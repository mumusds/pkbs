"""T7：标签索引、归一化、候选。规格：docs/04-PIPELINE.md 第 6 节（6.2–6.4、6.6）。"""
import json
import time
from pathlib import Path
from unittest import mock

from kb import manage, pipeline, quick
from kb import tags as T
from kb.config import Config, ConfigError
from kb.pipeline import Options, process_source
from kb.search import KBError
from tests.support import KBCase, MockLLM, TOML

WORDS = ["缓存", "队列", "索引", "事务", "分片", "副本", "选主", "快照", "回滚", "限流", "熔断", "降级", "网关", "路由", "鉴权",
         "审计", "加密", "压缩", "序列化", "调度"]


def note(n, tags="", extra="", topic=None):
    topic = topic or WORDS[n % len(WORDS)]
    body = f"这是第 {n} 篇笔记，讲{topic}在第 {n * 7919} 号系统里的做法和踩过的坑，前因后果都写在这里。" * 10
    return f"# 第 {n} 篇 {topic}笔记\n\n{body}\n\n{extra}\n\n" + (f"TAGS={tags}\n" if tags else "")


class TagCase(KBCase):
    def add(self, n, mtags="", extra="", **kw):
        kw.setdefault("category", "dev")
        r = process_source(self.cfg, self.store, self.write(f"n{n}.md", note(n, mtags, extra)), Options(**kw))
        self.assertIn(r["status"], ("archived",), r)
        return r

    def tags_of(self, r):
        return pipeline.read_frontmatter(self.root / self.store.get(r["id"])["doc_path"])[0].get("tags") or []

    def meta_of(self, r):
        return pipeline.read_frontmatter(self.root / self.store.get(r["id"])["doc_path"])[0]

    def index(self):
        return T.load_index(self.cfg, self.store, fresh=True)

    def put(self, n, tags, privacy="external", category="dev", **more):
        """不经过模型，直接放一篇带这些标签的文档（造大库用）。"""
        d = self.cfg.path("library") / category
        d.mkdir(parents=True, exist_ok=True)
        meta = {"id": f"{n:010x}", "title": f"文档 {n}", "category": category, "privacy": privacy, "tags": tags, **more}
        (d / f"d{n}.md").write_text(pipeline.render_doc(meta, f"# 文档 {n}\n\n正文 {n}\n"), encoding="utf-8")

    def norm(self, raw, from_model=True):
        return T.normalize(self.cfg, self.index(), raw, from_model=from_model)


class NormKeyTest(TagCase):
    def test_norm_key_basics(self):
        self.assertEqual(len({T.norm_key(t) for t in ("Kubernetes", "kubernetes ", "KUBERNETES", "Ｋubernetes")}), 1)

    def test_norm_key_keeps_plus_and_hash(self):
        self.assertEqual(len({T.norm_key(t) for t in ("C", "C++", "C#")}), 3)

    def test_norm_key_punct(self):
        self.assertEqual(len({T.norm_key(t) for t in ("Node.js", "nodejs", "node-js", "Node JS")}), 1)


class NormalizeTest(TagCase):
    def test_cleanup(self):
        self.put(1, ["Docker"])
        self.assertEqual(self.norm(["#docker", " “标签” ", "", "  ", None, {"a": 1}, 42]), ["Docker", "标签", "42"])
        long = "长" * 41
        self.assertEqual(self.norm([long]), [])                               # 模型给的超长：丢弃
        self.assertEqual(self.norm([long], from_model=False), ["长" * 40])    # 用户输入的：截断
        self.assertEqual(self.norm("不是列表"), [])
        self.assertEqual(self.norm(["多个   空格  的 标签", "《书名》"]), ["多个 空格 的 标签", "书名"])

    def test_stopwords_only_for_model(self):
        self.assertEqual(self.norm(["教程", "Docker", "Tutorial"]), ["Docker"])
        self.assertEqual(self.norm(["教程", "Docker"], from_model=False), ["教程", "Docker"])
        self.cfg["tags"]["stop"] = ["内部"]
        self.assertEqual(self.norm(["内部", "Docker"]), ["Docker"])

    def test_category_name_dropped(self):
        self.assertEqual(self.norm(["dev", "DEV", "Docker"]), ["Docker"])
        self.assertEqual(self.norm(["dev"], from_model=False), ["dev"])

    def test_builtin_alias(self):
        self.assertEqual(self.norm(["k8s", "K8S", "golang", "postgres", "nginx", "大模型"]),
                         ["Kubernetes", "Go", "PostgreSQL", "Nginx", "LLM"])
        self.assertEqual(self.norm(["c++", "C#", "c"]), ["C++", "C#", "c"])
        self.assertGreater(len(T.BUILTIN_ALIASES), 120)
        self.assertEqual(T.BUILTIN_ALIASES["docker-compose"], "Docker Compose")

    def test_config_alias_wins(self):
        self.assertEqual(self.norm(["es"]), ["Elasticsearch"])
        self.cfg["tags"]["aliases"] = {"ES": "ECMAScript", "容器编排": "Kubernetes"}
        self.assertEqual(self.norm(["es", "容器编排"]), ["ECMAScript", "Kubernetes"])
        self.cfg["tags"]["aliases"] = {"es": "es"}                             # 写成自己：取消内置的那条
        self.assertEqual(self.norm(["es"]), ["es"])

    def test_merge_alias_between(self):
        self.store.meta_set("tag_aliases", json.dumps({"postgres": "Postgres 数据库"}, ensure_ascii=False))
        self.assertEqual(self.norm(["postgres"]), ["Postgres 数据库"])         # 合并时记下的盖过内置的
        self.cfg["tags"]["aliases"] = {"postgres": "PG"}
        self.assertEqual(self.norm(["postgres"]), ["PG"])                      # 配置里的盖过合并记下的
        self.assertEqual(T.normalize(self.cfg, T.load_index(self.cfg), ["k8s"], from_model=True), ["Kubernetes"])   # 没有状态库也能用

    def test_existing_spelling_wins(self):
        self.put(1, ["FastAPI", "我的 写法"])
        self.assertEqual(self.norm(["fastapi", "我的写法", "fast-api"]), ["FastAPI", "我的 写法"])
        self.put(2, ["nginx"])
        self.put(3, ["nginx"])
        self.assertEqual(self.norm(["Nginx"]), ["nginx"])                      # 库里已经定下来的写法盖过内置表
        self.cfg["tags"]["aliases"] = {"nginx": "NGINX"}
        self.assertEqual(self.norm(["Nginx"]), ["NGINX"])                      # 但盖不过用户在配置里写的

    def test_dedupe_and_limit(self):
        got = self.norm(["k8s", "Redis", "Kubernetes", "甲", "redis", "乙", "丙", "丁", "戊"])
        self.assertEqual(got, ["Kubernetes", "Redis", "甲", "乙", "丙", "丁"])
        self.assertEqual(len(self.norm([f"用户{i}" for i in range(9)], from_model=False)), 9)

    def test_fewer_than_three_is_ok(self):
        self.assertEqual(self.norm(["只有一个"]), ["只有一个"])
        self.assertEqual(self.norm([]), [])

    def config(self, extra):
        f = Path(self.tmp.name) / "alias" / "kb.toml"
        f.parent.mkdir(exist_ok=True)
        f.write_text(TOML.format(url="http://127.0.0.1:9/v1", extra="") + extra, encoding="utf-8")
        return Config(f)

    def test_alias_cycle_is_config_error(self):
        with self.assertRaises(KBError) as cm:
            self.config('[tags.aliases]\n"a" = "b"\n"B" = "a"\n')
        self.assertIn("a → b → a", str(cm.exception))

    def test_alias_chain_resolved(self):
        cfg = self.config('[tags.aliases]\n"a" = "b"\n"b" = "C"\n"x" = "x"\n')
        self.assertEqual(cfg["tags"]["aliases"], {"a": "C", "b": "C", "x": "x"})
        self.assertEqual(T.normalize(cfg, T.load_index(cfg), ["A"], from_model=True), ["C"])


class IndexTest(TagCase):
    def test_counts_and_spelling(self):
        self.put(1, ["Docker", "甲"])
        self.put(2, ["Docker"], privacy="local", category="personal")
        self.put(3, ["docker", "docker"])
        idx = self.index()
        info = idx.tags[T.norm_key("docker")]
        self.assertEqual((info.name, info.count, info.count_public, info.user), ("Docker", 3, 2, 0))
        self.assertEqual(info.categories, {"dev": 2, "personal": 1})
        self.assertEqual(len(info.docs), 3)
        self.assertEqual(idx.public().tags[T.norm_key("docker")].count, 2)
        self.put(4, ["docker"], tags_by="user", tags_at="2026-12-01")
        self.put(5, ["docker"])
        self.assertEqual(self.index().tags["docker"].name, "docker")           # 次数多的写法赢
        self.put(6, ["Docker"])
        self.assertEqual(self.index().tags["docker"].name, "docker")           # 次数相同：用户改过的文档里的写法赢

    def test_excludes_review_links_collections(self):
        self.put(1, ["正常"])
        self.put(2, ["清单主题"], category="_collections")
        self.put(3, ["网址主题"], category="_links")
        self.put(4, ["备忘标签"], category="_memo")
        (self.cfg.path("review")).mkdir(parents=True, exist_ok=True)
        (self.cfg.path("review") / "x.md").write_text(pipeline.render_doc({"id": "r", "title": "草稿", "tags": ["草稿标签"]}, "正文"), encoding="utf-8")
        self.assertEqual(sorted(t.name for t in self.index().tags.values()), ["备忘标签", "正常"])

    def test_cache_file_written_and_reused(self):
        self.put(1, ["甲"])
        self.put(2, ["乙"])
        self.index()
        cache = self.cfg.path("state").parent / "tags.json"
        data = json.loads(cache.read_text(encoding="utf-8"))
        self.assertEqual((data["version"], sorted(data["files"])), (2, ["dev/d1.md", "dev/d2.md"]))
        with mock.patch.object(pipeline, "read_frontmatter", side_effect=AssertionError("不该重新读文件")):
            self.assertEqual(sorted(self.index().tags), ["乙", "甲"])

    def test_cache_sees_edit_remove_move(self):
        a, b, c = self.add(1, "甲,公共"), self.add(2, "乙,公共"), self.add(3, "丙,公共")
        self.assertEqual(self.index().tags["公共"].count, 3)
        manage.edit_item(self.cfg, self.store, a["id"], tags=["改过"])
        manage.remove_item(self.cfg, self.store, b["id"])
        manage.move_item(self.cfg, self.store, c["id"], "deploy")
        idx = self.index()
        self.assertEqual(sorted(idx.tags), ["丙", "公共", "改过"])
        self.assertEqual((idx.tags["公共"].count, idx.tags["公共"].categories), (1, {"deploy": 1}))
        self.assertEqual(idx.tags["改过"].user, 1)

    def test_corrupt_cache_rebuilds(self):
        self.put(1, ["甲"])
        cache = self.cfg.path("state").parent / "tags.json"
        for junk in ("乱码{{", '{"version": 99, "files": {}}', '{"version": 1, "files": [1]}', '{"version": 1, "files": {"dev/d1.md": 5}}'):
            cache.write_text(junk, encoding="utf-8")
            self.assertEqual(sorted(self.index().tags), ["甲"], junk)

    def test_memory_cache_only_when_enabled(self):
        self.put(1, ["甲"])
        with mock.patch.object(T, "MEMORY_TTL", 5.0):
            first = T.load_index(self.cfg, self.store)
            self.put(2, ["乙"])
            self.assertIs(T.load_index(self.cfg, self.store), first)                       # 5 秒内不重新扫
            self.assertEqual(sorted(T.load_index(self.cfg, self.store, fresh=True).tags), ["乙", "甲"])
        self.assertEqual(sorted(T.load_index(self.cfg, self.store).tags), ["乙", "甲"])      # 平时不用这层缓存


class CandidatesTest(TagCase):
    def big(self, n=60):
        for i in range(n):
            for k in range(1 + i % 5):                         # 使用次数 1 到 5 不等
                self.put(i * 10 + k, [f"标签{i:02d}甲乙"])
        self.put(9001, ["Redis"])
        self.put(9002, ["Kubernetes"])
        self.put(9003, ["Go"])

    def cand(self, text, title="", **kw):
        kw.setdefault("external", False)
        return T.candidates(self.cfg, self.index(), text, title, **kw)

    def test_all_when_few(self):
        for i in range(12):
            self.put(i, [f"词{i}"])
        self.assertEqual(len(self.cand("无关的正文")), 12)
        self.assertEqual(self.cand("x", external=True), self.cand("x"))
        self.assertEqual(T.candidates(self.cfg, T.TagIndex({}), "x", "", external=False), [])

    def test_literal_hit_ranks_first(self):
        self.big()
        got = [n for n, _ in self.cand("我们把 Redis 当缓存用，遇到了雪崩")]
        self.assertEqual(len(got), 40)
        self.assertEqual(got[0], "Redis")                      # 用得少，但正文里出现了：排在常用标签前面
        both = [n for n, _ in self.cand("别的内容", title="Redis 持久化")]
        self.assertEqual(both[0], "Redis")

    def test_alias_hit(self):
        self.big()
        got = [n for n, _ in self.cand("集群是用 k8s 搭的，没写全称")]
        self.assertEqual(got[0], "Kubernetes")
        self.cfg["tags"]["aliases"] = {"容器编排": "Kubernetes"}
        self.assertEqual([n for n, _ in self.cand("讲容器编排的一篇")][0], "Kubernetes")

    def test_ascii_word_boundary(self):
        self.big()
        self.assertNotIn("Go", [n for n, _ in self.cand("在 google 上搜到的 mongodb 文章")])
        self.assertEqual([n for n, _ in self.cand("用 Go 写的服务")][0], "Go")
        self.assertEqual([n for n, _ in self.cand("go.mod 里的依赖")][0], "Go")

    def test_fill_with_most_used(self):
        self.big()
        got = self.cand("Redis 和 Kubernetes 还有 Go")
        self.assertEqual(len(got), 40)
        self.assertEqual({n for n, _ in got[:3]}, {"Redis", "Kubernetes", "Go"})
        rest = [c for _, c in got[3:]]
        self.assertEqual(rest, sorted(rest, reverse=True))     # 其余按使用次数从高到低
        self.assertEqual(rest[0], 5)
        counts = {n: c for n, c in got}
        self.assertEqual(counts["Redis"], 1)

    def test_gram_overlap(self):
        self.big()
        self.put(9100, ["向量数据库"])
        got = [n for n, _ in self.cand("这篇讲向量库和数据库选型，没有出现完整的那个词")]
        self.assertLess(got.index("向量数据库"), 3)

    def test_category_bonus_and_limit(self):
        self.put(1, ["甲"], category="dev")
        self.put(2, ["乙"], category="deploy")
        self.assertEqual([n for n, _ in self.cand("无关", category="deploy")], ["乙", "甲"])
        self.assertEqual([n for n, _ in self.cand("无关", category="dev")], ["甲", "乙"])
        self.big()
        self.assertEqual(len(self.cand("Redis", limit=10)), 10)
        self.cfg["tags"]["max_candidates"] = 10
        section = T.prompt_sections(self.cfg, self.index(), "Redis", "", category=None, external=False)
        self.assertEqual(section.split("\n")[1].count("、"), 9)

    def test_deterministic(self):
        self.big()
        self.assertEqual(self.cand("Redis 和别的"), self.cand("Redis 和别的"))

    def test_external_hides_private_tags(self):
        self.put(1, ["公开的"])
        self.put(2, ["某种病", "公开的"], privacy="local", category="personal")
        self.assertEqual(self.cand("某种病 的记录", external=True), [("公开的", 1)])
        self.assertEqual(dict(self.cand("某种病 的记录")), {"某种病": 1, "公开的": 2})


class PromptTest(TagCase):
    def last(self):
        return [r for r in self.llm.requests if r["kind"] == "analyze"][-1]

    def test_candidates_in_prompt(self):
        self.add(1, "Kubernetes,Docker")
        self.assertNotIn("candidates", self.last())            # 空库入库第一篇：没有【已有标签】一节
        self.assertNotIn("【已有标签】", self.last()["text"])
        self.assertNotIn("【标签示例】", self.last()["text"])
        self.add(2)
        self.assertEqual(sorted(self.last()["candidates"]), ["Docker", "Kubernetes"])         # T34：不带用过几次
        self.assertLess(self.last()["text"].index("【已有标签】"), self.last()["text"].index("【来源】"))

    def test_examples_in_prompt(self):
        docs = [self.add(i, f"原{i}") for i in range(1, 7)]
        for i, r in enumerate(docs, start=1):
            manage.edit_item(self.cfg, self.store, r["id"], tags=[f"手改{i}", "共用"])
            pipeline.update_frontmatter(self.root / self.store.get(r["id"])["doc_path"], {"tags_at": f"2026-11-{i:02d}"})
        self.add(9)
        ex = self.last()["examples"]
        self.assertEqual(len(ex), 5)                           # 改过 6 篇：只给最近的 5 篇
        self.assertEqual(ex[0], f"《{self.store.get(docs[5]['id'])['title']}》→ 手改6、共用")
        self.assertFalse([e for e in ex if "手改1、" in e])

    def test_private_examples_not_sent_external(self):
        local = MockLLM()
        self.addCleanup(local.close)
        self.cfg.data["llm"]["local"] = {"base_url": local.url, "model": "mock-local"}
        secret = process_source(self.cfg, self.store, self.write("p.md", note(1, "某种病", topic="体检报告")), Options(private=True))
        self.assertEqual(secret["status"], "archived", secret)
        manage.edit_item(self.cfg, self.store, secret["id"], tags=["某种病", "家里的事"])
        self.add(2, category="dev")
        sent = self.llm.sent()
        for word in ("某种病", "家里的事", "体检报告"):
            self.assertNotIn(word, sent)                       # 外部模型看不到私密文档的标签和标题
        process_source(self.cfg, self.store, self.write("q.md", note(3, topic="另一份报告")), Options(private=True))
        self.assertIn("某种病", local.sent())                  # 本地模型分析时不受限
        self.assertIn("【标签示例】", local.sent())

    def test_mock_keywords_still_present(self):
        self.assertIn("入库编辑", pipeline.ANALYZE_SYSTEM)
        self.assertIn("3 到 6 个标签", pipeline.ANALYZE_SYSTEM)
        self.assertIn("英文文章保留英文标题，不要翻译", pipeline.ANALYZE_SYSTEM)      # T32：英文标题被译成中文
        self.assertIn("在前面补上产品或主题名", pipeline.ANALYZE_SYSTEM)              # 只说“沿用”时会得到“Pods”“13.1. Introduction”
        self.assertIn("【已有标签】", pipeline.ANALYZE_SYSTEM)


class CommonTagsTest(TagCase):
    """T34：用得多的标签（常用词）只在和这篇对得上时进候选，不拿来补名额。"""
    def keys(self, index):
        return {index.tags[k].name for k in index.common()}

    def test_threshold(self):
        for i in range(10):
            self.put(i, ["三篇"] if i < 3 else ["两篇"] if i < 5 else [f"别的{i}"])
        self.put(50, [])                                       # 没有标签的不算进分母
        self.put(51, [])
        self.assertEqual(self.keys(self.index()), {"三篇"})     # 不少于 3 篇，也不少于 10 篇的 10%
        for i in range(10, 40):
            self.put(i, [f"别的{i}"])
        self.assertEqual(self.keys(self.index()), set())       # 40 篇的 10% 是 4 篇：三篇不够了
        self.put(40, ["三篇"])
        self.put(41, ["三篇"])
        self.assertEqual(self.keys(self.index()), {"三篇"})                          # 42 篇里 5 篇

    def test_external_counts_public_only(self):
        for i in range(5):
            self.put(i, [f"别的{i}"])
        self.put(10, ["私事"], privacy="local", category="personal")
        self.put(11, ["私事", "常见"], privacy="local", category="personal")
        self.put(12, ["私事", "常见"], privacy="local", category="personal")
        self.put(13, ["常见"])
        self.assertEqual(self.keys(self.index()), {"私事", "常见"})
        self.assertEqual(self.keys(self.index().public()), set())                  # 非私密里“常见”只有 1 篇
        self.assertIn("常见", [n for n, _ in self.cand("无关", external=True)])
        self.assertNotIn("常见", [n for n, _ in self.cand("无关", external=False)])

    def cand(self, text, title="", **kw):
        kw.setdefault("external", False)
        return T.candidates(self.cfg, self.index(), text, title, **kw)

    def small(self):
        for i in range(10):
            self.put(i, ["性能优化", f"词{i}"] if i < 4 else [f"词{i}"])

    def test_small_library_only_when_related(self):
        self.small()
        got = [n for n, _ in self.cand("Python 描述符是怎么工作的", "Descriptor Guide")]
        self.assertNotIn("性能优化", got)                                          # 全库不到 40 个也不全给
        self.assertEqual(len(got), 10)                                             # 别的标签照旧全给
        self.assertEqual(self.cand("讲这次的性能优化")[0][0], "性能优化")            # 正文里出现了
        self.assertEqual(self.cand("别的", title="一次性能优化的记录")[0][0], "性能优化")
        self.assertIn("性能优化", [n for n, _ in self.cand("先看性能，再谈优化")])   # 中文字面重合过半

    def test_big_library_not_used_to_fill(self):
        CandidatesTest.big(self)
        for i in range(40):
            self.put(20000 + i, ["数据库"])                     # 223 篇里 40 篇：常用词
        self.assertIn("数据库", self.keys(self.index()))
        got = self.cand("Redis 和 Kubernetes 还有 Go")
        self.assertEqual(len(got), 40)
        self.assertNotIn("数据库", [n for n, _ in got])                             # 用得最多，但不拿来补名额
        rest = [c for _, c in got[3:]]
        self.assertEqual(rest, sorted(rest, reverse=True))                         # 别的标签补名额照旧
        self.assertEqual(rest[0], 5)
        got = self.cand("把 Redis 当数据库用")
        self.assertEqual(len(got), 40)
        self.assertEqual({n for n, _ in got[:2]}, {"Redis", "数据库"})

    def test_prompt_has_no_counts(self):
        self.small()
        section = T.prompt_sections(self.cfg, self.index(), "讲性能优化", "", category=None, external=False)
        first, names = section.split("\n")[:2]
        self.assertEqual(first, "【已有标签】")
        self.assertNotRegex(names, r"\(\d+\)")
        self.assertEqual(names.split("、")[0], "性能优化")

    def test_prompt_sentences(self):
        sys = pipeline.ANALYZE_SYSTEM
        self.assertIn("说的就是这篇内容的，照抄它的写法", sys)
        self.assertNotIn("意思相同或足够贴切的，必须照抄", sys)
        self.assertIn("标签写这篇主要讲的东西。很多文章都沾边的词（比如“性能优化”“数据库”），只有这篇主要讲它时才用", sys)
        self.assertIn("大小写不同可能是不同的词（ReAct 和 React）：不是同一个东西就不要照抄", sys)
        self.assertIn("大小写不同可能是不同的词（ReAct 和 React）", quick.LINK_SYSTEM)
        self.assertNotIn("必须照抄", quick.LINK_SYSTEM)


class CaseSensitiveTest(TagCase):
    """T34：ReAct 和 React 分开；其余标签仍然不分大小写。"""
    def test_three_spellings(self):
        self.put(1, ["ReAct"])
        self.assertEqual(self.norm(["React"]), ["React"])                          # 以前会被改成库里的 ReAct
        self.assertEqual(self.norm(["ReAct"]), ["ReAct"])
        self.assertEqual(self.norm(["react"]), ["React"])
        self.assertEqual(self.norm(["REACT"]), ["React"])
        self.assertEqual(self.norm(["React", "ReAct"]), ["React", "ReAct"])        # 两个都留
        self.put(2, ["React"])
        index = self.index()
        self.assertEqual(sorted(t.name for t in index.tags.values()), ["ReAct", "React"])
        self.assertEqual(self.norm(["ReAct", "react"]), ["ReAct", "React"])
        self.assertEqual(T.combine(["ReAct"], ["React", "react"], exact=index.exact), ["ReAct", "React"])
        self.assertEqual(len({T.norm_key(t) for t in ("Javascript", "JavaScript", "javascript")}), 1)   # 别的照旧不分大小写

    def test_builtin_words(self):
        self.put(1, ["LoRA"])
        self.assertEqual(self.norm(["LoRa", "LoRA", "PaLM"]), ["LoRa", "LoRA", "PaLM"])
        self.assertEqual(self.norm(["lora"]), ["lora"])                            # 不是表里的写法：不归到哪一个
        self.assertEqual(self.norm(["palm"]), ["palm"])

    def test_keys_never_collide(self):
        for word in T.CASE_SENSITIVE:
            k = T.norm_key(word)
            self.assertNotEqual(k, T.norm_key(word.lower()))
            self.assertNotEqual(k, T.norm_key(k))                                  # 普通写法算出来的键里没有括号

    def test_no_alias_lookup(self):
        self.cfg["tags"]["aliases"] = {"lora": "低功耗广域网", "palm": "Palm OS"}
        self.assertEqual(self.norm(["LoRA", "lora"]), ["LoRA", "低功耗广域网"])
        self.assertEqual(self.norm(["PaLM", "Palm"]), ["PaLM", "Palm OS"])

    def test_config_appends(self):
        self.cfg["tags"]["case_sensitive"] = ["ARC", "Arc"]
        self.put(1, ["ARC"])
        self.assertEqual(self.norm(["Arc", "ARC", "arc"]), ["Arc", "ARC", "arc"])
        self.assertEqual(self.norm(["ReAct"]), ["ReAct"])                           # 内置的还在
        self.assertEqual(T.case_sensitive(self.cfg), frozenset({"ReAct", "LoRA", "LoRa", "PaLM", "ARC", "Arc"}))

    def test_bad_config(self):
        toml = (self.root / "kb.toml").read_text(encoding="utf-8")
        for bad in ('"ReAct"', '[1, 2]'):
            (self.root / "kb.toml").write_text(toml.replace("[categories.deploy]", f"[tags]\ncase_sensitive = {bad}\n[categories.deploy]"),
                                               encoding="utf-8")
            with self.assertRaises((SystemExit, ConfigError)) as e:          # 不是一组值的，T88 的类型检查先拦下
                Config(self.root / "kb.toml")
            self.assertIn("case_sensitive", str(e.exception))
        (self.root / "kb.toml").write_text(toml.replace("[categories.deploy]", '[tags]\ncase_sensitive = ["ARC"]\n[categories.deploy]'),
                                           encoding="utf-8")
        self.assertIn("ARC", T.case_sensitive(Config(self.root / "kb.toml")))

    def test_candidates_match_case(self):
        CandidatesTest.big(self)
        self.put(9101, ["ReAct"])
        self.put(9102, ["React"])
        cand = lambda text, title="": [n for n, _ in T.candidates(self.cfg, self.index(), text, title, external=False)]   # noqa: E731
        got = cand("Thinking in React：先画组件树，再找状态放在哪")
        self.assertEqual(got[0], "React")
        self.assertNotIn("ReAct", got)                                             # 讲 React 的文章看不到 ReAct
        got = cand("ReAct 让模型交替地推理和行动")
        self.assertEqual(got[0], "ReAct")
        self.assertNotIn("React", got)                                             # 讲 Agent 的文章里的 ReAct 不算 React
        got = cand("react hooks 的用法", title="")
        self.assertEqual(got[0], "React")
        self.assertNotIn("ReAct", got)

    def test_merge_and_alias_do_not_touch_react(self):
        self.put(1, ["ReAct"])
        self.put(2, ["React"])
        res = T.merge(self.cfg, self.store, ["ReAct"], "Agent 模式")
        self.assertEqual(res["changed"], 1)
        self.assertEqual(sorted(t.name for t in self.index().tags.values()), ["Agent 模式", "React"])
        self.assertNotIn("react", T.recorded_aliases(self.store))                 # 记下 react 会把以后的 React 也改走
        self.assertEqual(self.norm(["React", "ReAct"]), ["React", "ReAct"])
        with self.assertRaises(KBError):
            T.alias(self.cfg, self.store, "LoRA", "微调")
        T.alias(self.cfg, self.store, "Reason and Act", "ReAct")                  # 指向表里的写法可以
        self.assertEqual(self.norm(["reason and act"]), ["ReAct"])
        self.assertEqual(self.norm(["react"]), ["React"])

    def test_related_and_review_keep_them_apart(self):
        from kb import related, review
        target = {"tag_keys": [T.norm_key("ReAct")]}
        self.assertIsNone(related.same_tags(target, {"tags": ["React"]}, {}))
        self.assertIsNotNone(related.same_tags(target, {"tags": ["ReAct"]}, {}))
        added = [{"title": "LLM Agent", "tags": ["ReAct"]}]
        self.assertEqual(list(review.by_shared_tags([{"title": "Thinking in React", "tags": ["React"]}], added, 7)), [])
        self.assertEqual(len(list(review.by_shared_tags([{"title": "另一篇 Agent", "tags": ["ReAct"]}], added, 7))), 1)

    def test_not_dup_and_check(self):
        self.put(1, ["LoRA"])
        self.put(2, ["LoRa"])
        self.put(3, ["ReAct"])
        self.put(4, ["React"])
        groups = [sorted(e["name"] for e in d["tags"]) for d in T.check(self.cfg, self.index())["duplicates"]]
        self.assertNotIn(["LoRA", "LoRa"], groups)                                 # 表里的两个写法本来就是两个词
        T.not_dup(self.cfg, self.store, "ReAct", "React")
        self.assertIn(frozenset({"(ReAct)", "react"}), self.index().not_dup)
        with self.assertRaises(KBError):
            T.not_dup(self.cfg, self.store, "React", "react")


class ReuseTest(TagCase):
    def test_three_spellings_one_tag(self):
        docs = [self.add(i, t) for i, t in enumerate(("Kubernetes", "k8s", "K8S", "kubernetes"), start=1)]
        for r in docs:
            self.assertEqual(self.tags_of(r), ["Kubernetes"])
        idx = self.index()
        self.assertEqual([(t.name, t.count) for t in idx.tags.values()], [("Kubernetes", 4)])

    def test_user_alias_for_chinese(self):
        self.cfg["tags"]["aliases"] = {"容器编排": "Kubernetes"}
        self.assertEqual(self.tags_of(self.add(1, "容器编排,教程,dev")), ["Kubernetes"])

    def test_user_tags_go_first(self):
        r = self.add(1, "甲,乙,丙,丁,戊,己,庚", tags=("我的标签", "k8s"), topics=("某清单",))
        meta = self.meta_of(r)
        self.assertEqual(meta["tags"], ["某清单", "我的标签", "Kubernetes", "甲", "乙", "丙", "丁", "戊", "己"])   # 模型的最多 6 个
        self.assertEqual(meta["user_tags"], ["某清单", "我的标签", "Kubernetes"])
        self.assertNotIn("tags_by", meta)
        many = self.add(2, "甲,乙,丙,丁,戊,己", tags=tuple(f"用户{i}" for i in range(8)))
        self.assertEqual(len(self.tags_of(many)), 10)

    def test_memo_tags_normalized(self):
        res = quick.save_memo(self.cfg, self.store, "记一下：集群证书下个月到期", tags=["k8s", " #证书 ", "K8S"])
        self.assertEqual(self.tags_of(res), ["Kubernetes", "证书"])

    def test_model_garbage_is_harmless(self):
        for junk in ("", ",,,", "教程,笔记"):
            self.assertEqual(self.tags_of(self.add(hash(junk) % 1000 + 10, junk or " ")) if junk else [], [])
        with mock.patch.object(pipeline.LLM, "chat_json", return_value={"tags": "不是列表", "category": "dev", "confidence": 1}):
            r = process_source(self.cfg, self.store, self.write("g.md", note(77)), Options(category="dev"))
        self.assertEqual(self.tags_of(r), [])


class UserTagsTest(TagCase):
    def test_edit_sets_tags_by_user(self):
        r = self.add(1, "甲,乙")
        manage.edit_item(self.cfg, self.store, r["id"], tags=["k8s", "乙", " 新的 "])
        meta = self.meta_of(r)
        self.assertEqual(meta["tags"], ["Kubernetes", "乙", "新的"])            # 用户输入的也归一化
        self.assertEqual((meta["tags_by"], meta["tags_at"]), ("user", time.strftime("%Y-%m-%d")))

    def test_edit_same_tags_does_not_set(self):
        r = self.add(1, "甲,乙")
        manage.edit_item(self.cfg, self.store, r["id"], tags=["甲", "乙"], note="只改备注")
        self.assertNotIn("tags_by", self.meta_of(r))
        manage.edit_item(self.cfg, self.store, r["id"], title="只改标题")
        self.assertNotIn("tags_by", self.meta_of(r))
        manage.edit_item(self.cfg, self.store, r["id"], tags=["乙", "甲"])       # 换了顺序也算改
        self.assertEqual(self.meta_of(r)["tags_by"], "user")

    def reprocess(self, r, n, tags, **kw):
        kw.setdefault("category", "dev")
        return process_source(self.cfg, self.store, self.write(f"n{n}.md", note(n, tags, extra="内容更新了。")), Options(force=True, **kw))

    def test_reprocess_keeps_user_tags_exactly(self):
        r = self.add(1, "甲,乙")
        manage.edit_item(self.cfg, self.store, r["id"], tags=["我定的", "乙", "还有这个"])
        pipeline.update_frontmatter(self.root / self.store.get(r["id"])["doc_path"], {"tags_at": "2026-11-11"})
        again = self.reprocess(r, 1, "模型这次,给了别的")
        self.assertEqual(again["id"], r["id"])
        meta = self.meta_of(r)
        self.assertEqual(meta["tags"], ["我定的", "乙", "还有这个"])
        self.assertEqual((meta["tags_by"], meta["tags_at"]), ("user", "2026-11-11"))

    def test_reprocess_adds_new_topic(self):
        r = self.add(1, "甲,乙")
        manage.edit_item(self.cfg, self.store, r["id"], tags=["我定的", "乙"])
        self.reprocess(r, 1, "模型这次", topics=("新清单", "乙"))
        self.assertEqual(self.tags_of(r), ["我定的", "乙", "新清单"])

    def test_reprocess_without_user_edit_recomputes(self):
        r = self.add(1, "甲,乙", tags=("入库时给的",))
        self.assertEqual(self.tags_of(r), ["入库时给的", "甲", "乙"])
        self.reprocess(r, 1, "丙")
        meta = self.meta_of(r)
        self.assertEqual(meta["tags"], ["入库时给的", "丙"])                    # 模型的用新的；用户入库时给的还在
        self.assertEqual(meta["user_tags"], ["入库时给的"])
        self.assertNotIn("tags_by", meta)

    def test_refresh_does_not_accumulate(self):
        from kb import refresh
        html = "<html><head><title>缓存笔记</title></head><body><article><h1>缓存笔记</h1>{}</article></body></html>"
        para = lambda v, tags: "".join(f"<p>第 {v} 版第 {i} 段：{WORDS[(v * 3 + i) % 20]}要配合{WORDS[(v * 7 + i + 5) % 20]}一起看，否则迟早出问题，这是第 {v * 131 + i} 次踩坑后记下的。</p>" for i in range(12)) + f"<p>TAGS={tags}</p>"   # noqa: E731
        url = "https://example.com/cache"
        r = process_source(self.cfg, self.store, url, Options(category="dev", prefetched=html.format(para(0, "甲,乙")).encode()))
        self.assertEqual(self.tags_of(r), ["甲", "乙"])
        for v, tags in ((1, "丙,丁"), (2, "戊,己"), (3, "庚,辛")):
            data = html.format(para(v, tags)).encode()
            with mock.patch("kb.fetch.fetch", return_value=(data, url, "text/html; charset=utf-8", "direct")):
                res = refresh.check_one(self.cfg, self.store, self.store.get(r["id"]))
            self.assertEqual(res["result"], "updated", res)
        self.assertEqual(self.tags_of(r), ["庚", "辛"])                         # 不随更新次数越积越多
