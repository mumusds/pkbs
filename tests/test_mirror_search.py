import shutil
import subprocess
import unittest
from pathlib import Path

from kb import mirror, search
from kb.config import Config
from tests.support import KBCase

CARD = """---
qmd:
  metadata:
    id: "{id}"
    category: "{cat}"
    trust: "own"
    privacy: "{privacy}"
    raw_start_line: 15
---

# {title}

## 速查流程卡
- {line}

<!-- RAW_DOCUMENT_START -->
{line}
"""


def put(cfg, base, rel, **kw):
    p = cfg.path(base) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(CARD.format(**kw), encoding="utf-8")
    return p


@unittest.skipUnless(shutil.which("git"), "没有安装 git")
class MirrorTest(KBCase):
    extra_toml = '[git]\nremote = "../mirror.git"\nexclude_categories = ["reading"]\n'

    def setUp(self):
        super().setUp()
        self.cfg["git"]["remote"] = str(self.root.parent / "mirror.git")
        put(self.cfg, "ready", "dev/a-aaaaaa.md", id="aaaaaa1111", cat="dev", privacy="external", title="甲", line="wireguard 握手")
        put(self.cfg, "ready", "dev/leak-bbbbbb.md", id="bbbbbb1111", cat="dev", privacy="local", title="乙", line="放错目录的私密文档")
        put(self.cfg, "ready", "reading/c-cccccc.md", id="cccccc1111", cat="reading", privacy="external", title="丙", line="被排除的分类")
        put(self.cfg, "ready_private", "personal/d-dddddd.md", id="dddddd1111", cat="personal", privacy="local", title="丁", line="私密")

    def test_publish_exports_only_public_docs(self):
        cards = self.cfg.path("ready") / ".cards"                 # 流程卡缓存（T5）：不是文档，不进镜像
        cards.mkdir(parents=True)
        (cards / ("0" * 32 + ".json")).write_text('{"card": {}}', encoding="utf-8")
        res = mirror.publish(self.cfg, self.store)
        self.assertTrue(res["pushed"])
        files = subprocess.run(["git", "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", "main"],
                               cwd=self.cfg["git"]["remote"], capture_output=True, text=True).stdout.split()
        self.assertEqual(sorted(files), ["README.md", "docs/dev/a-aaaaaa.md", "mirror.json"])
        self.assertEqual(mirror.publish(self.cfg, self.store)["changed"], 0)          # 没有变化时不产生新提交

    def test_refuses_repo_with_other_content(self):
        other = self.root.parent / "other.git"
        work = self.root.parent / "w"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(other)], check=True)
        subprocess.run(["git", "clone", "-q", str(other), str(work)], check=True, capture_output=True)
        (work / "x.txt").write_text("别人的东西")
        subprocess.run("git add -A && git -c user.name=t -c user.email=t@t commit -qm x && git push -q origin HEAD:main",
                       shell=True, cwd=work, check=True, capture_output=True)
        self.cfg["git"]["remote"] = str(other)
        with self.assertRaises(search.KBError):
            mirror.publish(self.cfg, self.store)

    def test_client_pull_and_read_by_id(self):
        mirror.publish(self.cfg, self.store)
        croot = self.root.parent / "client"
        croot.mkdir()
        (croot / "kb.toml").write_text(f'[mirror]\nurl = "{self.cfg["git"]["remote"]}"\nembed = false\n', encoding="utf-8")
        ccfg = Config(croot / "kb.toml")
        res = mirror.pull(ccfg, embed=False)
        self.assertEqual((res["docs"], res["first"]), (1, True))
        ccfg = Config(croot / "kb.toml")
        self.assertIn("dev", ccfg.categories)
        self.assertNotIn("personal", ccfg.categories)                                  # “仅本地”分类不进镜像
        out = search.read(ccfg, None, "aaaaaa", raw=True)
        self.assertIn("wireguard", out["text"])
        with self.assertRaises(search.KBError):
            search.read(ccfg, None, "dddddd")
        # 中心机删掉文档后，客户端再拉取也随之消失
        (self.cfg.path("ready") / "dev/a-aaaaaa.md").unlink()
        put(self.cfg, "ready", "dev/e-eeeeee.md", id="eeeeee1111", cat="dev", privacy="external", title="戊", line="新文档")
        mirror.publish(self.cfg, self.store)
        mirror.pull(ccfg, embed=False)
        self.assertEqual(sorted(p.name for p in (croot / "mirror/docs").rglob("*.md")), ["e-eeeeee.md"])


@unittest.skipUnless(shutil.which("qmd"), "没有安装 qmd")
class SearchTest(KBCase):
    def setUp(self):
        super().setUp()
        env = search.qmd_env(self.root)
        put(self.cfg, "ready", "dev/a-aaaaaa.md", id="aaaaaa1111", cat="dev", privacy="external", title="WireGuard 组网", line="wireguard 握手失败时检查公钥")
        put(self.cfg, "ready", "deploy/b-bbbbbb.md", id="bbbbbb1111", cat="deploy", privacy="external", title="Redis 持久化", line="appendonly yes 开启持久化")
        for args in (["init"], ["collection", "add", "rag_ready_mds", "--name", "tech-kb"], ["update"]):
            p = subprocess.run(["qmd", *args], cwd=self.root, env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.cfg["qmd"]["deep_fallback"] = False

    def test_find_filter_and_read(self):
        res = search.find(self.cfg, "wireguard")
        self.assertEqual([r["id"] for r in res["results"]], ["aaaaaa1111"])
        self.assertEqual(search.find(self.cfg, "wireguard", category="deploy")["results"], [])
        self.assertEqual(search.find(self.cfg, "持久化")["results"][0]["id"], "bbbbbb1111")
        self.store.upsert(id="aaaaaa1111", source_key="file:/x", content_sha="s", kind="md", status="archived",
                          doc_path="raw_mds/dev/a-aaaaaa.md")
        card = search.read(self.cfg, self.store, "aaaaaa")
        self.assertIn("速查流程卡", card["text"])
        self.assertNotIn("RAW_DOCUMENT_START", card["text"])
        with self.assertRaises(search.KBError):
            search.read(self.cfg, self.store, "../../kb.toml")
