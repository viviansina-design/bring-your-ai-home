"""AI 伙伴的嗓子：F5-TTS 封装，模型常驻内存，支持中文分句。"""
import re
import threading
import numpy as np
import mlx.core as mx
import soundfile as sf

SAMPLE_RATE = 24_000
HOP_LENGTH = 256
FRAMES_PER_SEC = SAMPLE_RATE / HOP_LENGTH
TARGET_RMS = 0.1

_lock = threading.Lock()
_model = None
_ref_audio = None
_ref_text = None


def _load(ref_audio_path: str, ref_text: str):
    global _model, _ref_audio, _ref_text
    if _model is None:
        from f5_tts_mlx.cfm import F5TTS
        _model = F5TTS.from_pretrained("lucasnewman/f5-tts-mlx")
    audio, sr = sf.read(ref_audio_path)
    if sr != SAMPLE_RATE:
        raise ValueError(f"参考音频必须是24kHz，当前{sr}")
    audio = mx.array(audio)
    rms = mx.sqrt(mx.mean(mx.square(audio)))
    if rms < TARGET_RMS:
        audio = audio * TARGET_RMS / rms
    _ref_audio, _ref_text = audio, ref_text


def clean_for_speech(text: str) -> str:
    """去掉动作神态括号、表情、markdown记号，只留下要念出来的话。"""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = re.sub(r"[（(][^）)]*[）)]", "", text)   # 成对括号，含中英混用
    text = re.sub(r"[（(][^）)]*$", "", text)        # 结尾未闭合的括号动作
    text = re.sub(r"[*#_`~\[\]]", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _split_sentences(text: str, max_len: int = 60):
    parts = re.split(r"(?<=[。！？!?；;…])", text)
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        while len(p) > max_len:
            cut = max(p.rfind("，", 0, max_len), p.rfind(",", 0, max_len))
            if cut <= 0:
                cut = max_len
            out.append(p[:cut + 1])
            p = p[cut + 1:].strip()
        if p:
            out.append(p)
    # 合并太短的碎句，避免生成太多次
    merged = []
    for p in out:
        if merged and len(merged[-1]) + len(p) < 35:
            merged[-1] += p
        else:
            merged.append(p)
    return merged


def _estimate_frames(gen_text: str, speed: float) -> int:
    ref_len = _ref_audio.shape[0] // HOP_LENGTH
    zh_pause = r"。，、；：？！"
    ref_t = len(_ref_text.encode("utf-8")) + 3 * len(re.findall(zh_pause, _ref_text))
    gen_t = len(gen_text.encode("utf-8")) + 3 * len(re.findall(zh_pause, gen_text))
    # 0.94：时长估计略收紧，避免结尾出现拖长/重复的尾音
    return ref_len + int(ref_len / ref_t * gen_t / speed * 0.94)


def synthesize(text: str, output_path: str, ref_audio_path: str, ref_text: str, speed: float = 1.0, steps: int = 16) -> bool:
    """把文字合成为 AI 伙伴的声音，写到 output_path (wav)。返回是否成功。"""
    from f5_tts_mlx.utils import convert_char_to_pinyin
    speak = clean_for_speech(text)
    if not speak:
        return False
    with _lock:
        if _model is None or ref_audio_path != getattr(synthesize, "_ref_path", None):
            _load(ref_audio_path, ref_text)
            synthesize._ref_path = ref_audio_path
        waves = []
        for sent in _split_sentences(speak):
            pin = convert_char_to_pinyin([_ref_text + " " + sent])
            dur = _estimate_frames(sent, speed)
            wave, _ = _model.sample(
                mx.expand_dims(_ref_audio, axis=0),
                text=pin, duration=dur, steps=steps, method="rk4",
                speed=speed, cfg_strength=2.0, sway_sampling_coef=-1.0,
            )
            wave = wave[_ref_audio.shape[0]:]
            mx.eval(wave)
            w = np.array(wave)
            # 裁掉结尾的低能量拖尾（尾音重复大多发生在这里）
            frame = 1200
            n = len(w)
            while n > frame * 4:
                seg = w[n - frame:n]
                if float(np.sqrt(np.mean(seg ** 2))) > 0.012:
                    break
                n -= frame
            waves.append(w[:n])
            waves.append(np.zeros(int(SAMPLE_RATE * 0.18)))  # 句间停顿
        if not waves:
            return False
        sf.write(output_path, np.concatenate(waves), SAMPLE_RATE)
    return True
