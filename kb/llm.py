"""模型接口：JSON 对话与图片转写。零第三方依赖。

两种接口：
  api = "openai"  OpenAI 兼容的 /chat/completions（外部接口，以及 LM Studio、llama.cpp、vLLM 等）
  api = "ollama"  Ollama 原生的 /api/chat。本地模型推荐用它：上下文长度、关闭思考、模型驻留时间
                  都随请求带上，不需要在 Ollama 那边改任何设置。
"""
from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import re
import socket
import time
import urllib.parse
import urllib.error
import urllib.request
from typing import Any

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def extract_json(raw: str) -> dict[str, Any]:
    text = _THINK_RE.sub("", raw).strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        s, e = text.find("{"), text.rfind("}")
        if s != -1 and e > s:
            text = text[s:e + 1]
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise json.JSONDecodeError("顶层不是 JSON 对象", text, 0)
    return obj


def host_is_own(base_url: str) -> bool:
    """本地模型的地址是否在自己的机器或自己的内网里：回环、内网段、Tailscale（100.64.0.0/10 与 *.ts.net）、*.local。"""
    host = (urllib.parse.urlsplit(base_url).hostname or "").lower()
    if host in ("localhost", "host.docker.internal") or host.endswith((".local", ".ts.net", ".lan", ".internal")):
        return True
    try:
        addrs = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addrs = {ipaddress.ip_address(i[4][0]) for i in socket.getaddrinfo(host, None)}
        except OSError:
            return False
    cgnat = ipaddress.ip_network("100.64.0.0/10")
    return all(a.is_loopback or a.is_private or a.is_link_local or (a.version == 4 and a in cgnat) for a in addrs)


class NoKey(RuntimeError):
    """外部接口要密钥，但放密钥的环境变量是空的。没有发出任何请求。"""


def no_key_where(env: str) -> str:
    """密钥缺在哪：括号里的那半句。几处提示都用它，说法不走样。"""
    return f"环境变量 {env} 是空的" if env else "[llm.external] 里没有写 api_key_env"


def no_key_message(env: str) -> str:
    return (f"没有外部模型的密钥（{no_key_where(env)}），内容没有发给任何接口。"
            "提交的内容留着：在启动 kb 的环境里设好密钥，再重新处理（kb retry --all，或后台“待处理”里的“重新处理”）。"
            "是网址又只想先记下链接的话，改存为网址（kb link）")


def key_missing(cfg: dict) -> bool:
    """这份模型配置是不是“公网上的 OpenAI 兼容接口，却没有密钥”。自己机器上的服务（Ollama、LM Studio 等）不要密钥。
    有密钥时不解析主机名。"""
    if cfg.get("api_key") or (cfg.get("api") or "openai").lower() != "openai":
        return False
    return not host_is_own(cfg["base_url"])


_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # 不用任何代理


class LLM:
    def __init__(self, cfg: dict, name: str, timeout: int | None = None, retries: int = 4) -> None:
        self.name = name                      # "external" 或 "local"
        self.base_url = cfg["base_url"].rstrip("/")
        self.api_key = cfg.get("api_key") or "EMPTY"
        self.key_env = cfg.get("api_key_env") or ""
        self._no_key: bool | None = False if cfg.get("api_key") else None      # None：还没查过（要解析主机名，用到时才查）
        self.model = cfg["model"]
        self.vision_model = cfg.get("vision_model") or ""
        self.api = (cfg.get("api") or "openai").lower()
        if self.api not in ("openai", "ollama"):
            raise RuntimeError(f"[{name}] api 只能是 openai 或 ollama，现在是 {self.api!r}")
        if self.api == "ollama":
            self.base_url = re.sub(r"/v1$", "", self.base_url)
        if name == "local" and not cfg.get("allow_public") and not host_is_own(self.base_url):
            # 私密内容只允许发给自己的机器。地址写错成公网服务时宁可停下，也不发送。
            raise RuntimeError(f"[local] 本地模型地址 {self.base_url} 不在本机或内网里，已拒绝使用。"
                               "确实是你自己的机器时，在 [llm.local] 里加 allow_public = true")
        self.num_ctx = int(cfg.get("num_ctx") or 16384)
        self.keep_alive = cfg.get("keep_alive") or "30m"
        self.think = cfg.get("think", False)
        self.reasoning_effort = cfg.get("reasoning_effort") or ""
        # 分段上限：本地模型的上下文比外部接口小，送入的正文要短一些
        self.max_input_chars = int(cfg.get("max_input_chars") or (10000 if name == "local" else 0))
        self.timeout = int(timeout or cfg.get("timeout") or (600 if name == "local" else 120))
        self.retries = retries
        self.last_usage: dict[str, Any] = {}
        self.before_call: Any = None          # 每次请求之前调用；抛异常就不发请求（每日上限用）
        self.on_usage: Any = None             # 每次请求成功之后调用 on_usage(name, usage)（记用量用）

    def _used(self) -> None:
        if self.on_usage:
            try:
                self.on_usage(self.name, self.last_usage)
            except Exception:
                pass

    def need_key(self) -> None:
        """没有密钥、接口又在公网上：不发请求，直接说清楚（T73）。以前会带着一个假密钥发出去，换回一句英文的 401。"""
        if self._no_key is None:
            self._no_key = key_missing({"api_key": "", "api": self.api, "base_url": self.base_url})
        if self._no_key:
            raise NoKey(no_key_message(self.key_env))

    def _request(self, path: str, payload: dict | None = None, timeout: int | None = None) -> dict:
        self.need_key()
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(self.base_url + path, method="POST" if data else "GET", headers=headers, data=data)
        # 本地模型只直连（T84）：环境变量里的 http_proxy 对内网地址同样生效，私密内容不该先过一道代理
        opener = _DIRECT.open if self.name == "local" else urllib.request.urlopen
        with opener(req, timeout=timeout or self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _payload(self, model: str, messages: list[dict], temperature: float, max_tokens: int, as_json: bool) -> tuple[str, dict]:
        if self.api == "ollama":
            p: dict[str, Any] = {"model": model, "messages": messages, "stream": False, "think": self.think,
                                 "keep_alive": self.keep_alive,
                                 "options": {"num_ctx": self.num_ctx, "temperature": temperature,
                                             "num_predict": max_tokens}}
            if as_json:
                p["format"] = "json"
            return "/api/chat", p
        p = {"model": model, "temperature": temperature, "max_tokens": max_tokens, "messages": messages}
        if as_json:
            p["response_format"] = {"type": "json_object"}
        if self.reasoning_effort:
            p["reasoning_effort"] = self.reasoning_effort
        return "/chat/completions", p

    def _post(self, model: str, messages: list[dict], temperature: float, max_tokens: int, as_json: bool) -> str:
        path, payload = self._payload(model, messages, temperature, max_tokens, as_json)
        attempt = 0
        while True:
            attempt += 1
            if self.before_call:
                self.before_call()
            try:
                data = self._request(path, payload)
                if self.api == "ollama":
                    self.last_usage = {k: data.get(k) for k in ("prompt_eval_count", "eval_count", "eval_duration",
                                                                 "load_duration", "total_duration")}
                    self._used()
                    n = data.get("prompt_eval_count") or 0
                    if n and n + 8 >= self.num_ctx:
                        raise RuntimeError(f"[{self.name}] 输入占满了上下文（{n}/{self.num_ctx} 个词元），"
                                           "内容很可能被截断。调大 num_ctx 或调小 max_input_chars")
                    return str((data.get("message") or {}).get("content") or "")
                self.last_usage = data.get("usage") or {}
                self._used()
                return str(data["choices"][0]["message"].get("content") or "")
            except urllib.error.HTTPError as e:
                err = e.read().decode("utf-8", errors="ignore")
                if e.code == 400:                 # 接口或模型不支持某个可选字段：去掉它重试，不计次数
                    low = err.lower()
                    for key, words in (("response_format", ("response_format",)), ("think", ("think",)),
                                       ("reasoning_effort", ("reasoning",))):
                        if key in payload and any(w in low for w in words):
                            payload.pop(key)
                            attempt -= 1
                            break
                    else:
                        raise RuntimeError(f"[{self.name}] HTTP 400: {err[:200]}") from e
                    continue
                if e.code == 404 and self.api == "ollama":
                    raise RuntimeError(f"[{self.name}] Ollama 里没有模型 {model}：先运行 ollama pull {model}") from e
                if e.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    time.sleep(min(30.0, 2.0 ** attempt))
                    continue
                raise RuntimeError(f"[{self.name}] HTTP {e.code}: {err[:200]}") from e
            # 对方中途断开（RemoteDisconnected、IncompleteRead、连接重置）不是 URLError：一样重试、一样包成中文（T98）
            except (urllib.error.URLError, TimeoutError, http.client.HTTPException, ConnectionError, json.JSONDecodeError, KeyError, IndexError) as e:
                if attempt < self.retries:
                    time.sleep(min(30.0, 2.0 ** attempt))
                    continue
                raise RuntimeError(f"[{self.name}] 调用失败: {e}") from e

    def chat_json(self, system: str, user: str, max_tokens: int = 1500) -> dict[str, Any]:
        last: Exception | None = None
        for _ in range(2):  # 模型偶尔输出非法 JSON：重问一次
            try:
                return extract_json(self._post(
                    self.model, [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    0.1, max_tokens, True))
            except json.JSONDecodeError as e:
                last = e
        raise RuntimeError(f"[{self.name}] 模型没有返回合法 JSON: {last}")

    def transcribe_image(self, image: bytes, mime: str, prompt: str, max_tokens: int = 4000) -> str:
        if not self.vision_model:
            raise RuntimeError(f"[{self.name}] 没有配置 vision_model")
        b64 = base64.b64encode(image).decode("ascii")
        if self.api == "ollama":
            messages = [{"role": "user", "content": prompt, "images": [b64]}]
        else:
            messages = [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]}]
        out = self._post(self.vision_model, messages, 0.0, max_tokens, False)
        out = _THINK_RE.sub("", out).strip()
        m = re.fullmatch(r"```(?:markdown|md)?\s*\n(.*)\n```", out, re.DOTALL)
        return m.group(1) if m else out
