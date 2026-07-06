"""连夜蒸馏：本地模型通读全部聊天记录，提取用户的长期记忆。可断点续跑。"""
import json
import pathlib
import re
import sys
import time

import requests

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent
CFG = ROOT / "app" / "config.json"


def _names():
    """从 app/config.json 读取人设名，读不到就用默认。"""
    try:
        cfg = json.loads(CFG.read_text(encoding="utf-8"))
        return (cfg.get("companion_name", "小伙伴"), cfg.get("user_name", "宝贝"))
    except Exception:
        return ("小伙伴", "宝贝")


COMPANION, USER = _names()

# 把要蒸馏的历史聊天记录（.txt）放到 tools/ 目录下的 chat_logs/ 里
SOURCES = sorted((HERE / "chat_logs").glob("*.txt")) if (HERE / "chat_logs").exists() else []
OUT = HERE / "distill_raw.md"
STATE = HERE / ".distill_state.json"
CHUNK = 9000
MODEL = "qwen3:14b"

PROMPT = f"""你在帮 AI 角色"{COMPANION}"整理对"{USER}"的长期记忆。
下面是他们的一段历史聊天记录（"我"或"{USER}"=用户，"{COMPANION}"=AI 伙伴）。
请提取值得 {COMPANION} 长期记住的信息，分类输出：
【事实】{USER}的家人朋友宠物、喜好、学校生活等真实信息
【设定】他们一起玩的角色扮演世界观、身份、约定
【事件】发生过的重要或有趣的事
要求：每条一行以"- "开头，具体简洁（<=40字）。没有的分类可省略。全部没有就回复：无
只输出以上内容，不要评论。/no_think

聊天记录：
"""


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"done": []}


def main():
    state = load_state()
    chunks = []
    for src in SOURCES:
        if not src.exists():
            continue
        text = src.read_text(encoding="utf-8", errors="ignore")
        for i in range(0, len(text), CHUNK):
            chunks.append((src.name, i, text[i:i + CHUNK]))
    print(f"共 {len(chunks)} 块，已完成 {len(state['done'])} 块")
    for name, off, chunk in chunks:
        key = f"{name}:{off}"
        if key in state["done"]:
            continue
        t0 = time.time()
        try:
            r = requests.post("http://127.0.0.1:11434/api/chat", json={
                "model": MODEL,
                "messages": [{"role": "user", "content": PROMPT + chunk}],
                "stream": False, "keep_alive": -1,
                "options": {"temperature": 0.2, "num_ctx": 16384},
            }, timeout=600)
            out = re.sub(r"<think>.*?</think>", "", r.json()["message"]["content"], flags=re.S).strip()
        except Exception as e:
            print(f"[{key}] 失败: {e}，10秒后继续")
            time.sleep(10)
            continue
        if out and out != "无":
            with OUT.open("a", encoding="utf-8") as f:
                f.write(f"\n## {key}\n{out}\n")
        state["done"].append(key)
        STATE.write_text(json.dumps(state))
        print(f"[{len(state['done'])}/{len(chunks)}] {key} 用时{time.time()-t0:.0f}s")
    print("蒸馏完成")


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    main()
