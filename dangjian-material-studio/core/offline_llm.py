# -*- coding: utf-8 -*-
"""本地离线大模型客户端：只用标准库，OpenAI 兼容接口。

为什么单独一个模块：问答链路对模型的依赖是**可选**的，不是必须的。
本 skill 的核心（抓取、入库、检索、出材料）全程零依赖、零网络，
本地模型只是把"检索结果"变成"一段可引用的成文"的一个可选加速器。
所以这个模块必须遵守和 core/ 其它模块一样的规矩：

1. **没配就静默降级，不报错刷屏。** status() 如实说明是"没配"、"配了连不通"
   还是"配了可用"——这三种在生成材料时必须区分开。
2. **只用标准库。** 整个 core 不引第三方包，这里也不例外：
   urllib 足够打本地 HTTP，再引 requests 就把"裸 Python 也能跑"这条卖点丢了。
3. **只连本机。** 默认地址是 127.0.0.1，不允许指向外网——
   这台机器上的材料不该发到任何外部服务去，配置里写公网地址直接拒绝。
4. **密钥只从环境变量读。** 与 Dify 的处理一致。

接口规范见 references/offline-local-llm.md。
"""
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request

from .util import truncate

# 本地服务的默认端口。Ollama 11434 / llama.cpp 8080 / vLLM 8000 / LM Studio 1234。
DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_MODEL = "qwen2.5:7b-instruct"
DEFAULT_EMBED_MODEL = "bge-small-zh-v1.5"
DEFAULT_TIMEOUT = 120

# 允许的环回主机名——只认本机，不接受公网地址。
_LOOPBACK = ("127.0.0.1", "localhost", "::1", "0:0:0:0:0:0:0:1")


class LLMError(Exception):
    """本地模型调用失败。消息要能直接当错误说明给人看。"""


def _env(name, default=""):
    """读环境变量。default 可能是数字，统一转成字符串再 strip。"""
    raw = os.environ.get(name)
    if raw is None:
        raw = default
    return str(raw).strip()


def base_url():
    """本地服务根地址。写公网地址直接拒绝——材料不出本机。"""
    raw = _env("DANGJIAN_LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    parsed = urllib.parse.urlparse(raw if "://" in raw else "http://" + raw)
    host = (parsed.hostname or "").lower()
    if host not in _LOOPBACK:
        raise LLMError(
            f"DANGJIAN_LLM_BASE_URL 只能指向本机（{', '.join(_LOOPBACK[:3])} 等），"
            f"当前是 {host!r}。本 skill 不把材料发到外部服务。")
    return raw


def model_name():
    return _env("DANGJIAN_LLM_MODEL", DEFAULT_MODEL)


def embed_model_name():
    return _env("DANGJIAN_LLM_EMBED_MODEL", DEFAULT_EMBED_MODEL)


def api_key():
    """本地服务一般不要 key；Ollama 允许任意占位。留空即可。"""
    return _env("DANGJIAN_LLM_API_KEY")


def timeout():
    try:
        return int(_env("DANGJIAN_LLM_TIMEOUT", DEFAULT_TIMEOUT))
    except ValueError:
        return DEFAULT_TIMEOUT


def enabled():
    """显式关闭开关：设 DANGJIAN_LLM=0 就整个模块不启用。"""
    return _env("DANGJIAN_LLM", "1").lower() not in ("0", "off", "false", "no")


def _post(path, payload, timeout_secs=None):
    """打本地服务。返回解析后的 JSON；失败抛 LLMError（消息里带上原因）。"""
    url = base_url() + path
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    key = api_key()
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_secs or timeout()) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        raise LLMError(f"本地模型服务返回 HTTP {e.code}{('：' + detail) if detail else ''}")
    except urllib.error.URLError as e:
        raise LLMError(f"连不上本地模型服务 {url}：{getattr(e, 'reason', e)}。"
                       "先起服务（Ollama: ollama serve），或设 DANGJIAN_LLM=0 关掉这条链路。")
    except socket.timeout:
        raise LLMError(f"本地模型服务 {url} 超时（>{timeout_secs or timeout()}s）。"
                       "换小模型，或调大 DANGJIAN_LLM_TIMEOUT。")
    except OSError as e:
        raise LLMError(f"本地模型服务 {url} 调用失败：{type(e).__name__}")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise LLMError(f"本地模型服务返回的不是 JSON：{truncate(raw, 120)}")


def _get(path, timeout_secs=None):
    url = base_url() + path
    try:
        with urllib.request.urlopen(url, timeout=timeout_secs or min(timeout(), 15)) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise LLMError(f"本地模型服务返回 HTTP {e.code}")
    except urllib.error.URLError as e:
        raise LLMError(f"连不上本地模型服务 {url}：{getattr(e, 'reason', e)}")
    except socket.timeout:
        raise LLMError(f"本地模型服务 {url} 超时")
    except OSError as e:
        raise LLMError(f"本地模型服务 {url} 调用失败：{type(e).__name__}")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise LLMError(f"本地模型服务返回的不是 JSON：{truncate(raw, 120)}")


def chat(messages, model=None, temperature=0.1, max_tokens=1024, timeout_secs=None):
    """对话补全。返回生成文本。

    temperature 默认给到 0.1：本 skill 要的是"照着检索到的原文写"，
    不是"发挥"。随机性高了就容易把原文改写成模型自己的说法，
    那等于绕过了"要点必须是原文摘录"这条铁律。
    """
    if not enabled():
        raise LLMError("本地模型链路已关闭（DANGJIAN_LLM=0）")
    payload = {
        "model": model or model_name(),
        "messages": list(messages),
        "temperature": float(temperature),
        "max_tokens": int(max_tokens),
        "stream": False,
    }
    data = _post("/chat/completions", payload, timeout_secs)
    choices = data.get("choices") or []
    if not choices:
        raise LLMError(f"本地模型没有返回内容：{truncate(json.dumps(data, ensure_ascii=False), 150)}")
    msg = choices[0].get("message") or {}
    text = (msg.get("content") or "").strip()
    if not text:
        raise LLMError("本地模型返回了空内容")
    if choices[0].get("finish_reason") == "length":
        # 截断了就明说，不要把半截话当完整答案交出去。
        return text + "\n（本地模型输出被 max_tokens 截断，以上为前半段）"
    return text


def embeddings(texts, model=None, timeout_secs=None):
    """文本向量化。返回 [[float, ...], ...]。

    一次可以传多条，服务端会批量算；少一次往返就少一次等待。
    """
    if not enabled():
        raise LLMError("本地模型链路已关闭（DANGJIAN_LLM=0）")
    items = [str(t or "") for t in (texts or [])]
    if not items:
        return []
    payload = {"model": model or embed_model_name(), "input": items}
    data = _post("/embeddings", payload, timeout_secs)
    rows = data.get("data") or []
    if len(rows) != len(items):
        raise LLMError(f"向量数对不上：要 {len(items)} 条，回来 {len(rows)} 条")
    out = []
    for row in sorted(rows, key=lambda r: r.get("index", 0)):
        vec = row.get("embedding") or []
        if not vec:
            raise LLMError("本地模型返回了空向量")
        out.append([float(x) for x in vec])
    return out


def list_models(timeout_secs=None):
    """列出本地服务上的模型名。status() 用它。"""
    data = _get("/models", timeout_secs)
    return [m.get("id") for m in (data.get("data") or []) if m.get("id")]


def status():
    """就绪情况。区分四种状态，别把"没配"说成"坏了"。"""
    if not enabled():
        return {"ok": False, "state": "disabled", "backend": "local-llm",
                "reason": "已用 DANGJIAN_LLM=0 关闭本地模型链路",
                "base_url": None, "model": None}
    try:
        url = base_url()
    except LLMError as e:
        return {"ok": False, "state": "misconfigured", "backend": "local-llm",
                "reason": str(e), "base_url": None, "model": None}
    try:
        models = list_models()
    except LLMError as e:
        return {"ok": False, "state": "unreachable", "backend": "local-llm",
                "reason": str(e), "base_url": url, "model": model_name()}
    want = model_name()
    return {
        "ok": True,
        "state": "ready",
        "backend": "local-llm",
        "base_url": url,
        "model": want,
        "embed_model": embed_model_name(),
        "models": models,
        "model_present": want in models if models else None,
        "hint": "" if (not models or want in models) else
                f"服务上没找到 {want}，可用：{', '.join(models[:8])}（用 DANGJIAN_LLM_MODEL 指定）",
        "timeout": timeout(),
    }
