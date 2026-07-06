"""AI 伙伴的大脑：默认本地 Ollama，可切换 Claude 中转 API（混合模式）。"""
import json
import re
import requests

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"


def _strip_think(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def chat(messages: list, cfg: dict) -> str:
    """messages: [{role, content}...] 含 system。返回 AI 伙伴的回复文本。"""
    provider = cfg.get("brain", {}).get("provider", "local")
    if provider == "claude" and cfg.get("brain", {}).get("claude_api_key"):
        return _chat_claude(messages, cfg)
    return _chat_local(messages, cfg)


def _chat_local(messages: list, cfg: dict) -> str:
    b = cfg.get("brain", {})
    model = b.get("local_model", "qwen3:14b")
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
    """流式生成：边想边吐字，产出文本增量。"""
    b = cfg.get("brain", {})
    with requests.post(OLLAMA_URL, json={
        "model": b.get("local_model", "qwen3:14b"),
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
                print(f"[流式指标] 提示词{d.get('prompt_eval_count')}tok/"
                      f"{d.get('prompt_eval_duration',0)/1e9:.1f}s "
                      f"生成{d.get('eval_count')}tok/{d.get('eval_duration',0)/1e9:.1f}s "
                      f"载入{d.get('load_duration',0)/1e9:.1f}s", flush=True)
                break


def prewarm(messages: list, cfg: dict):
    """空闲时预热模型缓存：把系统提示词+历史先喂进去，不生成内容。"""
    b = cfg.get("brain", {})
    try:
        requests.post(OLLAMA_URL, json={
            "model": b.get("local_model", "qwen3:14b"),
            "messages": messages,
            "stream": False,
            "keep_alive": b.get("keep_alive", "30m"),
            "think": False,
            "options": {"num_ctx": 8192, "num_predict": 1},
        }, timeout=180)
    except Exception:
        pass


def _chat_claude(messages: list, cfg: dict) -> str:
    b = cfg["brain"]
    base = b.get("claude_base_url", "https://api.anthropic.com").rstrip("/")
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    msgs = [m for m in messages if m["role"] != "system"]
    r = requests.post(f"{base}/v1/messages", headers={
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
