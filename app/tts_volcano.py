"""AI 伙伴的云端嗓子：火山引擎语音合成（声音复刻大模型），毫秒级出声。
只把要念的台词发给火山，聊天记录和用户的话都不出本地。"""
import base64
import json
import uuid

import requests

API_URL = "https://openspeech.bytedance.com/api/v1/tts"


def synthesize(text: str, output_path: str, vc: dict) -> bool:
    """vc: config['voice']['volcano'] = {appid, token, voice_type, cluster}
    output_path 应以 .mp3 结尾。成功返回 True。"""
    if not (vc.get("appid") and vc.get("token") and vc.get("voice_type")):
        return False
    payload = {
        "app": {
            "appid": vc["appid"],
            "token": vc["token"],
            "cluster": vc.get("cluster", "volcano_icl"),
        },
        "user": {"uid": "companion-home"},
        "audio": {
            "voice_type": vc["voice_type"],
            "encoding": "mp3",
            "speed_ratio": float(vc.get("speed", 1.0)),
        },
        "request": {
            "reqid": str(uuid.uuid4()),
            "text": text,
            "operation": "query",
        },
    }
    headers = {"Authorization": f"Bearer;{vc['token']}"}
    direct = {"http": None, "https": None}
    via_proxy = {"http": "http://127.0.0.1:7890", "https": "http://127.0.0.1:7890"}
    # 记住上次哪种方式成功（mini直连DNS会等30秒超时，只吃一次亏）
    order = [via_proxy, direct] if getattr(synthesize, "_proxy_first", False) else [direct, via_proxy]
    r = None
    for i, proxies in enumerate(order):
        try:
            r = requests.post(API_URL, json=payload, headers=headers,
                              timeout=30, proxies=proxies)
            synthesize._proxy_first = (proxies is via_proxy)
            break
        except requests.exceptions.ConnectionError:
            if i == len(order) - 1:
                raise
    r.raise_for_status()
    data = r.json()
    if data.get("code") != 3000:
        raise RuntimeError(f"火山TTS返回错误: {data.get('code')} {data.get('message')}")
    audio_b64 = data.get("data")
    if not audio_b64:
        return False
    with open(output_path, "wb") as f:
        f.write(base64.b64decode(audio_b64))
    return True
