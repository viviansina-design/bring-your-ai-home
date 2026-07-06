"""把纯净原声上传到火山引擎，训练复刻音色。
用法: python clone_volcano.py <声音ID> [参考音频路径]
  参考音频默认取仓库根的 voice/source.wav。
appid/token 从后台配置读取，不经过聊天。"""
import base64
import json
import pathlib
import sys
import time

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = ROOT / "app" / "config.json"
AUDIO = ROOT / "voice" / "source.wav"
UPLOAD_URL = "https://openspeech.bytedance.com/api/v1/mega_tts/audio/upload"
STATUS_URL = "https://openspeech.bytedance.com/api/v1/mega_tts/status"

def main():
    if len(sys.argv) < 2:
        print("用法: python clone_volcano.py <声音ID> [参考音频路径]")
        return
    speaker_id = sys.argv[1]
    audio = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else AUDIO
    if not audio.exists():
        print(f"❌ 找不到参考音频: {audio}")
        return
    vc = json.loads(CFG.read_text())["voice"]["volcano"]
    if not (vc.get("appid") and vc.get("token")):
        print("❌ 请先在家长后台填好火山 APP ID 和 Access Token")
        return
    headers = {
        "Authorization": f"Bearer;{vc['token']}",
        "Resource-Id": "volc.megatts.voiceclone",
        "Content-Type": "application/json",
    }
    proxies = {"http": None, "https": None}
    audio_b64 = base64.b64encode(audio.read_bytes()).decode()
    print(f"上传 {audio.name}（{audio.stat().st_size//1024}KB）→ 音色 {speaker_id} ...")
    r = requests.post(UPLOAD_URL, headers=headers, proxies=proxies, json={
        "appid": vc["appid"],
        "speaker_id": speaker_id,
        "audios": [{"audio_bytes": audio_b64, "audio_format": "wav"}],
        "source": 2,
        "language": 0,
        "model_type": 1,
    }, timeout=120)
    print("上传响应:", r.status_code, r.text[:300])
    if r.status_code != 200:
        return
    print("训练中，开始轮询状态...")
    for _ in range(60):
        time.sleep(10)
        s = requests.post(STATUS_URL, headers=headers, proxies=proxies, json={
            "appid": vc["appid"], "speaker_id": speaker_id}, timeout=30)
        d = s.json()
        status = d.get("status")
        print("状态:", status, d.get("demo_audio", "")[:60])
        if status in (2, 4):  # 2=训练成功 4=可用
            print(f"✅ 复刻完成！声音ID: {speaker_id}")
            return
        if status == 3:
            print("❌ 训练失败:", d)
            return
    print("超时，请稍后在控制台查看状态")

if __name__ == "__main__":
    main()
