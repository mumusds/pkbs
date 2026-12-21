"""T102：发版 0.10.1。规格：docs/10 的 T102。"""
from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path

import kb

REPO = Path(__file__).resolve().parent.parent


def read(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


class ReleaseTest(unittest.TestCase):
    def test_every_released_version_has_its_notes_and_upgrade_table(self):
        version = tomllib.loads(read("pyproject.toml"))["project"]["version"]
        self.assertEqual(kb.__version__, version)
        released = re.sub(r"\.dev\d+$", "", version)
        readme = read("README.md")
        if version == released:                      # 正式的版本号：要有它的发版说明，不能还留着“还没发版”的那一节
            self.assertRegex(readme, rf"(?m)^## {re.escape(released)} 发版说明（\d{{4}}-\d\d-\d\d）$")
            self.assertNotIn("（还没发版）", readme)
            self.assertIn(f"升到 {released} 会变的地方", read("docs/DEPLOY.md"))
            self.assertIn(f"v{released}", read("docs/15-OWNER-TODO.md"))
        self.assertIn("## 0.10.1 发版说明（2026-12-21）", readme)
        self.assertIn("从 0.10.0 升到 0.10.1 会变的地方", read("docs/DEPLOY.md"))

    def test_the_notes_can_be_cut_out_for_the_release_page(self):
        lines, on = [], False
        for line in read("README.md").splitlines():
            if line.startswith("## 0.10.1 发版说明"):
                on = True
                continue
            if line.startswith("## 0.10.0 发版说明"):
                break
            if on:
                lines.append(line)
        text = "\n".join(lines)
        for part in ("### 做了什么", "### 和规格不一致的地方", "### 没有验证的部分", "T101", "0.3.13"):
            self.assertIn(part, text)
        self.assertLess(len(text), 20000)


if __name__ == "__main__":
    unittest.main()
