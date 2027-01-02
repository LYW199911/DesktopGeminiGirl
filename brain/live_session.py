"""One real-time conversation with the Gemini Live API over a WebSocket (no Qt here).

Pictures, sound and text go up, her voice comes back. The turns are made on this side ("manual activity"):
the dialogue of a film never counts as somebody talking to her, and every answer, which is what costs money,
was asked for by this program.

Protocol: https://ai.google.dev/api/live , https://ai.google.dev/gemini-api/docs/live-api/capabilities
The key travels in a header like in Google's own SDK, so it stands in no address and in no error text.
"""

import asyncio
import base64
import collections
import json
import re
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

LIVE_URL = ("wss://generativelanguage.googleapis.com/ws/"
            "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")
IN_RATE = 16000                     # what goes up: 16-bit mono PCM
OUT_RATE = 24000                    # what comes back
MAX_AUDIO_WAITING = 150             # chunks; a slow connection drops the oldest sound instead of falling behind
_SILENCE = b"\0" * (IN_RATE // 10 * 2)

# What happened, in words for the user; True = worth another try
_KEY = "Google 不认这把 API Key，去设置的「AI 模型」里检查一下"
_QUOTA = "这把 Key 的额度用完了，或者连得太频繁，过一会儿再来"
_REGION = "Google 说这个网络所在的地区不能用实时模型"
_MODEL = "这个实时模型用不了，可能名字写错了或者已经下架"
_NETWORK = "连不上 Google，检查一下网络或代理"
_SERVER = "Google 的服务器出了点问题，过一会儿再来"


class LiveEnd(Exception):
    """The connection is over: `code` for the program, `text` for the user, `again` = worth another try."""

    def __init__(self, code: str, text: str = "", again: bool = False):
        super().__init__(code)
        self.code, self.text, self.again = code, text, again


def explain(status: int, said: str = "") -> LiveEnd:
    """A close code or HTTP status with the server's words -> what to tell the user."""
    low = (said or "").lower()
    short = re.sub(r"\s+", " ", said or "").strip()[:120]
    if "api key" in low or "api_key" in low or "unauthenticated" in low or status == 401:
        return LiveEnd("key", _KEY)
    if status == 429 or any(w in low for w in ("quota", "exhausted", "rate limit", "too many")):
        return LiveEnd("quota", _QUOTA)
    if "location" in low and "support" in low:
        return LiveEnd("region", _REGION)
    if status == 404 or "not found" in low or "not supported for bidi" in low:
        return LiveEnd("model", _MODEL)
    if status == 403:
        return LiveEnd("key", "这把 API Key 没有使用实时模型的权限")
    if status in (400, 1007):
        return LiveEnd("request", "Google 没有接受这次请求" + (f"：{short}" if short else ""))
    if status == 1008:
        return LiveEnd("refused", "Google 结束了这次连接" + (f"：{short}" if short else ""))
    if status == 1011 or 500 <= status < 600:
        return LiveEnd("server", _SERVER, True)
    return LiveEnd("network", _NETWORK, True)


def make_setup(model: str, instruction: str, voice: str = "Aoede", language: str = "zh-Hans",
               high_detail: bool = True, trigger_tokens: int = 16000, keep_tokens: int = 8000,
               tools: Optional[list] = None, input_transcription: bool = False) -> Dict[str, Any]:
    """The first message of a connection. The context is kept short: every answer is billed for all of it."""
    name = (model or "").strip()
    setup: Dict[str, Any] = {
        "model": name if name.startswith("models/") else f"models/{name}",
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "mediaResolution": "MEDIA_RESOLUTION_HIGH" if high_detail else "MEDIA_RESOLUTION_LOW",
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}, "languageCode": language},
        },
        "systemInstruction": {"parts": [{"text": instruction}]},
        "realtimeInputConfig": {"automaticActivityDetection": {"disabled": True},
                                "turnCoverage": "TURN_INCLUDES_ALL_INPUT"},
        "outputAudioTranscription": {},
        "contextWindowCompression": {"triggerTokens": str(int(trigger_tokens)),
                                     "slidingWindow": {"targetTokens": str(int(keep_tokens))}},
        "sessionResumption": {},
    }
    if input_transcription:
        setup["inputAudioTranscription"] = {}
    if tools:
        setup["tools"] = tools
    return setup


def system_proxy(url: str) -> Optional[str]:
    """The proxy of the system settings for this address (aiohttp itself only knows environment variables)."""
    try:
        from urllib.parse import urlsplit
        from urllib.request import getproxies, proxy_bypass
        parts = urlsplit(url)
        if parts.scheme != "wss" or proxy_bypass(parts.hostname or ""):
            return None
        found = getproxies()
        proxy = found.get("https") or found.get("all") or found.get("http") or ""
        return proxy if proxy.lower().startswith(("http://", "https://")) else None     # no SOCKS in aiohttp
    except Exception:
        return None


def _seconds(text: Any) -> float:
    """"57s" / "3.5s" -> seconds."""
    m = re.match(r"\s*([0-9.]+)", str(text or ""))
    return float(m.group(1)) if m else 0.0


class LiveSession:
    """Runs in its own thread. The methods may be called from any thread; `on_event(kind, data)` comes from its own.

    Events: ready, reconnecting(text), back, audio(24 kHz PCM), text(piece of what she says), spoken (all of an
    answer has arrived), turn_end, interrupted, usage(dict of the server), closed((code, text)).
    """

    def __init__(self, key: str, setup: Dict[str, Any], on_event: Callable[[str, Any], None], url: str = LIVE_URL,
                 pauses: Tuple[float, ...] = (1, 2, 4, 8), setup_timeout: float = 15, quiet_seconds: float = 40,
                 max_seconds: float = 4 * 3600, answer_timeout: float = 15):
        self._key, self._setup, self._on_event, self._url = key, setup, on_event, url
        self._pauses, self._setup_timeout, self._quiet = pauses, setup_timeout, quiet_seconds
        self._deadline = time.monotonic() + max_seconds
        self._answer_timeout = answer_timeout
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._waiting: "collections.deque[Tuple[str, Any]]" = collections.deque()
        self._wake: Optional[asyncio.Event] = None
        self._stop = threading.Event()
        self._closed = False
        self._open = False              # set up and ready to take pictures and sound
        self._talking = False           # the user is speaking (an activity is open)
        self._activity_sent = False     # ... and this connection knows
        self._in_turn = False           # an answer was asked for or is arriving
        self._has_voice = False         # ... and some of its sound has arrived
        self._drop = False              # she was cut short: the rest of that answer is thrown away
        self._usage: Optional[Dict] = None
        self._handle: Optional[str] = None
        self._leave_at: Optional[float] = None
        self._plain_text = False        # text goes as clientContent (see _check_answer)
        self._must_answer: Optional[Tuple[float, str]] = None

    # ------------------------------------------------------------ for the outside (any thread)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._main, name="live-session", daemon=True)
        self._thread.start()

    def stop(self, wait: float = 0) -> None:
        """End the conversation. The event `closed` follows with the code "stopped"."""
        self._stop.set()
        self._poke()
        if wait and self._thread and self._thread is not threading.current_thread():
            self._thread.join(wait)

    @property
    def is_open(self) -> bool:
        return self._open and not self._stop.is_set()

    @property
    def answering(self) -> bool:
        return self._in_turn

    def send_audio(self, pcm: bytes) -> None:
        """16 kHz 16-bit mono. What cannot be sent now is dropped: old sound is worth nothing."""
        if pcm and self.is_open:
            self._put("audio", pcm)

    def send_frame(self, jpeg: bytes) -> None:
        if jpeg and self.is_open:
            self._put("frame", jpeg)

    def talk_start(self, note: str = "") -> None:
        """The user begins to speak: she stops talking and listens."""
        with self._lock:
            if self._talking:
                return
            self._talking = True
        self._put("start", note)

    def talk_end(self) -> None:
        """The user has finished: she may answer."""
        with self._lock:
            if not self._talking:
                return
            self._talking = False
        self._put("end", None)

    def ask(self, text: str, must_answer: bool = False) -> None:
        """A turn of text. `must_answer`: silence would mean that the server did not understand this way of asking."""
        if text:
            self._put("ask", (text, must_answer))

    def send_tool_response(self, responses: list) -> None:
        """Send `toolResponse.functionResponses` back to the Live session."""
        if responses and self.is_open:
            self._put("tool_response", responses)

    def hush(self) -> None:
        """What is left of the answer she is giving right now is not passed on."""
        self._drop = self._in_turn and self._has_voice

    def allow(self, seconds: float) -> None:
        """How much longer it may run, whatever happens to the program around it."""
        self._deadline = time.monotonic() + seconds

    # ------------------------------------------------------------ queue

    def _put(self, kind: str, data: Any) -> None:
        with self._lock:
            if kind == "frame":         # only the newest picture counts
                for old in [w for w in self._waiting if w[0] == "frame"]:
                    self._waiting.remove(old)
            elif kind == "audio" and sum(1 for w in self._waiting if w[0] == "audio") >= MAX_AUDIO_WAITING:
                self._waiting.remove(next(w for w in self._waiting if w[0] == "audio"))
            self._waiting.append((kind, data))
        self._poke()

    def _take(self) -> Optional[Tuple[str, Any]]:
        with self._lock:
            return self._waiting.popleft() if self._waiting else None

    def _poke(self) -> None:
        loop, wake = self._loop, self._wake
        if loop and wake:
            try:
                loop.call_soon_threadsafe(wake.set)
            except RuntimeError:        # the loop has just closed
                pass

    # ------------------------------------------------------------ thread

    def _emit(self, kind: str, data: Any = None) -> None:
        try:
            self._on_event(kind, data)
        except Exception as e:
            print(f"[Live] {kind}: {type(e).__name__}: {self._clean(e)}", flush=True)

    def _clean(self, text: Any) -> str:
        text = str(text)
        return text.replace(self._key, "***") if self._key else text

    def _main(self) -> None:
        end = LiveEnd("stopped")
        try:
            asyncio.run(self._run())
        except LiveEnd as e:
            end = e
        except ImportError:
            end = LiveEnd("missing", "缺少 aiohttp 组件，重新安装依赖后再试")
        except Exception as e:
            print(f"[Live] {type(e).__name__}: {self._clean(e)}", flush=True)
            end = LiveEnd("error", f"实时连接出错了（{type(e).__name__}）")
        self._open, self._loop, self._wake = False, None, None
        self._flush_usage()
        if not self._closed:
            self._closed = True
            self._emit("closed", ("stopped", "") if self._stop.is_set() else (end.code, self._clean(end.text)))

    async def _run(self) -> None:
        import aiohttp
        self._loop, self._wake = asyncio.get_running_loop(), asyncio.Event()
        fails, rejected, first = 0, 0, True
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=self._setup_timeout)) as http:
            while not self._stop.is_set():
                self._check_deadline()
                opened = time.monotonic()
                try:
                    await self._connection(http, first)
                    fails, first = 0, False             # moved on in an orderly way
                    continue
                except LiveEnd as e:
                    end = e
                except aiohttp.WSServerHandshakeError as e:
                    end = explain(e.status, e.message)
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                    print(f"[Live] connection: {type(e).__name__}: {self._clean(e)}", flush=True)
                    end = explain(0)
                was_open, self._open = self._open, False
                self._forget_connection()
                if self._stop.is_set():
                    return
                if was_open:
                    first = False
                    if time.monotonic() - opened > 30:
                        fails = 0
                    if end.code in ("refused", "request"):
                        rejected += 1
                        end.again = rejected < 3        # it worked before: maybe only a stale connection
                if not end.again and self._handle:      # the handle may be what it did not like
                    self._handle, end.again = None, end.code in ("refused", "request", "model")
                if not end.again or fails >= len(self._pauses):
                    raise end
                if fails == 0 and not first:
                    self._emit("reconnecting", end.text)
                await self._sleep(self._pauses[fails])
                fails += 1

    async def _sleep(self, seconds: float) -> None:
        until = time.monotonic() + seconds
        while not self._stop.is_set() and time.monotonic() < until:
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), min(0.5, max(0.01, until - time.monotonic())))
            except asyncio.TimeoutError:
                pass

    def _check_deadline(self) -> None:
        if time.monotonic() > self._deadline:
            raise LiveEnd("limit", "这次陪看的时间到了")

    def _forget_connection(self) -> None:
        """What belongs to a dead connection. Typed words stay in the queue, old pictures and sound do not."""
        with self._lock:
            self._waiting = collections.deque(w for w in self._waiting if w[0] == "ask")
        if self._has_voice:
            self._emit("interrupted")
        self._flush_usage()
        self._in_turn = self._has_voice = self._drop = self._activity_sent = False
        self._leave_at = self._must_answer = None

    # ------------------------------------------------------------ one connection

    async def _connection(self, http, first: bool) -> None:
        """Returns when the server wants us to connect again, raises when the connection is over."""
        import aiohttp
        ws = await asyncio.wait_for(http.ws_connect(
            self._url, headers={"x-goog-api-key": self._key}, proxy=system_proxy(self._url), ssl=self._ssl(),
            heartbeat=20, max_msg_size=32 * 1024 * 1024, autoping=True), self._setup_timeout)
        try:
            setup = dict(self._setup)
            if self._handle:
                setup["sessionResumption"] = {"handle": self._handle}
            await ws.send_str(json.dumps({"setup": setup}, ensure_ascii=False))
            await asyncio.wait_for(self._until_ready(ws), self._setup_timeout)
            self._open = True
            self._emit("ready" if first else "back")
            sender, receiver = jobs = [asyncio.ensure_future(self._sender(ws)), asyncio.ensure_future(self._receiver(ws))]
            try:
                await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
                if sender.done() and isinstance(sender.exception(), ConnectionError):
                    await asyncio.wait([receiver], timeout=1)   # the reason is what the server said when it hung up
                for job in (receiver, sender):
                    if job.done():
                        job.result()                    # raises what ended it
            finally:
                for job in jobs:
                    job.cancel()
                await asyncio.gather(*jobs, return_exceptions=True)
            self._forget_connection()
        except ConnectionError:                         # sending into a connection that has just closed
            raise explain(ws.close_code or 0)
        finally:
            try:
                await asyncio.wait_for(ws.close(code=aiohttp.WSCloseCode.OK), 2)
            except Exception:
                pass

    def _ssl(self):
        if not self._url.startswith("wss"):
            return True
        import ssl
        context = ssl.create_default_context()
        try:
            import certifi
            context.load_verify_locations(certifi.where())     # a packaged macOS app has no certificates of its own
        except Exception:
            pass
        return context

    async def _until_ready(self, ws) -> None:
        while True:
            message = await self._next(ws)
            if "setupComplete" in message:
                return

    async def _next(self, ws) -> Dict[str, Any]:
        """The next JSON message; Google sends them as binary frames, too."""
        import aiohttp
        while True:
            msg = await ws.receive()
            if msg.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                try:
                    data = json.loads(msg.data)
                except ValueError:
                    continue
                if isinstance(data, dict):
                    return data
            elif msg.type == aiohttp.WSMsgType.CLOSE:
                said = str(msg.extra or "")
                print(f"[Live] closed by the server: {msg.data} {self._clean(said)[:200]}", flush=True)
                raise explain(int(msg.data or 0), said)
            elif msg.type in (aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                raise explain(ws.close_code or 0)

    # ------------------------------------------------------------ up

    async def _sender(self, ws) -> None:
        last = time.monotonic()
        if self._talking and not self._activity_sent:   # the user was speaking when the line broke
            await self._start_activity(ws, "")
        while not self._stop.is_set():
            self._check_deadline()
            now = time.monotonic()
            if self._leave_at is not None and (now > self._leave_at or not (self._in_turn or self._talking)):
                return
            await self._check_answer(ws)
            item = self._take()
            if item is None:
                if now - last > self._quiet:            # the server hangs up after 120 s without a message
                    await self._send(ws, {"audio": self._blob(_SILENCE, f"audio/pcm;rate={IN_RATE}")})
                    last = now
                self._wake.clear()
                if not self._waiting:
                    try:
                        await asyncio.wait_for(self._wake.wait(), min(0.5, self._quiet))
                    except asyncio.TimeoutError:
                        pass
                continue
            kind, data = item
            last = now
            if kind == "audio":
                await self._send(ws, {"audio": self._blob(data, f"audio/pcm;rate={IN_RATE}")})
            elif kind == "frame":
                await self._send(ws, {"video": self._blob(data, "image/jpeg")})
            elif kind == "start":
                if not self._activity_sent:
                    await self._start_activity(ws, data)
            elif kind == "end":
                if self._activity_sent:
                    await self._send(ws, {"activityEnd": {}})
                    self._activity_sent, self._in_turn = False, True
            elif kind == "ask":
                text, must = data
                if self._activity_sent:                 # said and typed at once: one turn
                    await self._send(ws, {"text": text})
                    continue
                self._cut_short()
                await self._ask(ws, text)
                self._must_answer = (time.monotonic() + self._answer_timeout, text) if must else None
            elif kind == "tool_response":
                await ws.send_str(json.dumps({"toolResponse": {"functionResponses": data}}, ensure_ascii=False))

    async def _ask(self, ws, text: str) -> None:
        if self._plain_text:
            await ws.send_str(json.dumps({"clientContent": {
                "turns": [{"role": "user", "parts": [{"text": text}]}], "turnComplete": True}}, ensure_ascii=False))
        else:
            await self._send(ws, {"activityStart": {}})
            await self._send(ws, {"text": text})
            await self._send(ws, {"activityEnd": {}})
        self._in_turn = True

    async def _check_answer(self, ws) -> None:
        """No answer at all to something that needs one: from now on text goes the other documented way."""
        if self._must_answer and time.monotonic() > self._must_answer[0]:
            text, self._must_answer = self._must_answer[1], None
            if not self._plain_text and not self._activity_sent:
                print("[Live] no answer to a text turn, trying clientContent", flush=True)
                self._plain_text = True
                await self._ask(ws, text)

    async def _start_activity(self, ws, note: str) -> None:
        self._cut_short()
        await self._send(ws, {"activityStart": {}})
        self._activity_sent = True
        if note:
            await self._send(ws, {"text": note})

    def _cut_short(self) -> None:
        """A new turn begins while she is still answering: what is left of the old answer is not played."""
        self._flush_usage()                     # of an answer that never said that it was over
        self._drop = self._in_turn and self._has_voice

    @staticmethod
    def _blob(data: bytes, mime: str) -> Dict[str, str]:
        return {"data": base64.b64encode(data).decode("ascii"), "mimeType": mime}

    @staticmethod
    async def _send(ws, part: Dict[str, Any]) -> None:
        await ws.send_str(json.dumps({"realtimeInput": part}, ensure_ascii=False))

    # ------------------------------------------------------------ down

    async def _receiver(self, ws) -> None:
        while True:
            self._handle_message(await self._next(ws))

    def _handle_message(self, message: Dict[str, Any]) -> None:
        update = message.get("sessionResumptionUpdate")
        if isinstance(update, dict):
            if update.get("resumable") and update.get("newHandle"):
                self._handle = str(update["newHandle"])
        going = message.get("goAway")
        if isinstance(going, dict):
            self._leave_at = time.monotonic() + max(0.0, _seconds(going.get("timeLeft")) - 5)
            self._wake.set()
        usage = message.get("usageMetadata")
        if isinstance(usage, dict):
            self._usage = usage                 # the last one of a turn has the whole turn
        tool_call = message.get("toolCall")
        if isinstance(tool_call, dict) and tool_call.get("functionCalls"):
            self._in_turn = True
            self._must_answer = None
            self._emit("tool_call", list(tool_call["functionCalls"]))
        content = message.get("serverContent")
        if isinstance(content, dict):
            self._handle_content(content)
        if not self._in_turn:
            self._flush_usage()

    def _handle_content(self, content: Dict[str, Any]) -> None:
        for part in (content.get("modelTurn") or {}).get("parts") or ():
            blob = part.get("inlineData") or {}
            if not str(blob.get("mimeType", "audio/pcm")).startswith("audio/"):
                continue
            try:
                pcm = base64.b64decode(blob.get("data") or "")
            except ValueError:
                continue
            if len(pcm) <= 4 and not any(pcm):  # an empty chunk that only opens the answer
                continue
            self._in_turn, self._must_answer = True, None
            if not self._drop:
                self._has_voice = True
                self._emit("audio", pcm)
        heard = (content.get("inputTranscription") or {}).get("text")
        if heard:
            self._emit("input_text", str(heard))
        said = (content.get("outputTranscription") or {}).get("text")
        if said and not self._drop:
            self._must_answer = None
            self._emit("text", str(said))
        if content.get("interrupted"):
            self._drop = self._has_voice = False
            self._emit("interrupted")
        if content.get("generationComplete") and not self._drop:
            self._emit("spoken")
        if content.get("turnComplete"):
            old = self._drop                    # the end of the answer that was cut short: a new one is under way
            self._drop = self._has_voice = False
            self._flush_usage()
            if not old:
                self._in_turn = False
                self._wake.set()
                self._emit("turn_end")

    def _flush_usage(self) -> None:
        if self._usage is not None:
            usage, self._usage = self._usage, None
            self._emit("usage", usage)
