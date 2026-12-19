"""T8：标签的体检、合并、别名、命令和接口。规格：docs/04-PIPELINE.md 6.5、6.7；docs/05-API.md 5.1。"""
import contextlib
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import manage, pipeline, server, webadmin
from kb import tags as T
from kb.pipeline import Options, process_source
from kb.search import KBError
from tests.test_server import ServerCase
from tests.test_tags import TagCase, note

OLD = (datetime.date.today() - datetime.timedelta(days=40)).isoformat()
NEW = (datetime.date.today() - datetime.timedelta(days=10)).isoformat()


class ManageCase(TagCase):
    def fm(self, rel):
        return pipeline.read_frontmatter(self.cfg.path("library") / rel)[0]

    def lib_tags(self, n, category="dev"):
        return self.fm(f"{category}/d{n}.md").get("tags") or []

    def check(self):
        return T.check(self.cfg, self.index())

    def group(self, *names):
        """体检结果里正好由这几个标签组成的那一组；没有就是 None。"""
        for g in self.check()["duplicates"]:
            if {e["name"] for e in g["tags"]} == set(names):
                return g
        return None

    def assertFlag(self, a, b, rule, confidence):
        g = self.group(a, b)
        self.assertIsNotNone(g, f"{a} / {b} 应该被列出：{self.check()['duplicates']}")
        self.assertEqual((g["rule"], g["confidence"]), (rule, confidence), g)
        return g

    def pair(self, a, b, na=2, nb=1, base=100):
        for i in range(na):
            self.put(base + i, [a, f"别的{base + i}"])
        for i in range(nb):
            self.put(base + 50 + i, [b, f"别的{base + 50 + i}"])


class MergeTest(ManageCase):
    def test_rewrites_library_and_review(self):
        self.put(1, ["k8s", "甲"])
        self.put(2, ["乙", "k8s"], privacy="local", category="personal")
        self.cfg.path("review").mkdir(parents=True, exist_ok=True)
        draft = self.cfg.path("review") / "x.md"
        draft.write_text(pipeline.render_doc({"id": "r1", "title": "草稿", "tags": ["k8s"], "user_tags": ["k8s", "丙"]}, "正文"), encoding="utf-8")
        res = T.merge(self.cfg, self.store, ["k8s"], "Kubernetes")
        self.assertEqual((res["to"], res["merged"], res["changed"], res["touched"]), ("Kubernetes", ["k8s"], 3, 2))
        self.assertIn("改了 3 篇", res["message"])
        self.assertEqual(self.lib_tags(1), ["Kubernetes", "甲"])
        self.assertEqual(self.lib_tags(2, "personal"), ["乙", "Kubernetes"])      # 私密文档一样改
        meta = pipeline.read_frontmatter(draft)[0]
        self.assertEqual((meta["tags"], meta["user_tags"]), (["Kubernetes"], ["Kubernetes", "丙"]))
        self.assertNotIn("id", json.dumps(res))                                  # 结果里只有篇数

    def test_dedupes_when_both_present(self):
        self.put(1, ["甲", "k8s", "乙", "Kubernetes"])
        self.put(2, ["kubernetes", "k8s"])
        T.merge(self.cfg, self.store, ["k8s"], "Kubernetes")
        self.assertEqual(self.lib_tags(1), ["甲", "Kubernetes", "乙"])            # 位置是先出现的那个
        self.assertEqual(self.lib_tags(2), ["Kubernetes"])                       # 重复时写法用目标的

    def test_records_alias_for_future(self):
        self.put(1, ["容器网络"])
        res = T.merge(self.cfg, self.store, ["容器网络"], "CNI")
        self.assertEqual(res["aliases_added"], 1)
        self.assertEqual(T.recorded_aliases(self.store), {"容器网络": "CNI"})
        self.assertEqual(self.tags_of(self.add(5, "容器网络,别的")), ["CNI", "别的"])

    def test_no_alias_flag(self):
        self.put(1, ["容器网络"])
        res = T.merge(self.cfg, self.store, ["容器网络"], "CNI", alias=False)
        self.assertEqual((res["changed"], res["aliases_added"]), (1, 0))
        self.assertEqual(T.recorded_aliases(self.store), {})

    def test_no_alias_chain(self):
        self.put(1, ["a甲"])
        T.merge(self.cfg, self.store, ["a甲"], "b乙")
        T.merge(self.cfg, self.store, ["b乙"], "c丙")
        self.assertEqual(T.recorded_aliases(self.store), {"a甲": "c丙", "b乙": "c丙"})
        self.assertEqual(self.lib_tags(1), ["c丙"])
        self.assertEqual(self.tags_of(self.add(5, "A甲")), ["c丙"])

    def test_merge_against_builtin_alias(self):
        """把 Kubernetes 合并到 k8s：和内置表的方向相反，以后入库也要听用户的。"""
        self.put(1, ["Kubernetes"])
        self.put(2, ["K8S"])
        res = T.merge(self.cfg, self.store, ["K8S", "Kubernetes"], "k8s")
        self.assertEqual(sorted(res["merged"]), ["K8S", "Kubernetes"])
        self.assertEqual((self.lib_tags(1), self.lib_tags(2)), (["k8s"], ["k8s"]))
        for spelling in ("Kubernetes", "K8s", "kube", "kubernetes"):
            self.assertEqual(self.norm([spelling]), ["k8s"], spelling)

    def test_case_only_merge(self):
        self.put(1, ["redis", "甲"])
        self.put(2, ["Redis"])
        self.put(3, ["redis "])
        res = T.merge(self.cfg, self.store, ["redis", "redis "], "Redis")
        self.assertEqual(res["changed"], 2)
        self.assertEqual([self.lib_tags(n) for n in (1, 2, 3)], [["Redis", "甲"], ["Redis"], ["Redis"]])
        self.assertEqual(self.norm(["redis"]), ["Redis"])

    def test_rename_to_new_tag(self):
        self.put(1, ["旧名字"])
        T.merge(self.cfg, self.store, ["旧名字"], "新名字")
        self.assertEqual(self.lib_tags(1), ["新名字"])

    def test_unknown_source_fails(self):
        self.put(1, ["甲"])
        before = (self.cfg.path("library") / "dev/d1.md").stat().st_mtime_ns
        with self.assertRaises(KBError) as cm:
            T.merge(self.cfg, self.store, ["没有的"], "甲")
        self.assertEqual(cm.exception.code, 404)
        self.assertEqual((self.cfg.path("library") / "dev/d1.md").stat().st_mtime_ns, before)
        self.assertEqual(T.recorded_aliases(self.store), {})
        res = T.merge(self.cfg, self.store, ["没有的", "甲"], "乙")               # 有一个存在就行；merged 只列存在的
        self.assertEqual(res["merged"], ["甲"])

    def test_into_itself_fails(self):
        self.put(1, ["甲"])
        for src, to in ((["甲"], "甲"), (["乙", "甲"], "甲"), ([], "甲"), (["甲"], " ")):
            with self.assertRaises(KBError):
                T.merge(self.cfg, self.store, src, to)
        self.assertEqual(self.lib_tags(1), ["甲"])

    def test_dry_run_changes_nothing(self):
        self.put(1, ["k8s"])
        self.put(2, ["k8s"])
        files = {p: p.read_bytes() for p in self.cfg.path("library").rglob("*.md")}
        res = T.merge(self.cfg, self.store, ["k8s"], "Kubernetes", dry_run=True)
        self.assertEqual((res["changed"], res["touched"], res["aliases_added"]), (2, 2, 0))
        self.assertEqual({p: p.read_bytes() for p in files}, files)
        self.assertEqual(T.recorded_aliases(self.store), {})

    def test_links_and_collections_untouched(self):
        self.put(1, ["k8s"])
        self.put(2, ["k8s"], category="_links")
        self.put(3, ["k8s"], category="_collections")
        self.put(4, ["k8s"], category="_memo")
        self.assertEqual(T.merge(self.cfg, self.store, ["k8s"], "Kubernetes")["changed"], 2)
        self.assertEqual([self.lib_tags(n, c) for n, c in ((2, "_links"), (3, "_collections"), (4, "_memo"))],
                         [["k8s"], ["k8s"], ["Kubernetes"]])

    def test_merge_keeps_tags_by(self):
        a, b = self.add(1, "容器网络,甲"), self.add(2, "容器网络,乙")
        manage.edit_item(self.cfg, self.store, a["id"], tags=["容器网络", "我定的"])
        pipeline.update_frontmatter(self.root / self.store.get(a["id"])["doc_path"], {"tags_at": "2026-11-11"})
        T.merge(self.cfg, self.store, ["容器网络"], "CNI")
        ma, mb = self.meta_of(a), self.meta_of(b)
        self.assertEqual((ma["tags"], ma["tags_by"], ma["tags_at"]), (["CNI", "我定的"], "user", "2026-11-11"))
        self.assertEqual(mb["tags"], ["CNI", "乙"])
        self.assertNotIn("tags_by", mb)                                          # 合并不算手动改

    def test_config_conflict_is_reported(self):
        self.cfg["tags"]["aliases"] = {"容器网络": "Container Network"}
        self.put(1, ["容器网络"])
        res = T.merge(self.cfg, self.store, ["容器网络"], "CNI")
        self.assertIn("kb.toml", res["message"])

    def test_alias_and_unalias(self):
        self.put(1, ["容器编排"])
        res = T.alias(self.cfg, self.store, " 容器编排 ", "Kubernetes")
        self.assertEqual((res["alias"], res["tag"]), ("容器编排", "Kubernetes"))
        self.assertEqual(self.lib_tags(1), ["容器编排"])                          # 现有文档没动
        self.assertEqual(self.norm(["容器编排"]), ["Kubernetes"])
        for bad in (("", "x"), ("x", ""), ("x", "x")):
            with self.assertRaises(KBError):
                T.alias(self.cfg, self.store, *bad)
        self.assertTrue(T.unalias(self.cfg, self.store, "容器编排"))
        self.assertFalse(T.unalias(self.cfg, self.store, "容器编排"))
        self.assertFalse(T.unalias(self.cfg, self.store, "k8s"))                 # 内置的删不了
        self.assertEqual(self.norm(["容器编排"]), ["容器编排"])

    def test_takes_write_lock(self):
        self.put(1, ["k8s"])
        code = textwrap.dedent(f"""
            import time
            from pathlib import Path
            from kb.config import Config
            from kb.manage import write_lock
            with write_lock(Config(Path({str(self.root / 'kb.toml')!r})), "另一个进程"):
                print("locked", flush=True)
                time.sleep(30)
        """)
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=env)
        try:
            self.assertEqual(p.stdout.readline().strip(), "locked")
            run = lambda *a: subprocess.run([sys.executable, "-m", "kb", "--config", str(self.root / "kb.toml"), "tags", *a],   # noqa: E731
                                            capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(run("--json").returncode, 0)                        # 列出和体检不拿锁
            self.assertEqual(run("check").returncode, 0)
            with mock.patch.object(manage, "write_lock", side_effect=KBError("另一个进程正在写入")) as lock, \
                    mock.patch.object(cli, "write_lock", lock), \
                    mock.patch.object(sys, "argv", ["kb", "--config", str(self.root / "kb.toml"), "tags", "merge", "k8s", "--to", "Kubernetes"]), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(cli.main(), 1)
            self.assertIn("另一个进程", err.getvalue())
            self.assertEqual(lock.call_args.kwargs["name"], "write")
            self.assertEqual(self.lib_tags(1), ["k8s"])
        finally:
            p.kill()
            p.wait()
            p.stdout.close()

    def test_cards_not_regenerated(self):
        """合并只改头部：下次同步沿用流程卡，不重新调用模型。不需要 qmd（索引那一步跳过），也不碰本机的 qmd 索引。"""
        a = self.add(1, "容器网络,甲")
        with mock.patch.object(shutil, "which", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            cli.cmd_sync(self.cfg, self.store, None)             # 没有 qmd 时返回 1（索引没更新），流程卡照常生成
        calls = len([r for r in self.llm.requests if r["kind"] == "other"])
        self.assertGreater(calls, 0)
        ready = next(self.cfg.path("ready").rglob("*.md"))
        before = ready.read_bytes()
        T.merge(self.cfg, self.store, ["容器网络"], "CNI")
        with mock.patch.object(shutil, "which", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            cli.cmd_sync(self.cfg, self.store, None)
        self.assertEqual(len([r for r in self.llm.requests if r["kind"] == "other"]), calls)
        self.assertEqual(ready.read_bytes(), before)               # 标签不在检索文件里（T37）：不用重算向量
        self.assertNotIn("CNI", before.decode("utf-8"))
        self.assertIn("CNI", T.head_index(self.cfg, self.store, fresh=True)[a["id"]]["tags"])      # 查找时从头部取
        self.assertTrue(a)


class CheckTest(ManageCase):
    def test_r1_spelling(self):
        self.put(1, ["Redis"])
        self.put(2, ["Redis"])
        self.put(3, ["redis "])
        g = self.assertFlag("Redis", "redis ", "R1", "sure")
        self.assertEqual((g["suggest"], g["tags"][0]), ("Redis", {"name": "Redis", "count": 2, "user": 0}))
        self.put(4, ["Node.js"])
        self.put(5, ["nodejs"])
        self.assertEqual(self.assertFlag("Node.js", "nodejs", "R1", "sure")["reason"], "只差空白或标点")

    def test_r2_alias(self):
        self.pair("PostgreSQL", "postgres")
        g = self.assertFlag("postgres", "PostgreSQL", "R2", "sure")
        self.assertEqual(g["suggest"], "PostgreSQL")
        self.pair("k8s", "Kubernetes", base=300)                                 # 内置表里有，算 R2 而不是 R6
        self.assertFlag("k8s", "Kubernetes", "R2", "sure")
        self.pair("js", "ECMAScript 语言", base=500)
        self.assertIsNone(self.group("js", "ECMAScript 语言"))
        self.store.meta_set("tag_aliases", json.dumps({"ecmascript 语言": "JavaScript"}, ensure_ascii=False))
        # 两个指向同一个规范写法，库里却没有那个写法：T98 起只提醒，不算“确定”（并到哪个都会把别名表带偏）
        self.assertFlag("js", "ECMAScript 语言", "R2", "likely")

    def test_r3_plural(self):
        self.pair("container", "containers")
        self.assertFlag("container", "containers", "R3", "likely")
        self.pair("box", "boxes", base=300)
        self.assertFlag("box", "boxes", "R3", "likely")
        self.pair("go", "gos", base=500)
        self.assertIsNone(self.group("go", "gos"))                               # 太短

    def test_r4_edit_distance(self):
        self.pair("Kubernetes", "Kubernetis")
        g = self.assertFlag("Kubernetes", "Kubernetis", "R4", "likely")
        self.assertEqual(g["suggest"], "Kubernetes")
        self.pair("gitlab", "gtilab", base=300)                                  # 相邻两个字母对调算一步
        self.assertFlag("gitlab", "gtilab", "R4", "likely")

    def test_r4_long(self):
        self.pair("elasticsearch", "elastcsearch")
        self.assertFlag("elasticsearch", "elastcsearch", "R4", "likely")
        self.pair("observability", "observabxyzty", base=300)                    # 距离 3
        self.assertIsNone(self.group("observability", "observabxyzty"))
        self.pair("terraform", "terrafrm", base=500)
        self.assertFlag("terraform", "terrafrm", "R4", "likely")

    def test_r4_short_not_flagged(self):
        self.pair("vue", "vie")
        self.pair("rust", "ruby", base=300)
        self.pair("java", "lava", base=500)
        self.assertEqual(self.check()["duplicates"], [])

    def test_r4_digits_not_flagged(self):
        self.pair("python2", "python3")
        self.pair("http2", "http3", base=300)
        self.pair("gpt4", "gpt5", base=500)
        self.pair("ipv4 地址", "ipv6 地址", base=700)
        self.assertEqual(self.check()["duplicates"], [])

    def test_r4_cjk(self):
        self.pair("机器学习", "机械学习")
        self.assertFlag("机器学习", "机械学习", "R4", "likely")
        self.pair("缓存", "缓冲", base=300)
        self.pair("前端", "后端", base=500)
        self.assertIsNone(self.group("缓存", "缓冲"))                             # 两个字的词差一个字不列
        self.assertIsNone(self.group("前端", "后端"))

    def test_r5_initials(self):
        self.pair("Continuous Integration", "CI")
        g = self.assertFlag("CI", "Continuous Integration", "R5", "likely")
        self.assertIn("首字母", g["reason"])
        self.pair("MachineLearning", "ML", base=300)                             # 驼峰也拆
        self.assertFlag("ML", "MachineLearning", "R5", "likely")

    def test_r6_numeronym(self):
        self.pair("accessibility", "a11y")
        self.assertFlag("a11y", "accessibility", "R6", "likely")
        self.pair("observability", "o11y", base=300)
        self.assertFlag("o11y", "observability", "R6", "likely")
        self.pair("localization", "l9n", base=500)                               # 数字对不上
        self.assertIsNone(self.group("l9n", "localization"))

    def test_cooccurrence_downgrades(self):
        self.pair("container", "containers")
        self.put(1, ["Docker", "Dockers"])
        self.put(2, ["Dockers", "Docker"])
        self.put(3, ["Docker"])
        g = self.assertFlag("Docker", "Dockers", "R3", "unlikely")
        self.assertIn("2 篇", g["reason"])
        self.assertEqual(self.check()["duplicates"][-1], g)                      # 排最后
        self.assertIn("[可能不是重复] Docker (3) / Dockers (2)", T.format_check(self.check()))

    def test_direction_prefers_user_then_count(self):
        self.pair("Kubernetes", "Kubernetis", na=3, nb=1)
        self.assertEqual(self.group("Kubernetes", "Kubernetis")["suggest"], "Kubernetes")       # 次数多的
        self.put(900, ["Kubernetis"], tags_by="user", tags_at="2026-12-01")
        g = self.group("Kubernetes", "Kubernetis")
        self.assertEqual(g["suggest"], "Kubernetis")                             # 用户改过的文档在用的
        self.assertEqual({e["name"]: e["user"] for e in g["tags"]}, {"Kubernetes": 0, "Kubernetis": 1})

    def test_singletons(self):
        self.put(1, ["向量数据库"], captured_at=OLD)
        self.put(2, ["向量数据库"], captured_at=OLD)
        self.put(3, ["向量数据库选型", "向量数据库"], captured_at=OLD)
        self.put(4, ["孤零零的"], captured_at=OLD)
        self.put(5, ["新来的"], captured_at=NEW)
        self.put(6, ["用户定的"], captured_at=OLD, tags_by="user", tags_at=OLD)
        got = {s["name"]: s for s in self.check()["singletons"]}
        self.assertEqual(sorted(got), ["向量数据库选型", "孤零零的"])
        self.assertEqual(got["向量数据库选型"], {"name": "向量数据库选型", "id": f"{3:010x}", "title": "文档 3", "suggest": "向量数据库"})
        self.assertEqual(got["孤零零的"]["suggest"], "")
        text = T.format_check(self.check())
        self.assertIn("只用过一次（2 个，入库超过 30 天）", text)
        self.assertIn("向量数据库选型 (1)：《文档 3》  最接近：向量数据库", text)

    def test_not_dup_is_remembered(self):
        self.pair("container", "containers")
        self.pair("Kubernetes", "Kubernetis", base=300)
        self.assertEqual(len(self.check()["duplicates"]), 2)
        T.not_dup(self.cfg, self.store, "Containers", "container")
        T.not_dup(self.cfg, self.store, "container", "containers")               # 记两次也只有一条
        self.assertIsNone(self.group("container", "containers"))
        self.assertIsNotNone(self.group("Kubernetes", "Kubernetis"))
        self.assertEqual(json.loads(self.store.meta_get("tags_not_dup")), [["container", "containers"]])
        for bad in (("", "x"), ("x", "X ")):
            with self.assertRaises(KBError):
                T.not_dup(self.cfg, self.store, *bad)

    def test_check_changes_nothing(self):
        self.pair("container", "containers")
        self.put(1, ["孤零零的"], captured_at=OLD)
        files = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.cfg.path("library").rglob("*.md")}
        self.index()
        res = self.check()
        self.assertTrue(res["duplicates"] and res["singletons"])
        self.assertEqual({p: (p.stat().st_mtime_ns, p.read_bytes()) for p in files}, files)

    def test_private_docs_hidden_from_public_index(self):
        self.put(1, ["秘密项目"], privacy="local", category="personal", captured_at=OLD)
        self.put(2, ["秘密项目s"], privacy="local", category="personal", captured_at=OLD)
        res = T.check(self.cfg, self.index().public())
        self.assertEqual(res, {"duplicates": [], "singletons": []})
        self.assertEqual(len(self.check()["singletons"]), 2)

    def test_output_has_merge_command(self):
        self.pair("Kubernetes", "Kubernetis", na=3, nb=1)
        text = T.format_check(self.check())
        self.assertIn("疑似重复（1 组）", text)
        self.assertIn('[疑似·字面很接近] Kubernetis (1) ← Kubernetes (3)', text)
        self.assertIn('kb tags merge "Kubernetis" --to "Kubernetes"', text)
        self.assertIn("没有发现", T.format_check({"duplicates": [], "singletons": []}))

    def test_many_tags_is_fast(self):
        for i in range(300):
            self.put(i, [f"tag{i:04d}word", f"标签第{i}号", f"x{i}"])
        start = time.time()
        self.check()
        self.assertLess(time.time() - start, 5)


class TagsCliTest(ManageCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.root / "kb.toml"), *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main()
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def fill(self):
        self.put(1, ["k8s", "甲"], captured_at=OLD)
        self.put(2, ["K8S"], captured_at=OLD)
        self.put(3, ["Kubernetes"], captured_at=OLD)
        self.put(4, ["Kubernetes", "乙"], category="deploy", captured_at=OLD)

    def test_tags_list_json(self):
        self.fill()
        for argv in (("tags", "--json"), ("tags", "list", "--json")):
            code, out, err = self.run_cli(*argv)
            self.assertEqual(code, 0, err)
            data = json.loads(out)
            self.assertEqual(data["total"], 4)
            self.assertEqual(data["tags"][:2], [{"name": "K8S", "count": 2}, {"name": "Kubernetes", "count": 2}])
        code, out, _ = self.run_cli("tags", "--category", "deploy", "--json")
        self.assertEqual(json.loads(out)["tags"], [{"name": "Kubernetes", "count": 1}, {"name": "乙", "count": 1}])
        code, out, _ = self.run_cli("tags", "list", "-n", "1")
        self.assertIn("    2  K8S", out)
        self.assertIn("共 4 个标签，还有 3 个没列出", out)
        code, _, err = self.run_cli("tags", "--category", "nope")
        self.assertEqual(code, 1)
        self.assertIn("没有分类", err)

    def test_tags_check_json(self):
        self.fill()
        code, out, err = self.run_cli("tags", "check", "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertTrue(data["duplicates"])
        self.assertEqual([s["name"] for s in data["singletons"]], ["乙", "甲"])
        self.assertEqual(T.last_check(self.store)["duplicates"], len(data["duplicates"]))    # 记下了这次体检
        code, out, _ = self.run_cli("tags", "check")
        self.assertIn("疑似重复", out)
        self.assertIn("kb tags merge", out)

    def test_tags_merge_cli(self):
        self.fill()
        code, out, err = self.run_cli("tags", "merge", "k8s", "K8S", "--to", "Kubernetes", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("要改 2 篇", out)
        self.assertEqual(self.lib_tags(1), ["k8s", "甲"])
        code, out, err = self.run_cli("tags", "merge", "k8s", "K8S", "--to", "Kubernetes")
        self.assertEqual(code, 0, err)
        self.assertIn("改了 2 篇", out)
        self.assertIn("查找马上按新的标签。", out)                                  # T43：标签从头部现取，不用同步
        self.assertNotIn("kb sync", out)
        self.assertEqual((self.lib_tags(1), self.lib_tags(2)), (["Kubernetes", "甲"], ["Kubernetes"]))
        code, _, err = self.run_cli("tags", "merge", "没有的", "--to", "x")
        self.assertEqual(code, 1)
        self.assertIn("没有这些标签", err)
        self.assertNotEqual(self.run_cli("tags", "merge", "k8s")[0], 0)           # --to 必填

    def test_tags_alias_cli(self):
        self.fill()
        code, out, err = self.run_cli("tags", "alias", "容器编排", "Kubernetes")
        self.assertEqual(code, 0, err)
        self.assertIn("现有文档没有改", out)
        self.assertEqual(T.recorded_aliases(self.store), {"容器编排": "Kubernetes"})
        self.assertEqual(self.lib_tags(1), ["k8s", "甲"])

    def test_agents_md_forbids_merge(self):
        root = Path(__file__).resolve().parent.parent
        text = (root / "kb" / "templates" / "AGENTS.md").read_text(encoding="utf-8")
        line = next(ln for ln in text.splitlines() if ln.startswith("- 不要运行"))
        self.assertIn("`kb tags merge`", line)
        self.assertIn("`kb tags alias`", line)

    def test_mirror_client_needs_hub(self):
        self.cfg.data["mirror"] = {"url": "x"}
        with mock.patch.object(type(self.cfg), "mirror", property(lambda s: "x")), \
                mock.patch.object(type(self.cfg), "remote", property(lambda s: "")):
            # T99：只有镜像的机器直接照镜像清单统计，不再报“要加 --hub”
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                cli.cmd_tags(self.cfg, None, mock.Mock(tags_cmd=None, hub=False, private=False, category="", n=50, json=True))
        self.assertIn("tags", json.loads(buf.getvalue()))

    def test_doctor_hint(self):
        from kb import doctor
        self.fill()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_library(self.cfg, doctor.Report())
        self.assertIn("标签体检还没跑过", out.getvalue())
        T.monthly_check(self.cfg, self.store)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_library(self.cfg, doctor.Report())
        self.assertIn("组疑似重复", out.getvalue())
        self.assertNotIn("还没跑过", out.getvalue())
        self.store.meta_set("tags_check", json.dumps({"duplicates": 0, "singletons": 0, "at": time.time() - 36 * 86400}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_library(self.cfg, doctor.Report())
        self.assertIn("超过 35 天没跑", out.getvalue())
        self.assertNotIn("组疑似重复", out.getvalue())


class TagsApiTest(ServerCase):
    def setUp(self):
        super().setUp()
        tok, sha = server.new_token()
        self.store.token_add("boss", sha, "admin", False)                        # 管理权限，但不能看私密
        self.tokens["boss"] = tok
        self.put(1, ["k8s", "公开的"], captured_at=OLD)
        self.put(2, ["Kubernetes", "公开的"], captured_at=OLD)
        self.put(3, ["Kubernetes"], captured_at=OLD)
        self.put(4, ["某种病", "k8s"], privacy="local", category="personal", captured_at=OLD)

    put = TagCase.put
    lib_tags = ManageCase.lib_tags
    fm = ManageCase.fm

    def test_api_tags_requires_auth(self):
        self.assertEqual(self.call("GET", "/v1/tags", token=None)[0], 401)
        code, data, _ = self.call("GET", "/v1/tags", token="reader")
        self.assertEqual(code, 200)
        self.assertEqual(data, {"total": 3, "tags": [{"name": "Kubernetes", "count": 2}, {"name": "公开的", "count": 2},
                                                     {"name": "k8s", "count": 1}]})
        full = self.call("GET", "/v1/tags")[1]                                   # admin 令牌带私密权限
        self.assertEqual({t["name"]: t["count"] for t in full["tags"]}, {"Kubernetes": 2, "公开的": 2, "k8s": 2, "某种病": 1})
        self.assertEqual(self.call("GET", "/v1/tags?q=KUBE&limit=5", token="reader")[1]["tags"], [{"name": "Kubernetes", "count": 2}])
        self.assertEqual([t["name"] for t in self.call("GET", "/v1/tags?sort=name", token="reader")[1]["tags"]], ["k8s", "Kubernetes", "公开的"])
        one = self.call("GET", "/v1/tags?limit=1", token="reader")[1]
        self.assertEqual((one["total"], len(one["tags"])), (3, 1))
        self.assertEqual(self.call("GET", "/v1/tags?category=personal", token="reader")[1]["total"], 0)
        code, data, _ = self.call("GET", "/v1/tags?category=nope", token="reader")
        self.assertEqual((code, data["error"]), (400, "没有分类 'nope'"))

    def test_api_check_admin_only(self):
        self.assertEqual(self.call("GET", "/v1/admin/tags/check", token="writer")[0], 403)
        code, data, _ = self.call("GET", "/v1/admin/tags/check", token="boss")
        self.assertEqual(code, 200)
        self.assertEqual(data["total"], 3)
        self.assertEqual([(g["rule"], g["confidence"], g["suggest"]) for g in data["duplicates"]], [("R2", "sure", "Kubernetes")])
        self.assertEqual(data["duplicates"][0]["tags"], [{"name": "Kubernetes", "count": 2, "user": 0}, {"name": "k8s", "count": 1, "user": 0}])
        self.assertNotIn("某种病", json.dumps(data, ensure_ascii=False))          # 没有私密权限：私密文档的标签不出现
        self.assertEqual(data["aliases"]["k8s"], "Kubernetes")
        self.assertEqual(data["recorded"], [])
        full = self.call("GET", "/v1/admin/tags/check")[1]
        self.assertEqual([s["name"] for s in full["singletons"]], ["某种病"])
        self.assertEqual(self.call("GET", "/v1/admin/tags/check?limit=0")[1]["duplicates"].__len__(), 1)   # 夹到 1

    def test_api_merge_admin_only(self):
        body = {"from": ["k8s"], "to": "Kubernetes"}
        self.assertEqual(self.call("POST", "/v1/admin/tags/merge", body, token="writer")[0], 403)
        # 没有私密权限的管理员：私密文档当作不存在，不看也不改（T84；以前照改，返回里还带私密文档的路径）
        dry = self.call("POST", "/v1/admin/tags/merge", {**body, "dry_run": True}, token="boss")[1]
        self.assertEqual((dry["changed"], len(dry["files"])), (1, 1))
        code, dry, _ = self.call("POST", "/v1/admin/tags/merge", {**body, "dry_run": True})
        self.assertEqual((code, dry["changed"], dry["aliases_added"]), (200, 2, 0))
        self.assertEqual(self.lib_tags(1), ["k8s", "公开的"])
        with mock.patch.object(self.app, "schedule_sync") as sync:
            code, res, _ = self.call("POST", "/v1/admin/tags/merge", body)
        self.assertEqual(code, 200)
        self.assertEqual(sorted(res), ["aliases_added", "changed", "files", "merged", "message", "to", "touched"])
        self.assertEqual((res["to"], res["merged"], res["changed"], res["touched"]), ("Kubernetes", ["k8s"], 2, 2))
        self.assertEqual(res["message"], "已把 1 个标签合并到 Kubernetes，改了 2 篇")
        sync.assert_called_once()                                                # 有已入库的文档被改：排一次同步
        self.assertEqual(self.lib_tags(1), ["Kubernetes", "公开的"])
        self.assertEqual(self.lib_tags(4, "personal"), ["某种病", "Kubernetes"])   # 私密文档一起改，不看令牌
        for bad, code, word in (({"from": [], "to": "x"}, 400, "from 不能为空"), ({"from": ["公开的"], "to": ""}, 400, "to 不能为空"),
                                ({"from": ["公开的"], "to": "公开的"}, 400, "to 不能出现在 from 里"),
                                ({"from": ["没有的"], "to": "x"}, 404, "没有这些标签"),
                                ({"from": [f"t{i}" for i in range(51)], "to": "x"}, 400, "最多")):
            got = self.call("POST", "/v1/admin/tags/merge", bad)
            self.assertEqual(got[0], code, bad)
            self.assertIn(word, got[1]["error"])
        code, res, _ = self.call("POST", "/v1/admin/tags/merge", {"from": "公开的", "to": "对外的", "alias": False})
        self.assertEqual((code, res["aliases_added"], self.lib_tags(1)), (200, 0, ["Kubernetes", "对外的"]))

    def test_schedules_sync_only_when_library_touched(self):
        self.cfg.path("review").mkdir(parents=True, exist_ok=True)
        (self.cfg.path("review") / "x.md").write_text(pipeline.render_doc({"id": "r1", "title": "草稿", "tags": ["只在草稿里"]}, "正文"), encoding="utf-8")
        with mock.patch.object(self.app, "schedule_sync") as sync:
            res = self.call("POST", "/v1/admin/tags/merge", {"from": ["只在草稿里"], "to": "新的"})[1]
        self.assertEqual((res["changed"], res["touched"]), (1, 0))
        sync.assert_not_called()

    def test_api_alias_admin_only(self):
        body = {"alias": "容器编排", "tag": "Kubernetes"}
        self.assertEqual(self.call("POST", "/v1/admin/tags/alias", body, token="writer")[0], 403)
        self.assertEqual(self.call("POST", "/v1/admin/tags/alias", body, token="boss")[0], 200)
        self.assertEqual(T.recorded_aliases(self.store), {"容器编排": "Kubernetes"})
        self.assertEqual(self.lib_tags(1), ["k8s", "公开的"])                     # 现有文档没动
        data = self.call("GET", "/v1/admin/tags/check")[1]
        self.assertEqual((data["recorded"], data["aliases"]["容器编排"]), (["容器编排"], "Kubernetes"))
        for bad, word in (({"tag": "x"}, "alias 不能为空"), ({"alias": "x"}, "tag 不能为空"), ({"alias": "x", "tag": "x"}, "别名不能和标签相同")):
            got = self.call("POST", "/v1/admin/tags/alias", bad)
            self.assertEqual((got[0], got[1]["error"]), (400, word))
        self.assertEqual(self.call("DELETE", "/v1/admin/tags/alias", {"alias": "容器编排"}, token="writer")[0], 403)
        code, res, _ = self.call("DELETE", "/v1/admin/tags/alias", {"alias": "容器编排"})
        self.assertEqual((code, res["message"]), (200, "已删除别名 容器编排"))
        self.assertEqual(T.recorded_aliases(self.store), {})
        self.assertEqual(self.call("DELETE", "/v1/admin/tags/alias", {"alias": "容器编排"})[0], 404)
        got = self.call("DELETE", "/v1/admin/tags/alias", {"alias": "k8s"})
        self.assertEqual(got[0], 400)
        self.assertIn("内置", got[1]["error"])
        self.assertEqual(self.call("DELETE", "/v1/admin/tags/alias", {})[0], 400)

    def test_api_notdup(self):
        self.assertEqual(self.call("POST", "/v1/admin/tags/notdup", {"a": "k8s", "b": "Kubernetes"}, token="writer")[0], 403)
        code, res, _ = self.call("POST", "/v1/admin/tags/notdup", {"a": "k8s", "b": "Kubernetes"})
        self.assertEqual((code, res["message"]), (200, "已记下：k8s 和 Kubernetes 不是重复"))
        self.assertEqual(self.call("GET", "/v1/admin/tags/check")[1]["duplicates"], [])
        self.assertEqual(self.call("POST", "/v1/admin/tags/notdup", {"a": "k8s"})[1]["error"], "a 和 b 都要填")
        self.assertEqual(self.call("POST", "/v1/admin/tags/notdup", {"a": "k8s", "b": "K8S"})[1]["error"], "两个标签不能相同")
        self.assertEqual(self.call("GET", "/v1/admin/tags/nope")[0], 404)

    def test_merged_alias_applies_to_next_add(self):
        self.call("POST", "/v1/admin/tags/merge", {"from": ["公开的"], "to": "对外的"})
        r = process_source(self.cfg, self.store, self.write("n.md", note(1, "公开的,别的")), Options(category="dev"))
        self.assertEqual(pipeline.read_frontmatter(self.root / self.store.get(r["id"])["doc_path"])[0]["tags"], ["对外的", "别的"])

    def test_housekeeping_runs_monthly_check(self):
        self.assertIsNone(self.call("GET", "/v1/admin/overview")[1]["tags_check"])
        self.store.meta_set("tags_checked_at", str(time.time() - 29 * 86400))
        self.app._housekeeping()
        self.assertIsNone(T.last_check(self.store))                              # 没到 30 天：不跑
        old = time.time() - 31 * 86400
        self.store.meta_set("tags_checked_at", str(old))
        self.app._housekeeping()
        self.assertGreater(float(self.store.meta_get("tags_checked_at")), old + 86400)
        chk = self.call("GET", "/v1/admin/overview")[1]["tags_check"]
        self.assertEqual((chk["duplicates"], chk["singletons"]), (1, 1))
        self.assertAlmostEqual(chk["at"], time.time(), delta=60)
        at = chk["at"]
        self.app._housekeeping()
        self.assertEqual(T.last_check(self.store)["at"], at)                     # 刚跑过：不重复跑
        self.assertTrue(webadmin.overview(self.app)["tags_check"])
