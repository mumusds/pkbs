"""T6b：老文档回填 kb reprocess。规格：docs/04-PIPELINE.md 9.2、docs/05-API.md 5.5。"""
import contextlib
import io
import os
import re
import sys
import time
from unittest import mock

from kb import __main__ as cli
from kb import assets, doctor, manage, pipeline
from kb.pipeline import Options, process_source
from kb.search import KBError
from tests.support import KBCase
from tests.test_assets import PNG, Site

PARA = "<p>" + "用 python -m venv 建一个虚拟环境，再用 pip 安装依赖，这样不同项目互不干扰。" * 6 + "</p>"
OTHER = "<p>" + "Redis 的 appendonly 打开以后每条写命令都会追加到文件里，重启时靠重放恢复数据，fsync 策略决定最多丢多少。" * 6 + "</p>"
CODE1 = "python -m venv .venv\nsource .venv/bin/activate\npip install -r requirements.txt"
CODE2 = "def main():\n    for i in range(3):\n        print(i)\n\nmain()"


def page(title="venv 用法", para=PARA, codes=(CODE1, CODE2), img=""):
    blocks = "".join(f"<pre><code>{c}</code></pre>{para}" for c in codes)
    return f"<html><head><title>{title}</title></head><body><article><h1>{title}</h1>{para}{img}{blocks}</article></body></html>"


def fences(body):
    lines = body.split("\n")
    return ["\n".join(lines[a:b + 1]) for a, b in manage._fences(body)[1]]


class ReprocessCase(KBCase):
    extra_toml = "[fetch]\nmin_interval = 0\n"

    def ingest(self, url="https://example.com/venv", html=None, **kw):
        r = process_source(self.cfg, self.store, url, Options(category=kw.pop("category", "dev"), no_llm=kw.pop("no_llm", True),
                                                              prefetched=(html or page()).encode(), **kw))
        self.assertEqual(r["status"], "archived", r)
        return r

    def age(self, r, mangle=None):
        """把一篇文档弄成“0.3 入库的”样子：代码块丢了换行，头部没有代码字段和抽取文件。返回弄坏之后的正文。"""
        doc = self.root / r["path"]
        meta, body = pipeline.read_frontmatter(doc)
        good = fences(body)
        for block in good:
            lines = block.split("\n")
            bad = "\n".join([lines[0], " ".join(lines[1:-1]), lines[-1]])
            body = body.replace(block, mangle(bad) if mangle else bad)
        (self.root / meta["extract_file"]).unlink()
        for k in ("code_blocks", "code_sha256", "extract_file"):
            meta.pop(k, None)
        doc.write_text(pipeline.render_doc(meta, body), encoding="utf-8")
        return pipeline.read_frontmatter(doc)[1], good

    def read(self, r):
        return pipeline.read_frontmatter(self.root / self.store.get(r["id"])["doc_path"])

    def one(self, r, **kw):
        out = manage.reprocess(self.cfg, self.store, [r["id"]], **kw)
        self.assertEqual(len(out["items"]), 1)
        return out["items"][0]


class ReprocessTest(ReprocessCase):
    def test_code_mode_fixes_blocks(self):
        r = self.ingest()
        old_body, good = self.age(r)
        self.assertNotEqual(fences(old_body), good)
        before = len(self.llm.requests)
        res = self.one(r)
        self.assertEqual((res["result"], res["message"]), ("updated", "2 个代码块"))
        meta, body = self.read(r)
        self.assertEqual(fences(body), good)                                   # 代码块逐字符回到原件里的样子
        self.assertIn(CODE2, body)
        strip = lambda b: re.sub(r"```.*?```", "", b, flags=re.S)              # noqa: E731
        self.assertEqual(strip(body), strip(old_body))                         # 别的段落一个字没变
        versions = pipeline.list_versions(self.cfg, r["id"])
        self.assertEqual(len(versions), 1)
        self.assertEqual(pipeline.read_frontmatter(versions[0])[1], old_body)  # 旧正文留下了
        self.assertEqual(meta["code_blocks"], 2)
        self.assertEqual(meta["code_sha256"], pipeline.code_meta(body)["code_sha256"])
        self.assertTrue((self.root / meta["extract_file"]).is_file())
        self.assertNotIn("edited_at", meta)
        self.assertEqual(len(self.llm.requests), before)                       # 没有调用模型
        rep, out = doctor.Report(), io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_layers(self.cfg, rep, full=True)
        self.assertEqual(rep.fail, 0, out.getvalue())
        self.assertEqual(self.one(r)["result"], "unchanged")                   # 再跑一次什么都不用做

    def test_count_mismatch_untouched(self):
        r = self.ingest()
        old_body, good = self.age(r)
        doc = self.root / r["path"]
        text = doc.read_text(encoding="utf-8")
        first = fences(old_body)[0]
        doc.write_text(text.replace(first, ""), encoding="utf-8")
        before = doc.read_bytes()
        res = self.one(r)
        self.assertEqual(res["result"], "need_full")
        self.assertIn("个数不同（文档里 1 个，原件里 2 个）", res["message"])
        self.assertEqual(doc.read_bytes(), before)
        self.assertEqual(pipeline.list_versions(self.cfg, r["id"]), [])

    def test_line_numbers_untouched(self):
        r = self.ingest()
        self.age(r, mangle=lambda b: b.replace("def main():", "1 def main(): 2") if "def main" in b else b)
        doc = self.root / r["path"]
        before = doc.read_bytes()
        res = self.one(r)
        self.assertEqual((res["result"], res["message"]), ("need_full", "第 2 个代码块对不上"))
        self.assertEqual(doc.read_bytes(), before)
        self.assertIn("要用 --mode full：第 2 个代码块对不上", manage.format_reprocess(res))

    def test_header_only(self):
        r = self.ingest()
        doc = self.root / r["path"]
        meta, body = pipeline.read_frontmatter(doc)
        (self.root / meta["extract_file"]).unlink()
        for k in ("code_blocks", "code_sha256", "extract_file"):
            meta.pop(k)
        doc.write_text(pipeline.render_doc(meta, body), encoding="utf-8")
        res = self.one(r)
        self.assertEqual(res["result"], "header")
        new_meta, new_body = self.read(r)
        self.assertEqual(new_body, pipeline.read_frontmatter(doc)[1])
        self.assertEqual(new_body.strip(), body.strip())
        self.assertEqual(new_meta["code_blocks"], 2)
        self.assertTrue((self.root / new_meta["extract_file"]).is_file())
        self.assertEqual(pipeline.list_versions(self.cfg, r["id"]), [])
        self.assertEqual(manage.format_reprocess(res).split("  ")[1], "只补了头部")

    def test_edited_skipped_unless_named(self):
        r = self.ingest()
        self.age(r)
        pipeline.update_frontmatter(self.root / r["path"], {"edited_at": "2026-12-01 10:00:00"})
        out = manage.reprocess(self.cfg, self.store)
        self.assertEqual([(i["result"], i["message"]) for i in out["items"]], [("skipped", "正文被人改过（要处理它，点名给出 ID）")])
        self.assertFalse(out["touched"])
        self.assertEqual(self.one(r)["result"], "updated")

    def test_no_source_and_not_web_skipped(self):
        r = self.ingest()
        (self.root / self.read(r)[0]["source_file"]).unlink()
        self.assertEqual(self.one(r)["message"], "没有原件")
        m = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(category="dev", no_llm=True))
        res = self.one(m)
        self.assertEqual((res["result"], res["message"]), ("skipped", "不是网页"))
        self.assertEqual(manage.reprocess(self.cfg, self.store)["counts"]["skipped"], 1)      # --all 只看网页文档
        with self.assertRaises(KBError):
            manage.reprocess(self.cfg, self.store, ["0000000000"])

    def test_dry_run_writes_nothing(self):
        site = Site()
        self.addCleanup(site.close)
        site.files["/a.png"] = ("image/png", PNG, False)
        self.cfg["fetch"]["images"] = False
        r = self.ingest(site.base + "/p", page(img=f'<p><img src="{site.base}/a.png" alt="图"></p>'))   # 图片和页面同一个主机
        self.cfg["fetch"]["images"] = True
        self.age(r)

        def snapshot():
            files = {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*")
                     if p.is_file() and "state" not in p.relative_to(self.root).parts[0] and not p.name.endswith((".db-wal", ".db-shm"))}
            return files, tuple(self.store.get(r["id"]))

        before = snapshot()
        dry = self.one(r, dry_run=True)
        self.assertEqual(snapshot(), before)
        self.assertEqual(site.hits, {})                                        # 没有下载图片
        real = self.one(r)
        self.assertEqual((dry["result"], dry["message"]), (real["result"], real["message"]))
        self.assertEqual(real["result"], "updated")
        meta, _ = self.read(r)
        self.assertEqual(meta["assets"], 1)                                    # 真跑时顺手把图片存下来了
        self.assertEqual(site.hits, {"/a.png": 1})
        self.assertTrue((assets.assets_dir(self.root / meta["source_file"]) / "index.json").is_file())

    def test_full_mode(self):
        r = self.ingest(category="ops" if "ops" in self.cfg.categories else "dev")
        cat = self.store.get(r["id"])["category"]
        self.age(r)
        before = len(self.llm.requests)
        with mock.patch("kb.fetch.fetch", side_effect=AssertionError("回填不该联网抓页面")):
            res = self.one(r, mode="full")
        self.assertEqual(res["result"], "updated", res)
        self.assertGreater(len(self.llm.requests), before)                     # 调用了模型
        row = self.store.get(r["id"])
        self.assertEqual((row["status"], row["category"]), ("archived", cat))
        meta, body = self.read(r)
        self.assertIn(CODE2, body)
        self.assertEqual(meta["code_blocks"], 2)
        self.assertTrue((self.root / meta["extract_file"]).is_file())

    def test_full_mode_retags(self):
        """T34：旧的模型标签不再当成用户给的标签传回去（和 refresh 一样）。"""
        r = self.ingest(html=page(para=PARA + "<p>TAGS=甲,乙</p>"), no_llm=False, tags=("入库时给的",))
        meta, _ = self.read(r)
        self.assertEqual((meta["tags"], meta["user_tags"]), (["入库时给的", "甲", "乙"], ["入库时给的"]))
        src = self.root / meta["source_file"]
        src.write_bytes(src.read_bytes().replace("TAGS=甲,乙".encode(), "TAGS=丙".encode()))   # 这次模型给的是别的
        self.assertEqual(self.one(r, mode="full")["result"], "updated")
        meta, _ = self.read(r)
        self.assertEqual(meta["tags"], ["入库时给的", "丙"])                    # 以前是 入库时给的、甲、乙、丙，越积越多
        self.assertEqual(meta["user_tags"], ["入库时给的"])
        manage.edit_item(self.cfg, self.store, r["id"], tags=["我定的"])
        self.assertEqual(self.one(r, mode="full")["result"], "updated")
        self.assertEqual(self.read(r)[0]["tags"], ["我定的"])                  # 用户改过的照旧保留

    def test_local_html_file_and_excerpt(self):
        f = process_source(self.cfg, self.store, self.write("p.html", page()), Options(category="dev", no_llm=True))
        self.assertEqual(self.store.get(f["id"])["kind"], "html")
        _, good = self.age(f)
        os.unlink(self.inbox / "p.html")                                       # 原来的文件不在了：靠 sources/ 里那份
        self.assertEqual(self.one(f)["result"], "updated")
        self.assertEqual(fences(self.read(f)[1]), good)
        self.age(f)
        self.assertEqual(self.one(f, mode="full")["result"], "updated")
        self.assertEqual(fences(self.read(f)[1]), good)
        e = self.ingest("https://example.com/sel", page("选中的一段", OTHER), excerpt=True)
        _, good = self.age(e)
        self.assertEqual(self.one(e)["result"], "updated")
        self.age(e)
        res = self.one(e, mode="full")
        self.assertEqual(res["result"], "updated", res)
        self.assertEqual(fences(self.read(e)[1]), good)
        self.assertTrue(self.read(e)[0]["excerpt"])

    def test_filters(self):
        a = self.ingest()
        b = self.ingest("https://example.com/redis", page("Redis 持久化", OTHER, ("appendonly yes\nappendfsync everysec",)))
        c = self.ingest("https://example.com/old", page("很早的一篇", "<p>" + "Nginx 反向代理的超时要和上游一致，否则长请求会被掐断，日志里只看得到 499。" * 6 + "</p>",
                                                         ("proxy_read_timeout 300s;\nproxy_send_timeout 300s;",)))
        for r in (a, b, c):
            self.age(r)
        self.store.set_fields(c["id"], added_at=time.time() - 90 * 86400)
        since = time.time() - 86400
        out = manage.reprocess(self.cfg, self.store, since=since, category="dev", limit=1, dry_run=True)
        self.assertEqual(len(out["items"]), 1)
        out = manage.reprocess(self.cfg, self.store, since=since, dry_run=True)
        self.assertEqual({i["id"] for i in out["items"]}, {a["id"], b["id"]})
        self.assertEqual(manage.reprocess(self.cfg, self.store, category="personal", dry_run=True)["items"], [])
        out = manage.reprocess(self.cfg, self.store)
        self.assertEqual(out["counts"]["updated"], 3)
        self.assertTrue(out["touched"])


class ReprocessCliTest(ReprocessCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        cwd = os.getcwd()
        os.chdir(self.root)
        try:
            with mock.patch.object(sys, "argv", ["kb", *argv]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = cli.main()
                except SystemExit as e:
                    code = e.code
        finally:
            os.chdir(cwd)
        return code, out.getvalue(), err.getvalue()

    def test_cli_requires_target(self):
        code, _, err = self.run_cli("reprocess")
        self.assertNotEqual(code, 0)
        self.assertIn("--all", err)
        code, _, err = self.run_cli("reprocess", "abc", "--all")
        self.assertNotEqual(code, 0)

    def test_cli_output(self):
        r = self.ingest()
        self.age(r)
        code, out, err = self.run_cli("reprocess", "--all", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn(f"{r['id']}  已更新（2 个代码块）  venv 用法", out)
        self.assertIn("已更新 1，只补了头部 0，没有变化 0，要用 --mode full 0，跳过 0", out)
        self.assertIn("试运行", out)
        self.assertEqual(pipeline.list_versions(self.cfg, r["id"]), [])
        code, out, _ = self.run_cli("reprocess", r["id"])
        self.assertEqual(code, 0)
        self.assertIn("kb sync", out)
        self.assertEqual(len(pipeline.list_versions(self.cfg, r["id"])), 1)
        code, _, err = self.run_cli("reprocess", "--all", "--since", "昨天")
        self.assertEqual(code, 1)
        self.assertIn("YYYY-MM-DD", err)

    def test_swap_code(self):
        new = "甲\n\n```bash\na=1\nb=2\n```\n\n乙"
        self.assertEqual(manage.swap_code("头\n\n```\na=1 b=2\n```\n\n尾", new), ("头\n\n```bash\na=1\nb=2\n```\n\n尾", ""))
        self.assertEqual(manage.swap_code("没有代码", "也没有"), ("没有代码", ""))
        self.assertEqual(manage.swap_code("```\na=1 b=3\n```", new), (None, "第 1 个代码块对不上"))
