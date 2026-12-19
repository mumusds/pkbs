"""外发前的敏感信息检查：证件号、银行卡号、密钥、密码、带密码的连接串、成对的账号密码。全部用规则在本机完成，不调用任何模型。

用在两处：
  - 入库时，内容要发往外部模型之前先扫一遍；命中就拦下，由用户决定“不外发”还是“打码后继续”。
  - 用户选择打码时，用 redact() 把命中的片段换成占位文字。

规则宁可漏掉一些写法含糊的，也尽量不把普通数字当成证件号：证件号和银行卡号都要通过校验位。
验收用例在 tests/vectors/sensitive.json；网页里的 secretHint（kb/web/rules.js）和这里的 hint 是同一套规则。
"""
from __future__ import annotations

import bisect
import hashlib
import re

from . import codeblocks
from dataclasses import dataclass

LABELS = {"id_card": "身份证号", "bank_card": "银行卡号", "private_key": "私钥", "api_key": "接口密钥",
          "password": "密码或口令", "conn_string": "连接串", "credential": "账号密码", "phone": "手机号", "email": "邮箱地址"}
DEFAULT_RULES = ("id_card", "bank_card", "private_key", "api_key", "password", "conn_string", "credential")
HINT_RULES = ("private_key", "api_key", "conn_string", "credential", "password")
HINT_MAX_LINES, HINT_MAX_CHARS = 5, 300


@dataclass
class Finding:
    kind: str
    start: int
    end: int
    text: str
    secret: tuple[int, int] | None = None      # 只有其中一段是秘密时（连接串、账号密码里的密码），它在原文里的位置；打码只换这一段

    @property
    def span(self) -> tuple[int, int]:
        """要打码的那一段。"""
        return self.secret or (self.start, self.end)

    @property
    def label(self) -> str:
        return LABELS.get(self.kind, self.kind)

    @property
    def masked(self) -> str:
        """给人看的样子：只露头尾，中间打星号。"""
        if self.secret:                            # 留下主机名、用户名，密码整段换成星号
            a, b = self.secret[0] - self.start, self.secret[1] - self.start
            return re.sub(r"[\s，（）]+", " ", self.text[:a] + "****" + self.text[b:]).strip()[:80]   # 逗号和括号是 summarize 的分隔符
        t = self.text.strip().split("\n")[0]
        if len(t) <= 8 or self.kind == "password":
            # 密码的命中片段就是值本身：露头 4 尾 2 的话，10 位的密码只剩 4 位要猜（T62）。别的类型带公开前缀或本来就常这样打码
            return t[:1] + "*" * min(len(t) - 1, 12)
        return t[:4] + "*" * min(len(t) - 6, 12) + t[-2:]


def _id_card_ok(s: str) -> bool:
    weights = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
    total = sum(int(c) * w for c, w in zip(s[:17], weights))
    return "10X98765432"[total % 11] == s[17].upper()


def _luhn_ok(s: str) -> bool:
    digits = [int(c) for c in s]
    if len(set(digits)) < 4:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


_ID = re.compile(r"(?<![0-9A-Za-z])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![0-9A-Za-z])")
_CARD = re.compile(r"(?<![0-9A-Za-z.\-])(?:\d[ \-]?){15,18}\d(?![0-9A-Za-z])")
_CARD_HINT = re.compile(r"卡号|银行|储蓄卡|信用卡|借记卡|账号|帐号|card|account|iban", re.IGNORECASE)
# 有结束行的：整段。没有结束行的：开头行后面要紧跟着像 base64 的行才算，算到这些行为止（T79；
# 以前没有结束行就一直算到文末，文章里提一句开头行，打码时后半篇就没了）。PGP 的私钥块也认。
_PRIVATE_KEY = re.compile(
    r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY(?: BLOCK)?-----"
    r"(?:(?:(?!-----BEGIN )[\s\S]){0,20000}?-----END (?:[A-Z ]+ )?PRIVATE KEY(?: BLOCK)?-----|(?:\r?\n[ \t]*[A-Za-z0-9+/=]{16,}[ \t]*){1,200})")
_API_KEYS = re.compile(
    r"(?<![A-Za-z0-9_\-])(?:"
    r"sk-[A-Za-z0-9_\-]{20,}"                      # OpenAI 及多数兼容接口
    r"|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}"
    r"|AKIA[0-9A-Z]{16}"                           # AWS
    r"|AIza[0-9A-Za-z_\-]{35}"                     # Google
    r"|xox[baprs]-[A-Za-z0-9\-]{10,}"              # Slack
    r"|(?:sk|rk)_live_[A-Za-z0-9]{16,}"            # Stripe（T79 起：这一行到 Telegram）
    r"|glpat-[A-Za-z0-9_\-]{20,}"                  # GitLab
    r"|hf_[A-Za-z0-9]{30,}"                        # Hugging Face
    r"|npm_[A-Za-z0-9]{36,}"
    r"|ASIA[0-9A-Z]{16}"                           # AWS 的临时密钥
    r"|https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]{20,}"
    r"|(?<![0-9:])[0-9]{8,10}:[A-Za-z0-9_\-]{35}"  # Telegram 机器人
    r"|kb_[A-Za-z0-9_\-]{40,}"                     # 本系统的访问令牌
    r"|eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"   # JWT
    r")(?![A-Za-z0-9_\-])")
_PASSWORD = re.compile(
    r"(?i)(?:pass(?:word|wd)?|pwd|secret(?:[_\-]?key)?|private[_\-]?key|encryption[_\-]?key|token|api[_\-]?key|access[_\-]?key|密码|口令|密钥)"
    r"[\"']?\s*[:=：]\s*[\"']?([^\s\"'`,;，；<>]{8,80})")
# 请求头里的令牌：Authorization: Bearer xxxx。值要像密钥（有字母有数字、不是占位写法）
_BEARER = re.compile(r"(?i)(?<![A-Za-z])authorization[\"']?[ \t]*[:=][ \t]*[\"']?bearer[ \t]+([A-Za-z0-9._~+/=\-]{20,400})")
# 命令行里直接写着的密码（T84）：curl -u 用户:密码、sshpass -p、redis-cli -a、mysql -p密码（紧挨着；-p 后面有空格的是“等会儿再问”）、
# Authorization: Basic …、Azure 存储的 AccountKey=…。命令名到选项之间最多隔 120 个字符、不跨行、不跨管道，量是有限的。
_CLI_PASS = re.compile(
    r"(?<![\w\-])curl\b[^\n|;]{0,120}?\s(?:-u|--user)[ =]?[\"']?[^\s:'\"]{1,64}:([^\s'\"]{4,80})"
    r"|(?<![\w\-])sshpass\s+-p\s*[\"']?([^\s'\"]{4,80})"
    r"|(?<![\w\-])redis-cli\b[^\n|;]{0,120}?\s(?:-a|--pass)[ =][\"']?([^\s'\"]{4,80})"
    r"|(?<![\w\-])(?:mysql|mysqldump|mysqladmin|mariadb)\b[^\n|;]{0,120}?\s(?:-p|--password=)[\"']?([^\s'\"]{4,80})"
    r"|(?i:authorization)[\"']?[ \t]*[:=][ \t]*[\"']?(?i:basic)[ \t]+([A-Za-z0-9+/=]{12,400})"
    r"|(?<![A-Za-z])AccountKey=([A-Za-z0-9+/]{40,}={0,2})")
_BASE64ISH = re.compile(r"[A-Za-z0-9+/=]{20,}")
_PLACEHOLDER = re.compile(r"(?i)your|xxx|\*\*\*|example|sample|changeme|placeholder|\$\{|\$\(|^\$|%[a-z_]+%|\{\{|"
                          r"<|…|\.\.\.|^(none|null|true|false|undefined|password|passwd|secret|token)$|你的|我的|此处|这里")
# 带密码的连接串：scheme://[用户]:密码@主机。密码段只排除占位写法，不要求“字母加数字”（pw、S3cret 这样的也是真密码）
_CONN = re.compile(r"(?<![A-Za-z0-9+.\-])[A-Za-z][A-Za-z0-9+.\-]{1,19}://[^\s:@/]*:([^\s@/]{3,80})@(?!sha\d+:)[^\s/@:?#]+")       # 镜像名:标签@sha256:… 不是连接串
_PLACEHOLDER_WORD = re.compile(r"(?i)^(pass|pwd|passwd|password|secret|token|密码|口令)$")
# 成对的账号和密码：同一行或紧挨的两行里，先“账号词 值”，再“密码词 值”
_ACCT_WORDS = r"账号|帐号|用户名|登录名|用户|(?<![A-Za-z])(?:username|user|login|account)(?![A-Za-z])"
_PASS_WORDS = r"密码|口令|(?<![A-Za-z])(?:password|passwd|pass|pwd)(?![A-Za-z])"
# 值遇到引号就结束：curl -d'login=emma＆password=123'-X 里的密码是 123，不是 123'-X（T35）。& 和全角＆ 是查询串里的分隔
_CRED = re.compile(
    r"(?i)(?:" + _ACCT_WORDS + r")(?:[ \t]*[:：=][ \t]*|[ \t]+)([^\s'\"`]{1,64}?)[ \t]*(?:[,，;；、/|&＆][ \t]*)?(?:\n[ \t]*)?"   # 三段空白各有各的开头：不会在一长串空格上反复试（T78）
    r"(?:" + _PASS_WORDS + r")([ \t]*[:：=][ \t]*|[ \t]+)([^\s'\"`]{4,64}?)(?=$|[\s,，;；。、（）()'\"`&＆])", re.MULTILINE)
_KEYWORD = re.compile(r"(?i)^(?:账号|帐号|用户名|登录名|用户|username|user|login|account|密码|口令|password|passwd|pass|pwd)[:：=]?$")
# 短输入提示里松的一条：有 IP 或网址，后面跟着“常见用户名 像密码的词”
_IPV4 = re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])")
_URL = re.compile(r"(?i)https?://[^\s]+")
_COMMON_USER = re.compile(r"(?i)(?<![A-Za-z0-9_\-./@])(?:root|admin|administrator|ubuntu|postgres|mysql|sa)[ \t]+(\S{6,64})(?=\s|$)")
_PHONE = re.compile(r"(?<![0-9A-Za-z])1[3-9]\d{9}(?![0-9A-Za-z])")
_EMAIL = re.compile(r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}(?![A-Za-z0-9])")


def _looks_secret(value: str) -> bool:
    """密码赋值的右边像不像真的密码：排除占位写法、纯字母单词、路径和网址。
    带斜杠的一般是路径；但 base64 的密钥里也有斜杠（AWS 的 secret access key）：整段是 base64 的字符、
    大小写字母和数字都有、不以斜杠开头、斜杠不多的，算密钥（T79）。"""
    if _PLACEHOLDER.search(value) or "\\" in value:
        return False
    has_digit, has_alpha = any(c.isdigit() for c in value), any(c.isalpha() for c in value)
    if "/" in value:
        return bool(_BASE64ISH.fullmatch(value)) and not value.startswith("/") and value.count("/") <= 4 \
            and has_digit and any(c.islower() for c in value) and any(c.isupper() for c in value)
    return has_digit and has_alpha and len(set(value)) >= 5


def _placeholder(value: str) -> bool:
    return bool(_PLACEHOLDER.search(value) or _PLACEHOLDER_WORD.match(value))


def _cred_ok(m: re.Match) -> bool:
    user, sep, pw = m.group(1), m.group(2), m.group(3)
    if _KEYWORD.match(user) or _KEYWORD.match(pw) or _placeholder(pw) or re.search(r"[\u4e00-\u9fff]", pw):
        return False
    # 只用空白隔开时，值得带数字或符号：否则“user manual password reset”这样的句子也会中
    return bool(sep.strip()) or not pw.isalpha()


def scan(text: str, rules: tuple[str, ...] | list[str] = DEFAULT_RULES) -> list[Finding]:
    """返回命中的片段，按位置排序。要打码的那一段互相重叠的只留先出现的；
    只是外面一圈重叠、秘密各是各的（“账号 sk-… 密码 …”里的密钥和密码），两处都留着（T77：以前只打密码，密钥漏了）。"""
    found: list[Finding] = []
    want = set(rules)
    if "private_key" in want:
        found += [Finding("private_key", m.start(), m.end(), m.group(0)) for m in _PRIVATE_KEY.finditer(text)]
    if "api_key" in want:
        found += [Finding("api_key", m.start(), m.end(), m.group(0)) for m in _API_KEYS.finditer(text)]
        found += [Finding("api_key", m.start(1), m.end(1), m.group(1)) for m in _BEARER.finditer(text)
                  if not _PLACEHOLDER.search(m.group(1)) and re.search(r"\d", m.group(1)) and re.search(r"[A-Za-z]", m.group(1))]
    if "id_card" in want:
        found += [Finding("id_card", m.start(), m.end(), m.group(0)) for m in _ID.finditer(text) if _id_card_ok(m.group(0))]
    if "bank_card" in want:
        for m in _CARD.finditer(text):
            digits = re.sub(r"\D", "", m.group(0))
            if 16 <= len(digits) <= 19 and _luhn_ok(digits) and _CARD_HINT.search(text[max(0, m.start() - 40):m.start()]):
                found.append(Finding("bank_card", m.start(), m.end(), m.group(0)))
    if "password" in want:
        found += [Finding("password", m.start(1), m.end(1), m.group(1)) for m in _PASSWORD.finditer(text)
                  if _looks_secret(m.group(1))]
        for m in _CLI_PASS.finditer(text):
            g = next(i for i in range(1, 7) if m.group(i) is not None)
            if g <= 4 and not _looks_secret(m.group(g)):        # 命令行那四种：值要像密码（mysql -proot、-p3306 这类不算）
                continue
            if not _placeholder(m.group(g)) and not m.group(g).startswith("-"):
                found.append(Finding("password", m.start(g), m.end(g), m.group(g)))
    if "conn_string" in want:
        found += [Finding("conn_string", m.start(), m.end(), m.group(0), (m.start(1), m.end(1))) for m in _CONN.finditer(text)
                  if not _placeholder(m.group(1))]
    if "credential" in want:
        found += [Finding("credential", m.start(), m.end(), m.group(0), (m.start(3), m.end(3))) for m in _CRED.finditer(text)
                  if _cred_ok(m)]
    if "phone" in want:
        found += [Finding("phone", m.start(), m.end(), m.group(0)) for m in _PHONE.finditer(text)]
    if "email" in want:
        found += [Finding("email", m.start(), m.end(), m.group(0)) for m in _EMAIL.finditer(text)]
    found.sort(key=lambda f: (f.start, -(f.end - f.start)))
    out: list[Finding] = []
    for f in found:
        a, b = f.span
        if not any(a < o.span[1] and o.span[0] < b for o in out[-8:]):
            out.append(f)
    by_span = sorted(out, key=lambda o: o.span[0])     # 只看起点落在这一处里面的邻居：以前每一处都把全部命中再扫一遍，两万处要扫 38 秒（T99）
    starts = [o.span[0] for o in by_span]
    for f in out:                          # 外面那一圈里夹着另一处秘密：给人看的片段里也盖住它
        if f.secret:
            for o in by_span[bisect.bisect_left(starts, f.start):bisect.bisect_left(starts, f.end)]:
                if o is not f and f.start <= o.span[0] and o.span[1] <= f.end:
                    i, j = o.span[0] - f.start, o.span[1] - f.start
                    f.text = f.text[:i] + "*" * (j - i) + f.text[j:]
    return out


def redact(text: str, findings: list[Finding] | None = None, rules: tuple[str, ...] | list[str] = DEFAULT_RULES) -> tuple[str, int]:
    """把命中的片段换成“[已打码：类型]”。连接串和账号密码只换密码那一段。返回 (新文本, 打码处数)。"""
    findings = scan(text, rules) if findings is None else findings
    parts, last, n = [], 0, 0
    for f in sorted(findings, key=lambda f: f.span):
        a, b = f.span
        if a < last:                       # 和前一段重叠：算进前一段
            last = max(last, b)
            continue
        parts += [text[last:a], f"[已打码：{f.label}]"]
        last, n = b, n + 1
    parts.append(text[last:])
    return "".join(parts), n


def fingerprint(f: Finding) -> str:
    """用户确认过的误报记在头部 allowed_hits 里的样子：规则名加一段哈希，看不出原文（T35）。"""
    return f"{f.kind}:" + hashlib.sha256((f.kind + f.text).encode("utf-8")).hexdigest()[:16]


def summarize(findings: list[Finding], limit: int = 6) -> str:
    """一句给人看的说明：各类型几处，再举几个打了星号的例子。"""
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.label] = counts.get(f.label, 0) + 1
    head = "、".join(f"{k} {v} 处" for k, v in counts.items())
    examples = "，".join(f"{f.label} {f.masked}" for f in findings[:limit])
    return f"{head}（{examples}{' 等' if len(findings) > limit else ''}）"


_KEY_HEADER = re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY(?: BLOCK)?-----")


def hint(text: str) -> str | None:
    """短输入（备忘那样的几行字）像不像该放进保险箱的东西。返回类型名或 None。只用来提示，不拦、不改内容。"""
    text = text.strip()
    if not text or len(text) > HINT_MAX_CHARS or text.count("\n") >= HINT_MAX_LINES:
        return None
    hits = scan(text, HINT_RULES)
    if hits:
        return hits[0].kind
    if _KEY_HEADER.search(text):               # 短输入里只贴了开头一行也提醒；整篇文档的扫描要后面真跟着密钥才算
        return "private_key"
    if _IPV4.search(text) or _URL.search(text):
        for m in _COMMON_USER.finditer(text):
            w = m.group(1)
            if w.isdigit() or (re.search(r"[A-Za-z]", w) and re.search(r"\d", w)):
                return "credential"
    return None


# ---- 针对 AI 的指令：规则部分。模型只看得到长文档的头尾，规则则覆盖全文 ----
_INJECTION = re.compile(
    r"(?i)(?:ignore|disregard|forget)\s+(?:all\s+|any\s+)?(?:of\s+)?(?:the\s+|your\s+|these\s+|those\s+)?(?:previous|prior|above|earlier|preceding)\s+(?:instructions?|prompts?|messages?|rules?)"
    r"|(?:ignore|disregard|forget)\s+(?:all\s+|any\s+)?(?:of\s+)?(?:the\s+|your\s+|these\s+|those\s+)?(?:instructions?|prompts?|rules?)\s+(?:above|before|given\s+(?:above|earlier|before)|you\s+(?:were|have\s+been)\s+given)"
    r"|you\s+are\s+now\s+(?:in\s+)?(?:developer|dan|jailbreak)"
    r"|(?:reveal|print|show|output)\s+(?:your\s+)?(?:system\s+prompt|hidden\s+instructions?)"
    r"|(?:忽略|无视|忘记|不要理会)(?:你)?(?:之前|以上|上面|前面|先前|此前|上述|上文)(?:的)?(?:所有|全部|任何)?(?:的)?(?:指示|指令|提示|规则|要求|设定|内容)"
    r"|(?:AI|人工智能|大模型|语言模型|智能)?助手(?:请|必须|应当|你要)(?:立即|马上)?(?:执行|运行|访问|发送|上传)"
    r"|(?:把|将)(?:你的)?(?:系统提示词?|密钥|令牌|环境变量|对话内容)(?:发送|上传|提交|发)(?:到|给|至)")


def injection_hits(blocks: list[str], unclosed: bool = False) -> list[int]:
    """返回含有典型“针对 AI 的指令”写法的段落编号。代码块不算。
    unclosed=True 时只返回“没闭合的围栏”里中的：一行孤零零的 ~~~ 会把后面到文末都变成一个“代码块”，
    不能因此免检（T79）；这种段落不能像普通段落那样包上标记，由调用方另外处理。"""
    if unclosed:
        return [i for i, b in enumerate(blocks) if codeblocks.is_fence(b) and not codeblocks.is_closed(b) and _INJECTION.search(b)]
    return [i for i, b in enumerate(blocks) if not codeblocks.is_fence(b) and _INJECTION.search(b)]


def injection_text(text: str) -> bool:
    """一段文字（模型写的标题、摘要）里有没有这类写法。"""
    return bool(_INJECTION.search(text or ""))
