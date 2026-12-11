"""T18：文档头部索引、开源项目排行、网址逐条查找（04 的 10.4、10.5；05 的 7.1、7.2）。"""
import contextlib
import io
import json
import sys
from unittest import mock

from kb import __main__ as cli
from kb import browse, quick
from kb import tags as T
from kb.pipeline import render_doc
from kb.search import KBError
from tests.support import KBCase
from tests.test_server import ServerCase


class Library:
    """2 个仓库、1 篇网页、1 篇笔记、1 篇网址文档、1 个私密仓库。"""

    def put(self, doc_id, rel, title, **meta):
        path = self.cfg.path("library") / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {"id": doc_id, "title": title, "status": "active", "category": rel.split("/")[0], "privacy": "external", **meta}
        path.write_text(render_doc(meta, f"# {title}\n\n正文。\n"), encoding="utf-8")
        self.store.upsert(id=doc_id, source_key=meta.get("source_url") or f"file:{rel}", content_sha="", kind=meta.get("source_type", "md"),
                          status="archived", category=meta["category"], privacy=meta["privacy"], title=title,
                          doc_path=str(path.relative_to(self.cfg.root)))
        return path

    def build(self):
        repo = lambda name, **kw: {"source_type": "repo", "source_url": f"https://github.com/{name.lower()}", "repo": name,      # noqa: E731
                                   "trust": "external", "refreshed_at": "2026-12-06", **kw}
        self.put("aaaaaaaaa1", "dev/uv-aaaaaa.md", "astral-sh/uv", tags=["Python", "包管理"], captured_at="2026-03-02",
                 **repo("astral-sh/uv", stars=74200, language="Rust", pushed_at="2026-12-06", repo_description="An extremely fast Python package manager"))
        self.put("aaaaaaaaa2", "dev/reviewdog-aaaaaa.md", "reviewdog/reviewdog", tags=["评审", "CI"], captured_at="2026-09-03", note="接 CI 用",
                 **repo("reviewdog/reviewdog", stars=8100, language="Go", pushed_at="2025-03-14", stale=True, refreshed_at="2026-12-01"))
        self.put("aaaaaaaaa3", "dev/norepo-aaaaaa.md", "someone/nostars", tags=["评审"], captured_at="2026-11-01",
                 **{k: v for k, v in repo("someone/nostars", language="go").items() if k != "refreshed_at"})
        self.put("aaaaaaaaa4", "dev/web-aaaaaa.md", "如何做好一次代码评审", tags=["评审"], captured_at="2026-10-09",
                 source_type="web", source_url="https://sspai.com/post/90412", trust="external")
        self.put("aaaaaaaaa5", "dev/note-aaaaaa.md", "我的笔记", tags=["评审", "Python"], captured_at="2026-10-01", source_type="md", trust="own")
        self.put("aaaaaaaaa6", "dev/secret-aaaaaa.md", "corp/secret-tool", tags=["内部"], captured_at="2026-11-20", privacy="local",
                 **repo("corp/secret-tool", stars=999999, language="Go", pushed_at="2026-12-07"))
        with mock.patch("kb.quick._page_info", return_value=("", "")):
            quick.save_links(self.cfg, self.store, [
                quick.Link(url="https://conventionalcomments.org/", title="Conventional Comments", note="给评审意见加统一前缀的约定", tags=["评审", "约定"]),
                quick.Link(url="https://github.com/reviewdog/reviewdog", title="reviewdog 书签", note="以后看"),
                quick.Link(url="https://www.github.com/withgraphite/graphite-cli", title="Graphite"),
                quick.Link(url="https://docs.sspai.com/guide", title="少数派指南")], topic="代码评审")


class HeadIndexTest(Library, KBCase):
    def test_cache_and_fields(self):
        self.build()
        heads = T.head_index(self.cfg, self.store)
        self.assertEqual(len(heads), 7)
        uv = heads["aaaaaaaaa1"]
        self.assertEqual((uv["source_type"], uv["repo"], uv["stars"], uv["language"], uv["pushed_at"], uv["archived"], uv["stale"], uv["tagged"], uv["path"]),
                         ("repo", "astral-sh/uv", 74200, "Rust", "2026-12-06", False, False, True, "dev/uv-aaaaaa.md"))
        self.assertEqual((heads["aaaaaaaaa2"]["stale"], heads["aaaaaaaaa3"]["stars"], heads["aaaaaaaaa2"]["note"]), (True, None, "接 CI 用"))
        link = next(h for h in heads.values() if h["source_type"] == "link")
        self.assertEqual((link["tagged"], link["category"], link["title"]), (False, "_links", "网址：代码评审"))
        data = json.loads((self.cfg.path("state").parent / "tags.json").read_text(encoding="utf-8"))
        self.assertEqual((data["version"], len(T._read_cache(self.cfg))), (2, 7))     # 基准文件加追加的改动（T81）

    def test_tag_counts_ignore_link_documents(self):
        """网址文档的 tags 是主题名和各行的标签，进了头部索引，但不进标签统计：标签页的数字和升级前一样。"""
        self.build()
        idx = T.load_index(self.cfg, self.store, fresh=True)
        self.assertEqual(len(idx.docs), 6)
        self.assertEqual(idx.tags[T.norm_key("评审")].count, 4)             # 四篇文档；书签行里的“评审”不算
        self.assertNotIn(T.norm_key("代码评审"), idx.tags)                   # 主题名不是标签
        self.assertNotIn(T.norm_key("约定"), idx.tags)
        self.assertEqual(len(idx.public().heads), 6)                         # 去掉私密的那篇

    def test_cache_from_before_0_6_is_rebuilt(self):
        self.build()
        cache = self.cfg.path("state").parent / "tags.json"
        T.load_index(self.cfg, self.store, fresh=True)
        data = json.loads(cache.read_text(encoding="utf-8"))
        old = {rel: {k: v for k, v in f.items() if k in ("mtime_ns", "size", "id", "title", "category", "privacy", "tags", "tags_by", "tags_at")}
               for rel, f in data["files"].items() if not rel.startswith("_links/")}
        for f in old.values():
            f["title"] = "旧缓存里的标题"
        cache.write_text(json.dumps({"version": 2, "files": old}), encoding="utf-8")
        heads = T.head_index(self.cfg, self.store, fresh=True)
        self.assertEqual((len(heads), heads["aaaaaaaaa1"]["title"], heads["aaaaaaaaa1"]["stars"]), (7, "astral-sh/uv", 74200))
        self.assertIn("tagged", T._read_cache(self.cfg)["dev/uv-aaaaaa.md"])       # 重读的那几篇记在追加的改动里（T81）


class ReposTest(Library, KBCase):
    def names(self, **kw):
        return [r["repo"] for r in browse.repos(self.cfg, self.store, **kw)["items"]]

    def test_sorts(self):
        self.build()
        self.assertEqual(self.names(), ["astral-sh/uv", "reviewdog/reviewdog", "someone/nostars"])                 # 没有星标数的排最后
        self.assertEqual(self.names(sort="pushed"), ["astral-sh/uv", "reviewdog/reviewdog", "someone/nostars"])
        self.assertEqual(self.names(sort="added"), ["someone/nostars", "reviewdog/reviewdog", "astral-sh/uv"])
        res = browse.repos(self.cfg, self.store)
        self.assertEqual((res["total"], res["refreshed_at"]), (3, "2026-12-06"))
        self.assertEqual(res["items"][1], {"id": "aaaaaaaaa2", "title": "reviewdog/reviewdog", "repo": "reviewdog/reviewdog", "stars": 8100,
                                           "language": "Go", "pushed_at": "2025-03-14", "archived": False, "stale": True, "category": "dev",
                                           "tags": ["评审", "CI"], "note": "接 CI 用", "captured_at": "2026-09-03"})

    def test_filters(self):
        self.build()
        self.assertEqual(self.names(q="评审"), ["reviewdog/reviewdog", "someone/nostars"])
        self.assertEqual(self.names(q="评审 ci"), ["reviewdog/reviewdog"])                       # 多个词是“且”
        self.assertEqual(self.names(q="PACKAGE manager"), ["astral-sh/uv"])                      # 仓库简介，不分大小写
        self.assertEqual(self.names(language="GO"), ["reviewdog/reviewdog", "someone/nostars"])
        self.assertEqual(self.names(category="dev", n=1, offset=1), ["reviewdog/reviewdog"])
        self.assertEqual(browse.repos(self.cfg, self.store, q="没有这个词"), {"total": 0, "refreshed_at": "", "items": []})
        with self.assertRaisesRegex(KBError, "没有分类 'nope'"):
            browse.repos(self.cfg, self.store, category="nope")
        with self.assertRaisesRegex(KBError, "不认识的排序"):
            browse.repos(self.cfg, self.store, sort="name")

    def test_private_and_not_archived(self):
        self.build()
        res = browse.repos(self.cfg, self.store, private=True)
        self.assertEqual((res["total"], res["items"][0]["repo"]), (4, "corp/secret-tool"))
        self.store.set_fields("aaaaaaaaa2", status="review")                                     # 不是“已入库”的不算
        self.assertEqual(self.names(), ["astral-sh/uv", "someone/nostars"])
        self.assertEqual(self.names.__self__ is self and browse.repos(self.cfg, None)["total"], 3)   # 没有状态库（镜像）：文件在就算


class LinksTest(Library, KBCase):
    def test_one_row_per_url(self):
        self.build()
        res = browse.links(self.cfg, self.store)
        urls = [r["url"] for r in res["items"]]
        self.assertEqual(res["total"], 7)                                # 4 条书签 + 2 个仓库 + 网页；reviewdog 两边都有只算一行；笔记和私密的没有
        self.assertEqual(len(urls), len(set(urls)))
        dog = next(r for r in res["items"] if "reviewdog" in r["url"])
        self.assertEqual((dog["title"], dog["note"], dog["from"]["kind"], dog["from"]["title"], dog["also"]),
                         ("reviewdog 书签", "以后看", "bookmark", "网址：代码评审", ["aaaaaaaaa2"]))
        cc = next(r for r in res["items"] if "conventional" in r["url"])
        self.assertEqual((cc["host"], cc["tags"], cc["note"], len(cc["date"])), ("conventionalcomments.org", ["评审", "约定"], "给评审意见加统一前缀的约定", 10))
        uv = next(r for r in res["items"] if r["url"].endswith("/uv"))
        self.assertEqual((uv["from"], uv["tags"], uv["date"]), ({"kind": "item", "id": "aaaaaaaaa1", "title": "astral-sh/uv", "type": "repo"}, ["Python", "包管理"], "2026-03-02"))
        self.assertEqual([r["date"] for r in res["items"]], sorted((r["date"] for r in res["items"]), reverse=True))

    def test_query_and_domain(self):
        self.build()
        res = browse.links(self.cfg, self.store, q="评审")
        self.assertEqual({r["title"] for r in res["items"]}, {"Conventional Comments", "reviewdog 书签", "Graphite", "少数派指南", "如何做好一次代码评审", "someone/nostars"})   # 主题名也算
        self.assertEqual([r["title"] for r in browse.links(self.cfg, self.store, q="评审 约定")["items"]], ["Conventional Comments"])
        self.assertEqual([r["title"] for r in browse.links(self.cfg, self.store, q="GRAPHITE-cli")["items"]], ["Graphite"])                  # 网址里的词
        res = browse.links(self.cfg, self.store, domain="sspai.com")
        self.assertEqual({r["host"] for r in res["items"]}, {"sspai.com", "docs.sspai.com"})                                                 # 含子域名
        self.assertEqual(res["total"], 2)
        self.assertEqual(res["domains"][0], {"host": "github.com", "count": 4})                                                             # 计数是筛选之前的；www. 去掉了
        self.assertEqual(sum(d["count"] for d in res["domains"]), 7)
        self.assertEqual(browse.links(self.cfg, self.store, domain="pai.com")["total"], 0)                                                   # 不是后缀匹配

    def test_domains_fold_into_other(self):
        with mock.patch("kb.quick._page_info", return_value=("", "")):
            quick.save_links(self.cfg, self.store, [quick.Link(url=f"https://site{i}.example/a", title=f"t{i}") for i in range(11)]
                             + [quick.Link(url="https://site0.example/b", title="again")], topic="杂")
        d = browse.links(self.cfg, self.store)["domains"]
        self.assertEqual((len(d), d[0], d[-1]), (9, {"host": "site0.example", "count": 2}, {"host": "", "count": 3}))

    def test_private_source_urls_are_hidden(self):
        self.build()
        self.assertFalse([r for r in browse.links(self.cfg, self.store)["items"] if "secret" in r["url"]])
        self.assertEqual(len([r for r in browse.links(self.cfg, self.store, private=True)["items"] if "secret" in r["url"]]), 1)

    def test_parse_rows(self):
        body = ("- [标题](https://a.example/x) — 说明（带括号）（2026-11-30） <!-- icon: https://a.example/i.png -->\n  简介：一句话\n  标签：甲、乙\n"
                "- [https://b.example/](https://b.example/)（2026-11-29）\n- [无日期](https://c.example/)\n普通的一行\n")
        self.assertEqual(quick.parse_rows(body), [
            {"title": "标题", "url": "https://a.example/x", "note": "说明（带括号）", "date": "2026-11-30", "summary": "一句话", "tags": ["甲", "乙"]},
            {"title": "", "url": "https://b.example/", "note": "", "date": "2026-11-29", "summary": "", "tags": []},
            {"title": "无日期", "url": "https://c.example/", "note": "", "date": "", "summary": "", "tags": []}])


class BrowseApiTest(Library, ServerCase):
    def test_repos_api(self):
        self.build()
        code, out, _ = self.call("GET", "/v1/repos?q=%E8%AF%84%E5%AE%A1&sort=added", token="reader")
        self.assertEqual((code, out["total"], [r["repo"] for r in out["items"]]), (200, 2, ["someone/nostars", "reviewdog/reviewdog"]))
        self.assertEqual(self.call("GET", "/v1/repos?sort=name", token="reader")[0], 400)
        self.assertEqual(self.call("GET", "/v1/repos?category=nope", token="reader")[0], 400)
        self.assertEqual(self.call("GET", "/v1/repos?n=abc", token="reader")[0], 400)
        self.assertEqual(self.call("GET", "/v1/repos?private=1", token="reader")[0], 403)
        self.assertEqual(self.call("GET", "/v1/repos?private=1")[1]["total"], 4)
        self.assertEqual(self.call("GET", "/v1/repos")[1]["total"], 3)                     # 有权限也要明说才带私密的
        self.assertEqual(len(self.call("GET", "/v1/repos?n=1000&offset=1", token="reader")[1]["items"]), 2)
        self.assertEqual(self.call("GET", "/v1/repos", token="")[0], 401)

    def test_links_api(self):
        self.build()
        code, out, _ = self.call("GET", "/v1/links?q=%E8%AF%84%E5%AE%A1&domain=github.com", token="reader")
        self.assertEqual((code, out["total"], {r["host"] for r in out["items"]}), (200, 3, {"github.com"}))
        self.assertEqual(out["domains"][0], {"host": "github.com", "count": 3})
        self.assertEqual(self.call("GET", "/v1/links?private=1", token="reader")[0], 403)
        self.assertEqual(self.call("GET", "/v1/links?private=1")[1]["total"], 8)
        self.assertEqual(self.llm.requests, [])                                            # 不调用模型


class BrowseCliTest(Library, KBCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.cfg.file), *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main()
        return code or 0, out.getvalue()

    def test_repos_text(self):
        self.build()
        code, out = self.run_cli("repos", "--sort", "stars")
        lines = out.split("\n")
        self.assertEqual(code, 0, out)
        self.assertEqual(lines[0], "  1   74.2k  astral-sh/uv  [dev]  最近提交 2026-12-06  aaaaaaaaa1")
        self.assertEqual(lines[1], "  2    8.1k  reviewdog/reviewdog  [dev]  最近提交 2025-03-14  久未更新  aaaaaaaaa2")
        self.assertEqual(lines[2], "  3       -  someone/nostars  [dev]  aaaaaaaaa3")
        self.assertEqual(lines[3], "共 3 个项目，星标数更新于 2026-12-06。")
        self.assertEqual(json.loads(self.run_cli("repos", "评审", "--json", "--lang", "go")[1])["total"], 2)
        self.assertIn("没有找到符合条件的开源项目", self.run_cli("repos", "没有这个词")[1])
        self.assertEqual(self.run_cli("repos", "--category", "nope")[0], 1)

    def test_links_text(self):
        self.build()
        code, out = self.run_cli("links", "约定")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"^\d{4}-\d\d-\d\d  Conventional Comments  https://conventionalcomments\.org/  — 给评审意见加统一前缀的约定\n共 1 个网址。\n$")
        self.assertEqual(json.loads(self.run_cli("links", "--domain", "sspai.com", "--json")[1])["total"], 2)

    def test_stars_format(self):
        self.assertEqual([cli.fmt_stars(n) for n in (None, 0, 999, 1000, 8100, 74249, 158000)], ["-", "0", "999", "1k", "8.1k", "74.2k", "158k"])

    def test_online_client_forwards(self):
        self.build()
        remote = type("C", (), {"remote": "http://hub", "mirror": ""})()
        args = type("A", (), {"cmd": "links", "words": ["评审"], "domain": "github.com", "n": 5, "json": True, "private": False, "hub": False})()
        with mock.patch("kb.client.call", return_value={"total": 0, "items": [], "domains": []}) as call, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cmd_browse(remote, None, args), 0)
        call.assert_called_once_with(remote, "GET", "/v1/links", query={"q": "评审", "domain": "github.com", "n": 5, "private": ""})


if __name__ == "__main__":
    import unittest
    unittest.main()
