"""AI 伙伴服务：聊天 API + 语音 + 网页界面 + 家长后台。"""
import datetime
import hashlib
import json
import pathlib
import sqlite3
import subprocess
import threading
import time
import uuid

import queue

from fastapi import FastAPI, UploadFile, File, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import brain
import memory_mgr
import tts as tts_mod

ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT.parent / "data"
AUDIO_DIR = DATA / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / "app.db"
CFG_PATH = ROOT / "config.json"

app = FastAPI(title="AI 伙伴")


@app.middleware("http")
async def no_cache_for_shell(request, call_next):
    """界面文件禁用缓存，避免手机主屏幕App卡在旧版本。"""
    resp = await call_next(request)
    p = request.url.path
    if p == "/" or p.endswith((".html", ".css", ".js", ".json")):
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    return resp


def load_cfg() -> dict:
    return json.loads(CFG_PATH.read_text(encoding="utf-8"))


def save_cfg(cfg: dict):
    CFG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


with db() as _c:
    _c.execute("""CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT NOT NULL,
        role TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT 'text',
        content TEXT NOT NULL,
        audio TEXT
    )""")
    _c.execute("""CREATE TABLE IF NOT EXISTS tts_usage(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT NOT NULL,
        provider TEXT NOT NULL,
        chars INTEGER NOT NULL
    )""")

_asr_lock = threading.Lock()


def transcribe(wav_path: str) -> str:
    import mlx_whisper
    with _asr_lock:
        r = mlx_whisper.transcribe(
            wav_path,
            path_or_hf_repo=str(ROOT.parent / "voice/models/whisper-large-v3-turbo"),
            language="zh",
            condition_on_previous_text=False,   # 短句识别提速
            temperature=0.0,
            no_speech_threshold=0.5)
    return r["text"].strip()


def save_msg(role: str, content: str, kind: str = "text", audio: str = None) -> int:
    with db() as c:
        cur = c.execute(
            "INSERT INTO messages(ts, role, kind, content, audio) VALUES(?,?,?,?,?)",
            (datetime.datetime.now().isoformat(timespec="seconds"), role, kind, content, audio))
        return cur.lastrowid


_hist_anchor = {"id": None}


def recent_history(limit_turns: int, before_id: int = None) -> list:
    """锚定式历史窗口：平时只往末尾追加（模型缓存命中，快），
    攒得太长才前移一次锚点（那一轮慢一点，偶尔发生）。"""
    with db() as c:
        if _hist_anchor["id"] is None:
            rows_init = c.execute("SELECT id FROM messages ORDER BY id DESC LIMIT ?",
                                  (limit_turns * 2,)).fetchall()
            _hist_anchor["id"] = (rows_init[-1]["id"] - 1) if rows_init else 0
        q = "SELECT id, role, content FROM messages WHERE id > ?"
        args = [_hist_anchor["id"]]
        if before_id:
            q += " AND id < ?"
            args.append(before_id)
        rows = [dict(r) for r in c.execute(q + " ORDER BY id", args).fetchall()]
    max_msgs = limit_turns * 2 + 24
    if len(rows) > max_msgs:
        keep = limit_turns * 2
        _hist_anchor["id"] = rows[len(rows) - keep - 1]["id"]
        rows = rows[len(rows) - keep:]
    return [{"role": r["role"], "content": r["content"]} for r in rows]


# ---------- 使用时长限制 ----------

def _goodbye(cfg: dict) -> str:
    who = cfg.get("user_name", "宝贝")
    return (f"（打了个大大的哈欠，揉揉眼睛）{who}，今天我们聊得够久啦！"
            "（挥挥手）明天再来找我玩好不好？拜拜！")


def _sleeping(cfg: dict) -> str:
    who = cfg.get("user_name", "宝贝")
    return (f"（睡眼惺忪地探出头）呼啊……{who}，现在是休息时间，我在打盹儿呢。"
            "（打了个哈欠）等白天再来找我玩吧，做个好梦！")


def check_time_limit(cfg: dict):
    """返回 None 表示可以聊；否则返回 AI 伙伴的拒绝话术。"""
    tl = cfg.get("time_limits", {})
    if not tl.get("enabled"):
        return None
    now = datetime.datetime.now()
    hm = now.strftime("%H:%M")
    if hm < tl.get("allowed_start", "00:00") or hm > tl.get("allowed_end", "23:59"):
        return _sleeping(cfg)
    today = now.date().isoformat()
    with db() as c:
        rows = c.execute(
            "SELECT ts FROM messages WHERE role='user' AND ts LIKE ?",
            (today + "%",)).fetchall()
    minutes = {r["ts"][:16] for r in rows}
    if len(minutes) >= tl.get("daily_minutes", 60):
        return _goodbye(cfg)
    return None


# ---------- 聊天核心 ----------

def make_tts(text: str, cfg: dict):
    v = cfg.get("voice", {})
    # 优先云端（火山，秒级）；失败或未配置则回落本地克隆
    if v.get("provider") == "volcano":
        try:
            import tts_volcano
            speak = tts_mod.clean_for_speech(text)
            if speak:
                name = f"msg_{uuid.uuid4().hex[:10]}.mp3"
                out = AUDIO_DIR / name
                vc = dict(v.get("volcano", {}))
                vc.setdefault("speed", v.get("speed", 1.0))
                if tts_volcano.synthesize(speak, str(out), vc):
                    with db() as c:
                        c.execute("INSERT INTO tts_usage(ts, provider, chars) VALUES(?,?,?)",
                                  (datetime.datetime.now().isoformat(timespec="seconds"),
                                   "volcano", len(speak)))
                    return f"/audio/{name}"
        except Exception as e:
            print("火山TTS失败，回落本地:", e)
    if not v.get("ref_wav"):
        return None
    name = f"msg_{uuid.uuid4().hex[:10]}.wav"
    out = AUDIO_DIR / name
    try:
        ok = tts_mod.synthesize(tts_mod.clean_for_speech(text), str(out), v["ref_wav"], v["ref_text"],
                                float(v.get("speed", 1.0)), int(v.get("steps", 16)))
        return f"/audio/{name}" if ok else None
    except Exception as e:
        print("TTS失败:", e)
        return None


_msg_counter = {"n": 0}
_idle_state = {"last_msg": 0.0, "pending": False}


def _build_msgs(cfg: dict) -> list:
    """预习用的请求，形状必须和正式请求完全一致，否则会反过来洗掉缓存。"""
    return ([{"role": "system", "content": memory_mgr.build_system_prompt(cfg)}]
            + recent_history(cfg.get("history_turns", 24))
            + [{"role": "system", "content": memory_mgr.now_note()
                + "。这条回复会转成语音，必须不超过三句话、80字以内，热情依旧"},
               {"role": "user", "content": "……"}])


def _idle_memory_worker():
    """聊天空闲90秒后做记忆提炼，之后立刻预热缓存，保证下一句秒回。"""
    warmed = False
    while True:
        time.sleep(20)
        try:
            cfg = load_cfg()
            idle = time.time() - _idle_state["last_msg"]
            if _idle_state["pending"] and idle > 90:
                _idle_state["pending"] = False
                memory_mgr.maybe_remember(recent_history(10), cfg)
                brain.prewarm(_build_msgs(cfg), cfg)   # 整理完记忆马上重新热身
                warmed = True
            elif not warmed and idle > 60:
                brain.prewarm(_build_msgs(cfg), cfg)   # 服务启动后的首次热身
                warmed = True
        except Exception:
            pass


threading.Thread(target=_idle_memory_worker, daemon=True).start()


def companion_reply(user_text: str, want_audio: bool, user_msg_id: int = None) -> dict:
    cfg = load_cfg()
    blocked = check_time_limit(cfg)
    if blocked:
        audio = make_tts(blocked, cfg) if want_audio else None
        return {"text": blocked, "audio": audio, "blocked": True}
    system = memory_mgr.build_system_prompt(cfg)
    msgs = [{"role": "system", "content": system}]
    msgs += recent_history(cfg.get("history_turns", 24), before_id=user_msg_id)
    tail_note = memory_mgr.now_note()
    if want_audio:
        tail_note += "。这条回复会转成语音，必须不超过两句话、60字以内，热情依旧"
    msgs.append({"role": "system", "content": tail_note})
    msgs.append({"role": "user", "content": user_text})
    _t0 = time.time()
    reply = brain.chat(msgs, cfg)
    print(f"[计时] 大脑{time.time()-_t0:.1f}s 历史{len(msgs)}条", flush=True)
    audio = make_tts(reply, cfg) if want_audio else None
    # 记忆提炼：只做计数标记，等聊天空闲时再执行（避免插队搅乱模型缓存）
    _msg_counter["n"] += 1
    _idle_state["last_msg"] = time.time()
    if _msg_counter["n"] % max(cfg.get("remember_every", 20), 1) == 0:
        _idle_state["pending"] = True
    return {"text": reply, "audio": audio, "blocked": False}


class ChatIn(BaseModel):
    text: str
    want_audio: bool = False


@app.post("/api/chat")
def api_chat(inp: ChatIn):
    text = inp.text.strip()[:2000]
    if not text:
        raise HTTPException(400, "空消息")
    mid = save_msg("user", text, "text")
    out = companion_reply(text, inp.want_audio, user_msg_id=mid)
    save_msg("assistant", out["text"], "voice" if out["audio"] else "text", out["audio"])
    return out


@app.post("/api/voice")
async def api_voice(file: UploadFile = File(...), defer: int = 0):
    raw = AUDIO_DIR / f"in_{uuid.uuid4().hex[:10]}"
    ext = pathlib.Path(file.filename or "a.webm").suffix or ".webm"
    raw_path = raw.with_suffix(ext)
    raw_path.write_bytes(await file.read())
    wav_path = raw.parent / (raw.name + "_16k.wav")
    _t0 = time.time()
    ffmpeg = "/opt/homebrew/bin/ffmpeg"
    if not pathlib.Path(ffmpeg).exists():
        ffmpeg = "ffmpeg"
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(raw_path),
                    "-ar", "16000", "-ac", "1", str(wav_path)], check=True)
    _t1 = time.time()
    text = transcribe(str(wav_path))
    _t2 = time.time()
    print(f"[计时] 转格式{_t1-_t0:.1f}s 识别{_t2-_t1:.1f}s", flush=True)
    wav_path.unlink(missing_ok=True)
    if not text:
        who = load_cfg().get("user_name", "宝贝")
        return {"transcript": "", "text": f"（挠挠头）{who}，我没听清，你再说一遍好不好？", "audio": None}
    umid = save_msg("user", text, "voice", f"/audio/{raw_path.name}")
    if defer:
        # 先回文字（快），语音由前端随后调 /api/tts_msg 生成
        out = companion_reply(text, want_audio=False, user_msg_id=umid)
        mid = save_msg("assistant", out["text"], "text", None)
        return {"transcript": text, "id": mid, **out}
    out = companion_reply(text, want_audio=True, user_msg_id=umid)
    save_msg("assistant", out["text"], "voice" if out["audio"] else "text", out["audio"])
    return {"transcript": text, **out}


class TTSMsgIn(BaseModel):
    id: int


@app.post("/api/tts_msg")
def api_tts_msg(inp: TTSMsgIn):
    """为一条已存在的 AI 伙伴消息生成语音，并更新记录。"""
    with db() as c:
        row = c.execute("SELECT * FROM messages WHERE id=? AND role='assistant'",
                        (inp.id,)).fetchone()
    if not row:
        raise HTTPException(404)
    if row["audio"]:
        return {"audio": row["audio"]}
    audio = make_tts(row["content"], load_cfg())
    if not audio:
        raise HTTPException(500, "语音生成失败")
    with db() as c:
        c.execute("UPDATE messages SET audio=?, kind='voice' WHERE id=?", (audio, inp.id))
    return {"audio": audio}


def _pop_sentences(buf: str):
    """从缓冲里切出完整句子（忽略括号内的动作描写边界）。返回(句子列表, 剩余)。"""
    out, cur, depth = [], "", 0
    for ch in buf:
        cur += ch
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        elif depth == 0 and ch in "。！？!?…":
            out.append(cur)
            cur = ""
    return out, cur


@app.post("/api/voice_stream")
async def api_voice_stream(file: UploadFile = File(...)):
    """流式语音对话：转写→边想边说，逐句推送文字和语音。NDJSON流。"""
    raw = AUDIO_DIR / f"in_{uuid.uuid4().hex[:10]}"
    ext = pathlib.Path(file.filename or "a.webm").suffix or ".webm"
    raw_path = raw.with_suffix(ext)
    raw_path.write_bytes(await file.read())

    def gen():
        def j(obj):
            return json.dumps(obj, ensure_ascii=False) + "\n"
        try:
            ffmpeg = "/opt/homebrew/bin/ffmpeg"
            if not pathlib.Path(ffmpeg).exists():
                ffmpeg = "ffmpeg"
            wav_path = raw.parent / (raw.name + "_16k.wav")
            subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(raw_path),
                            "-ar", "16000", "-ac", "1", str(wav_path)], check=True)
            text = transcribe(str(wav_path))
            wav_path.unlink(missing_ok=True)
            if not text:
                who = load_cfg().get("user_name", "宝贝")
                yield j({"type": "text", "text": f"（挠挠头）{who}，我没听清，你再说一遍好不好？"})
                yield j({"type": "done"})
                return
            yield j({"type": "transcript", "text": text})
            cfg = load_cfg()
            umid = save_msg("user", text, "voice", f"/audio/{raw_path.name}")
            _idle_state["last_msg"] = time.time()
            blocked = check_time_limit(cfg)
            if blocked:
                yield j({"type": "text", "text": blocked})
                audio = make_tts(blocked, cfg)
                if audio:
                    yield j({"type": "audio", "url": audio})
                save_msg("assistant", blocked, "voice" if audio else "text", audio)
                yield j({"type": "done"})
                return

            sys_prompt = memory_mgr.build_system_prompt(cfg)
            hist = recent_history(cfg.get("history_turns", 24), before_id=umid)
            msgs = [{"role": "system", "content": sys_prompt}]
            msgs += hist
            msgs.append({"role": "system", "content": memory_mgr.now_note()
                         + "。这条回复会转成语音，必须不超过三句话、80字以内，热情依旧"})
            msgs.append({"role": "user", "content": text})
            import hashlib
            print(f"[指纹] 系统={hashlib.md5(sys_prompt.encode()).hexdigest()[:8]} "
                  f"历史{len(hist)}条={hashlib.md5(json.dumps(hist,ensure_ascii=False).encode()).hexdigest()[:8]} "
                  f"首条id≥锚点{_hist_anchor['id']}", flush=True)

            out_q = queue.Queue()
            tts_q = queue.Queue()
            full = {"text": "", "audios": []}

            def tts_worker():
                n = 0
                while True:
                    sent = tts_q.get()
                    if sent is None:
                        out_q.put(("tts_done", None))
                        return
                    url = make_tts(sent, cfg)
                    if url:
                        n += 1
                        full["audios"].append(url)
                        out_q.put(("audio", {"url": url, "seq": n}))

            def llm_worker():
                buf = ""
                try:
                    for delta in brain.chat_stream(msgs, cfg):
                        full["text"] += delta
                        buf += delta
                        out_q.put(("delta", {"text": delta}))
                        sents, buf = _pop_sentences(buf)
                        for s in sents:
                            say = tts_mod.clean_for_speech(s)   # 去掉括号动作再合成，避免停顿/念出来
                            if say:
                                tts_q.put(say)
                except Exception as e:
                    out_q.put(("error", {"msg": str(e)[:100]}))
                tail = tts_mod.clean_for_speech(buf)
                if tail:
                    tts_q.put(tail)
                tts_q.put(None)
                out_q.put(("llm_done", None))

            threading.Thread(target=tts_worker, daemon=True).start()
            threading.Thread(target=llm_worker, daemon=True).start()

            done_flags = set()
            while len(done_flags) < 2:
                kind, payload = out_q.get()
                if kind in ("llm_done", "tts_done"):
                    done_flags.add(kind)
                    continue
                yield j({"type": kind, **(payload or {})})

            # 存档：合并语音为一条，历史里可回放
            final_audio = full["audios"][0] if full["audios"] else None
            if len(full["audios"]) > 1:
                try:
                    name = f"msg_{uuid.uuid4().hex[:10]}.mp3"
                    paths = [str(AUDIO_DIR / a.split("/")[-1]) for a in full["audios"]]
                    subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                                    "-i", "concat:" + "|".join(paths), "-c", "copy",
                                    str(AUDIO_DIR / name)], check=True)
                    final_audio = f"/audio/{name}"
                except Exception:
                    pass
            if full["text"]:
                save_msg("assistant", full["text"],
                         "voice" if final_audio else "text", final_audio)
            _msg_counter["n"] += 1
            _idle_state["last_msg"] = time.time()
            if _msg_counter["n"] % max(cfg.get("remember_every", 20), 1) == 0:
                _idle_state["pending"] = True
            # 回答完立刻后台预习最新对话，保证下一句永远秒回
            threading.Thread(target=brain.prewarm,
                             args=(_build_msgs(cfg), cfg), daemon=True).start()
            yield j({"type": "done"})
        except Exception as e:
            yield j({"type": "error", "msg": str(e)[:120]})
            yield j({"type": "done"})

    return StreamingResponse(gen(), media_type="application/x-ndjson")


class TTSIn(BaseModel):
    text: str


@app.post("/api/tts")
def api_tts(inp: TTSIn):
    audio = make_tts(inp.text[:1500], load_cfg())
    if not audio:
        raise HTTPException(500, "声音还没配置好")
    return {"audio": audio}


@app.get("/api/history")
def api_history(limit: int = 50, before: int = 0):
    q = "SELECT * FROM messages"
    args = []
    if before:
        q += " WHERE id < ?"
        args.append(before)
    q += " ORDER BY id DESC LIMIT ?"
    args.append(min(limit, 200))
    with db() as c:
        rows = [dict(r) for r in c.execute(q, args).fetchall()]
    return list(reversed(rows))


@app.get("/audio/{name}")
def get_audio(name: str):
    p = (AUDIO_DIR / name).resolve()
    if not str(p).startswith(str(AUDIO_DIR.resolve())) or not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


# ---------- 家长后台 ----------

def _token(pin: str) -> str:
    return hashlib.sha256(("companion-salt-" + pin).encode()).hexdigest()


def require_admin(x_admin_token: str):
    if x_admin_token != _token(load_cfg().get("pin", "")):
        raise HTTPException(401, "PIN不对")


class LoginIn(BaseModel):
    pin: str


@app.post("/api/admin/login")
def admin_login(inp: LoginIn):
    if inp.pin != load_cfg().get("pin", ""):
        time.sleep(1)
        raise HTTPException(401, "PIN不对")
    return {"token": _token(inp.pin)}


@app.get("/api/admin/settings")
def admin_get_settings(x_admin_token: str = Header("")):
    require_admin(x_admin_token)
    import copy as _copy
    cfg = _copy.deepcopy(load_cfg())
    cfg["brain"]["claude_api_key_set"] = bool(cfg["brain"].get("claude_api_key"))
    cfg["brain"]["doubao_api_key_set"] = bool(cfg["brain"].get("doubao_api_key"))
    # 密钥绝不回传浏览器（"留空=不修改"机制不受影响）
    cfg["brain"].pop("claude_api_key", None)
    cfg["brain"].pop("doubao_api_key", None)
    if isinstance(cfg.get("voice", {}).get("volcano"), dict):
        cfg["voice"]["volcano"].pop("token", None)
    cfg.pop("pin", None)
    return cfg


class SettingsIn(BaseModel):
    settings: dict


@app.post("/api/admin/settings")
def admin_set_settings(inp: SettingsIn, x_admin_token: str = Header("")):
    require_admin(x_admin_token)
    cfg = load_cfg()
    new = inp.settings
    for key in ("pin", "history_turns", "remember_every"):
        if key in new:
            cfg[key] = new[key]
    for section in ("brain", "voice", "time_limits"):
        if section in new:
            for k, v in new[section].items():
                if k in ("claude_api_key", "doubao_api_key") and v == "":
                    continue  # 空值表示不修改已保存的key
                if k == "volcano" and isinstance(v, dict):
                    vol = cfg.setdefault(section, {}).setdefault("volcano", {})
                    for vk, vv in v.items():
                        if vk == "token" and vv == "":
                            continue  # 空值不覆盖已保存的token
                        vol[vk] = vv
                    continue
                cfg.setdefault(section, {})[k] = v
    save_cfg(cfg)
    return {"ok": True}


@app.get("/api/admin/memory/{name}")
def admin_get_memory(name: str, x_admin_token: str = Header("")):
    require_admin(x_admin_token)
    if name not in memory_mgr.FILES:
        raise HTTPException(404)
    return {"content": memory_mgr.read(name)}


class MemIn(BaseModel):
    content: str


@app.post("/api/admin/memory/{name}")
def admin_set_memory(name: str, inp: MemIn, x_admin_token: str = Header("")):
    require_admin(x_admin_token)
    if name not in memory_mgr.FILES:
        raise HTTPException(404)
    memory_mgr.write(name, inp.content)
    return {"ok": True}


@app.get("/api/admin/history")
def admin_history(date: str = "", x_admin_token: str = Header("")):
    require_admin(x_admin_token)
    like = (date or datetime.date.today().isoformat()) + "%"
    with db() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM messages WHERE ts LIKE ? ORDER BY id", (like,)).fetchall()]
    return rows


@app.get("/api/admin/usage")
def admin_usage(x_admin_token: str = Header("")):
    require_admin(x_admin_token)
    today = datetime.date.today().isoformat()
    month = today[:7]
    with db() as c:
        rows = c.execute(
            "SELECT substr(ts,1,10) d, COUNT(*) n FROM messages WHERE role='user' "
            "GROUP BY d ORDER BY d DESC LIMIT 14").fetchall()
        daily = [{"date": r["d"], "messages": r["n"]} for r in rows]
        minutes_today = c.execute(
            "SELECT COUNT(DISTINCT substr(ts,1,16)) m FROM messages "
            "WHERE role='user' AND ts LIKE ?", (today + "%",)).fetchone()["m"]
        tts_total = c.execute("SELECT COALESCE(SUM(chars),0) s FROM tts_usage").fetchone()["s"]
        tts_today = c.execute("SELECT COALESCE(SUM(chars),0) s FROM tts_usage WHERE ts LIKE ?",
                              (today + "%",)).fetchone()["s"]
        tts_month = c.execute("SELECT COALESCE(SUM(chars),0) s FROM tts_usage WHERE ts LIKE ?",
                              (month + "%",)).fetchone()["s"]
    free_quota = 20000
    price_per_10k = 6.5  # 元/万字符（超出免费额度后的估算单价）
    over = max(0, tts_total - free_quota)
    return {
        "daily": daily,
        "today": {"messages": daily[0]["messages"] if daily and daily[0]["date"] == today else 0,
                  "minutes": minutes_today},
        "voice": {
            "total_chars": tts_total,
            "today_chars": tts_today,
            "month_chars": tts_month,
            "free_quota": free_quota,
            "free_left": max(0, free_quota - tts_total),
            "est_cost_month": round(over * price_per_10k / 10000, 2),
            "note": "字符数为本地统计（准确账单以火山引擎控制台为准）；大脑和语音识别在本地运行，免费",
        },
    }


@app.get("/avatar.png")
def get_avatar():
    p = DATA / "avatar.png"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.get("/api/status")
def api_status():
    cfg = load_cfg()
    return {"voice_ready": bool(cfg["voice"].get("ref_wav")),
            "provider": cfg["brain"].get("provider", "local")}


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")
