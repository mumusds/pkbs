"""T44：网页和扩展里认标签和服务器一样。规格：docs/10 的 T44。规则本身的用例在 tests/vectors/tag_norm.json。"""
import contextlib
import io
import json
import re
import sys
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import quick
from kb import tags as T
from tests.test_linkinfo import LinkCase
from tests.test_server import ServerCase

ROOT = Path(__file__).resolve().parent.parent


class BuiltinListTest(LinkCase):
    def test_same_builtin_list_everywhere(self):
        """内置的区分大小写表有三份：kb/tags.py、网页 rules.js、扩展 lib.js。"""
        web = re.search(r"const TAG_EXACT = (\[[^\]]*\]);", (ROOT / "kb" / "web" / "rules.js").read_text(encoding="utf-8"))
        ext = re.search(r"TAG_EXACT: (\[[^\]]*\]),", (ROOT / "extension" / "lib.js").read_text(encoding="utf-8"))
        want = sorted(T.CASE_SENSITIVE)
        self.assertEqual(sorted(json.loads(web.group(1).replace("'", '"'))), want)
        self.assertEqual(sorted(json.loads(ext.group(1).replace("'", '"'))), want)

    def test_split_tags_uses_norm_key(self):
        self.assertEqual(quick.split_tags("React ReAct react"), (["React", "ReAct"], ""))
        self.assertEqual(quick.split_tags("golang GoLang"), (["golang"], ""))
        self.assertEqual(quick.split_tags("golang GoLang", exact=T._exact_set(("GoLang",))), (["golang", "GoLang"], ""))
        (a,) = quick.links_from_text("golang GoLang https://a.example/1", smart=True, exact=T._exact_set(("GoLang",)))
        self.assertEqual(a.tags, ["golang", "GoLang"])

    def test_kb_link_uses_config(self):
        self.cfg["tags"]["case_sensitive"] = ["QuickBase"]                      # 随便起的词：不在内置的别名表里
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.cfg.file), "link", "quickbase QuickBase https://a.example/1", "--topic", "工具"]), \
                mock.patch.object(cli, "find_config", return_value=self.cfg), \
                mock.patch("kb.quick._page_info", return_value=("标题", "")), mock.patch("shutil.which", return_value=None), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main()
        self.assertEqual(code or 0, 0, out.getvalue())
        self.assertIn("  标签：quickbase、QuickBase", self.body())


class MeTest(ServerCase):
    def test_me_lists_case_sensitive_tags(self):
        code, me, _ = self.call("GET", "/v1/me", token="reader")
        self.assertEqual((code, me["case_sensitive_tags"]), (200, sorted(T.CASE_SENSITIVE)))
        self.app.cfg["tags"]["case_sensitive"] = ["GoLang", " ReAct "]
        self.assertEqual(self.call("GET", "/v1/me", token="reader")[1]["case_sensitive_tags"], ["GoLang", "LoRA", "LoRa", "PaLM", "ReAct"])
