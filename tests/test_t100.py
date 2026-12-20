"""T100：扩展 0.3.13（商店批准 0.3.12 之后攒的几处）和三条收紧的语言规则。规格：docs/10 的 T100。"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from kb.codeblocks import detect_lang

REPO = Path(__file__).resolve().parent.parent
LIB = (REPO / "extension" / "lib.js").read_text(encoding="utf-8")

API_JS = r"""
const fs = require('fs'), vm = require('vm');
const replies = JSON.parse(process.argv[3]);
const out = {};
(async () => {
  for (const [name, r] of Object.entries(replies)) {
    const box = { self: {}, crypto: { randomUUID: () => 'k' }, fetch: async () => ({ ok: r.status < 400, status: r.status, json: async () => JSON.parse(r.body) }) };
    vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), box);
    try { out[name] = { data: await box.self.KB.api('GET', '/v1/me', undefined, { url: 'http://hub', token: 't' }) }; }
    catch (e) { out[name] = { error: e.message, network: !!e.network, status: e.status || 0 }; }
  }
  console.log(JSON.stringify(out));
})();
"""


class ExtensionTest(unittest.TestCase):
    def test_version_and_license(self):
        from scripts import build_extension as B
        self.assertEqual(json.loads((REPO / "extension" / "manifest.json").read_text(encoding="utf-8"))["version"], "0.3.13")
        with tempfile.TemporaryDirectory() as tmp:
            for z in B.build(Path(tmp)):
                if "source" in z.name:
                    continue
                with zipfile.ZipFile(z) as f:
                    self.assertIn("LICENSE", f.namelist(), z.name)
                    self.assertIn("GNU AFFERO", f.read("LICENSE").decode("utf-8")[:400])

    @unittest.skipUnless(shutil.which("node"), "没有 node")
    def test_api_refuses_a_page_that_is_not_json(self):
        replies = {"ok": {"status": 200, "body": '{"name": "laptop"}'}, "html": {"status": 200, "body": "<html>hi</html>"},
                   "text": {"status": 200, "body": '"just a string"'}, "bad": {"status": 403, "body": '{"error": "没有权限"}'},
                   "proxy": {"status": 502, "body": "<html>Bad Gateway</html>"}}
        with tempfile.TemporaryDirectory() as tmp:
            js = Path(tmp) / "api.js"
            js.write_text(API_JS, encoding="utf-8")
            p = subprocess.run(["node", str(js), str(REPO / "extension" / "lib.js"), json.dumps(replies)], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["ok"], {"data": {"name": "laptop"}})
        for name in ("html", "text"):
            self.assertIn("不是知识库的内容", out[name]["error"])
            self.assertTrue(out[name]["network"])
        self.assertEqual((out["bad"]["error"], out["bad"]["status"]), ("没有权限", 403))
        self.assertEqual((out["proxy"]["error"], out["proxy"]["status"]), ("请求失败（502）", 502))

    def test_sources(self):
        self.assertNotIn("new URL(el.getAttribute(attr), location.href)", LIB)
        self.assertEqual(LIB.count("document.baseURI"), 3)
        self.assertIn("if (!res.ok) return { error: 'fetch' };", LIB)
        self.assertIn("(c.pathname !== '/' || location.pathname === '/')", LIB)
        self.assertIn("!r.category.startsWith('_')", (REPO / "extension" / "popup.js").read_text(encoding="utf-8"))
        self.assertIn("!r.category.startsWith('_')", (REPO / "extension" / "background.js").read_text(encoding="utf-8"))
        self.assertNotIn("ext_pending", (REPO / "tests" / "vectors" / "tag_norm.json").read_text(encoding="utf-8"))
        self.assertNotIn("ext_pending", (REPO / "tests" / "vectors_node.js").read_text(encoding="utf-8"))


class LangTest(unittest.TestCase):
    def test_select_from_in_prose_is_not_sql(self):
        self.assertEqual(detect_lang("Select a file from the menu and click OK"), "")
        self.assertEqual(detect_lang("select the first row from the result set, then close it"), "")
        for sql in ("select name from users", "SELECT id,\n  name\nFROM users WHERE id = 1;", "select * from t where a = 1",
                    "select count(id) from t", "SELECT name FROM users u JOIN t ON 1 = 1", "select name from `users`;"):
            self.assertEqual(detect_lang(sql), "sql", sql)

    def test_package_line_alone_is_not_enough_for_go(self):
        self.assertEqual(detect_lang("package com.example\n\nimport kotlinx.coroutines\n\nfun main() = println(1)"), "")
        self.assertEqual(detect_lang("package demo\n\nobject Main extends App"), "")
        for go in ("package main", "// 入口\npackage main\n\nfunc main() {}", "package main\n\nimport \"fmt\"", "package x\n\nvar a = 1\nb := 2"):
            self.assertEqual(detect_lang(go), "go", go)

    def test_lone_import_with_other_languages_keywords_is_not_python(self):
        self.assertEqual(detect_lang("import UIKit\nlet x = 1"), "")
        self.assertEqual(detect_lang("import Foundation\nfunc run() -> Int"), "")
        for py in ("import os\nprint(os.getcwd())", "import numpy as np\ndata = np.zeros(3)"):
            self.assertEqual(detect_lang(py), "python", py)


if __name__ == "__main__":
    unittest.main()
