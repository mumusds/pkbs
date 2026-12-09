"""T43：只改了常变的头部字段时，命令不再提示运行 kb sync。规格：docs/10 的 T43。"""
import contextlib
import io
import sys
from unittest import mock

from kb import __main__ as cli
from kb import github, pipeline, refresh
from tests.test_tags_manage import ManageCase

SYNC = "运行 `kb sync`"
MIRROR = "用 Git 镜像的，下次 `kb sync` 时带到别的机器。"
REPO = "https://github.com/acme/widget"


class HintCase(ManageCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.root / "kb.toml"), *argv]), \
                mock.patch.object(cli, "find_config", return_value=self.cfg), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main()
        self.assertEqual(code, 0, err.getvalue())
        return out.getvalue()

    def mirror(self):
        self.cfg["git"]["remote"] = "~/kb-mirror.git"

    def review_doc(self, tags):
        d = self.cfg.path("review")
        d.mkdir(parents=True, exist_ok=True)
        (d / "r.md").write_text(pipeline.render_doc({"id": "00000000ff", "title": "待确认的", "tags": tags}, "# 待确认的\n\n正文\n"),
                                encoding="utf-8")


class TagsHintTest(HintCase):
    def test_merge(self):
        self.put(1, ["k8s", "甲"])
        self.put(2, ["Kubernetes"])
        out = self.run_cli("tags", "merge", "k8s", "--to", "Kubernetes")
        self.assertIn("查找马上按新的标签。\n", out)
        self.assertNotIn(SYNC, out)
        self.put(3, ["K8S"])
        self.mirror()
        self.assertIn("查找马上按新的标签。" + MIRROR, self.run_cli("tags", "merge", "K8S", "--to", "Kubernetes", "--no-alias"))
        self.assertNotIn("查找马上", self.run_cli("tags", "merge", "甲", "--to", "乙", "--dry-run"))

    def test_only_review_docs(self):
        self.put(1, ["留着"])
        self.review_doc(["待定", "留着"])
        out = self.run_cli("tags", "merge", "待定", "--to", "以后再说", "--no-alias")
        self.assertEqual(out, "已把 1 个标签合并到 以后再说，改了 1 篇\n")              # 待确认的本来就查不到：不说“查找马上”
        self.assertEqual(self.run_cli("tags", "remove", "以后再说"), "已从 1 篇文档上去掉标签 以后再说\n")


class EditHintTest(HintCase):
    def test_note_and_tags(self):
        r = self.add(1, "甲,乙")
        out = self.run_cli("edit", r["id"], "--note", "看第三节")
        self.assertEqual(out, "已保存。查找结果马上更新。\n")
        self.mirror()
        self.assertEqual(self.run_cli("edit", r["id"], "--tags", "丙,丁"), "已保存。查找结果马上更新。" + MIRROR + "\n")

    def test_title(self):
        r = self.add(1, "甲")
        out = self.run_cli("edit", r["id"], "--title", "新标题", "--note", "备注")
        self.assertEqual(out, "已保存。下一步：运行 `kb sync` 让查找结果用上新的标题。\n")

    def test_review(self):
        r = self.add(1, "甲")
        row = self.store.get(r["id"])
        self.store.upsert(**{**dict(row), "status": "review"})
        self.assertEqual(self.run_cli("edit", r["id"], "--title", "新标题"), "已保存。\n")


class RefreshHintTest(HintCase):
    def repo(self, **head):
        path = self.cfg.path("library") / "tools" / "widget.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(pipeline.render_doc({"id": "00000000aa", "title": "widget", "source_type": "repo", "source_url": REPO,
                                             "stars": 10, "pushed_at": "2026-11-01", "archived": False, "stale": False,
                                             "language": "Go", "license": "MIT", **head},
                                            "# widget\n\n正文\n"), encoding="utf-8")
        self.store.upsert(id="00000000aa", source_key=REPO, content_sha="", kind="repo", status="archived",
                          category="tools", privacy="normal", title="widget", doc_path=str(path.relative_to(self.root)))
        return path

    def facts(self, **kw):
        return {"repo": "acme/widget", "stars": 10, "pushed_at": "2026-11-01", "archived": False, "stale": False,
                "language": "Go", "license": "MIT", "refreshed_at": "2026-12-09", **kw}

    def refresh_repo(self, **facts):
        with mock.patch.object(github, "repo_facts", return_value=self.facts(**facts)):
            return self.run_cli("refresh")

    def test_repo_stars_only(self):
        path = self.repo()
        out = self.refresh_repo(stars=12, pushed_at="2026-12-01")
        self.assertIn("有变化 1", out)
        self.assertIn("星标数、最近提交这些，查找结果里马上就是新的。\n", out)
        self.assertNotIn(SYNC, out)
        self.assertEqual(pipeline.read_frontmatter(path)[0]["stars"], 12)
        self.mirror()
        self.assertIn(MIRROR, self.refresh_repo(stars=13))

    def test_repo_language_or_license(self):
        self.repo()
        self.assertIn("下一步：运行 `kb sync` 更新流程卡和索引。", self.refresh_repo(stars=11, language="Rust"))
        self.assertIn("下一步：运行 `kb sync` 更新流程卡和索引。", self.refresh_repo(license="Apache-2.0"))

    def test_repo_nothing_changed(self):
        self.repo()
        out = self.refresh_repo()
        self.assertIn("有变化 0", out)
        self.assertNotIn("查找", out)
        self.assertNotIn(SYNC, out)

    def test_web(self):
        stats = {"checked": 1, "unchanged": 0, "updated": 0, "dead": 1, "shrunk": 0, "failed": 0, "skipped": 0, "touched": 1}
        with mock.patch.object(refresh, "run", return_value=stats):
            out = self.run_cli("refresh", "--type", "web")
        self.assertEqual(out, "失效标记的变化，查找结果里马上就有。\n")
        with mock.patch.object(refresh, "run", return_value={**stats, "updated": 1, "touched": 2}):
            self.assertEqual(self.run_cli("refresh", "--type", "web"), "下一步：运行 `kb sync` 更新流程卡和索引。\n")
        with mock.patch.object(refresh, "run", return_value={**stats, "dead": 0, "touched": 0, "unchanged": 1}):
            self.assertEqual(self.run_cli("refresh", "--type", "web"), "")
