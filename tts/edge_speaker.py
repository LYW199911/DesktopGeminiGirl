import os
import sys
import time
import uuid
import glob
import base64
import asyncio
import tempfile
import threading
import queue
import socket
import subprocess
from typing import Optional
from urllib.parse import urlsplit
from tts import loudness

try:
    import requests
except ImportError:
    requests = None

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_WIN:
    import ctypes
    winmm = ctypes.windll.winmm
else:
    winmm = None

class LocalVoice:
    """Whether a voice service (HachiMic, a custom endpoint) is worth asking.

    Once it fails, lines go straight to Edge-TTS: no waiting for it and no message per line. It is
    looked for again in the background and used as soon as it answers."""
    CHECK_EVERY = 60.0          # while nothing listens there
    REST = 300.0                # it runs but gives no speech
    MAX_FAILS = 2

    def __init__(self, name: str):
        self.name = name
        self.reset()

    def reset(self):
        self.down = False
        self._told = False
        self._fails = 0
        self._next = 0.0
        self._checking = False

    def ready(self, url: str) -> bool:
        if self.down and not self._checking and time.monotonic() >= self._next:
            self._checking = True
            threading.Thread(target=self._check, args=(url,), daemon=True).start()
        return not self.down

    @staticmethod
    def listening(url: str) -> bool:
        try:
            u = urlsplit(url if "://" in url else "http://" + url)
            socket.create_connection((u.hostname, u.port or (443 if u.scheme == "https" else 80)), timeout=3).close()
            return True
        except (OSError, ValueError):
            return False

    def _check(self, url: str):
        if self.listening(url):
            self.down = False
        else:
            self._next = time.monotonic() + self.CHECK_EVERY
        self._checking = False

    def worked(self):
        if self._told:
            print(f"[TTS] {self.name} 恢复了，换回它的声音", flush=True)
        self._told, self._fails = False, 0

    def failed(self, why: str, unreachable: bool):
        self._fails += 1
        if unreachable or self._told or self._fails >= self.MAX_FAILS:
            self.down = True
            self._next = time.monotonic() + (self.CHECK_EVERY if unreachable else self.REST)
            if not self._told:
                print(f"[TTS] {self.name} 用不了（{why[:80]}），先用 Edge-TTS；它恢复后会自动换回去", flush=True)
                self._told = True


class EdgeSpeaker:
    def __init__(
        self,
        voice: str = "zh-CN-XiaoyiNeural",
        rate: str = "+10%",
        pitch: str = "+10Hz",
        enabled: bool = True,
        engine_type: str = "edge_tts",
        api_url: str = "",
        api_key: str = "",
        model: str = "",
        gemini_api_key: str = "",
        gemini_voice: str = "Aoede",
        gemini_model: str = "gemini-3.8-flash-tts",
        hachimic_url: str = "http://127.0.0.1:8794",
        hachimic_voice: str = "kimi",
        hachimic_speed: float = 1.0,
        volume: int = 100
    ):
        self.voice = voice or "zh-CN-XiaoyiNeural"
        self.rate = rate or "+10%"
        self.pitch = pitch or "+10Hz"
        self.volume = max(0, min(100, int(volume)))
        self.enabled = enabled
        self.engine_type = engine_type or "edge_tts"
        self.api_url = (api_url or "").strip()
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.gemini_api_key = (gemini_api_key or "").strip()
        self.gemini_voice = (gemini_voice or "Aoede").strip()
        self.gemini_model = (gemini_model or "gemini-3.8-flash-tts").strip()
        self.hachimic_url = (hachimic_url or "http://127.0.0.1:8794").strip().rstrip("/")
        self.hachimic_voice = (hachimic_voice or "kimi").strip()
        try:
            self.hachimic_speed = max(0.7, min(1.5, float(hachimic_speed)))
        except Exception:
            self.hachimic_speed = 1.0

        self._temp_dir = os.path.join(tempfile.gettempdir(), "gemini_pet_tts")
        os.makedirs(self._temp_dir, exist_ok=True)
        self._current_alias = "gemini_voice"
        self._hachimic = LocalVoice("HachiMic")
        self._custom = LocalVoice("自定义语音接口")
        self._lock = threading.Lock()
        self._speech_queue: queue.Queue = queue.Queue()     # of (number of cut_off() calls before it, text)
        self._cuts = 0
        self._cut_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._current_process: Optional[subprocess.Popen] = None
        self._by_winsound = False           # it plays where MCI cannot open a WAV file
        self.on_start = None  # Callback signature: Callable[[int], None] -> duration_ms
        self.last_speech_active_ms: int = 0
        # Set by the worker thread while a clip plays. MCI aliases belong to the thread that
        # opened them, so other threads cannot ask MCI for the status themselves.
        self._playing = False
        self._clip, self._clip_began = None, 0.0        # loudness of the clip being played
        self._worker_thread = threading.Thread(target=self._tts_worker_loop, daemon=True)
        self._worker_thread.start()

    def is_playing(self) -> bool:
        """True while a TTS clip is playing (safe to call from any thread)."""
        return self._playing and not self._stop_event.is_set()

    def mouth_level(self) -> Optional[float]:
        """How far her mouth is open for the sound right now, 0 to 1; None without a clip whose loudness is known
        (safe to call from any thread)."""
        clip = self._clip
        if clip is None or not self.is_playing():
            return None
        return clip.level(time.monotonic() - self._clip_began)

    def _estimate_active_speech_ms(self, duration_ms: int) -> int:
        """Length of the clip up to its last word, so that her mouth stops on time."""
        dur = max(0, int(duration_ms))
        if self._clip:
            return min(dur, int(self._clip.end * 1000) + 80)
        # MP3 / Edge-TTS typically appends ~650-850ms of trailing silence
        return max(min(dur, 300), dur - 650)

    def update_config(
        self,
        voice: Optional[str] = None,
        rate: Optional[str] = None,
        pitch: Optional[str] = None,
        enabled: Optional[bool] = None,
        engine_type: Optional[str] = None,
        api_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        gemini_api_key: Optional[str] = None,
        gemini_voice: Optional[str] = None,
        gemini_model: Optional[str] = None,
        hachimic_url: Optional[str] = None,
        hachimic_voice: Optional[str] = None,
        hachimic_speed: Optional[float] = None,
        volume: Optional[int] = None
    ):
        for voice_service in (self._hachimic, self._custom):
            voice_service.reset()           # settings applied: try them afresh
        if voice is not None:
            self.voice = voice
        if rate is not None:
            self.rate = rate
        if pitch is not None:
            self.pitch = pitch
        if enabled is not None:
            self.enabled = enabled
        if engine_type is not None:
            self.engine_type = engine_type
        if api_url is not None:
            self.api_url = api_url.strip()
        if api_key is not None:
            self.api_key = api_key.strip()
        if model is not None:
            self.model = model.strip()
        if gemini_api_key is not None:
            self.gemini_api_key = gemini_api_key.strip()
        if gemini_voice is not None:
            self.gemini_voice = gemini_voice.strip()
        if gemini_model is not None:
            self.gemini_model = gemini_model.strip()
        if hachimic_url is not None:
            self.hachimic_url = hachimic_url.strip().rstrip("/") or "http://127.0.0.1:8794"
        if hachimic_voice is not None:
            self.hachimic_voice = hachimic_voice.strip() or "kimi"
        if hachimic_speed is not None:
            try:
                self.hachimic_speed = max(0.7, min(1.5, float(hachimic_speed)))
            except Exception:
                pass
        if volume is not None:
            self.volume = max(0, min(100, int(volume)))

    def toggle(self) -> bool:
        self.enabled = not self.enabled
        if not self.enabled:
            self.clear_queue()
            self.stop()
        return self.enabled

    def _close_mci(self):
        try:
            winmm.mciSendStringW(f"close {self._current_alias}", None, 0, None)
        except Exception:
            pass
        self._playing = False

    def clear_queue(self):
        while not self._speech_queue.empty():
            try:
                self._speech_queue.get_nowait()
                self._speech_queue.task_done()
            except queue.Empty:
                break

    def stop(self):
        """Immediately stop any currently playing speech (callable from any thread)."""
        self._stop_event.set()
        self._halt_current()

    def cut_off(self):
        """She falls silent at once: what she says, what is being generated and what is queued are all dropped
        (callable from any thread). What is said after this call is spoken as usual."""
        with self._cut_lock:
            self._cuts += 1
            self.clear_queue()
            self.stop()

    def _halt_current(self):
        """Stop the current clip without signalling the worker to give up on what comes next."""
        if IS_WIN and winmm:
            # The MCI alias belongs to the worker thread that opened it; from any other thread
            # "close" fails, so there the worker closes it when it sees the stop event.
            if threading.current_thread() is self._worker_thread:
                self._close_mci()
                if self._by_winsound:
                    import winsound
                    winsound.PlaySound(None, 0)
                    self._by_winsound = False
            return
        process, self._current_process = self._current_process, None
        if process:
            try:
                if process.poll() is None:
                    process.terminate()
            except Exception:
                pass

    def speak_async(self, text: str):
        if not self.enabled or not text:
            return
        clean_text = self._clean_text_for_speech(text)
        if not clean_text:
            return
        # Cap backlog at 3 queued sentences so speech never falls far behind
        while self._speech_queue.qsize() >= 3:
            try:
                self._speech_queue.get_nowait()
                self._speech_queue.task_done()
            except queue.Empty:
                break
        with self._cut_lock:
            self._speech_queue.put((self._cuts, clean_text))

    def _tts_worker_loop(self):
        try:
            import edge_tts  # noqa: F401  (takes two seconds, which her start need not wait for)
        except ImportError:
            pass                                # told when it is needed
        while True:
            cuts, text = self._speech_queue.get()
            try:
                with self._cut_lock:            # a cut_off() from here on sets the event again, and it stays set
                    wanted = self.enabled and cuts == self._cuts
                    if wanted:
                        self._stop_event.clear()
                if wanted:
                    duration_ms = self._run_tts_and_play(text)
                    if duration_ms and duration_ms > 0:
                        self._wait_playback_or_cutoff(duration_ms)
            except Exception as e:
                print(f"[TTS] Worker error: {e}", flush=True)
            finally:
                self._playing = False
                self._speech_queue.task_done()

    def _wait_playback_or_cutoff(self, duration_ms: int):
        """Waits for current speech to finish; cuts off overly long speech (>12s) if next item is queued."""
        max_wait_s = min(max(duration_ms, 500) / 1000.0 + 0.2, 25.0)
        t0 = time.monotonic()
        while not self._stop_event.is_set() and self.enabled:
            elapsed = time.monotonic() - t0
            if elapsed >= max_wait_s:
                break
            # If next sentence is waiting and current sentence has played > 12s, cut it off cleanly
            if not self._speech_queue.empty() and elapsed >= 12.0:
                self.stop()
                break
            if IS_WIN and winmm and elapsed > 0.35:
                try:
                    buf = ctypes.create_unicode_buffer(64)
                    if winmm.mciSendStringW(f"status {self._current_alias} mode", buf, 64, None) == 0:
                        if buf.value.strip().lower() == "stopped":
                            break
                except Exception:
                    pass
            process = self._current_process
            if process is not None and process.poll() is not None:
                break
            self._stop_event.wait(0.03)
        # Stopped from another thread (stop(), TTS switched off): close the clip here, in the
        # thread that opened it.
        if self._dropped():
            self._halt_current()

    def _dropped(self) -> bool:
        """The line in work is not wanted any more."""
        return self._stop_event.is_set() or not self.enabled

    def _clean_text_for_speech(self, text: str) -> str:
        # Filter markdown symbols and emotion tags like [confident], [shocked]
        import re
        t = re.sub(r"\[[a-zA-Z]{2,16}\]", "", text, flags=re.IGNORECASE)
        t = t.replace("*", "").replace("#", "").replace("`", "").replace("~", "")
        return t.strip()

    def _run_tts_and_play(self, text: str):
        with self._lock:
            try:
                # End the previous clip before starting a new one. Not stop(): that sets the stop
                # event, and the wait loop would then close this new clip as soon as it starts.
                self._halt_current()

                # Unique filename every time to prevent file-locking
                unique_id = uuid.uuid4().hex[:10]
                audio_path = None

                # Mode 1: Gemini 3.8 Flash TTS
                if self.engine_type == "gemini_tts":
                    audio_path = self._generate_gemini_tts(text, unique_id)
                    if not audio_path:
                        print("[TTS] Gemini TTS generation failed, falling back to Edge-TTS", flush=True)
                        audio_path = os.path.join(self._temp_dir, f"speech_{unique_id}.mp3")
                        self._generate_edge_tts(text, audio_path)

                # Mode 1.5: HachiMic (哈基麦本地声音工作室)
                elif self.engine_type == "hachimic":
                    if self._hachimic.ready(self.hachimic_url):
                        audio_path = self._generate_hachimic_tts(text, unique_id)
                    if not audio_path:
                        audio_path = os.path.join(self._temp_dir, f"speech_{unique_id}.mp3")
                        self._generate_edge_tts(text, audio_path)

                # Mode 2: OpenAI-compatible custom TTS endpoint (GPT-SoVITS / CosyVoice / Fish Audio)
                elif (self.engine_type == "openai_tts" and self.api_url and requests
                      and self._custom.ready(self.api_url)):
                    try:
                        headers = {"Content-Type": "application/json"}
                        if self.api_key:
                            headers["Authorization"] = f"Bearer {self.api_key}"
                        payload = {
                            "model": self.model or "tts-1",
                            "input": text,
                            "voice": self.voice or "default"
                        }
                        endpoint = self.api_url
                        if not endpoint.endswith("/v1/audio/speech") and not endpoint.endswith("/speech") and "/v1" not in endpoint:
                            endpoint = endpoint.rstrip("/") + "/v1/audio/speech"

                        resp = requests.post(endpoint, json=payload, headers=headers, timeout=12)
                        if resp.status_code == 200 and len(resp.content) > 100:
                            is_wav = resp.content.startswith(b"RIFF") or "wav" in resp.headers.get("Content-Type", "").lower()
                            ext = ".wav" if is_wav else ".mp3"
                            out_path = os.path.join(self._temp_dir, f"speech_{unique_id}{ext}")
                            with open(out_path, "wb") as f:
                                f.write(resp.content)
                            audio_path = out_path
                            self._custom.worked()
                        else:
                            self._custom.failed(f"{resp.status_code} {resp.text[:60]}", False)
                            fallback_path = os.path.join(self._temp_dir, f"speech_{unique_id}.mp3")
                            self._generate_edge_tts(text, fallback_path)
                            audio_path = fallback_path
                    except Exception as e:
                        self._custom.failed(type(e).__name__, isinstance(e, requests.exceptions.ConnectionError))
                        fallback_path = os.path.join(self._temp_dir, f"speech_{unique_id}.mp3")
                        self._generate_edge_tts(text, fallback_path)
                        audio_path = fallback_path
                else:
                    # Mode 3: Edge-TTS
                    audio_path = os.path.join(self._temp_dir, f"speech_{unique_id}.mp3")
                    self._generate_edge_tts(text, audio_path)

                if audio_path and os.path.exists(audio_path) and not self._dropped():
                    dur = self._play_audio(audio_path, text=text)
                    self._cleanup_old_files()
                    return dur
            except Exception as e:
                print(f"[TTS] Error generating or playing speech: {e}", flush=True)
            return 0

    def _generate_gemini_tts(self, text: str, unique_id: str) -> Optional[str]:
        if not requests:
            print("[TTS] requests library is not installed, cannot use Gemini TTS", flush=True)
            return None

        # Resolve API Key: passed key -> tts_api_key -> config_manager api_key
        key = self.gemini_api_key or self.api_key
        if not key:
            try:
                from config_manager import ConfigManager
                key = ConfigManager().get("api_key", "").strip()
            except Exception:
                pass

        if not key:
            print("[TTS] No Gemini API key found for Gemini TTS", flush=True)
            return None

        model_name = self.gemini_model or "gemini-3.8-flash-tts"
        voice_name = self.gemini_voice or "Aoede"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"

        payload = {
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {
                            "voiceName": voice_name
                        }
                    }
                }
            }
        }

        try:
            resp = requests.post(url, json=payload, headers={"Content-Type": "application/json"}, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    for part in parts:
                        if "inlineData" in part:
                            inline = part["inlineData"]
                            mime = inline.get("mimeType", "audio/wav")
                            b64_data = inline.get("data", "")
                            if b64_data:
                                ext = ".wav" if "wav" in mime else ".mp3"
                                out_path = os.path.join(self._temp_dir, f"speech_{unique_id}{ext}")
                                with open(out_path, "wb") as f:
                                    f.write(base64.b64decode(b64_data))
                                return out_path
            print(f"[TTS] Gemini TTS API returned {resp.status_code}: {resp.text[:120]}", flush=True)
        except Exception as e:
            print(f"[TTS] Gemini TTS request error: {e}", flush=True)
        return None

    @staticmethod
    def fetch_hachimic_voices(base_url: str = "http://127.0.0.1:8794", timeout: float = 3.0):
        """Queries HachiMic /api/status on loopback and returns (ok, [(id, label)], error_msg)."""
        if not requests:
            return False, [], "缺少 requests 库"
        url = (base_url or "http://127.0.0.1:8794").strip().rstrip("/")
        headers = {
            "X-Voice-Studio": "1",
            "Origin": url,
            "Sec-Fetch-Site": "same-origin",
        }
        try:
            resp = requests.get(
                f"{url}/api/status",
                headers=headers,
                proxies={"http": None, "https": None},
                timeout=timeout,
            )
            if resp.status_code != 200:
                return False, [], f"HTTP {resp.status_code}"
            data = resp.json()
            if not isinstance(data, dict) or data.get("app") != "voice-studio":
                return False, [], "目标端口不是 HachiMic 哈基麦服务"
            voices = []
            for v in data.get("voices", []):
                if isinstance(v, dict) and v.get("id"):
                    vid = str(v["id"])
                    vname = str(v.get("name") or vid)
                    voices.append((vid, f"{vname} ({vid})"))
            if not voices:
                voices = [("kimi", "预设音色1-哈基米 (kimi)")]
            return True, voices, ""
        except Exception as e:
            return False, [], str(e)

    def _generate_hachimic_tts(self, text: str, unique_id: str) -> Optional[str]:
        """Generates transient WAV speech via local HachiMic HTTP API (/api/render -> /api/job -> /api/audio/<id>)."""
        if not requests:
            self._hachimic.failed("没有安装 requests", False)
            return None

        base_url = (self.hachimic_url or "http://127.0.0.1:8794").strip().rstrip("/")
        headers = {
            "X-Voice-Studio": "1",
            "Origin": base_url,
            "Sec-Fetch-Site": "same-origin",
            "Content-Type": "application/json",
        }
        no_proxy = {"http": None, "https": None}
        text_chunk = text.strip()[:300]
        if not text_chunk:
            return None

        speed = round(max(0.7, min(1.5, float(self.hachimic_speed))), 2)
        payload = {
            "voice": self.hachimic_voice or "kimi",
            "text": text_chunk,
            "speed": speed,
            "temporary": True,
        }

        try:
            resp = requests.post(
                f"{base_url}/api/render",
                json=payload,
                headers=headers,
                proxies=no_proxy,
                timeout=10,
            )
            if resp.status_code != 200:
                self._hachimic.failed(f"{resp.status_code} {resp.text[:60]}", False)
                return None
            job = resp.json()
            job_id = job.get("id")
            if not job_id:
                self._hachimic.failed("没有返回任务编号", False)
                return None

            deadline = time.monotonic() + 45.0
            state = job.get("state", "queued")
            while state not in ("done", "error", "cancelled"):
                if self._dropped():
                    return None
                if time.monotonic() >= deadline:
                    self._hachimic.failed("45 秒没有生成完", False)
                    return None
                time.sleep(0.15)
                jr = requests.post(
                    f"{base_url}/api/job",
                    json={"id": job_id},
                    headers=headers,
                    proxies=no_proxy,
                    timeout=6,
                )
                if jr.status_code != 200:
                    self._hachimic.failed(f"任务查询返回 {jr.status_code}", False)
                    return None
                jdata = jr.json()
                state = jdata.get("state", "error")
                if state in ("error", "cancelled"):
                    self._hachimic.failed(f"{state} {jdata.get('error', '')}", False)
                    return None

            ar = requests.get(
                f"{base_url}/api/audio/{job_id}",
                headers={"X-Voice-Studio": "1", "Origin": base_url, "Sec-Fetch-Site": "same-origin"},
                proxies=no_proxy,
                timeout=15,
            )
            if ar.status_code == 200 and ar.content.startswith(b"RIFF"):
                out_path = os.path.join(self._temp_dir, f"speech_{unique_id}.wav")
                with open(out_path, "wb") as f:
                    f.write(ar.content)
                self._hachimic.worked()
                return out_path
            self._hachimic.failed(f"取音频返回 {ar.status_code}", False)
        except Exception as e:
            refused = isinstance(e, requests.exceptions.ConnectionError)
            self._hachimic.failed("没有启动或连不上" if refused else type(e).__name__, refused)
        return None

    def _generate_edge_tts(self, text: str, output_path: str):
        if self._dropped():
            return
        import edge_tts
        voice = self.voice or "zh-CN-XiaoyiNeural"

        async def _generate():
            communicate = edge_tts.Communicate(
                text=text,
                voice=voice,
                rate=self.rate,
                pitch=self.pitch
            )
            with open(output_path, "wb") as f:
                async for chunk in communicate.stream():
                    if self._dropped():         # the next line need not wait for the rest of this one
                        break
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])

        asyncio.run(_generate())
        loudness.trim(output_path)

    def _get_audio_duration_ms(self, filepath: str, text: str = "") -> int:
        """Accurately calculates or queries audio duration in milliseconds across different TTS formats."""
        # 1. Exact measurement for WAV (RIFF) using python standard library wave
        try:
            with open(filepath, "rb") as f:
                sig = f.read(4)
            if sig == b"RIFF":
                import wave
                with wave.open(filepath, "rb") as w:
                    frames = w.getnframes()
                    rate = w.getframerate()
                    if rate > 0:
                        return int(frames * 1000 / rate)
        except Exception:
            pass

        # 2. Query Windows MCI length in milliseconds
        if IS_WIN and winmm:
            try:
                buf = ctypes.create_unicode_buffer(128)
                winmm.mciSendStringW(f"set {self._current_alias} time format milliseconds", None, 0, None)
                winmm.mciSendStringW(f"status {self._current_alias} length", buf, 128, None)
                val = buf.value.strip()
                if val.isdigit() and int(val) > 0:
                    return int(val)
            except Exception:
                pass

        # 3. As long as its frames
        if self._clip:
            return int(len(self._clip.db) * self._clip.step * 1000)

        # 4. Fallback estimation based on text length (~3.5 Chinese characters per second)
        return max(3500, int(len(text) * 280))

    def _scale_wav_volume(self, filepath: str):
        """Scales 16-bit PCM WAV amplitude in-place when volume < 100 so all players honor volume."""
        if self.volume >= 100:
            return
        try:
            import wave
            import numpy as np
            with wave.open(filepath, "rb") as wf:
                params = wf.getparams()
                if wf.getsampwidth() != 2:
                    return
                raw = wf.readframes(wf.getnframes())
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            scaled = np.clip(arr * (self.volume / 100.0), -32768, 32767).astype(np.int16)
            with wave.open(filepath, "wb") as wf:
                wf.setparams(params)
                wf.writeframes(scaled.tobytes())
        except Exception:
            pass

    def _play_audio(self, filepath: str, text: str = ""):
        duration_ms = 0
        self._clip = loudness.of(filepath)
        if self.volume <= 0:
            duration_ms = self._get_audio_duration_ms(filepath, text=text)
            self.last_speech_active_ms = self._estimate_active_speech_ms(duration_ms)
            if self.on_start:
                self.on_start(duration_ms)
            return

        # Check magic bytes to detect true audio format
        is_wav = False
        try:
            with open(filepath, "rb") as f:
                if f.read(4) == b"RIFF":
                    is_wav = True
        except Exception:
            pass
        if is_wav and self.volume < 100:
            self._scale_wav_volume(filepath)

        if IS_WIN and winmm:
            try:
                # Safely close existing MCI alias
                winmm.mciSendStringW(f"close {self._current_alias}", None, 0, None)
                time.sleep(0.05)

                file_ext = os.path.splitext(filepath)[1].lower()
                if is_wav or file_ext == ".wav":
                    type_clause = "type waveaudio "
                elif file_ext == ".mp3":
                    type_clause = "type mpegvideo "
                else:
                    type_clause = ""

                cmd_open = f'open "{filepath}" {type_clause}alias {self._current_alias}'
                res_open = winmm.mciSendStringW(cmd_open, None, 0, None)
                if res_open != 0:
                    # Retry without type clause or with waveaudio
                    alt_type = "type waveaudio " if not is_wav else ""
                    cmd_open = f'open "{filepath}" {alt_type}alias {self._current_alias}'
                    res_open = winmm.mciSendStringW(cmd_open, None, 0, None)

                duration_ms = self._get_audio_duration_ms(filepath, text=text)

                if self._dropped():
                    self._close_mci()
                    return 0
                if res_open == 0:
                    if not is_wav and self.volume < 100:
                        winmm.mciSendStringW(f"setaudio {self._current_alias} volume to {self.volume * 10}", None, 0, None)
                    winmm.mciSendStringW(f"play {self._current_alias}", None, 0, None)
                elif is_wav or file_ext == ".wav":
                    import winsound
                    winsound.PlaySound(filepath, winsound.SND_FILENAME | winsound.SND_ASYNC)
                    self._by_winsound = True
                else:
                    print(f"[TTS] Windows MCI open failed with error code: {res_open}", flush=True)
            except Exception as e:
                print(f"[TTS] Windows MCI Play Error: {e}", flush=True)
        elif IS_MAC:
            try:
                duration_ms = self._get_audio_duration_ms(filepath, text=text)
                # macOS built-in native audio player supports both .wav and .mp3 + -v volume
                self._current_process = subprocess.Popen(
                    ["afplay", "-v", f"{self.volume / 100.0:.2f}", filepath],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
            except Exception as e:
                print(f"[TTS] macOS afplay Error: {e}", flush=True)
        else:
            # Linux fallback (paplay / ffplay / aplay / mpv)
            duration_ms = self._get_audio_duration_ms(filepath, text=text)
            for player in ["mpv", "ffplay", "paplay", "aplay"]:
                try:
                    args = [player, filepath]
                    if player == "mpv":
                        args = [player, f"--volume={self.volume}", filepath]
                    elif player == "ffplay":
                        args = [player, "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", str(self.volume), filepath]
                    elif player == "mpv":
                        args = [player, "--no-video", filepath]
                    self._current_process = subprocess.Popen(
                        args,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    break
                except FileNotFoundError:
                    continue
                except Exception as e:
                    print(f"[TTS] Linux {player} Error: {e}", flush=True)

        # Notify callback that playback has started with the detected audio duration
        self.last_speech_active_ms = self._estimate_active_speech_ms(duration_ms)
        self._clip_began = time.monotonic() + 0.02      # measured: the mouth fits the sound best then
        self._playing = duration_ms > 0
        if callable(self.on_start):
            try:
                self.on_start(duration_ms)
            except Exception as e:
                print(f"[TTS] on_start callback error: {e}", flush=True)
        return duration_ms

    def _play_mp3(self, filepath: str):
        self._play_audio(filepath)

    def _cleanup_old_files(self):
        try:
            files = glob.glob(os.path.join(self._temp_dir, "speech_*.*"))
            # Keep only the last 5 audio files
            if len(files) > 5:
                files.sort(key=os.path.getmtime)
                for f in files[:-5]:
                    try:
                        os.remove(f)
                    except Exception:
                        pass
        except Exception:
            pass
