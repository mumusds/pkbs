"""T96：第九轮审核之后的修复。规格：docs/10 的 T96。"""
from __future__ import annotations

import errno
import json
import shutil
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from kb import backup, convert, fix, linklist, mirror, pipeline, quick, refresh, remind, search, sensitive, trash
from kb.config import Config, ConfigError
from kb.pipeline import Options, process_source, read_frontmatter, update_frontmatter
from kb.search import KBError
from tests.support import TOML, KBCase
from tests.test_backup_verify import note
from tests.test_find_tag import doc
from tests.test_linkinfo import LinkCase

REPO = Path(__file__).resolve().parent.parent
TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 17, 10, 0, tzinfo=TZ)            # 周四


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


class RemindRegressionTest(unittest.TestCase):
    """T95 加的两条规则管得太宽：内容里的字被当成了时间。"""

    def got(self, text, now=NOW):
        p = remind.parse(text, now)
        return (datetime.fromtimestamp(p["due"], TZ).strftime("%m-%d %H:%M") if p["due"] else None), p["recur"], p["text"], bool(p["unclear"])

    def test_weekdays_inside_the_content_are_content(self):
        self.assertEqual(self.got("明天9点 整理周一到周五的排班表"), ("12-18 09:00", "", "整理周一到周五的排班表", False))
        self.assertEqual(self.got("每天9点 看周三到周五的日程"), ("12-18 09:00", "daily", "看周三到周五的日程", False))
        for text, rest in (("每周五日常备份", "日常备份"), ("每周一日报提交", "日报提交"), ("每周六一早出发", "一早出发"),
                           ("每周五一下班就交周报", "一下班就交周报"), ("每周一天气预报", "天气预报")):
            due, recur, body, unclear = self.got(text)
            self.assertEqual((recur, body, unclear), ("weekly", rest, False), text)
        self.assertFalse(self.got("周一到五楼开会")[3])

    def test_several_weekdays_are_still_refused(self):
        for text in ("每周一三五 跑步", "每周一三五跑步", "每周二四晚上跑步", "周一到周五9点 打卡", "周三到周五 出差", "每周一到五 9点 打卡"):
            self.assertEqual(self.got(text), (None, "", text, True), text)

    def test_sharp_is_not_eaten_out_of_a_word(self):
        self.assertEqual(self.got("明天3点整理报销单"), ("12-18 15:00", "", "整理报销单", False))
        self.assertEqual(self.got("8点钟表店取表")[2], "钟表店取表")
        self.assertEqual(self.got("明天8点整 开会")[2], "开会")
        self.assertEqual(self.got("8点整开会")[2], "开会")

    def test_a_day_the_calendar_does_not_have_is_refused(self):
        for text in ("2月30日 去玩", "4月31日 交报告", "2027-02-30 x", "每年2月30日 x"):
            p = remind.parse(text, NOW)
            self.assertEqual((p["due"], p["text"]), (None, text), text)
            self.assertIn("日历上没有这一天", p["unclear"])
        self.assertEqual(self.got("每年2月29日 生日")[:2], ("02-28 09:00", "yearly"))        # 这一种照旧：平年落在 28 日
        self.assertEqual(self.got("每月31号 对账")[1], "monthly:31")

    def test_a_quantity_is_not_a_date(self):
        self.assertEqual(self.got("明天 买 10-20 个鸡蛋"), ("12-18 09:00", "", "买 10-20 个鸡蛋", False))
        self.assertEqual(self.got("12-25 14:00 取快递")[0], "12-25 14:00")


class FindTest(KBCase):
    def row(self, i, title, **meta):
        return {"file": f"qmd://tech-kb/dev/{i}.md", "title": title, "score": 0.9, "metadata": {"id": i, "category": "dev", **meta}}

    def find(self, ranking, fallback=False, **kw):
        asks, deep = [], []

        def fake(cfg, mode, query, coll, n, flt, timeout, rerank=False):
            asks.append(n)
            return json.loads(json.dumps(ranking[:n]))

        def fake_deep(cfg, q, coll, n, flt, rerank):
            deep.append(n)
            return []
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", fake), \
                mock.patch("kb.search._deep", fake_deep), mock.patch.object(search, "IN_MAX", 2), mock.patch.object(search, "OR_MAX", 2):
            res = search.find(self.cfg, "续费", log=False, fallback=fallback, rescore=False, **kw)
        return [r["title"] for r in res["results"]], asks, deep

    def test_scope_too_big_for_qmd_still_asks_for_more_when_days_filter_bites(self):
        today = time.strftime("%Y-%m-%d")
        for k in range(6):
            doc(self.cfg, f"dev/in{k}.md", f"in{k:08d}", f"带标签 {k}", ["待读"])
        ranking = [self.row(f"in{k:08d}", f"带标签 {k}", captured_at="2020-01-01") for k in range(5)] \
            + [self.row(f"no{k:08d}", f"别的 {k}") for k in range(25)] + [self.row("in00000005", "带标签 5", captured_at=today)]
        titles, asks, _ = self.find(ranking, n=3, tag="待读", days=7)
        self.assertEqual(titles, ["带标签 5"])
        self.assertEqual(asks, [25, 100])

    def test_filtered_by_days_does_not_wait_for_deep_search(self):
        ranking = [self.row(f"old{k:07d}", f"旧 {k}", captured_at="2020-01-01") for k in range(3)]
        titles, _, deep = self.find(ranking, fallback=True, days=7)
        self.assertEqual((titles, deep), ([], []))

    def test_filtered_memos_still_fall_back(self):
        ranking = [self.row(f"memo{k:06d}", f"备忘 {k}", source_type="memo") for k in range(3)]
        self.assertEqual(len(self.find(ranking, fallback=True)[2]), 1)


class PrivacyRuleTest(KBCase):
    def conf(self, rules: str) -> Config:
        (self.root / "kb.toml").write_text(TOML.format(url=self.llm.url, extra=f"[privacy]\nrules = [{rules}]\n"), encoding="utf-8")
        return Config(self.root / "kb.toml")

    def test_domain_spellings_all_match(self):
        for rule in ('{ domain = "Secret.Corp" }', '{ domain = "*.secret.corp" }', '{ domain = ".secret.corp" }', '{ domain = " secret.corp. " }'):
            cfg = self.conf(rule)
            for url in ("https://secret.corp/a", "https://wiki.SECRET.corp/a", "https://secret.corp./a"):
                self.assertTrue(pipeline.private_by_rule(cfg, url), (rule, url))
            self.assertFalse(pipeline.private_by_rule(cfg, "https://notsecret.corp/a"), rule)

    def test_domain_with_scheme_or_path_is_an_error(self):
        for bad in ("https://git.corp", "pan.corp/", "git.corp:8443", "*"):
            with self.assertRaises(ConfigError, msg=bad) as cm:
                self.conf(f'{{ domain = "{bad}" }}')
            self.assertIn("domain 只写域名", str(cm.exception))

    def test_glob_expands_home(self):
        cfg = self.conf('{ glob = "~/private/*" }')
        self.assertTrue(pipeline.private_by_rule(cfg, str(Path.home() / "private" / "a.md")))
        self.assertFalse(pipeline.private_by_rule(cfg, str(Path.home() / "public" / "a.md")))


class IngestTest(KBCase):
    def test_same_content_again_with_private_seals_the_document(self):
        src = self.write("工资条.md", note(1))
        first = process_source(self.cfg, self.store, src, Options(category="dev", no_llm=True))
        self.assertEqual((first["status"], self.store.get(first["id"])["privacy"]), ("archived", "external"))
        again = process_source(self.cfg, self.store, src, Options(category="dev", no_llm=True, private=True, tags=("家庭",)))
        self.assertEqual(again["status"], "unchanged")
        self.assertIn("标成私密", again["reasons"][0])
        row = self.store.get(first["id"])
        self.assertEqual(row["privacy"], "local")
        head = read_frontmatter(self.root / row["doc_path"])[0]
        self.assertEqual(head["privacy"], "local")
        self.assertIn("家庭", head["tags"])

    def test_duplicate_with_private_seals_the_original(self):
        first = process_source(self.cfg, self.store, self.write("a.md", note(2)), Options(category="dev", no_llm=True))
        dup = process_source(self.cfg, self.store, self.write("b.md", note(2)), Options(category="dev", no_llm=True, private=True))
        self.assertEqual((dup["status"], dup["of"]), ("duplicate", first["id"]))
        self.assertEqual(self.store.get(first["id"])["privacy"], "local")

    def test_same_content_again_without_private_changes_nothing(self):
        src = self.write("a.md", note(3))
        first = process_source(self.cfg, self.store, src, Options(category="dev", no_llm=True))
        again = process_source(self.cfg, self.store, src, Options(category="dev", no_llm=True))
        self.assertEqual((again["status"], again.get("reasons")), ("unchanged", None))
        self.assertEqual(self.store.get(first["id"])["privacy"], "external")

    def test_frontmatter_with_a_bom(self):
        r = process_source(self.cfg, self.store, self.write("a.md", note(4)), Options(category="dev", no_llm=True))
        p = self.root / r["path"]
        p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())
        self.assertEqual(read_frontmatter(p)[0]["id"], r["id"])
        update_frontmatter(p, {"tags": ["新标签"]})
        head, body = read_frontmatter(p)
        self.assertEqual((head["id"], head["tags"]), (r["id"], ["新标签"]))
        self.assertNotIn("\n---\nid:", body)

    def test_messages_are_plain_chinese(self):
        self.assertEqual(pipeline.error_text(convert.BadFile("转换后没有任何正文")), "转换后没有任何正文")
        src = read("kb/pipeline.py") + read("kb/convert.py")
        for text in ('RuntimeError("转换后没有任何正文")', 'RuntimeError(f"不支持的文件类型'):
            self.assertNotIn(text, src)
        self.assertIn("Word 文档打不开", src)
        self.assertNotIn('f"{type(e).__name__}: {e}"', read("kb/refresh.py"))
        self.assertTrue(callable(refresh.error_text))


class CanonicalUrlTest(unittest.TestCase):
    def test_non_utf8_query_keeps_two_pages_apart(self):
        a = convert.canonical_url("https://a.com/view.asp?kw=%D6%D0%CE%C4&utm_source=x")
        b = convert.canonical_url("https://a.com/view.asp?kw=%B2%E2%CA%D4")
        self.assertEqual(a, "https://a.com/view.asp?kw=%D6%D0%CE%C4")
        self.assertNotEqual(a, b)

    def test_utf8_query_is_unchanged(self):
        self.assertEqual(convert.canonical_url("https://A.com/x/?b=1&utm_medium=q&a=%E4%B8%AD#top"), "https://a.com/x?b=1&a=%E4%B8%AD")
        self.assertEqual(convert.canonical_url("https://a.com/?q=a+b&x="), "https://a.com/?q=a+b&x=")


class LinkListTest(KBCase):
    def urls(self, name, text):
        return [e.url for e in linklist.parse(Path(self.write(name, text))).entries]

    def test_url_and_note_on_one_line_is_kept(self):
        got = self.urls("g.txt", "https://a.com/1 很好的入门文章\nhttps://a.com/2\nhttps://a.com/3\n")
        self.assertEqual(got, ["https://a.com/1", "https://a.com/2", "https://a.com/3"])
        got = self.urls("h.txt", "Rust 教程 https://a.com/3\nGo 教程 https://a.com/4\nhttps://a.com/5\n")
        self.assertEqual(got, ["https://a.com/3", "https://a.com/4", "https://a.com/5"])

    def test_list_markers_before_urls(self):
        self.assertEqual(self.urls("b.urls", "- https://a.com/1\n- https://a.com/2\n1. https://a.com/3\n"),
                         ["https://a.com/1", "https://a.com/2", "https://a.com/3"])

    def test_heading_above_a_url_is_still_its_title(self):
        ll = linklist.parse(Path(self.write("t.txt", "很好的入门文章\nhttps://a.com/1\n\nhttps://a.com/2\n")))
        self.assertEqual([e.url for e in ll.entries], ["https://a.com/1", "https://a.com/2"])

    def test_full_width_punctuation_ends_a_url(self):
        for text, want in (("https://a.com/x、https://b.com/y", ["https://a.com/x", "https://b.com/y"]),
                           ("参考“https://a.com/x”这篇", ["https://a.com/x"]), ("https://a.com/x！好文", ["https://a.com/x"]),
                           ("https://zh.wikipedia.org/wiki/Python_(编程语言)", ["https://zh.wikipedia.org/wiki/Python_(编程语言)"])):
            self.assertEqual(linklist.URL_RE.findall(text), want, text)


class PrivateLinksTest(LinkCase):
    def seal(self):
        (p,) = (self.cfg.path("library") / "_links").glob("*.md")
        head = read_frontmatter(p)[0]
        update_frontmatter(p, {"privacy": "local"})
        self.store.patch(head["id"], privacy="local")

    def test_new_row_in_a_private_link_doc_is_not_sent_out(self):
        self.save(url="https://a.example.com/1", title="第一条", topic="家里的事")
        self.seal()
        self.save(url="https://bank.example.com/loan", title="房贷合同下载页", topic="家里的事")
        before = len(self.llm.requests)
        res = self.enrich()
        self.assertEqual(len(self.llm.requests), before)                 # 外部模型一次都没被问
        self.assertIn("这篇是私密的", res["reasons"][0])

    def test_import_preview_skips_urls_inside_a_private_link_doc(self):
        self.save(url="https://example.com/secret", title="私密的一条", topic="家里的事")
        self.assertEqual(quick.known_urls(self.store, self.cfg, ["https://example.com/secret"], private=False), 1)
        self.seal()
        self.assertEqual(quick.known_urls(self.store, self.cfg, ["https://example.com/secret"], private=False), 0)
        self.assertEqual(quick.known_urls(self.store, self.cfg, ["https://example.com/secret"]), 1)


class SensitiveTest(unittest.TestCase):
    def test_secret_key_family(self):
        value = "Zx81" + "kq9Lp2" + "Wm4TyUv7"                          # 拼出来的假值
        for name in ("SECRET_KEY", "secret_key", "SecretKey", "secret-key", "private_key", "encryption_key"):
            for sep in (" = '", ": "):
                self.assertTrue(sensitive.scan(f"{name}{sep}{value}"), name + sep)
        self.assertFalse(sensitive.scan("secret_key 的用法见文档"))
        self.assertIn("secret(?:[_\\-]?key)?|private[_\\-]?key|encryption[_\\-]?key", read("kb/web/rules.js"))


class RestoreTest(KBCase):
    def test_disk_full_leaves_no_half_file_and_says_so(self):
        for i in range(1, 5):
            process_source(self.cfg, self.store, self.write(f"n{i}.md", note(i)), Options(category="dev", no_llm=True))
        pack = backup.create(self.cfg, self.store, check=False)["file"]
        docs = sorted(self.cfg.path("library").rglob("*.md"))
        victim = docs[1]
        good = victim.read_bytes()
        real = shutil.copyfileobj

        def copy(src, dst, *a):
            if Path(dst.name).name == victim.name + ".part":
                dst.write(b"half")
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(src, dst, *a)
        self.store.close() if hasattr(self.store, "close") else None
        with mock.patch.object(backup.shutil, "copyfileobj", copy), self.assertRaises(KBError) as cm:
            backup.restore(pack, str(self.root), force=True)
        self.assertIn("一半新一半旧", str(cm.exception))
        self.assertEqual(victim.read_bytes(), good)                      # 原来的好文件没有被截断
        self.assertFalse(victim.with_name(victim.name + ".part").exists())

    def test_backup_clears_what_a_killed_backup_left_behind(self):
        d = backup.backup_dir(self.cfg, None)
        d.mkdir(parents=True, exist_ok=True)
        old = time.time() - 7200
        stale, part, mine, fresh = d / "tmpab12cd34", d / f"{backup.PREFIX}20200101-000000.tar.gz.part", d / "tmp-我自己的目录", d / "tmpzz99yy88"
        for p in (stale, mine, fresh):
            p.mkdir()
        part.write_bytes(b"x")
        import os
        for p in (stale, part, mine):
            os.utime(p, (old, old))
        backup.create(self.cfg, self.store, check=False)
        self.assertEqual([p.exists() for p in (stale, part, mine, fresh)], [False, False, True, True])


class OpsTest(KBCase):
    def test_fix_reasons_runs_under_the_write_lock(self):
        src = read("kb/fix.py")
        i = src.index("r = fix_reasons(cfg, store)")
        self.assertIn("with write_lock(cfg", src[i - 200:i])

    def test_half_done_delete_points_to_the_trash(self):
        r = process_source(self.cfg, self.store, self.write("a.md", note(5)), Options(category="dev", no_llm=True))
        row = self.store.get(r["id"])
        self.assertTrue(trash.put(self.cfg, self.store, row, "archived"))          # 文档进了回收站，状态库还没改：删除断在这里
        issues, _ = fix.audit(self.cfg, self.store)
        hit = [i for i in issues if i.kind == "no_file"]
        self.assertEqual(len(hit), 1)
        self.assertIn("kb trash restore " + r["id"], "".join(str(v) for v in vars(hit[0]).values()))

    @unittest.skipUnless(shutil.which("git"), "没有安装 git")
    def test_publish_refuses_to_empty_the_mirror(self):
        self.cfg["git"]["remote"] = str(self.root.parent / "mirror.git")
        doc(self.cfg, "dev/a.md", "aaaaaa0001", "甲", ["标签"])
        mirror.publish(self.cfg, self.store)
        shutil.rmtree(self.cfg.path("ready"))
        self.cfg.path("ready").mkdir()
        with self.assertRaises(KBError) as cm:
            mirror.publish(self.cfg, self.store)
        self.assertIn("先运行 kb sync", str(cm.exception))


class WebSourceTest(unittest.TestCase):
    """网页的几处只对着源码查；行为在 tests/test_e2e.py 里。"""

    def test_web_fixes_are_in(self):
        js = read("kb/web/app.js")
        self.assertIn("offset = Math.floor((res.total - 1) / limit) * limit; return load();", js)
        self.assertIn("const adminHere = () => can('admin') && window.innerWidth >= ADMIN_MIN_WIDTH;", js)
        self.assertNotIn("can('admin') ? h('a', { href: '#/admin/pending' }, '去确认')", js)
        self.assertIn("if (e.status !== 401) failed = e;", js)
        self.assertIn("只列出先存的", js)
        css = read("kb/web/app.css")
        for rule in (".note {", ".why-here {", ".toast {"):
            self.assertRegex(css, r"(?m)^" + rule.replace(".", r"\.").replace("{", r"\{") + r"[^}]*overflow-wrap: anywhere", rule)

    def test_extension_package_is_untouched(self):
        self.assertNotIn("overflow-wrap", read("extension/tokens.css").split(".toast {", 1)[1].split("}", 1)[0])
        self.assertEqual(json.loads(read("extension/manifest.json"))["version"], "0.3.13")

    def test_store_text_matches_the_add_on(self):
        notes = read("extension/store/reviewer-notes.md")
        self.assertIn("权限：读写", notes)
        self.assertIn("权限：${SCOPE[me.scope] || me.scope}", read("extension/options.js"))
        self.assertNotIn("It contacts no other host", notes)
        self.assertNotIn("不向你填的地址以外的任何地方发请求", read("extension/store/privacy.zh.md"))


class HandEditedTest(KBCase):
    """直接改了库里的文件（不经网页）：内容更新时盖之前留一版。"""
    URL = "https://example.com/price"

    def page(self, word):
        return ("<html><head><title>说明书</title></head><body><article><h1>说明书</h1>"
                + f"<p>这是一段讲{word}的正文，写得足够长，转换之后不会被当成没有内容。</p>" * 8 + "</article></body></html>").encode()

    def add(self, word):
        nofetch = mock.patch.object(pipeline.fetch, "fetch", side_effect=AssertionError("测试不许联网"))
        with nofetch:
            return process_source(self.cfg, self.store, self.URL, Options(prefetched=self.page(word), no_llm=True, category="dev", force=True))

    def versions(self, item_id):
        d = self.cfg.root / "versions" / item_id
        return sorted(d.glob("*.md")) if d.is_dir() else list((self.cfg.root).rglob(f"versions/{item_id}/*.md"))

    def test_hand_edit_is_kept_before_it_is_replaced(self):
        first = self.add("安装")
        p = self.root / first["path"]
        p.write_text(p.read_text(encoding="utf-8") + "\n我的批注：这一步要先关电源。\n", encoding="utf-8")
        import os
        later = time.time() + 600
        os.utime(p, (later, later))
        second = self.add("保养")
        self.assertEqual(second["status"], "archived")
        kept = self.versions(first["id"])
        self.assertEqual(len(kept), 1)
        self.assertIn("我的批注", kept[0].read_text(encoding="utf-8"))
        self.assertTrue(any("替换之前的那一版存在" in r for r in second.get("reasons") or []), second)

    def test_untouched_file_leaves_no_version(self):
        first = self.add("安装")
        self.add("保养")
        self.assertEqual(self.versions(first["id"]), [])


class DecisionsTest(unittest.TestCase):
    def test_domain_is_no_longer_tentative(self):
        self.assertNotIn("暂定", read("README.md").split("\n", 4)[2])
