"""A stand-in for the Gemini Live API on this computer: it records what arrives and says what the test tells it to."""
import asyncio
import base64
import json
import threading
import time


def pcm(seconds: float, value: int = 1000) -> bytes:
    return value.to_bytes(2, "little", signed=True) * int(24000 * seconds)


class FakeLive:
    """`got` holds (connection number, message). `on_turn(server, ws, n)` answers the n-th turn of all."""

    def __init__(self, on_turn=None, on_setup=None, status: int = 0):
        self.got, self.headers, self.paths = [], [], []
        self.connections = self.turns = 0
        self.on_turn, self.on_setup, self.status = on_turn, on_setup, status
        self.sockets = []
        self._ready = threading.Event()
        self._thread = threading.Thread(target=lambda: asyncio.run(self._main()), daemon=True)
        self._thread.start()
        if not self._ready.wait(10):
            raise RuntimeError("the test server does not start")

    async def _main(self):
        from aiohttp import web
        self.loop, self._end = asyncio.get_running_loop(), asyncio.Event()
        app = web.Application()
        app.router.add_get("/live", self._serve)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        self.url = f"ws://127.0.0.1:{runner.addresses[0][1]}/live"
        self._ready.set()
        await self._end.wait()
        for ws in self.sockets:
            await ws.close()
        await runner.cleanup()

    def close(self):
        if self._thread.is_alive():
            self.loop.call_soon_threadsafe(self._end.set)
        self._thread.join(5)

    async def _serve(self, request):
        from aiohttp import WSMsgType, web
        self.headers.append(dict(request.headers))
        self.paths.append(str(request.rel_url))
        if self.status:
            return web.Response(status=self.status, text="no")
        ws = web.WebSocketResponse(max_msg_size=0)
        await ws.prepare(request)
        self.connections += 1
        number = self.connections
        self.sockets.append(ws)
        async for msg in ws:
            if msg.type not in (WSMsgType.TEXT, WSMsgType.BINARY):
                break
            data = json.loads(msg.data)
            self.got.append((number, data))
            if "setup" in data:
                if self.on_setup and await self.on_setup(self, ws, number):
                    continue
                await self.send(ws, {"setupComplete": {}})
            elif "activityEnd" in data.get("realtimeInput", {}) or data.get("clientContent", {}).get("turnComplete"):
                self.turns += 1
                if self.on_turn:
                    await self.on_turn(self, ws, self.turns)
        return ws

    async def send(self, ws, message):
        await ws.send_bytes(json.dumps(message).encode())       # Google sends binary frames

    async def answer(self, ws, text="你好呀", seconds=0.1, done=True, usage=None):
        sound = pcm(seconds)
        await self.send(ws, {"serverContent": {"modelTurn": {"parts": [
            {"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(sound).decode()}}]}}})
        await self.send(ws, {"serverContent": {"outputTranscription": {"text": text}}})
        if done:
            await self.send(ws, {"serverContent": {"generationComplete": True}})
            await self.send(ws, {"serverContent": {"turnComplete": True}, "usageMetadata": usage or {
                "promptTokenCount": 1000, "responseTokenCount": 10,
                "promptTokensDetails": [{"modality": "VIDEO", "tokenCount": 1000}],
                "responseTokensDetails": [{"modality": "AUDIO", "tokenCount": 10}]}})

    def say(self, message, index=-1):
        """From the test's thread: send a message over a connection."""
        asyncio.run_coroutine_threadsafe(self.send(self.sockets[index], message), self.loop).result(5)

    def hang_up(self, code=1011, reason=b"", index=-1):
        """Says why, and lets the other side hang up. (ws.close() would cut the line in the same moment while
        _serve is reading; what the other side is just sending then makes its system drop the reason.)"""
        asyncio.run_coroutine_threadsafe(self.sockets[index]._writer.close(code, reason), self.loop).result(5)

    def cut(self, index=-1):
        """The line is dead without a word."""
        self.loop.call_soon_threadsafe(self.sockets[index]._req.transport.abort)

    def inputs(self, kind=None, connection=None):
        """The realtimeInput messages, e.g. inputs("video")."""
        out = [m["realtimeInput"] for n, m in list(self.got) if "realtimeInput" in m and connection in (None, n)]
        return out if kind is None else [m[kind] for m in out if kind in m]

    def setups(self):
        return [m["setup"] for _, m in list(self.got) if "setup" in m]


def wait_for(condition, seconds=5.0, pump=None):
    """True as soon as the condition holds; `pump` lets a window program go on meanwhile."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if pump:
            pump()
        if condition():
            return True
        time.sleep(0.005)
    return bool(condition())
