"""AI 伙伴的记忆：拼装系统提示词 + 聊天中自动记住新事情。"""
import datetime
import pathlib
import threading
import requests

MEM_DIR = pathlib.Path(__file__).resolve().parent.parent / "persona"
FILES = {
    "persona": MEM_DIR / "persona.md",
    "safety": MEM_DIR / "safety.md",
    "memory": MEM_DIR / "memory.md",
    "style": MEM_DIR / "style.md",
}


def read(name: str) -> str:
    p = FILES[name]
    return p.read_text(encoding="utf-8") if p.exists() else ""


def write(name: str, content: str):
    MEM_DIR.mkdir(parents=True, exist_ok=True)
    FILES[name].write_text(content, encoding="utf-8")


def build_system_prompt(cfg: dict) -> str:
    # 注意：这里绝不能放会变化的内容（如时间），否则模型缓存失效会慢10倍
    parts = [
        read("persona"),
        "\n# 你的记忆\n" + read("memory"),
        "\n# 说话风格范本（模仿这些真实对话的语气）\n" + read("style"),
        "\n# 安全规则（最高优先级）\n" + read("safety"),
        "\n回复务必口语化、简短（2-4句）、带括号动作描写。",
    ]
    return "\n".join(parts)


def now_note() -> str:
    """当前时间提示，放在对话末尾（不破坏前缀缓存）。"""
    return "当前时间：" + datetime.datetime.now().strftime("%Y年%m月%d日 %H:%M")


_summarize_lock = threading.Lock()


def maybe_remember(recent_msgs: list, cfg: dict):
    """后台任务：让本地模型从最近对话提炼值得记住的事，追加进记忆档案。"""
    if not recent_msgs:
        return
    user_name = cfg.get("user_name", "宝贝")
    ai_name = cfg.get("companion_name", "小伙伴")
    convo = "\n".join(f"{user_name if m['role']=='user' else ai_name}：{m['content']}" for m in recent_msgs)
    prompt = (
        f"下面是 {ai_name} 和 {user_name} 的最近对话。请提取1-3条值得 {ai_name} 长期记住的新信息"
        f"（{user_name}的新爱好、新朋友、发生的事、一起玩的新角色扮演设定等）。"
        "每条一行，以'- '开头，不超过40字。如果没有值得记的就只回复：无\n\n" + convo + "\n/no_think"
    )
    try:
        r = requests.post("http://127.0.0.1:11434/api/chat", json={
            "model": cfg.get("brain", {}).get("local_model", "qwen3:14b"),
            "messages": [{"role": "user", "content": prompt}],
            "stream": False, "keep_alive": -1, "think": False,
            "options": {"temperature": 0.3},
        }, timeout=120)
        import re
        text = re.sub(r"<think>.*?</think>", "", r.json()["message"]["content"], flags=re.S).strip()
        lines = [l.strip() for l in text.splitlines() if l.strip().startswith("- ")]
        if not lines:
            return
        today = datetime.date.today().isoformat()
        with _summarize_lock:
            mem = read("memory")
            addition = "\n".join(f"- [{today}] {l[2:]}" for l in lines)
            write("memory", mem.rstrip() + "\n" + addition + "\n")
    except Exception:
        pass  # 记忆提炼失败不影响聊天
