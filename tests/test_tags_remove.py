"""T42：kb tags remove，从所有文档上去掉标签。规格：docs/10 的 T42、docs/04 的 6.5。"""
import contextlib
import io
import sys
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import manage, pipeline
from kb import tags as T
from kb.pipeline import Options, process_source
from kb.search import KBError
from tests.test_server import ServerCase
from tests.test_tags import TagCase
from tests.test_tags_manage import OLD, ManageCase

PAGE = ("<html><head><title>Redis 持久化</title></head><body><article><h1>Redis 持久化</h1>"
        + "".join(f"<p>第 {i} 段：RDB 和 AOF 各有取舍，这里把踩过的坑一条条列出来，免得下次再查一遍。TAGS=甲,乙</p>" for i in range(12))
        + "</article></body></html>").encode()


class RemoveTest(ManageCase):
    def review_doc(self, tags):
        d = self.cfg.path("review")
        d.mkdir(parents=True, exist_ok=True)
        (d / "r.md").write_text(pipeline.render_doc({"id": "00000000ff", "title": "待确认的", "tags": tags}, "# 待确认的\n\n正文\n"),
                                encoding="utf-8")
        return d / "r.md"

    def test_removes_from_tags_user_tags_and_collections(self):
        r = self.add(1, "甲,乙", topics=("Redis 资料",), tags=("我给的",))
        meta = self.meta_of(r)
        self.assertEqual((meta["tags"], meta["user_tags"], meta["collections"]),
                         (["Redis 资料", "我给的", "甲", "乙"], ["Redis 资料", "我给的"], ["Redis 资料"]))
        self.put(2, ["丙", "redis 资料"])                                         # 不分大小写
        res = T.remove(self.cfg, self.store, ["Redis 资料"])
        self.assertEqual((res["removed"], res["changed"], res["touched"]), (["Redis 资料"], 2, 2))
        self.assertEqual(res["message"], "已从 2 篇文档上去掉标签 Redis 资料")
        meta = self.meta_of(r)
        self.assertEqual((meta["tags"], meta["user_tags"]), (["我给的", "甲", "乙"], ["我给的"]))
        self.assertNotIn("collections", meta)                                     # 空了就不留这个字段
        self.assertEqual(self.lib_tags(2), ["丙"])
        self.assertNotIn(T.norm_key("Redis 资料"), self.index().tags)

    def test_case_sensitive_words(self):
        self.put(1, ["ReAct", "甲"])
        self.put(2, ["React", "乙"])
        self.assertEqual(T.remove(self.cfg, self.store, ["React"])["changed"], 1)
        self.assertEqual((self.lib_tags(1), self.lib_tags(2)), (["ReAct", "甲"], ["乙"]))

    def test_not_by_alias(self):
        self.put(1, ["Kubernetes"])
        with self.assertRaises(KBError):
            T.remove(self.cfg, self.store, ["k8s"])                                # 只认写法，不查别名表
        self.assertEqual(self.lib_tags(1), ["Kubernetes"])

    def test_everywhere_but_links_and_collections(self):
        self.put(1, ["a", "b", "c"])
        self.put(2, ["b"], privacy="local", category="personal")
        self.put(3, ["a"], category="_memo")
        self.put(4, ["a"], category="_links")
        self.put(5, ["a"], category="_collections")
        review = self.review_doc(["a", "留着"])
        res = T.remove(self.cfg, self.store, ["a", "B", "没有的"])
        self.assertEqual((res["removed"], res["changed"], res["touched"]), (["a", "B"], 4, 3))
        self.assertEqual([self.lib_tags(1), self.lib_tags(2, "personal"), self.lib_tags(3, "_memo")], [["c"], [], []])
        self.assertEqual([self.lib_tags(4, "_links"), self.lib_tags(5, "_collections")], [["a"], ["a"]])
        self.assertEqual(pipeline.read_frontmatter(review)[0]["tags"], ["留着"])

    def test_keeps_tags_by(self):
        r = self.add(1, "甲,乙")
        manage.edit_item(self.cfg, self.store, r["id"], tags=["我定的", "乙"])
        pipeline.update_frontmatter(self.root / self.store.get(r["id"])["doc_path"], {"tags_at": "2026-11-11"})
        T.remove(self.cfg, self.store, ["乙"])
        meta = self.meta_of(r)
        self.assertEqual((meta["tags"], meta["tags_by"], meta["tags_at"]), (["我定的"], "user", "2026-11-11"))

    def test_dry_run_changes_nothing(self):
        self.put(1, ["urls", "甲"])
        self.put(2, ["urls"])
        files = {p: p.read_bytes() for p in self.cfg.path("library").rglob("*.md")}
        res = T.remove(self.cfg, self.store, ["urls"], dry_run=True)
        self.assertEqual((res["changed"], res["touched"]), (2, 2))
        self.assertEqual(res["message"], "会从 2 篇文档上去掉标签 urls（没有改动）")
        self.assertEqual({p: p.read_bytes() for p in files}, files)

    def test_unknown_or_empty(self):
        self.put(1, ["甲"])
        with self.assertRaises(KBError) as cm:
            T.remove(self.cfg, self.store, ["没有的"])
        self.assertEqual((cm.exception.code, str(cm.exception)), (404, "没有这些标签：没有的"))
        for bad in ([], ["", "  "]):
            with self.assertRaises(KBError):
                T.remove(self.cfg, self.store, bad)

    def test_only_in_collections_is_not_a_tag(self):
        r = self.add(1, "甲", topics=("urls",))                                   # T41：随手起的清单名不当标签，只在 collections 里
        with self.assertRaises(KBError):
            T.remove(self.cfg, self.store, ["urls"])
        self.assertEqual(self.meta_of(r)["collections"], ["urls"])

    def test_not_back_after_reprocess(self):
        url = "https://example.com/redis"
        r = process_source(self.cfg, self.store, url, Options(category="dev", topics=("Redis 资料",), prefetched=PAGE))
        self.assertEqual((r["status"], self.tags_of(r)[0]), ("archived", "Redis 资料"), r)
        T.remove(self.cfg, self.store, ["Redis 资料"])
        out = manage.reprocess(self.cfg, self.store, [r["id"]], mode="full")["items"][0]
        self.assertEqual(out["result"], "updated", out)
        self.assertEqual(self.tags_of(r), ["甲", "乙"])                          # 没有从清单的名字加回来


class RemoveCliTest(ManageCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.root / "kb.toml"), *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main()
        return code, out.getvalue(), err.getvalue()

    def test_cli(self):
        self.put(1, ["urls", "甲"], captured_at=OLD)
        self.put(2, ["URLs"], captured_at=OLD)
        code, out, err = self.run_cli("tags", "remove", "urls", "--dry-run")
        self.assertEqual((code, out), (0, "会从 2 篇文档上去掉标签 urls（没有改动）\n"), err)
        self.assertEqual(self.lib_tags(1), ["urls", "甲"])
        code, out, err = self.run_cli("tags", "remove", "urls")
        self.assertEqual((code, out), (0, "已从 2 篇文档上去掉标签 urls\n查找马上按新的标签。\n"), err)
        self.assertEqual((self.lib_tags(1), self.lib_tags(2)), (["甲"], []))
        code, _, err = self.run_cli("tags", "remove", "urls")
        self.assertEqual(code, 1)
        self.assertIn("没有这些标签：urls", err)

    def test_mirror_hint_and_lock(self):
        self.put(1, ["甲", "乙"])
        self.cfg["git"]["remote"] = "~/kb-mirror.git"
        with mock.patch.object(cli, "find_config", return_value=self.cfg):
            code, out, _ = self.run_cli("tags", "remove", "甲")
        self.assertIn("下次 `kb sync` 时带到别的机器", out)
        with mock.patch.object(cli, "write_lock", side_effect=KBError("另一个进程正在写入")) as lock:
            code, _, err = self.run_cli("tags", "remove", "乙")
        self.assertEqual(code, 1)
        self.assertEqual(lock.call_args.kwargs["name"], "write")
        self.assertEqual(self.lib_tags(1), ["乙"])

    def test_refused_on_client(self):
        self.put(1, ["甲"])
        self.cfg.data["remote"]["url"] = "https://hub.example"
        with mock.patch.object(cli, "find_config", return_value=self.cfg):
            code, _, err = self.run_cli("tags", "remove", "甲")
        self.assertEqual(code, 1)
        self.assertIn("要在中心机上运行", err)
        self.assertEqual(self.lib_tags(1), ["甲"])

    def test_agents_md_forbids_it(self):
        text = (Path(__file__).resolve().parent.parent / "kb" / "templates" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("`kb tags remove`", next(ln for ln in text.splitlines() if ln.startswith("- 不要运行")))


class RemoveApiTest(ServerCase):
    put = TagCase.put
    lib_tags = ManageCase.lib_tags
    fm = ManageCase.fm

    def setUp(self):
        super().setUp()
        self.put(1, ["urls", "公开的"])
        self.put(2, ["urls"])
        self.put(3, ["urls", "某种病"], privacy="local", category="personal")

    def test_api(self):
        self.assertEqual(self.call("POST", "/v1/admin/tags/remove", {"tags": ["urls"]}, token="writer")[0], 403)
        code, dry, _ = self.call("POST", "/v1/admin/tags/remove", {"tags": "urls", "dry_run": True})
        self.assertEqual((code, dry["changed"], dry["removed"]), (200, 3, ["urls"]))
        self.assertEqual(self.lib_tags(1), ["urls", "公开的"])
        with mock.patch.object(self.app, "schedule_sync") as sync:
            code, res, _ = self.call("POST", "/v1/admin/tags/remove", {"tags": ["urls"]})
        self.assertEqual((code, res["changed"], res["touched"]), (200, 3, 3))
        sync.assert_called_once()
        self.assertEqual((self.lib_tags(1), self.lib_tags(2), self.lib_tags(3, "personal")), (["公开的"], [], ["某种病"]))
        self.assertEqual(self.call("POST", "/v1/admin/tags/remove", {"tags": ["urls"]})[0], 404)
        for body, msg in (({}, "tags 不能为空"), ({"tags": []}, "tags 不能为空"),
                          ({"tags": [None, 3, {"a": 1}]}, "tags 不能为空"),
                          ({"tags": [f"t{i}" for i in range(51)]}, "一次最多去掉 50 个标签")):
            code, data, _ = self.call("POST", "/v1/admin/tags/remove", body)
            self.assertEqual(code, 400, body)
            self.assertIn(msg, data["error"])
