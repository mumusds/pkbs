"""测试用的公共部件：一个假的模型接口，和一个建在临时目录里的知识库。

运行全部测试：在项目根目录执行  python3 -m unittest discover -s tests -v
不需要联网、不需要真实的模型。用到 qmd 或 git 的测试在没有安装它们时自动跳过。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from kb.config import Config
from kb.store import Store

VALID_ID = "11010519491231002X"          # 校验位正确的身份证号（公开的示例号码）
VALID_CARD = "6222020200112233446"       # 通过 Luhn 校验的 19 位卡号（编造的）
FAKE_KEY = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"


def _keep_qmd_off_the_global_index() -> None:
    """装了 qmd 的机器上：临时库没有自己的 .qmd 时，qmd 会去开全局索引（~/.cache/qmd）。
    测试不许碰它：这种情况下把索引指到一个用完就删的临时文件。有 .qmd 的临时库不受影响。"""
    import atexit
    import shutil
    from kb import mirror, search
    tmp = tempfile.mkdtemp(prefix="kb-test-qmd-")
    atexit.register(shutil.rmtree, tmp, True)
    real = search.qmd_env

    def qmd_env(root):
        env = real(root)
        if not (Path(root) / ".qmd").exists():
            env["INDEX_PATH"] = os.path.join(tmp, "index.sqlite")
        return env

    search.qmd_env = mirror.qmd_env = qmd_env          # doctor、manage 是用的时候才从 search 里取，一起生效


_keep_qmd_off_the_global_index()


class MockLLM:
    """OpenAI 兼容的假接口。记录收到的每一次请求，测试据此断言“什么内容被发了出去”。"""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.usage: dict | None = None        # 设了就在每次回答里带上 usage（测用量统计）
        mock = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                msgs = body["messages"]
                system, last = msgs[0]["content"], msgs[-1]["content"]
                kind = ("link" if "给网址写简介" in system else "analyze" if "入库编辑" in system        # 顺序不能反：网址简介的提示词里也有“入库编辑”
                        else "injection" if "入库检查员" in system else "other")
                mock.requests.append({"kind": kind, "text": last if isinstance(last, str) else "<image>",
                                      "max_tokens": body.get("max_tokens")})
                raw, finish = None, "stop"
                if isinstance(last, str):                # 提示里的【已有标签】【标签示例】原文，供断言
                    m = re.search(r"【已有标签】[^\n]*\n(.*)", last)
                    if m:
                        mock.requests[-1]["candidates"] = m.group(1).split("、")
                    m = re.search(r"【标签示例】\n((?:《.*\n)+)", last)
                    if m:
                        mock.requests[-1]["examples"] = m.group(1).strip().split("\n")
                if kind == "link" and isinstance(last, str) and "MOCK-FAIL" in last:      # 模型出错
                    self.send_response(500)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                blocks = re.findall(r"^\[(\d+)\] (.*)$", last, re.M) if isinstance(last, str) else []
                if kind == "analyze":
                    cat, conf = "reading", 0.9
                    for kw, c in (("venv", "dev"), ("Nginx", "deploy"), ("个人所得税", "personal")):
                        if kw.lower() in last.lower():
                            cat = c
                            break
                    if "拿不准" in last:
                        conf = 0.2
                    m = re.search(r"用户已指定分类：(\w+)", last)
                    title = re.sub(r"^#+\s*", "", blocks[0][1])[:40] if blocks else "无标题"
                    content = {"title": title, "category": m.group(1) if m else cat, "confidence": conf,
                               "tags": ["示例"], "summary": "测试摘要", "quality": 4,
                               "drop_blocks": [int(i) for i, t in blocks if "版权所有" in t or "DROP-ME" in t],
                               "suspicious_blocks": [int(i) for i, t in blocks if "MODEL-ONLY-INJECT" in t]}
                    given = re.search(r"TAGS=([^\n…]*)", last)
                    if given:                            # 正文里写 TAGS=a,b,c：模型就给这几个标签
                        content["tags"] = [t.strip() for t in given.group(1).split(",") if t.strip()]
                    sc = re.search(r"SUGGEST-CAT=([^\s…：:]*)(?:[:：]([^\n…]*))?", last)
                    if sc:                               # 模型觉得现有分类都不合适，建议新设一个
                        content["category"] = "_unsorted"
                        content["suggest_category"] = {"name": sc.group(1), "description": (sc.group(2) or "测试建议").strip()}
                    mc = re.search(r"MODEL-CAT=([^\s…]*)", last)
                    if mc:                               # 模型在 category 里直接填了这个名字
                        content["category"] = mc.group(1)
                    begins = [int(i) for i, t in blocks if "CODE-RANGE-BEGIN" in t]
                    ends = [int(i) for i, t in blocks if "CODE-RANGE-END" in t]
                    if begins:                           # 让“模型”指出一段其实是代码的连续段落
                        content["code_ranges"] = [[b, next((e for e in ends if e >= b), b)] for b in begins]
                elif kind == "link":
                    t = re.search(r"【标题】([^\n]*)", last)
                    given = re.search(r"TAGS=([^\n…]*)", last)
                    content = {"summary": f"测试简介：{t.group(1)[:20] if t else '没有标题'}",
                               "tags": [x.strip() for x in given.group(1).split(",") if x.strip()] if given else ["示例"]}
                    if "NO-SUMMARY" in last:
                        content = {"summary": "", "tags": []}
                elif kind == "injection":
                    content = {"suspicious_blocks": [int(i) for i, t in blocks if "MODEL-ONLY-INJECT" in t]}
                else:
                    content = {"topic": "测试流程卡"}
                    cut = isinstance(last, str) and ("CARD-ALWAYS-CUT" in last
                                                     or ("CARD-TOO-LONG" in last and (body.get("max_tokens") or 0) < 4096))
                    if cut:                              # 流程卡写到一半被长度上限截断
                        raw, finish = '{"topic": "写到一半', "length"
                out = json.dumps({"choices": [{"message": {"content": raw if raw is not None else json.dumps(content, ensure_ascii=False)},
                                               "finish_reason": finish}],
                                  **({"usage": mock.usage} if mock.usage else {})}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def sent(self) -> str:
        return "\n".join(r["text"] for r in self.requests)

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


TOML = '''
[llm.external]
base_url = "{url}"
api_key_env = ""
model = "mock"
vision_model = ""
{extra}
[categories.deploy]
description = "部署与运维"
[categories.dev]
description = "编程"
[categories.reading]
description = "其他文章"
[categories.personal]
description = "个人事务"
local_only = true
'''


class KBCase(unittest.TestCase):
    """每个测试一个全新的知识库目录和一个假的外部模型。"""
    extra_toml = ""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "kb"
        self.root.mkdir()
        self.llm = MockLLM()
        (self.root / "kb.toml").write_text(TOML.format(url=self.llm.url, extra=self.extra_toml), encoding="utf-8")
        self.cfg = Config(self.root / "kb.toml")
        self.store = Store(self.cfg.path("state"))
        self.inbox = Path(self.tmp.name).resolve() / "in"
        self.inbox.mkdir()

    def tearDown(self) -> None:
        self.llm.close()
        self.store._db.close()
        self.tmp.cleanup()

    def write(self, name: str, text: str) -> str:
        p = self.inbox / name
        p.write_text(text, encoding="utf-8")
        return str(p)

    def doc(self, title: str = "venv 用法", extra: str = "") -> str:
        return (f"# {title}\n\n" + "用 python -m venv 建立虚拟环境，再用 pip 安装依赖。" * 12
                + f"\n\n{extra}\n\n版权所有 示例站\n")
