"""T10（服务器这一半）：存为网址的简介和标签、图片的来源页面。规格：docs/04-PIPELINE.md 第 7 节；docs/05-API.md 5.2。"""
import contextlib
import io
import json
import sys
import time
from unittest import mock

from kb import __main__ as cli
from kb import manage, pipeline, quick
from kb import tags as T
from kb.llm import LLM
from kb.pipeline import Options, process_source
from tests.support import VALID_ID, KBCase, MockLLM
from tests.test_server import ServerCase
from tests.test_tags import TagCase

URL = "https://docs.example.com/uv/"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PRIVATE_RULE = '[[privacy.rules]]\ndomain = "intranet.example"\n'


class LinkCase(TagCase):
    def save(self, url=URL, title="uv：Python 包管理器", topic="工具", **kw):
        link = quick.Link(url=url, title=title, **kw)
        res = quick.save_links(self.cfg, self.store, [link], topic)
        self.new = res.pop("new")
        return res

    def enrich(self, i=0):
        return quick.enrich_link(self.cfg, self.store, self.new[i])["results"][0]

    def doc(self, topic="工具"):
        (p,) = [f for f in (self.cfg.path("library") / "_links").glob("*.md") if f"网址：{topic}" in f.read_text(encoding="utf-8")]
        return pipeline.read_frontmatter(p)

    def body(self, topic="工具"):
        return self.doc(topic)[1]

    def link_calls(self, llm=None):
        return [r for r in (llm or self.llm).requests if r["kind"] == "link"]


class LinkInfoTest(LinkCase):
    def test_summary_and_tags_written(self):
        self.save(note="替代 pip", description="一个很快的包管理工具", excerpt="uv 是用 Rust 写的 TAGS=Python,uv,包管理")
        first = [ln for ln in self.body().splitlines() if ln.startswith("- [")]
        r = self.enrich()
        self.assertEqual((r["status"], r["url"], r["summary"], r["tags"], r["reasons"]),
                         ("done", URL, "测试简介：uv：Python 包管理器", ["Python", "uv", "包管理"], []))
        lines = self.body().splitlines()
        i = lines.index(first[0])                                              # 第一行没变
        self.assertEqual(lines[i + 1:i + 3], ["  简介：测试简介：uv：Python 包管理器", "  标签：Python、uv、包管理"])
        self.assertRegex(first[0], r"^- \[uv：Python 包管理器\]\(https://docs\.example\.com/uv/\) — 替代 pip（\d{4}-\d\d-\d\d）$")
        meta = self.doc()[0]
        self.assertEqual((meta["tags"], meta["trust"]), (["工具", "Python", "uv", "包管理"], "external"))   # 简介来自外部网页：不再算用户自己的话

    def test_saved_immediately(self):
        res = self.save(description="描述")
        self.assertEqual((res["added"], res["results"][0]["status"]), (1, "archived"))
        self.assertIn(f"]({URL})", self.body())
        self.assertEqual(self.llm.requests, [])                                # 用户不等模型
        self.assertEqual(self.doc()[0]["trust"], "own")

    def test_prompt_has_fields_and_candidates(self):
        self.put(1, ["Python", "包管理"])
        self.save(note="我的说明", description="页面的描述", excerpt="正文开头的一段")
        self.enrich()
        (req,) = self.link_calls()
        for part in (f"【网址】{URL}", "【标题】uv：Python 包管理器", "【描述】页面的描述", "【用户说明】我的说明", "【正文开头】\n正文开头的一段",
                     "【已有标签】\n"):
            self.assertIn(part, req["text"])
        self.assertIn("Python", req["text"])
        self.assertNotIn("Python(1)", req["text"])                             # T34：不带用过几次
        self.assertIn("给网址写简介", quick.LINK_SYSTEM)
        self.save(url="https://example.com/bare", title="只有标题")
        self.enrich()
        self.assertNotIn("【描述】", self.link_calls()[-1]["text"])              # 没有的项整行不出现
        self.assertNotIn("【正文开头】", self.link_calls()[-1]["text"])

    def test_excerpt_truncated(self):
        self.save(excerpt="长" * 5000, description="短" * 900)
        self.enrich()
        text = self.link_calls()[0]["text"]
        self.assertEqual((text.count("长"), text.count("短")), (1500, 500))

    def test_tags_are_normalized(self):
        self.save(excerpt="TAGS=k8s,教程,网站,K8S,docker")
        self.assertEqual(self.enrich()["tags"], ["Kubernetes", "Docker"])
        self.assertIn("  标签：Kubernetes、Docker", self.body())
        self.assertNotIn("教程", self.body())

    def test_no_model_configured(self):
        del self.cfg.data["llm"]["external"]
        self.assertFalse(quick.can_describe(self.cfg))
        self.save(description="描述")
        before = self.body()
        r = self.enrich()                                                      # 就算被调用也只是不写
        self.assertEqual((r["status"], r["summary"], r["tags"]), ("done", "", []))
        self.assertIn("没有可用的模型", r["reasons"][0])
        self.assertEqual(self.body(), before)

    def test_sensitive_excerpt_not_sent(self):
        self.save(excerpt=f"我的身份证号是 {VALID_ID}，请查收")
        before = self.body()
        r = self.enrich()
        self.assertEqual(self.llm.requests, [])
        self.assertEqual((r["summary"], r["reasons"]), ("", ["页面摘要里含敏感信息，没有生成简介"]))
        self.assertEqual(self.body(), before)

    def test_model_failure_is_silent(self):
        self.save(title="MOCK-FAIL 的页面")
        before = self.body()
        r = self.enrich()
        self.assertEqual((r["status"], r["summary"]), ("done", ""))
        self.assertIn("模型调用失败", r["reasons"][0])
        self.assertEqual(self.body(), before)
        self.save(url="https://example.com/empty", title="NO-SUMMARY 的页面")
        self.assertIn("没有给出", self.enrich()["reasons"][0])
        with mock.patch.object(LLM, "chat_json", return_value={"summary": ["不是字符串"], "tags": "不是列表"}):
            self.save(url="https://example.com/junk", title="乱答")
            self.assertEqual(self.enrich()["summary"], "")

    def test_summary_is_one_line(self):
        with mock.patch.object(LLM, "chat_json", return_value={"summary": "第一行\n  第二行  " + "长" * 100, "tags": []}):
            self.save()
            r = self.enrich()
        self.assertEqual(len(r["summary"]), 60)
        self.assertTrue(r["summary"].startswith("第一行 第二行 长"))
        self.assertNotIn("  标签：", self.body())                               # 只有简介时只写简介那一行

    def test_idempotent(self):
        self.save(description="描述")
        self.enrich()
        again = self.enrich()
        self.assertEqual((again["summary"], again["reasons"]), ("", ["已经有简介了"]))
        self.assertEqual(self.body().count("  简介："), 1)
        self.assertEqual(len(self.link_calls()), 1)

    def test_row_deleted_meanwhile(self):
        self.save(description="描述")
        meta, body = self.doc()
        p = self.root / self.store.get(meta["id"])["doc_path"]
        p.write_text(pipeline.render_doc(meta, "\n".join(ln for ln in body.splitlines() if URL not in ln)), encoding="utf-8")
        r = self.enrich()
        self.assertEqual(r["reasons"], ["这条网址已经不在文档里了"])
        self.assertNotIn(URL, self.body())
        manage.remove_item(self.cfg, self.store, meta["id"])
        self.assertEqual(self.enrich()["reasons"], ["这条网址所在的文档已经不在了"])
        self.assertEqual(self.llm.requests, [])

    def test_duplicate_url_no_second_call(self):
        self.save(description="描述")
        self.enrich()
        res = self.save(description="描述")
        self.assertEqual((res["added"], res["duplicate"], self.new), (0, 1, []))
        self.assertEqual(len(self.link_calls()), 1)

    def test_dedupe_still_works_with_continuation_lines(self):
        self.save(description="描述")
        self.enrich()
        res = self.save(url=URL + "?utm_source=x&utm_medium=y")
        self.assertEqual((res["added"], res["duplicate"]), (0, 1))
        res = self.save(url="https://example.com/second", title="第二条", description="另一条")
        self.assertEqual(res["added"], 1)
        self.enrich()
        self.assertEqual(self.body().count("  简介："), 2)                      # 续行跟着各自的那一行
        lines = self.body().splitlines()
        self.assertTrue(lines[[i for i, ln in enumerate(lines) if "第二条" in ln][0] + 1].startswith("  简介：测试简介：第二条"))

    def test_url_with_parenthesis(self):
        url = "https://en.wikipedia.org/wiki/Rust_(programming_language)"
        self.save(url=url, title="Rust")
        r = self.enrich()                                                      # T89：带括号的网址也找得到那一行（以前定位不到就不生成）
        self.assertEqual(r["summary"], "测试简介：Rust")
        res = self.save(url=url, title="Rust")                                 # 再存一次认得出是同一条
        self.assertEqual((res["added"], res["duplicate"]), (0, 1))
        self.assertIn("Rust_(programming_language)", self.body())

    def test_doc_tags_aggregate(self):
        for i in range(12):
            self.save(url=f"https://example.com/p{i}", title=f"第 {i} 页", excerpt=f"TAGS=独有{i:02d},共用")
            self.enrich()
        meta = self.doc()[0]
        self.assertEqual(meta["tags"][:2], ["工具", "共用"])                    # 第一个是主题名，其后按出现次数
        self.assertEqual(len(meta["tags"]), 10)

    def test_icon_only_in_comment(self):
        self.save(icon="https://docs.example.com/favicon.ico", description="描述")
        row = [ln for ln in self.body().splitlines() if ln.startswith("- [")][0]
        self.assertTrue(row.endswith(" <!-- icon: https://docs.example.com/favicon.ico -->"))
        self.enrich()
        self.assertIn("  简介：", self.body())
        self.assertEqual(self.save()["duplicate"], 1)                          # 去重不受影响
        for bad in ("javascript:alert(1)", "https://x.example/a --> <script>", "data:image/png;base64,AAAA", "https://x.example/a b"):
            self.save(url=f"https://example.com/{abs(hash(bad))}", icon=bad)
        self.assertEqual(self.body().count("<!-- icon:"), 1)

    def test_links_not_in_tag_index(self):
        self.save(excerpt="TAGS=只在网址里的标签")
        self.enrich()
        self.assertEqual(T.listing(self.cfg, self.index())["tags"], [])

    def test_private_domain_never_external(self):
        self.cfg.data["privacy"]["rules"] = [{"domain": "intranet.example"}]
        self.save(url="https://wiki.intranet.example/page", title="内部页面", description="内部的描述")
        before = self.body()
        r = self.enrich()
        self.assertEqual(self.llm.requests, [])
        self.assertEqual(r["summary"], "")
        self.assertIn("隐私规则", r["reasons"][0])
        self.assertEqual(self.body(), before)

    def test_private_domain_uses_local(self):
        local = MockLLM()
        self.addCleanup(local.close)
        self.cfg.data["llm"]["local"] = {"base_url": local.url, "model": "mock-local"}
        self.cfg.data["privacy"]["rules"] = [{"domain": "intranet.example"}]
        self.put(1, ["某种病"], privacy="local", category="personal")
        self.save(url="https://wiki.intranet.example/page", title="内部页面", description=f"证件号 {VALID_ID}")
        r = self.enrich()
        self.assertEqual(self.llm.requests, [])
        self.assertEqual(len(self.link_calls(local)), 1)                       # 本地模型：敏感内容不拦，候选里可以有私密标签
        self.assertIn("某种病", local.sent())
        self.assertTrue(r["summary"])

    def run_cli(self, *argv):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.root / "kb.toml"), *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main()
        return code, out.getvalue()

    def test_cli_reuses_title_fetch(self):
        html = b'<html><head><title>uv \xe6\x96\x87\xe6\xa1\xa3</title><meta property="og:description" content=" \xe5\xbe\x88\xe5\xbf\xab\xe7\x9a\x84\xe5\x8c\x85\xe7\xae\xa1\xe7\x90\x86 "></head></html>'
        with mock.patch("kb.fetch.fetch", return_value=(html, URL, "text/html; charset=utf-8", "direct")) as fetch:
            code, out = self.run_cli("link", URL, "--describe", "--topic", "工具")
            self.assertEqual(code, 0)
            self.assertEqual(fetch.call_count, 1)                              # 取标题的那次请求顺便取了描述
            self.assertIn("【描述】很快的包管理", self.link_calls()[0]["text"])
            self.assertIn("测试简介：uv 文档", out)
            self.assertIn("  简介：测试简介：uv 文档", self.body())
            code, out = self.run_cli("link", "https://example.com/other", "--topic", "工具")
            self.assertEqual((code, fetch.call_count), (0, 2))
        self.assertEqual(len(self.link_calls()), 1)                            # 不带 --describe：不生成
        self.assertEqual(self.body().count("  简介："), 1)

    def test_cli_describe_without_model(self):
        del self.cfg.data["llm"]["external"]
        (self.root / "kb.toml").write_text("[categories.dev]\ndescription = \"编程\"\n", encoding="utf-8")
        with mock.patch("kb.fetch.fetch", return_value=(b"<title>T</title>", URL, "text/html", "direct")):
            code, out = self.run_cli("link", URL, "--describe")
        self.assertEqual(code, 0)
        self.assertIn("没有配置模型", out)

    def test_page_info(self):
        html = ('<title> A\n B </title><meta content="x" name="keywords">'
                "<meta name='description' content='单引号 &amp; 实体'><meta property=\"og:description\" content=\"后面的\">").encode()
        with mock.patch("kb.fetch.fetch", return_value=(html, URL, "text/html; charset=utf-8", "direct")):
            self.assertEqual(quick._page_info(self.cfg, URL), ("A B", "单引号 & 实体"))
        with mock.patch("kb.fetch.fetch", side_effect=RuntimeError("断网")):
            self.assertEqual(quick._page_info(self.cfg, URL), ("", ""))


class LinkApiTest(ServerCase):
    BODY = {"bookmark": True, "topic": "工具", "describe": True,
            "links": [{"url": "https://example.com/tool", "title": "Example Tool"}],
            "page": {"description": "一个命令行小工具", "excerpt": "正文前 1500 字…… TAGS=cli,工具类",
                     "icon": "https://example.com/favicon.ico"}}

    def wait(self, job):
        for _ in range(100):
            data = self.call("GET", f"/v1/jobs/{job}", token="writer")[1]
            if data.get("done"):
                return data
            time.sleep(0.1)
        self.fail(f"任务没有完成：{data}")

    def links_doc(self):
        (p,) = (self.cfg.path("library") / "_links").glob("*.md")
        return p.read_text(encoding="utf-8")

    def run_queue(self):
        """测试里没有常驻的队列线程：把排着的任务当场做完。"""
        while (row := self.store.queue_next(sync=False)) is not None:
            self.app._run_task(row)

    def test_bookmark_with_page_and_describe(self):
        code, res, _ = self.call("POST", "/v1/add", self.BODY, token="writer")
        self.assertEqual(code, 200, res)
        self.assertEqual((res["counts"], res["added"], res["duplicate"], res["topics"]), ({"archived": 1}, 1, 0, 1))
        self.assertRegex(res["job"], r"^[0-9a-f]{12}$")
        self.assertNotIn("new", res)
        self.assertIn("](https://example.com/tool)", self.links_doc())          # 当场已经存好
        self.assertNotIn("简介：", self.links_doc())
        self.assertEqual(self.llm.requests, [])
        with mock.patch.object(self.app, "schedule_sync") as sync:
            self.run_queue()
        sync.assert_called_once()
        data = self.wait(res["job"])
        result = json.dumps(data, ensure_ascii=False)
        self.assertIn("测试简介：Example Tool", result)
        doc = self.links_doc()
        self.assertIn("  简介：测试简介：Example Tool\n  标签：cli、工具类", doc)
        self.assertIn("<!-- icon: https://example.com/favicon.ico -->", doc)
        (req,) = [r for r in self.llm.requests if r["kind"] == "link"]
        self.assertIn("【描述】一个命令行小工具", req["text"])
        code, again, _ = self.call("POST", "/v1/add", self.BODY, token="writer")
        self.assertEqual((again["added"], again["duplicate"]), (0, 1))          # 再存一次：已经有了，不再排任务
        self.assertNotIn("job", again)

    def test_bookmark_without_describe(self):
        body = {k: v for k, v in self.BODY.items() if k != "describe"}
        code, res, _ = self.call("POST", "/v1/add", body, token="writer")
        self.assertEqual((code, res["added"]), (200, 1))
        self.assertNotIn("job", res)
        self.assertEqual(self.llm.requests, [])
        self.assertNotIn("简介：", self.links_doc())
        self.assertEqual(self.store.queue_counts().get("queued", 0), 0)

    def test_page_ignored_for_many_links(self):
        body = {**self.BODY, "links": [{"url": "https://example.com/a", "title": "A"}, {"url": "https://example.com/b"}]}
        with mock.patch.object(quick, "_page_info", return_value=("", "")):
            res = self.call("POST", "/v1/add", body, token="writer")[1]
        self.assertEqual(res["added"], 2)
        self.assertNotIn("icon:", self.links_doc())
        rows = self.store.queue_job(res["job"])                                 # 只给有标题的那条排了任务
        self.assertEqual([json.loads(r["opts"])["url"] for r in rows], ["https://example.com/a"])
        self.assertEqual(json.loads(rows[0]["opts"])["description"], "")

    def test_no_model_no_job(self):
        del self.app.cfg.data["llm"]["external"]
        code, res, _ = self.call("POST", "/v1/add", self.BODY, token="writer")
        self.assertEqual((code, res["added"]), (200, 1))
        self.assertNotIn("job", res)

    def test_bad_page_is_harmless(self):
        for page in ("字符串", ["列表"], {"description": {"x": 1}, "excerpt": 5, "icon": "javascript:alert(1)"}):
            body = {**self.BODY, "page": page, "links": [{"url": f"https://example.com/{abs(hash(str(page)))}", "title": "T"}]}
            self.assertEqual(self.call("POST", "/v1/add", body, token="writer")[0], 200, page)
        self.assertNotIn("icon:", self.links_doc())

    def test_private_bookmark_still_rejected(self):
        code, res, _ = self.call("POST", "/v1/add", {**self.BODY, "private": True}, token="writer")
        self.assertEqual(code, 400)
        self.assertIn("不支持“私密”", res["error"])
        self.assertNotIn("请等", res["error"])


class ImageOriginTest(KBCase):
    ORIGIN = dict(origin_url="https://blog.example.com/post", origin_title="系统架构说明")
    TEXT = "# 架构图\n\n" + "图里画的是三层结构：接入层、服务层、存储层，箭头从上到下。" * 12

    def setUp(self):
        super().setUp()
        self.cfg.data["llm"]["external"]["vision_model"] = "mock-vision"

    def image(self, name="arch.png", salt=b""):
        p = self.inbox / name
        p.write_bytes(PNG + salt)
        return str(p)

    def add(self, src=None, **kw):
        with mock.patch.object(LLM, "transcribe_image", return_value=self.TEXT):
            return process_source(self.cfg, self.store, src or self.image(), Options(**{"category": "dev", **kw}))

    def meta(self, r):
        return pipeline.read_frontmatter(self.root / self.store.get(r["id"])["doc_path"])[0]

    def pending(self):
        return json.loads(self.store.meta_get("pending_origin") or "{}")

    def test_origin_in_frontmatter(self):
        r = self.add(**self.ORIGIN)
        self.assertEqual(r["status"], "archived", r)
        meta = self.meta(r)
        self.assertEqual((meta["origin_url"], meta["origin_title"], meta["source_type"]), ("https://blog.example.com/post", "系统架构说明", "image"))
        self.assertFalse(meta.get("source_url"))                                # 上传的文件没有 source_url：来源页面只是出处
        self.assertEqual(meta["trust"], "external")
        self.assertEqual(self.pending(), {})

    def test_origin_in_prompt(self):
        self.add(**self.ORIGIN)
        (req,) = [r for r in self.llm.requests if r["kind"] == "analyze"]
        self.assertIn("【图片来自网页】系统架构说明（https://blog.example.com/post）", req["text"])

    def test_origin_fields_only_for_images(self):
        r = process_source(self.cfg, self.store, self.write("note.md", self.TEXT), Options(category="dev", **self.ORIGIN))
        meta = self.meta(r)
        self.assertNotIn("origin_url", meta)
        self.assertNotIn("origin_title", meta)
        self.assertNotIn("图片来自网页", self.llm.sent())
        self.assertEqual(self.pending(), {})

    def test_origin_url_must_be_http(self):
        for i, bad in enumerate(("javascript:alert(1)", "file:///etc/passwd", "不是网址")):
            r = self.add(self.image(f"x{i}.png", bytes([i])), origin_url=bad, origin_title="标题")
            self.assertEqual(r["status"], "archived")
            self.assertNotIn("origin_url", self.meta(r))
            self.assertNotIn("origin_title", self.meta(r))

    def test_origin_private_rule(self):
        self.cfg.data["privacy"]["rules"] = [{"domain": "intranet.example"}]
        r = self.add(category=None, origin_url="https://wiki.intranet.example/page", origin_title="内部页面")
        self.assertEqual(r["status"], "blocked_private")
        self.assertEqual(self.llm.requests, [])
        self.assertEqual(self.pending(), {r["id"]: ["https://wiki.intranet.example/page", "内部页面"]})

    def test_origin_kept_on_reprocess(self):
        r = self.add(**self.ORIGIN)
        again = self.add(force=True)
        self.assertEqual(again["id"], r["id"])
        self.assertEqual(self.meta(r)["origin_url"], "https://blog.example.com/post")

    def test_no_vision_model(self):
        self.cfg.data["llm"]["external"]["vision_model"] = ""
        src = self.image()
        r = process_source(self.cfg, self.store, src, Options(category="dev", **self.ORIGIN))
        self.assertEqual(r["status"], "failed")                                 # 和以前一样的失败状态
        self.assertEqual(self.pending(), {r["id"]: ["https://blog.example.com/post", "系统架构说明"]})
        self.cfg.data["llm"]["external"]["vision_model"] = "mock-vision"
        with mock.patch.object(LLM, "transcribe_image", return_value=self.TEXT):
            done = process_source(self.cfg, self.store, src, Options(category="dev", force=True))   # 重试时参数里没有来源页面：从记下的取
        self.assertEqual(done["status"], "archived", done)
        self.assertEqual(self.meta(r)["origin_title"], "系统架构说明")
        self.assertEqual(self.pending(), {})                                    # 成功后清掉

    def test_pending_cleared_on_remove_and_capped(self):
        self.cfg.data["llm"]["external"]["vision_model"] = ""
        r = process_source(self.cfg, self.store, self.image(), Options(category="dev", **self.ORIGIN))
        manage.remove_item(self.cfg, self.store, r["id"])
        self.assertEqual(self.pending(), {})
        self.store.meta_set("pending_origin", json.dumps({f"{i:010x}": ["https://e.example/p", str(i)] for i in range(200)}))
        r = process_source(self.cfg, self.store, self.image("b.png", b"b"), Options(category="dev", **self.ORIGIN))
        table = self.pending()
        self.assertEqual(len(table), 200)
        self.assertIn(r["id"], table)
        self.assertNotIn(f"{0:010x}", table)                                    # 去掉最早写入的
        self.store.meta_set("pending_origin", "乱码{")
        self.assertEqual(process_source(self.cfg, self.store, self.image("c.png", b"c"), Options(category="dev", **self.ORIGIN))["status"], "failed")

    def test_origin_in_card(self):
        """流程卡里有“来源页面”一行。不需要 qmd：只跑流程卡工具。"""
        import shutil
        r = self.add(**self.ORIGIN)
        with mock.patch.object(shutil, "which", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            cli.cmd_sync(self.cfg, self.store, None)
        ready = next(self.cfg.path("ready").rglob("*.md")).read_text(encoding="utf-8")
        self.assertIn("- **来源页面**：系统架构说明（https://blog.example.com/post）", ready)
        self.assertIn('origin_url: "https://blog.example.com/post"', ready.split("---")[1])
        self.assertTrue(r)


class ImageOriginApiTest(ServerCase):
    def test_upload_with_origin(self):
        import base64
        self.app.cfg.data["llm"]["external"]["vision_model"] = "mock-vision"
        body = {"filename": "arch.png", "content_b64": base64.b64encode(PNG).decode(), "category": "dev",
                "origin_url": "https://blog.example.com/post", "origin_title": "  系统\n架构说明  "}
        with mock.patch.object(LLM, "transcribe_image", return_value=ImageOriginTest.TEXT):
            code, res, _ = self.call("POST", "/v1/add", body, token="writer")
        self.assertEqual((code, res["counts"]), (200, {"archived": 1}), res)
        item = self.call("GET", f"/v1/admin/items/{res['results'][0]['id']}")[1]
        self.assertEqual((item["origin_url"], item["origin_title"]), ("https://blog.example.com/post", "系统 架构说明"))
        opts = self.app._base_options({"origin_url": "javascript:alert(1)", "origin_title": "x"})
        self.assertEqual((opts["origin_url"], opts["origin_title"]), ("", ""))
        opts = self.app._base_options({"origin_url": ["x"], "origin_title": "x" * 500, "describe": "yes"})
        self.assertEqual((opts["origin_url"], opts["describe"]), ("", False))
        self.assertEqual(len(self.app._base_options({"origin_url": "https://e.example/", "origin_title": "x" * 500})["origin_title"]), 200)

    def test_async_keeps_origin(self):
        import base64
        body = {"filename": "arch.png", "content_b64": base64.b64encode(PNG).decode(), "async": True,
                "origin_url": "https://blog.example.com/post", "origin_title": "系统架构说明"}
        res = self.call("POST", "/v1/add", body, token="writer")[1]
        (row,) = self.store.queue_job(res["job"])
        opts = json.loads(row["opts"])
        self.assertEqual((opts["origin_url"], opts["origin_title"]), ("https://blog.example.com/post", "系统架构说明"))
