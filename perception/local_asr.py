import io
import re
import wave
import base64
import threading

from lang import LANGUAGES, tr
from perception import voice_model


def pcm_to_wav_bytes(pcm_data: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    """Convert raw 16-bit PCM bytes into an in-memory WAV file."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_data)
    return buf.getvalue()


def _spoken(pcm_data: bytes) -> bytes:
    """16 kHz sound from the first voice in it to the last, b"" without any."""
    try:
        import numpy as np
        from perception.voice_finder import span
        found = span(np.frombuffer(pcm_data, dtype=np.int16))
    except Exception as e:                      # onnxruntime is missing: take it as it is
        print(f"[LocalASR] no speech detector: {type(e).__name__}: {e}", flush=True)
        return pcm_data
    return pcm_data[found[0] * 2:found[1] * 2] if found else b""


def transcribe_pcm_gemini_audio(pcm_data: bytes, api_key: str, model: str = "gemini-3.8-flash", language: str = "zh") -> str:
    """
    Use Gemini native multimodal audio understanding to transcribe speech directly.
    Zero extra local models or third-party ASR keys required.
    """
    if not api_key:
        raise RuntimeError(tr("使用 Gemini 原生语音识别需要先配置 Gemini API Key。"))

    if not _spoken(pcm_data):          # asked to write down silence, Gemini makes something up
        return ""

    # Ensure we use an active Gemini Flash model that supports native audio on AI Studio
    m_low = (model or "").lower()
    if not m_low or any(k in m_low for k in ("2.5", "argon", "hydrogen", "claude", "gpt")):
        model = "gemini-3.8-flash"

    wav_bytes = pcm_to_wav_bytes(pcm_data)
    audio_b64 = base64.b64encode(wav_bytes).decode("utf-8")

    # The key goes into the header only: an address stands in error messages, and those in the log
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key
    }
    from brain.gemini_client import _gemini_config, _post_gemini
    payload = {
        "contents": [{
            "role": "user",
            "parts": [
                {
                    "inline_data": {
                        "mime_type": "audio/wav",
                        "data": audio_b64
                    }
                },
                {
                    "text": "请准确听写这段音频中的人声内容，只输出识别出的纯文本，不要添加任何标点以外的解释或前缀。如果听不清或没有声音，请输出空字符串。"
                            + ("中文一律写成简体。" if language == "zh" else "" if language == "auto" else f"说的是{LANGUAGES[language].prompt}，照原话写，不要翻译。")
                }
            ]
        }]
    }

    resp = None
    for candidate_model in (model, "gemini-flash-latest"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate_model}:generateContent"
        # Hardly any thinking, and room for it: it counts as output, and a tight limit cut sentences off
        payload["generationConfig"] = _gemini_config(candidate_model, 0.1)
        resp = _post_gemini(url, payload, headers=headers, timeout=20)
        if resp.status_code != 404:
            break
    if resp.status_code != 200:
        raise RuntimeError(tr("Gemini 语音识别请求失败 ({status_code}): {x}", status_code=resp.status_code, x=resp.text[:160]))

    data = resp.json()
    candidates = data.get("candidates", [])
    if candidates:
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought") and p.get("text")).strip()
        return text
    return ""


# SenseVoiceSmall, on the processor. It writes down people talking in the background, too.
_MODEL = None
_MODEL_LANGUAGE = ""            # what _MODEL listens for
_LOADING = threading.Lock()


def _load(language: str):
    import sherpa_onnx  # type: ignore
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(model=voice_model.path("model.int8.onnx"), tokens=voice_model.path("tokens.txt"), num_threads=4,
                                                          language=language, use_itn=True)       # with punctuation


def _model(language: str):
    """The model, loaded once for each choice of language."""
    global _MODEL, _MODEL_LANGUAGE
    with _LOADING:
        if _MODEL is None or _MODEL_LANGUAGE != language:
            _MODEL = None
            _MODEL, _MODEL_LANGUAGE = _load(language), language
        return _MODEL


def warm_up(language: str = "zh") -> None:
    """Loads what transcribe_pcm_local needs, in the background: the first time that takes seconds, later nothing."""
    def load():
        try:
            if voice_model.ready():
                _model(language)
                _spoken(bytes(2 * 512))
        except Exception as e:                  # transcribe_pcm_local tries again and says what is wrong
            print(f"[LocalASR] not loaded ahead: {type(e).__name__}: {e}", flush=True)

    threading.Thread(target=load, daemon=True).start()


def _highpass_80hz(pcm_data: bytes) -> bytes:
    """Fast linear-phase DC & sub-80Hz rumble blocker (desk bumps, hum) via pure numpy."""
    if not pcm_data or len(pcm_data) < 640:
        return pcm_data
    try:
        import numpy as np
        x = np.frombuffer(pcm_data, dtype=np.int16).astype(np.float32)
        win = 161  # ~10 ms at 16 kHz: >93% attenuation at 20 Hz, >97% retained at 1 kHz
        if x.size <= win:
            return pcm_data
        pad = win // 2
        padded = np.pad(x, (pad, pad), mode="edge")
        csum = np.empty(padded.size + 1, dtype=np.float32)
        csum[0] = 0.0
        np.cumsum(padded, out=csum[1:])
        low = (csum[win:] - csum[:-win]) / float(win)
        y = np.clip(x - low, -32768.0, 32767.0).astype(np.int16)
        return y.tobytes()
    except Exception:
        return pcm_data


def transcribe_pcm_local(pcm_data: bytes, language: str = "zh") -> str:
    """Speech recognition on this computer, of 16 kHz sound."""
    try:
        import numpy as np
        import sherpa_onnx  # type: ignore  # noqa: F401
    except ImportError:
        raise RuntimeError(
            tr("本机识别缺少语音库。\n"
            "请运行: pip install sherpa-onnx onnxruntime\n"
            "或者在设置里把语音识别换成「Gemini 听写」。")
        )
    if not voice_model.ready():
        raise RuntimeError(tr("还没下载语音模型，请在设置的「对她说话」里点「下载」。"))
    model, pcm_data = _model(language), _spoken(_highpass_80hz(pcm_data))
    if not pcm_data:                            # it writes 我 for silence
        return ""
    stream = model.create_stream()
    stream.accept_waveform(16000, np.frombuffer(pcm_data, dtype=np.int16).astype(np.float32) / 32768.0)
    model.decode_stream(stream)
    text = stream.result.text.strip()
    return text if re.search(r"\w", text) else ""
