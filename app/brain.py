"""AI 伙伴的大脑：默认本地 Ollama；可切换豆包（火山方舟）或 Claude API。
Brain of your companion: local Ollama by default; can switch to Doubao (Volcano Ark) or Claude API.
云端失败会自动回落本地，聊天永不中断。"""
import json
import re
import requests

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
ARK_URL = "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
on_usage = None            # 可选钩子：server 注入以记录云端用量 (in_tokens, out_tokens)
_sess = requests.Session()  # 连接复用：省掉每次 DNS+TLS 握手


def _strip_think(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def chat(messages: list, cfg: dict) -> str:
    """messages: [{role, content}...] 含 system。返回回复文本。按 brain.provider 路由。"""
    b = cfg.get("brain", {})
    provider = b.get("provider", "local")
    if provider == "claude" and b.get("claude_api_key"):
        return _chat_claude(messages, cfg)
    if provider == "doubao" and b.get("doubao_api_key"):
        try:
            return _chat_doubao(messages, cfg)
        except Exception as e:
            print(f"[豆包大脑失败，回落本地] {e}", flush=True)
    return _chat_local(messages, cfg)


def _chat_local(messages: list, cfg: dict) -> str:
    b = cfg.get("brain", {})
    model = b.get("local_model", "qwen3:8b")
    r = requests.post(OLLAMA_URL, json={
        "model": model,
        "messages": messages,
        "stream": False,
        # 聊完多久后释放内存（如"30m"）；-1=永久占着
        "keep_alive": b.get("keep_alive", "30m"),
        "think": False,  # 关键：关闭内部思考，快10倍
        "options": {"temperature": 0.9, "num_ctx": 8192},
    }, timeout=120)
    r.raise_for_status()
    d = r.json()
    print(f"[大脑指标] 提示词{d.get('prompt_eval_count')}tok/{d.get('prompt_eval_duration',0)/1e9:.1f}s "
          f"生成{d.get('eval_count')}tok/{d.get('eval_duration',0)/1e9:.1f}s "
          f"载入{d.get('load_duration',0)/1e9:.1f}s", flush=True)
    return _strip_think(d["message"]["content"])


def chat_stream(messages: list, cfg: dict):
    """流式生成：按大脑设置路由；豆包失败自动回落本地。"""
    b = cfg.get("brain", {})
    if b.get("provider") == "doubao" and b.get("doubao_api_key"):
        try:
            yield from _chat_doubao_stream(messages, cfg)
            return
        except Exception as e:
            print(f"[豆包流式失败，回落本地] {e}", flush=True)
    yield from _chat_local_stream(messages, cfg)


def _chat_local_stream(messages: list, cfg: dict):
    """本地 Ollama 流式。"""
    b = cfg.get("brain", {})
    with requests.post(OLLAMA_URL, json={
        "model": b.get("local_model", "qwen3:8b"),
        "messages": messages,
        "stream": True,
        "keep_alive": b.get("keep_alive", "30m"),
        "think": False,
        "options": {"temperature": 0.9, "num_ctx": 8192, "num_predict": 200},
    }, timeout=120, stream=True) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            d = json.loads(line)
            c = d.get("message", {}).get("content", "")
            if c:
                yield c
            if d.get("done"):
                break


def prewarm(messages: list, cfg: dict):
    """空闲时预热本地模型缓存：把系统提示词+历史先喂进去，不生成内容。"""
    b = cfg.get("brain", {})
    if b.get("provider") not in (None, "", "local"):
        return   # 云端大脑不需要预热
    try:
        requests.post(OLLAMA_URL, json={
            "model": b.get("local_model", "qwen3:8b"),
            "messages": messages,
            "stream": False,
            "keep_alive": b.get("keep_alive", "30m"),
            "think": False,
            "options": {"num_ctx": 8192, "num_predict": 1},
        }, timeout=180)
    except Exception:
        pass


def _report_usage(u):
    if on_usage and u:
        try:
            on_usage(int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0)))
        except Exception:
            pass


# ---------- 豆包（火山方舟，OpenAI 兼容接口） ----------

def _doubao_body(messages, b, stream):
    body = {
        "model": b.get("doubao_model", ""),   # 火山方舟的模型 ID，如 doubao-seed-2-1-turbo-xxxxxx
        "messages": messages,
        "temperature": 0.9,
        "max_tokens": 400,
        "thinking": {"type": "disabled"},  # 关思考，回复快
    }
    if stream:
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
    return body


def _chat_doubao(messages: list, cfg: dict) -> str:
    b = cfg["brain"]
    r = _sess.post(ARK_URL, headers={"Authorization": "Bearer " + b["doubao_api_key"]},
                   json=_doubao_body(messages, b, False), timeout=60)
    r.raise_for_status()
    d = r.json()
    _report_usage(d.get("usage"))
    return _strip_think(d["choices"][0]["message"]["content"])


def _chat_doubao_stream(messages: list, cfg: dict):
    b = cfg["brain"]
    with _sess.post(ARK_URL, headers={"Authorization": "Bearer " + b["doubao_api_key"]},
                    json=_doubao_body(messages, b, True), timeout=60, stream=True) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            line = line.decode("utf-8") if isinstance(line, bytes) else line
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            d = json.loads(payload)
            if d.get("usage"):
                _report_usage(d["usage"])
            ch = d.get("choices") or []
            if ch:
                c = ch[0].get("delta", {}).get("content", "")
                if c:
                    yield c


# ---------- Claude API（Anthropic 格式，支持中转地址） ----------

def _chat_claude(messages: list, cfg: dict) -> str:
    b = cfg["brain"]
    base = b.get("claude_base_url", "https://api.anthropic.com").rstrip("/")
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    msgs = [m for m in messages if m["role"] != "system"]
    r = _sess.post(f"{base}/v1/messages", headers={
        "x-api-key": b["claude_api_key"],
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }, json={
        "model": b.get("claude_model", "claude-sonnet-5"),
        "max_tokens": 800,
        "system": system,
        "messages": msgs,
    }, timeout=120)
    r.raise_for_status()
    return "".join(blk.get("text", "") for blk in r.json()["content"])
