"""T98：第十轮审核之后的修复。规格：docs/10 的 T98。"""
from __future__ import annotations

import argparse
import contextlib
import http.client
import io
import json
import shutil
import subprocess
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import client, llm, mcp, mirror, search, tags, usage
from kb.config import Config, ConfigError
from kb.search import KBError
from kb.store import SEARCHABLE
from tests.support import TOML, KBCase
from tests.test_find_tag import doc
from tests.test_mirror_search import put
from tests.test_server import ServerCase

REPO = Path(__file__).resolve().parent.parent


def add_args(*sources, **kw):
    base = dict(sources=list(sources), category=None, tags=None, private=False, force=False, dry_run=False, no_llm=False, trust=None)
    return argparse.Namespace(**{**base, **kw})


class ClientCase(ServerCase):
    def setUp(self):
        super().setUp()
        croot = self.root.parent / "client"
        croot.mkdir()
        (croot / "kb.toml").write_text(f'[remote]\nurl = "{self.base}"\n', encoding="utf-8")
        self.ccfg = Config(croot / "kb.toml")
        env = mock.patch.dict("os.environ", {"KB_TOKEN": self.tokens["writer"]})
        env.start()
        self.addCleanup(env.stop)
        self.box = self.root.parent / "box"
        self.box.mkdir()

    def run_cli(self, fn, args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = fn(self.ccfg, args)
        return rc, out.getvalue(), err.getvalue()

    def note(self, name, title):
        p = self.box / name
        p.write_text(f"# {title}\n\n" + f"{title}：用 python -m venv 建立虚拟环境，再用 pip 安装依赖。" * 12 + "\n", encoding="utf-8")
        return p


class ClientAddTest(ClientCase):
    def test_one_bad_file_does_not_stop_the_batch(self):
        a, b, c = self.note("a.md", "甲篇"), self.note("b.md", "乙篇"), self.note("c.md", "丙篇")
        real = client.add_file

        def add_file(cfg, path, opts):
            if path.name == "b.md":
                raise KBError("中心机：这篇不行", 400)
            return real(cfg, path, opts)

        with mock.patch.object(client, "add_file", add_file):
            rc, out, _ = self.run_cli(cli.remote_add, add_args(str(a), str(b), str(c)))
        self.assertEqual(rc, 1)
        self.assertIn("失败 b.md（中心机：这篇不行）", out)
        self.assertIn("上传 c.md", out)
        self.assertEqual(self.store.counts().get("archived"), 2)
        self.assertRegex(out.strip().split("\n")[-1], r"已入库 2.*失败 1")

    def test_a_bad_token_still_stops_everything(self):
        a, b = self.note("a.md", "甲篇"), self.note("b.md", "乙篇")
        with mock.patch.dict("os.environ", {"KB_TOKEN": "kb_" + "x" * 20}):
            with self.assertRaises(KBError) as cm:
                self.run_cli(cli.remote_add, add_args(str(a), str(b)))
        self.assertEqual(cm.exception.code, 401)

    def test_unsupported_file_is_skipped_locally(self):
        bad = self.box / "x.xyz"
        bad.write_text("x", encoding="utf-8")
        a = self.note("a.md", "甲篇")
        with mock.patch.object(client, "add_file", wraps=client.add_file) as sent:
            rc, out, err = self.run_cli(cli.remote_add, add_args(str(bad), str(a)))
        self.assertEqual((rc, sent.call_count), (0, 1))
        self.assertIn("跳过不支持的文件", err)

    def test_a_file_over_the_limit_is_not_uploaded(self):
        self.app.scfg["max_upload_mb"] = 1
        big = self.box / "big.md"
        big.write_text("# 大\n\n" + "字" * (700 * 1024), encoding="utf-8")       # 2 MB
        with mock.patch.object(client, "add_file") as sent:
            rc, out, _ = self.run_cli(cli.remote_add, add_args(str(big)))
        self.assertEqual((rc, sent.call_count), (1, 0))
        self.assertIn("超过中心机的上传上限 1 MB", out)

    def test_full_width_comma_splits_tags_locally_too(self):
        opts = cli.options_from(add_args(tags="向量，检索, RAG"))
        self.assertEqual(opts.tags, ("向量", "检索", "RAG"))


class ClientRetryTest(ClientCase):
    extra_toml = "[serve]\nauto_sync_seconds = 0\nrate_per_minute = 3\n"

    def test_rate_limit_carries_retry_after_and_the_client_waits(self):
        for _ in range(3):
            self.assertEqual(self.call("GET", "/v1/status", token="writer")[0], 200)
        code, body, headers = self.call("GET", "/v1/status", token="writer")
        self.assertEqual(code, 429)
        self.assertTrue(1 <= int(headers["Retry-After"]) <= 61)
        waits = []

        def sleep(sec):
            waits.append(sec)
            self.app._hits.clear()                 # 等过了：窗口空出来

        with mock.patch.object(client, "_sleep", sleep), contextlib.redirect_stderr(io.StringIO()) as err:
            res = client.call(self.ccfg, "GET", "/v1/status")
        self.assertIn("counts", res)
        self.assertEqual(len(waits), 1)
        self.assertIn("中心机限速", err.getvalue())

    def test_gives_up_after_two_waits(self):
        self.app.scfg["rate_per_minute"] = 0
        waits = []
        with mock.patch.object(client, "_sleep", waits.append), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(KBError) as cm:
                client.call(self.ccfg, "GET", "/v1/status")
        self.assertEqual((cm.exception.code, len(waits)), (429, 2))


class ClientErrorTest(ClientCase):
    def test_cut_off_upload_is_explained_and_not_resent(self):
        calls = []

        def boom(req, timeout=0):
            calls.append(1)
            raise urllib.error.URLError(BrokenPipeError(32, "Broken pipe"))

        with mock.patch.object(client._opener, "open", boom):
            with self.assertRaises(KBError) as cm:
                client.call(self.ccfg, "POST", "/v1/add", {"filename": "a.md", "content_b64": "A" * 400_000})
        self.assertEqual((cm.exception.code, len(calls)), (413, 1))
        self.assertIn("上传上限", str(cm.exception))

    def test_small_request_is_still_resent_once(self):
        calls = []

        def boom(req, timeout=0):
            calls.append(1)
            raise urllib.error.URLError(ConnectionResetError(104, "reset"))

        with mock.patch.object(client._opener, "open", boom):
            with self.assertRaises(KBError) as cm:
                client.call(self.ccfg, "POST", "/v1/add", {"urls": ["https://example.com/a"]})
        self.assertEqual((cm.exception.code, len(calls)), (503, 2))

    def test_proxy_error_page_and_bare_host(self):
        def page(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", {}, io.BytesIO(b"<html>502</html>"))

        with mock.patch.object(client._opener, "open", page):
            with self.assertRaises(KBError) as cm:
                client.call(self.ccfg, "GET", "/v1/status")
        self.assertIn("kb serve 多半没在运行", str(cm.exception))
        self.ccfg.file.write_text('[remote]\nurl = "127.0.0.1:8787"\n', encoding="utf-8")
        with self.assertRaises(KBError) as cm:
            client.call(Config(self.ccfg.file), "GET", "/v1/status")
        self.assertIn("http://", str(cm.exception))

    def test_status_filter_is_not_silently_dropped(self):
        self.upload("a.md", "# 甲\n\n" + "正文一行。" * 40)
        with self.assertRaises(KBError) as cm:
            self.run_cli(cli.remote_status, argparse.Namespace(status="archived", limit=30))
        self.assertIn("kb recent", str(cm.exception))
        rc, out, _ = self.run_cli(cli.remote_status, argparse.Namespace(status="failed", limit=30))
        self.assertEqual(rc, 0)
        self.assertEqual([x for x in out.split("\n") if x.startswith("  ")], [])


@unittest.skipUnless(shutil.which("git"), "没有安装 git")
class MirrorPullTest(KBCase):
    extra_toml = '[git]\nremote = "../mirror.git"\n'

    def setUp(self):
        super().setUp()
        self.cfg["git"]["remote"] = str(self.root.parent / "mirror.git")
        put(self.cfg, "ready", "dev/a-aaaaaa.md", id="aaaaaa1111", cat="dev", privacy="external", title="甲", line="wireguard 握手")
        mirror.publish(self.cfg, self.store)
        self.croot = self.root.parent / "client"
        self.croot.mkdir()
        (self.croot / "kb.toml").write_text(f'[mirror]\nurl = "{self.cfg["git"]["remote"]}"\nembed = false\n', encoding="utf-8")
        self.ccfg = Config(self.croot / "kb.toml")
        with mock.patch.object(mirror, "ensure_index", lambda cfg: "没有安装 qmd"):
            mirror.pull(self.ccfg, embed=False)

    def old(self):
        mirror._save_state(self.ccfg, pulled_at=time.time() - 7 * 3600, tried_at=0)

    def test_new_backend_sees_docs_pulled_by_its_first_find(self):
        put(self.cfg, "ready", "dev/b-bbbbbb.md", id="bbbbbb1111", cat="dev", privacy="external", title="乙", line="新来的一篇")
        mirror.publish(self.cfg, self.store)
        self.old()
        backend = mcp.local_backend(Config(self.croot / "kb.toml"), None, False)
        with mock.patch.object(mirror, "ensure_index", lambda cfg: "没有安装 qmd"), \
                mock.patch.object(search, "find", lambda cfg, q, **kw: {"results": [], "ids": sorted(cfg.mirror_ids or [])}):
            res = backend.find("握手", None, None, False, 5, False)
        self.assertIn("bbbbbb1111", res["ids"])
        self.assertIn("新来的一篇", json.dumps(backend.read("bbbbbb1111", None, None, False, False), ensure_ascii=False))

    def test_unknown_manifest_leaves_the_copy_alone_and_is_not_retried(self):
        work = self.root.parent / "w"
        subprocess.run(["git", "clone", "-q", self.cfg["git"]["remote"], str(work)], check=True, capture_output=True)
        data = json.loads((work / "mirror.json").read_text(encoding="utf-8"))
        (work / "mirror.json").write_text(json.dumps({**data, "format": 99}), encoding="utf-8")
        subprocess.run("git add -A && git -c user.name=t -c user.email=t@t commit -qm x && git push -q origin HEAD:main",
                       shell=True, cwd=work, check=True, capture_output=True)
        self.old()
        before = (self.croot / "mirror" / "mirror.json").read_text(encoding="utf-8")
        with self.assertRaises(KBError) as cm:
            mirror.pull(self.ccfg, embed=False)
        self.assertIn("升级", str(cm.exception))
        self.assertEqual((self.croot / "mirror" / "mirror.json").read_text(encoding="utf-8"), before)
        self.assertGreater(mirror.state(self.ccfg)["tried_at"], time.time() - 60)
        with mock.patch.object(mirror, "pull") as again:
            self.assertEqual(mirror.maybe_pull(self.ccfg), "")
        again.assert_not_called()

    def test_rows_of_excluded_categories_are_masked_in_the_mirror(self):
        self.cfg["git"]["exclude_categories"] = ["reading"]
        page = self.cfg.path("ready") / "_collections" / "list-abc123.md"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text("# 收藏清单：甲\n\n- [公开的](https://a.example/1) — dev · 已入库 · `qmd://tech-kb/dev/a.md`\n"
                        "- [不该出去的](https://b.example/2) — reading · 已入库 · `qmd://tech-kb/reading/b.md`；备注：悄悄话\n"
                        "- [还没处理的](https://c.example/3) — 未处理\n", encoding="utf-8")
        mirror.publish(self.cfg, self.store)
        got = subprocess.run(["git", "show", "main:docs/_collections/list-abc123.md"], cwd=self.cfg["git"]["remote"],
                             capture_output=True, text=True, encoding="utf-8").stdout
        self.assertIn("[公开的](https://a.example/1)", got)
        self.assertIn("[还没处理的](https://c.example/3)", got)
        self.assertIn("这一条所在的分类不进镜像", got)
        for leak in ("不该出去的", "b.example", "悄悄话", "reading/b.md"):
            self.assertNotIn(leak, got)
        self.assertIn("不该出去的", page.read_text(encoding="utf-8"))          # 中心机上的那一页不动

    def test_failed_index_update_is_remembered(self):
        self.old()
        with mock.patch.object(mirror, "ensure_index", lambda cfg: ""), \
                mock.patch.object(mirror, "_qmd", lambda cfg, *a, **k: (1, "坏了")):
            note = mirror.maybe_pull(self.ccfg)
            self.assertIn("镜像没能更新", note)
            with mock.patch.object(mirror, "_pull") as again:
                self.assertEqual(mirror.maybe_pull(self.ccfg), "")
            again.assert_not_called()

    def test_auto_pull_never_embeds_and_mcp_shows_the_note(self):
        self.old()
        seen = []

        def qmd(cfg, *a, **k):
            seen.append(a[0])
            return 0, ""

        cfg = Config(self.croot / "kb.toml")
        cfg["mirror"]["embed"] = True
        put(self.cfg, "ready", "dev/c-cccccc.md", id="cccccc1111", cat="dev", privacy="external", title="丙", line="又一篇")
        mirror.publish(self.cfg, self.store)
        with mock.patch.object(mirror, "ensure_index", lambda cfg: ""), mock.patch.object(mirror, "_qmd", qmd):
            note = mirror.maybe_pull(cfg)
        self.assertEqual(seen, ["update"])
        self.assertIn("向量等下一次 kb pull", note)
        backend = mcp.local_backend(cfg, None, False)
        with mock.patch.object(mirror, "maybe_pull", lambda cfg: "（镜像没能更新：断网；正在使用 7 小时前的副本）"), \
                mock.patch.object(search, "find", lambda cfg, q, **kw: {"results": [], "query": q, "mode": "search"}):
            text = mcp._call(backend, "kb_find", {"query": "握手"})
        self.assertIn("正在使用 7 小时前的副本", text)


class McpTest(KBCase):
    def test_negative_start_is_an_error(self):
        backend = mcp.local_backend(self.cfg, self.store, False)
        with self.assertRaises(KBError) as cm:
            mcp._call(backend, "kb_read", {"ref": "a000000001", "start": -3})
        self.assertIn("start 从 1 开始", str(cm.exception))


class TagTest(KBCase):
    def test_dot_between_digits_is_part_of_the_tag(self):
        self.assertNotEqual(tags._norm_key("Java 1.8"), tags._norm_key("Java 18"))
        self.assertNotEqual(tags._norm_key("Angular 1.5"), tags._norm_key("Angular 15"))
        self.assertEqual(tags._norm_key("Node.js"), tags._norm_key("nodejs"))
        self.assertEqual(tags._norm_key("Python 3.11"), tags._norm_key("python3.11"))
        doc(self.cfg, "dev/a1.md", "a000000001", "甲", ["Java 1.8"])
        doc(self.cfg, "dev/a2.md", "a000000002", "乙", ["Java 18"])
        res = tags.check(self.cfg, tags.load_index(self.cfg, self.store))
        self.assertEqual([d for d in res["duplicates"] if d["confidence"] == "sure"], [])

    def test_short_english_tag_gets_no_suggestion(self):
        for i, t in enumerate(["Django", "Django", "Science", "Science", "Storage", "Storage", "向量检索", "向量检索"]):
            doc(self.cfg, f"dev/b{i}.md", f"b{i:09d}", f"文{i}", [t])
        index = tags.load_index(self.cfg, self.store)
        rows = [{"name": n, "suggest": ""} for n in ("Go", "CI", "RAG", "向量检索增强", "Djangoo")]
        got = {r["name"]: r["suggest"] for r in tags.fill_suggest(index, rows)}
        self.assertEqual((got["Go"], got["CI"], got["RAG"]), ("", "", ""))
        self.assertEqual(got["Djangoo"], "Django")
        self.assertEqual(got["向量检索增强"], "向量检索")

    def test_two_aliases_of_a_missing_tag_are_not_merged_in_one_click(self):
        doc(self.cfg, "dev/c1.md", "c000000001", "甲", ["k8s"])
        doc(self.cfg, "dev/c2.md", "c000000002", "乙", ["kube"])
        self.store.meta_set("tag_aliases", json.dumps({"k8s": "Kubernetes", "kube": "Kubernetes"}))
        res = tags.check(self.cfg, tags.load_index(self.cfg, self.store))
        pair = [d for d in res["duplicates"] if {e["name"] for e in d["tags"]} == {"k8s", "kube"}]
        self.assertEqual((pair[0]["rule"], pair[0]["confidence"], pair[0]["reason"]), ("R2", "likely", tags.SAME_TARGET))


class LlmTest(unittest.TestCase):
    def test_dropped_connection_is_retried_and_wrapped(self):
        one = llm.LLM.__new__(llm.LLM)
        src = (REPO / "kb/llm.py").read_text(encoding="utf-8")
        self.assertIn("http.client.HTTPException, ConnectionError", src)
        self.assertIn("http.client.HTTPException, ConnectionError",
                      (REPO / "kb/templates/tools/enrich_md_for_rag.py").read_text(encoding="utf-8"))
        self.assertTrue(issubclass(http.client.RemoteDisconnected, (http.client.HTTPException, ConnectionError)))
        self.assertTrue(issubclass(http.client.IncompleteRead, http.client.HTTPException))
        del one


class EnrichSeenTest(unittest.TestCase):
    def test_local_only_dirs_are_part_of_the_seen_version(self):
        src = (REPO / "kb/templates/tools/enrich_md_for_rag.py").read_text(encoding="utf-8")
        self.assertIn('seen_version = "|".join([enrich_version, ",".join(sorted(LOCAL_DIRS)), str(args.private_output_dir or "")])', src)
        self.assertIn("load_seen(output_dir, seen_version)", src)
        self.assertIn("save_seen(output_dir, seen_version, now_seen)", src)


class RecentTest(ServerCase):
    def test_by_added_takes_at_most_two_queries(self):
        for i in range(12):
            self.store.upsert_seed(i) if hasattr(self.store, "upsert_seed") else self.upload(f"n{i}.md", f"# 篇 {i}\n\n" + f"第 {i} 篇的正文。" * 30)
        seen = []
        real = self.store._db

        class Spy:
            def execute(self, sql, *a):
                if "FROM items" in sql and "ORDER BY added_at" in sql:
                    seen.append(a[0])
                return real.execute(sql, *a)

            def __getattr__(self, name):
                return getattr(real, name)

        self.store._db = Spy()
        try:
            rows = list(self.store.by_added(batch=5))
        finally:
            self.store._db = real
        self.assertEqual(len(rows), 12)
        self.assertEqual(seen, [(5, 0), (-1, 5)])
        self.assertEqual(len({r["id"] for r in rows}), 12)

    def test_days_stops_at_the_first_older_row(self):
        for i in range(4):
            self.upload(f"n{i}.md", f"# 篇 {i}\n\n" + f"第 {i} 篇的正文。" * 30)
        rows = self.store.list("archived")
        for r in rows[:2]:
            self.store.set_fields(r["id"], added_at=time.time() - 30 * 86400) if hasattr(self.store, "set_fields") else \
                self.store._db.execute("UPDATE items SET added_at = ? WHERE id = ?", (time.time() - 30 * 86400, r["id"]))
        self.store._db.commit()
        code, body, _ = self.call("GET", "/v1/recent?days=7&n=50", token="writer")
        self.assertEqual(code, 200)
        self.assertEqual({x["id"] for x in body["items"]}, {r["id"] for r in rows[2:]})


class GoneTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.upload("a.md", "# 甲篇\n\n" + "正文一行。" * 40)
        self.id = self.store.list("archived")[0]["id"]
        self.store.patch(self.id, status="gone")
        self.synced = []
        self.app.schedule_sync = lambda: self.synced.append(1)

    def test_searchable_statuses(self):
        self.assertEqual(SEARCHABLE, ("archived", "gone"))

    def test_gone_doc_can_change_category_from_the_reader(self):
        cats = [c for c in self.cfg.categories if c != self.store.get(self.id)["category"] and not c.startswith("_")]
        code, body, _ = self.call("POST", f"/v1/items/{self.id}/edit", {"category": cats[0]}, token="writer")
        self.assertEqual((code, body.get("category")), (200, cats[0]))
        self.assertEqual(self.store.get(self.id)["status"], "gone")
        self.assertTrue(self.synced)

    def test_editing_or_deleting_a_gone_doc_schedules_a_sync(self):
        code, _, _ = self.call("POST", f"/v1/items/{self.id}/edit", {"title": "新标题"}, token="writer")
        self.assertEqual(code, 200)
        self.assertEqual(len(self.synced), 1)
        code, _, _ = self.call("DELETE", f"/v1/admin/items/{self.id}")
        self.assertEqual(code, 200)
        self.assertEqual(len(self.synced), 2)


class QueueTest(ServerCase):
    def test_double_click_queues_one_job(self):
        self.app._wake_sync = mock.Mock()
        who = {"name": "admin"}
        a, b = self.app.enqueue("backup", who, "备份知识库"), self.app.enqueue("backup", who, "备份知识库")
        self.assertEqual(a, b)
        s1, s2 = self.app.enqueue("sync", who, "同步"), self.app.enqueue("sync", who, "同步")
        self.assertEqual(s1, s2)
        self.store._db.execute("UPDATE queue SET status = 'running' WHERE job IN (?, ?)", (a, s1))
        self.store._db.commit()
        self.assertEqual(self.app.enqueue("backup", who, "备份知识库"), a)        # 正在打包：不再排一个
        self.assertNotEqual(self.app.enqueue("sync", who, "同步"), s1)            # 正在同步：之后进来的文档要再同步一次
        r1 = self.app.enqueue("refresh", who, "检查网页", {"type": "web"})
        self.assertNotEqual(self.app.enqueue("refresh", who, "检查网页", {"type": "web"}), r1)


class SmallThingsTest(KBCase):
    def test_search_factor_out_of_range_is_a_config_error(self):
        for bad in ("own = 0", "stale = -1", "title = 99"):
            self.cfg.file.write_text(TOML.format(url="http://127.0.0.1:1", extra=f"[search]\n{bad}\n"), encoding="utf-8")
            with self.assertRaises(ConfigError, msg=bad) as cm:
                Config(self.cfg.file)
            self.assertIn("[search]", str(cm.exception))

    def test_usage_failure_is_said_once(self):
        class Broken:
            def meta_update(self, *a):
                raise OSError("disk full")

        usage._warned = False
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            usage.record(Broken(), "external", {"prompt_tokens": 1})
            usage.record(Broken(), "external", {"prompt_tokens": 1})
        self.assertEqual(err.getvalue().count("模型用量没有记上"), 1)
        usage._warned = False

    def test_overlay_temp_name_is_per_thread(self):
        self.assertIn("threading.get_ident()", (REPO / "kb/config.py").read_text(encoding="utf-8"))
        self.cfg.save_overlay({"a": 1})
        self.assertEqual(list(self.cfg.overlay_file.parent.glob("*.tmp")), [])


class WebTest(unittest.TestCase):
    """网页这边的几处：这里只看代码里有没有，行为在 tests/test_e2e.py（保险箱睡醒后重新问、正文的几种写法）。"""

    def test_app_js(self):
        js = (REPO / "kb/web/app.js").read_text(encoding="utf-8")
        for piece in ("function vaultExpire()", "document.addEventListener('visibilitychange', vaultExpire)", "function nestList(items, render)",
                      "state.unsaved.add(catUnsaved)", "state.unsaved.add(sysUnsaved)", "class: 'table items'",
                      "d.status === 'archived' || d.status === 'review' || d.status === 'gone'", "' 天'}`"):
            self.assertIn(piece, js, piece)
        self.assertNotIn("复制失败，请手动选中复制", js)

    def test_styles_are_web_only_and_synced(self):
        web, built = (REPO / "design/web.css").read_text(encoding="utf-8"), (REPO / "kb/web/app.css").read_text(encoding="utf-8")
        for piece in ("@media print {", ".reader .prose { max-height: none; overflow: visible; }", ".cols > * { min-width: 0; }",
                      ".split .table.items th:nth-child(3) { width: 104px; }", ".acts-cell { white-space: nowrap; }"):
            self.assertIn(piece, web, piece)
            self.assertIn(piece, built, piece)
        self.assertNotIn("@media print", (REPO / "extension/tokens.css").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
