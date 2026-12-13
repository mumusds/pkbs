"""T89：第五轮审核之后的修复。"""
from __future__ import annotations

import tempfile
import unittest.mock
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from kb import convert, linklist, manage, pipeline, quick, remind, search
from kb.pipeline import Options, process_source, read_frontmatter
from kb.search import KBError
from tests.support import KBCase

FILLER = "这一段是凑字数用的正文，讲的是怎么部署和排查问题。" * 12


class FrontMatterTest(unittest.TestCase):
    """用户自己的 Markdown：头部认得准，不把正文当头部，也不被正文里的字带偏编码。"""

    def test_crlf_head_is_recognized(self):
        c = convert._markdown_file("---\r\nsource: https://a.example/p\r\ntitle: 标题\r\n---\r\n正文\r\n")
        self.assertEqual((c.source_url, c.title, c.markdown.strip()), ("https://a.example/p", "标题", "正文"))

    def test_rule_at_top_is_not_a_head(self):
        text = "---\n\n第一节 ALPHA\n\n---\n\n第二节\n"
        self.assertEqual(convert._markdown_file(text).markdown, text)
        text = "---\n这是一句话，不是键值\n---\n后面\n"
        self.assertEqual(convert._markdown_file(text).markdown, text)

    def test_empty_and_multiline_values(self):
        c = convert._markdown_file('---\ntitle:\ndate: 2026-01-01\nauthor: "带 \\"引号\\""\n---\n正文')
        self.assertEqual((c.title, c.published, c.author), ("", "2026-01-01", '带 "引号"'))
        for head in ("title: >\n  折叠的", "title:\n  - 列表", "title: [a, b]"):
            self.assertEqual(convert._markdown_file(f"---\n{head}\n---\n正文").title, "", head)
        self.assertEqual(convert._markdown_file("---\nauthor:\ntitle: 真标题\n---\n正文").author, "")

    def test_charset_in_text_is_not_the_encoding(self):
        raw = '# 讲编码\n\n网页里常写 <meta charset="iso-8859-1">。\n'.encode()
        self.assertTrue(convert.decode_bytes(raw, meta=False).startswith("# 讲编码"))
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.md", "a.txt"):
                p = Path(tmp) / name
                p.write_bytes(raw)
                self.assertIn("讲编码", convert.convert_file(p).markdown)
        html = '<html><head><meta charset="gbk"></head><body>中文</body></html>'.encode("gbk")
        self.assertIn("中文", convert.decode_bytes(html))                      # 网页照旧看 meta

    def test_utf16_without_bom(self):
        for enc in ("utf-16-le", "utf-16-be"):
            self.assertEqual(convert.decode_bytes("hello 世界\nsecond line\n".encode(enc), meta=False), "hello 世界\nsecond line\n")
        self.assertEqual(convert.decode_bytes("纯中文，没有 NUL 以外的麻烦".encode("gbk"), meta=False), "纯中文，没有 NUL 以外的麻烦")


class CrlfPrivacyTest(KBCase):
    extra_toml = '[[privacy.rules]]\ndomain = "wiki.corp.example"\n'

    def test_crlf_head_with_private_source_stays_home(self):
        text = f"---\r\nsource: https://wiki.corp.example/page\r\ntitle: 内部页面\r\n---\r\n\r\n# 内部页面\r\n\r\n{FILLER}\r\n"
        p = self.root / "inbox" / "crlf.md"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(text.encode())
        res = process_source(self.cfg, self.store, str(p), Options())
        self.assertEqual(res["status"], "blocked_private")
        self.assertEqual(self.llm.requests, [])                               # 没有发给外部模型


class TitleTest(KBCase):
    def test_heading_inside_code_is_not_the_title(self):
        body = f"先说两句。\n\n```bash\n# install deps\npip install x\n```\n\n{FILLER}\n"
        self.assertEqual(pipeline.first_h1(body), "")
        self.assertEqual(pipeline.first_h1("```\n# no\n```\n\n# 真标题\n"), "真标题")
        self.assertEqual(pipeline.first_h1("# 老苹果的换行\r第一段"), "老苹果的换行")
        res = process_source(self.cfg, self.store, self.write("安装笔记.md", body), Options(no_llm=True, category="dev"))
        self.assertEqual(res["title"], "安装笔记")

    def test_control_chars_and_non_strings(self):
        self.assertEqual(pipeline.clean_title("a\x00b\x07c\x1b[31m\n d"), "abc[31m d")
        self.assertEqual(pipeline.model_text({"title": ["a", "b"], "summary": {"x": 1}})[:2], ("", ""))
        self.assertEqual(pipeline.model_text({"title": " 好\x00标题 ", "summary": "摘\x1b要"})[:2], ("好标题", "摘要"))

    def test_bad_quality_does_not_zero_confidence(self):
        for bad in (None, "x", [1]):
            self.llm.answer = {"title": "质量写坏的一篇", "category": "dev", "confidence": 0.95, "tags": ["示例", True, 3],
                               "summary": "摘要", "quality": bad, "drop_blocks": [], "suspicious_blocks": []}
            res = process_source(self.cfg, self.store, self.write(f"q{type(bad).__name__}.md", self.doc(f"质量 {bad!r}", extra=str(bad) * 9)), Options())
            self.assertEqual(res["status"], "archived", res)
            tags = read_frontmatter(self.root / res["path"])[0]["tags"]
            self.assertNotIn("True", tags)
            self.assertNotIn("3", tags)


class RemindTest(unittest.TestCase):
    NOW = datetime(2026, 12, 13, 8, 0)

    def at(self, text: str) -> tuple[str, str]:
        p = remind.parse(text, self.NOW)
        return datetime.fromtimestamp(p["due"]).strftime("%m-%d %H:%M"), p["text"]

    def test_number_after_the_hour_is_not_always_minutes(self):
        self.assertEqual(self.at("明天9点 3号楼开会"), ("12-14 09:00", "3号楼开会"))
        self.assertEqual(self.at("明天10点20人团建"), ("12-14 10:00", "20人团建"))
        self.assertEqual(self.at("明天9点一个会"), ("12-14 09:00", "一个会"))
        self.assertEqual(self.at("明天9点15开会"), ("12-14 09:15", "开会"))
        self.assertEqual(self.at("明天 9 点 15 分开会"), ("12-14 09:15", "开会"))
        self.assertEqual(self.at("晚上8点05看球"), ("12-13 20:05", "看球"))
        self.assertEqual(self.at("明天三点十五开会")[0], "12-14 15:15")

    def test_feb_29_comes_back(self):
        tz = timezone(timedelta(hours=8))
        d, seen = datetime(2028, 2, 29, 9, 0, tzinfo=tz).timestamp(), []
        for _ in range(4):
            d = remind.next_due(d, "yearly:29", after=d, tz=tz)
            seen.append(datetime.fromtimestamp(d, tz).strftime("%Y-%m-%d"))
        self.assertEqual(seen, ["2029-02-28", "2030-02-28", "2031-02-28", "2032-02-29"])


class RemindZoneTest(KBCase):
    def test_next_time_follows_the_callers_zone(self):
        tz = timezone(timedelta(hours=8))
        first = datetime(2027, 1, 1, 7, 0, tzinfo=tz).timestamp()          # 北京时间 1 号 7 点 = UTC 12 月 31 日 23 点
        rid = self.store.reminder_add("交房租", first, "monthly:1")
        with unittest.mock.patch("kb.remind.time.time", return_value=first + 60):
            res = remind.act(self.store, rid, "done", tz=tz)
        self.assertEqual(datetime.fromtimestamp(res["due_at"], tz).strftime("%m-%d %H:%M"), "02-01 07:00")
        self.assertIn("2027-02-01 周一 07:00", res["message"])

    def test_yearly_feb_29_is_remembered(self):
        tz = timezone(timedelta(hours=8))
        r = remind.create(self.store, "每年2月29日 9点 体检", tz=tz)
        self.assertEqual(r["recur"], "yearly:29")
        self.assertEqual(r["recur_label"], "每年")


class LinkTest(KBCase):
    def test_parentheses_in_urls(self):
        find = linklist.URL_RE.findall
        self.assertEqual(find("见 https://zh.wikipedia.org/wiki/Python_(编程语言) 很好"), ["https://zh.wikipedia.org/wiki/Python_(编程语言)"])
        self.assertEqual(find("（https://a.example/c）和(https://a.example/d)"), ["https://a.example/c", "https://a.example/d"])
        self.assertEqual(find("HTTPS://A.example/x，然后"), ["HTTPS://A.example/x"])

    def test_every_saved_row_reads_back(self):
        urls = ["https://a.example/A_(b_(c))", "https://a.example/x)", "https://a.example/q?a=(1", "https://a.example/a b", "https://a.example/W_(x)"]
        links = [quick.Link(url=u, title=f"多行\n标题 {i}", note="备注有\n换行") for i, u in enumerate(urls)]
        res = quick.save_links(self.cfg, self.store, links, "工具", fetch_titles=False)
        self.assertEqual(res["added"], len(urls))
        doc = next((self.cfg.path("library") / quick.LINKS_CATEGORY).glob("*.md"))
        rows = quick.parse_rows(read_frontmatter(doc)[1])
        self.assertEqual(len(rows), len(urls))
        self.assertEqual([r["title"] for r in rows], [f"多行 标题 {i}" for i in range(len(urls))])
        self.assertTrue(all(r["note"] == "备注有 换行" and r["date"] for r in rows), rows)
        again = quick.save_links(self.cfg, self.store, [quick.Link(url=u) for u in urls], "工具", fetch_titles=False)
        self.assertEqual((again["added"], again["duplicate"]), (0, len(urls)))


class SmallTest(KBCase):
    def test_id_prefix_must_look_like_an_id(self):
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        for bad in ("", "%", "_", "a%", "zz"):
            with self.assertRaises(KBError) as cm:
                manage.remove_item(self.cfg, self.store, bad)
            self.assertEqual(cm.exception.code, 404)
        self.assertEqual(self.store.get(res["id"])["status"], "archived")

    def test_move_does_not_overwrite_a_strangers_file(self):
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        name = Path(res["path"]).name
        other = self.cfg.path("library") / "deploy" / name
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_text("---\nid: \"ffffffffff\"\ntitle: \"别人的\"\n---\n别人的内容\n", encoding="utf-8")
        moved = manage.move_item(self.cfg, self.store, res["id"], "deploy")
        self.assertIn("别人的内容", other.read_text(encoding="utf-8"))
        row = self.store.get(res["id"])
        self.assertNotEqual(Path(row["doc_path"]).name, name)
        self.assertTrue((self.root / row["doc_path"]).is_file(), moved)

    def test_query_and_line_numbers(self):
        with self.assertRaises(KBError) as cm:
            search.find(self.cfg, "字" * 5000)
        self.assertIn("查询太长了", str(cm.exception))
        for spec in ("abc:-5", "abc:1.5", "abc:" + "9" * 5000):
            with self.assertRaises(KBError) as cm:
                search.read(self.cfg, self.store, spec)
            self.assertIn("行号要写成正整数", str(cm.exception), spec[:20])


if __name__ == "__main__":
    unittest.main()


# ---------- 结构清理和上手体验 ----------

ROOT = Path(__file__).resolve().parent.parent


class TextTest(unittest.TestCase):
    """几句提示各只写在一处；界面上不露内部名字。看源码的断言。"""

    def read(self, rel: str) -> str:
        return (ROOT / rel).read_text(encoding="utf-8")

    def test_sync_hint_is_not_hardcoded(self):
        self.assertNotIn("索引约", self.read("kb/trash.py"))
        self.assertNotIn("auto_sync_seconds || 60", self.read("kb/web/app.js"))
        self.assertNotIn(".replace('索引约", self.read("kb/__main__.py"))

    def test_folder_upload_accepts_what_the_server_accepts(self):
        import re
        m = re.search(r"const OK_EXT = /(.+?)/i;", self.read("kb/web/app.js"))
        ok = re.compile(m.group(1), re.I)
        for ext in [*convert.EXT_KIND, *linklist.LIST_EXT]:
            self.assertTrue(ok.search("x" + ext), ext)

    def test_one_warning_three_places(self):
        for f in ("kb/server.py", "kb/doctor.py", "kb/webadmin.py"):
            text = self.read(f)
            self.assertIn("no_local_model_warning()", text, f)
            self.assertNotIn("但没有配置本地模型", text, f)

    def test_no_dead_helpers(self):
        self.assertNotIn("def _page_title", self.read("kb/quick.py"))
        self.assertNotIn("def found_message", self.read("kb/trash.py"))
        self.assertNotIn("def _archived", self.read("kb/browse.py"))
        css = self.read("kb/web/app.css") + self.read("extension/ui.css")
        for cls in (".more-menu", ".taglist", ".side-group", ".switch-row"):
            self.assertNotIn(cls, css)

    def test_web_names(self):
        js = self.read("kb/web/app.js")
        self.assertIn("_links: '网址', _memo: '备忘', _unsorted: '未分类'", js)
        self.assertGreaterEqual(js.count("'aria-label': '标签'"), 3)
        self.assertNotIn("[trash] keep_days 里", js)

    def test_vault_page_inputs_have_names(self):
        import re
        html = self.read("extension/vault.html")
        fields = re.findall(r"<(?:input|textarea)\b[^>]*>", html)
        self.assertGreaterEqual(len(fields), 11)
        for f in fields:
            self.assertIn("aria-label=", f, f)
        self.assertIn("'去设置'", self.read("extension/vaultpage.js"))

    def test_readme_does_not_make_the_same_token_twice(self):
        self.assertNotIn("kb token add web ", self.read("README.md"))


class CliHelpTest(unittest.TestCase):
    def test_every_subcommand_says_what_it_is(self):
        from kb import __main__ as cli
        ap = cli.build_parser()
        sub = next(a for a in ap._actions if hasattr(a, "choices") and isinstance(a.choices, dict))
        self.assertGreater(len(sub.choices), 30)
        for name, p in sub.choices.items():
            text = p.format_help()
            self.assertTrue(p.description, name)
            self.assertTrue(text.startswith("用法："), name)
            self.assertNotIn("show this help", text, name)
            self.assertNotIn("options:", text, name)
        self.assertIn("recover 忘了主密码时用恢复码重设", sub.choices["vault"].format_help())

    def test_status_labels_have_one_home(self):
        from kb import __main__ as cli
        from kb.store import STATUS_LABEL
        self.assertEqual({k: cli.LABEL[k] for k in STATUS_LABEL}, STATUS_LABEL)

    def test_messages(self):
        from kb import llm
        text = llm.no_key_message("KEY_X")
        self.assertIn("kb retry --all", text)
        self.assertIn("环境变量 KEY_X 是空的", text)
        import socket
        import urllib.error
        self.assertTrue(pipeline.error_text(urllib.error.URLError(socket.gaierror(-2, "x"))).startswith("域名解析不了"))
        self.assertTrue(pipeline.error_text(ConnectionRefusedError(111, "x")).startswith("对方拒绝连接"))
        self.assertEqual(pipeline.error_text(ValueError("y")), "ValueError: y")


class ConfigTest(KBCase):
    def test_no_categories_is_a_config_error(self):
        from kb.config import Config, ConfigError
        f = self.root / "kb.toml"
        text = f.read_text(encoding="utf-8")
        import re
        f.write_text(re.sub(r"\[categories\.[\s\S]*", "", text), encoding="utf-8")
        with self.assertRaises(ConfigError) as cm:
            Config(f)
        self.assertIn("没有定义任何", str(cm.exception))

    def test_trash_restore_message_leaves_the_when_to_the_caller(self):
        from kb import trash
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        manage.remove_item(self.cfg, self.store, res["id"])
        self.assertEqual(trash.restore(self.cfg, self.store, res["id"])["message"], "已放回 dev 分类")


# ---------- 接口和冷门模块 ----------

class UrlTest(unittest.TestCase):
    def test_broken_url_is_not_a_url(self):
        self.assertFalse(convert.is_url("http://[::1/x"))
        self.assertFalse(convert.is_url("http://"))
        self.assertTrue(convert.is_url("HTTPS://a.example/x"))
        self.assertEqual(convert.canonical_url("http://[::1/x"), "http://[::1/x")

    def test_github_pages_that_are_not_repos(self):
        from kb import github
        for u in ("https://github.com/readme/guides", "https://github.com/stars/someone", "https://github.com/issues/assigned"):
            self.assertIsNone(github.parse_repo_url(u), u)
        self.assertEqual(github.parse_repo_url("https://github.com/astral-sh/uv")[:2], ("astral-sh", "uv"))

    def test_github_errors_are_sentences(self):
        import urllib.error
        from kb import fetch, github
        from unittest import mock

        def api(code):
            err = urllib.error.HTTPError("https://api.github.com/x", code, "x", {}, None)
            with mock.patch("urllib.request.urlopen", side_effect=err), mock.patch("kb.github.throttle"):
                github._api({}, {}, "/repos/a/b")
        for code, word in ((401, "不认环境变量"), (500, "暂时不可用"), (451, "暂时不可用")):
            with self.assertRaises(fetch.FetchBlocked) as cm:
                api(code)
            self.assertIn(word, str(cm.exception))
        for body in (b"<html>", b"[1, 2]"):
            with mock.patch("kb.github._api", return_value=body), self.assertRaises(fetch.FetchBlocked):
                github.repo_facts({}, {}, "a", "b")
        with mock.patch("kb.github._api", return_value=b'{"pushed_at": "not-a-date", "stargazers_count": 3}'):
            self.assertEqual(github.repo_facts({}, {}, "a", "b")["pushed_at"], "")

    def test_push_error_never_carries_the_address(self):
        import http.client
        import urllib.error
        secret = "https://push.example/DEVICE" + "KEY123/x y"
        for e in (http.client.InvalidURL(f"URL can't contain control characters. {secret!r}"),
                  urllib.error.URLError(ConnectionRefusedError(111, "refused")), ValueError(secret)):
            text = remind.push_error(e)
            self.assertNotIn("KEY123", text)
            self.assertNotIn("Error", text.replace("ConnectionRefusedError", ""))
        self.assertEqual(remind.push_error(urllib.error.URLError(ConnectionRefusedError())), "推送地址拒绝连接")


class EvalsetTest(KBCase):
    def test_expect_as_a_string_is_one_item(self):
        import json
        from kb import evalset
        f = evalset.path_of(self.cfg)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"queries": [{"query": "怎么装", "expect": "0abc123456"}, {"query": 5, "expect": ["x"]},
                                             {"query": "q2", "expect": [1, "ab12", " "]}, {"query": "q3", "expect": {"a": 1}}]}), encoding="utf-8")
        self.assertEqual([(q["query"], q["expect"]) for q in evalset.load(self.cfg)], [("怎么装", ["0abc123456"]), ("q2", ["ab12"])])
        evalset.last_file(self.cfg).parent.mkdir(parents=True, exist_ok=True)
        evalset.last_file(self.cfg).write_text("[1, 2]", encoding="utf-8")
        self.assertIsNone(evalset.previous(self.cfg))


class McpTest(KBCase):
    def test_bad_arguments_get_a_sentence(self):
        from kb import mcp
        backend = mcp.local_backend(self.cfg, self.store, False)
        for args, word in (({"query": "x", "n": "abc"}, "n 要是一个整数"), ({"query": "x", "tag": 123}, "tag 要是一个标签"),
                           ({"query": "x", "category": ["dev"]}, "category 要是一段文字"), ({"query": ["x"]}, "query 要是一段文字")):
            with self.assertRaises(KBError) as cm:
                mcp._call(backend, "kb_find", args)
            self.assertIn(word, str(cm.exception), args)
        with self.assertRaises(KBError) as cm:
            mcp._call(backend, "kb_read", {"ref": "abc", "start": "x"})
        self.assertIn("start 要是一个整数", str(cm.exception))

    def test_find_rejects_non_strings(self):
        with self.assertRaises(KBError) as cm:
            search.find(self.cfg, "x", category=["dev"])
        self.assertIn("category 应该是一段文字", str(cm.exception))


from tests.test_server import ServerCase  # noqa: E402


class ApiTest(ServerCase):
    def raw(self, path: str, body: bytes) -> tuple[int, bytes]:
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=15)
        try:
            c.request("POST", path, body=body, headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.tokens["admin"]})
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def test_lone_surrogate_is_400_not_a_dropped_connection(self):
        rid = self.call("POST", "/v1/reminders", {"text": "明天 9 点 开会"})[1]["id"]
        for path, body in ((f"/v1/reminders/{rid}", b'{"action": "\\ud83d"}'), ("/v1/reminders", b'{"text": "x", "recur": "\\ud83d"}'),
                           ("/v1/add", b'{"memo": "\\ud83d \\u5907\\u5fd8"}'), ("/v1/admin/tags/merge", b'{"from": "\\ud83d", "to": "a"}')):
            code, data = self.raw(path, body)
            self.assertEqual(code, 400, (path, data[:200]))
            self.assertIn("落单的代理字符", data.decode("utf-8"))
        code, data = self.raw("/v1/reminders/parse", '{"text": "\\ud83d\\ude00 明天 9 点"}'.encode())     # 成对的是一个表情：照常
        self.assertEqual(code, 200, data[:200])

    def test_one_broken_url_does_not_sink_the_batch(self):
        code, out, _ = self.call("POST", "/v1/add", {"urls": ["http://[::1/x", "https://a.example/ok"], "bookmark": True, "topic": "工具"})
        self.assertEqual(code, 200, out)
        self.assertEqual(out.get("added"), 1, out)
        self.assertNotIn("new", out)                                           # 内部字段不随响应出去

    def test_find_with_a_list_category_is_400(self):
        code, out, _ = self.call("POST", "/v1/find", {"query": "x", "category": ["dev"]})
        self.assertEqual(code, 400, out)

    def test_settings_are_not_half_saved_when_kb_toml_is_broken(self):
        before = self.call("GET", "/v1/admin/settings")[1]["pipeline"]["min_quality"]
        toml = self.root / "kb.toml"
        good = toml.read_text(encoding="utf-8")
        toml.write_text(good + "\n[serve\n", encoding="utf-8")
        try:
            code, out, _ = self.call("PUT", "/v1/admin/settings", {"pipeline": {"min_quality": 5 if before != 5 else 4}})
        finally:
            toml.write_text(good, encoding="utf-8")
        self.assertEqual(code, 409, out)
        self.assertIn("kb.toml 现在读不了", out["error"])
        self.assertEqual(self.call("GET", "/v1/admin/settings")[1]["pipeline"]["min_quality"], before)

    def test_overview_says_when_the_key_is_missing(self):
        from unittest import mock
        with mock.patch("kb.llm.key_missing", return_value=True):
            self.app.__dict__.pop("_no_key_warning", None)
            warnings = self.call("GET", "/v1/admin/overview")[1]["warnings"]
        self.app.__dict__.pop("_no_key_warning", None)
        self.assertTrue(any("没有外部模型的密钥" in w for w in warnings), warnings)
