"""brain/live_session.py against a server on this computer (tests/live_server.py). Nothing goes to Google."""
import base64
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import aiohttp
except ImportError:
    aiohttp = None

from brain import live_session as ls
from live_server import FakeLive, wait_for

KEY = "AIza" + "x" * 35


@unittest.skipIf(aiohttp is None, "needs aiohttp")
class Session(unittest.TestCase):
    def server(self, **kw):
        s = FakeLive(**kw)
        self.addCleanup(s.close)
        return s

    def session(self, server, **kw):
        self.events = []
        kw = {"pauses": (0.02, 0.02, 0.02), "setup_timeout": 3, **kw}
        s = ls.LiveSession(KEY, ls.make_setup("gemini-live-1", "说中文"), lambda k, d: self.events.append((k, d)), url=server.url, **kw)
        self.addCleanup(s.stop, 3)
        s.start()
        return s

    def kinds(self):
        return [k for k, _ in list(self.events)]

    def expect(self, kind, count=1):
        self.assertTrue(wait_for(lambda: self.kinds().count(kind) >= count), f"{kind} in {self.kinds()}")

    def closed(self):
        self.expect("closed")
        return next(d for k, d in self.events if k == "closed")

    def test_setup(self):
        srv = self.server()
        s = self.session(srv)
        self.expect("ready")
        setup = srv.setups()[0]
        self.assertEqual(setup["model"], "models/gemini-live-1")
        self.assertEqual(setup["generationConfig"]["responseModalities"], ["AUDIO"])
        self.assertTrue(setup["realtimeInputConfig"]["automaticActivityDetection"]["disabled"])
        self.assertIn("slidingWindow", setup["contextWindowCompression"])
        self.assertEqual(srv.headers[0]["x-goog-api-key"], KEY)
        self.assertNotIn(KEY, srv.paths[0])                 # in no address, so in no log of addresses either
        s.stop(3)
        self.assertEqual(self.closed(), ("stopped", ""))

    def test_nothing_is_sent_before_the_connection_stands(self):
        async def slow(server, ws, n):
            import asyncio
            await asyncio.sleep(0.2)
        srv = self.server(on_setup=slow)
        s = self.session(srv)
        s.send_audio(b"\1\0" * 640)
        s.send_frame(b"jpeg")
        self.expect("ready")
        time.sleep(0.05)
        self.assertEqual(srv.inputs(), [])

    def test_a_turn(self):
        async def turn(server, ws, n):
            await server.answer(ws)
        srv = self.server(on_turn=turn)
        s = self.session(srv)
        self.expect("ready")
        s.send_frame(b"picture")
        s.send_audio(b"\1\0" * 640)
        s.ask("[轮到你]")
        self.expect("turn_end")
        self.expect("usage")
        sent = [next(iter(m)) for m in srv.inputs()]
        self.assertEqual(sent, ["video", "audio", "activityStart", "text", "activityEnd"])
        self.assertEqual(srv.inputs("video")[0]["mimeType"], "image/jpeg")
        self.assertEqual(base64.b64decode(srv.inputs("video")[0]["data"]), b"picture")
        self.assertEqual(srv.inputs("audio")[0]["mimeType"], "audio/pcm;rate=16000")
        self.assertEqual([k for k in self.kinds() if k != "usage"], ["ready", "audio", "text", "spoken", "turn_end"])
        self.assertEqual(self.kinds().count("usage"), 1)

    def test_only_the_newest_picture_waits_and_old_sound_is_dropped(self):
        srv = self.server()
        s = self.session(srv)
        self.expect("ready")
        s._poke = lambda: None                              # as if the line were blocked
        for i in range(400):
            s._put("audio", bytes([i % 250, 0]))
            s._put("frame", bytes([i % 250]))
        with s._lock:
            kinds = [k for k, _ in s._waiting]
        self.assertLessEqual(kinds.count("frame"), 1)
        self.assertLessEqual(kinds.count("audio"), ls.MAX_AUDIO_WAITING)

    def test_the_user_interrupts(self):
        async def turn(server, ws, n):
            if n == 1:
                await server.answer(ws, "很长的一句话", done=False)
            else:
                await server.answer(ws, "好的")
        srv = self.server(on_turn=turn)
        s = self.session(srv)
        self.expect("ready")
        s.ask("说点什么")
        self.expect("text")
        s.talk_start("[主人说话]")
        s.send_audio(b"\5\0" * 512)
        self.assertTrue(wait_for(lambda: srv.inputs("audio")))
        late = {"serverContent": {"modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm", "data": base64.b64encode(b"\7\0" * 50).decode()}}]}}}
        before = self.kinds().count("audio")
        srv.say(late)                                       # was on its way when she was interrupted
        srv.say({"serverContent": {"interrupted": True}})
        self.expect("interrupted")
        self.assertEqual(self.kinds().count("audio"), before)
        srv.say({"serverContent": {"turnComplete": True}})
        s.talk_end()
        self.expect("audio", before + 1)                    # the answer to what the user said
        self.assertIn(("text", "好的"), self.events)
        self.assertEqual([next(iter(m)) for m in srv.inputs()][3:], ["activityStart", "text", "audio", "activityEnd"])

    def test_hush_drops_the_rest_of_the_answer_only(self):
        async def turn(server, ws, n):
            await server.answer(ws, f"第{n}句", done=n > 1)
        srv = self.server(on_turn=turn)
        s = self.session(srv)
        self.expect("ready")
        s.ask("1")
        self.expect("text")
        s.hush()
        srv.say({"serverContent": {"outputTranscription": {"text": "不该出现"}}})
        srv.say({"serverContent": {"turnComplete": True}})
        s.ask("2")
        self.expect("turn_end")
        said = [d for k, d in self.events if k == "text"]
        self.assertEqual(said, ["第1句", "第2句"])

    def test_reconnects_with_the_handle_and_keeps_typed_words(self):
        srv = self.server()
        s = self.session(srv, pauses=(0.1, 0.1))
        self.expect("ready")
        srv.say({"sessionResumptionUpdate": {"newHandle": "h-1", "resumable": True}})
        time.sleep(0.05)
        srv.hang_up(1011, b"Internal error")
        self.expect("reconnecting")
        s.ask("还在吗")
        s.send_audio(b"\1\0" * 512)                         # lost: nobody needs old sound
        self.expect("back")
        self.assertTrue(wait_for(lambda: srv.inputs("text", 2)))
        self.assertEqual(srv.setups()[1]["sessionResumption"], {"handle": "h-1"})
        self.assertEqual(srv.inputs("text", 2), ["还在吗"])
        self.assertEqual(srv.inputs("audio", 2), [])

    def test_a_refused_handle_is_given_up(self):
        async def setup(server, ws, n):
            if n == 2:
                await ws.close(code=1008, message=b"BidiGenerateContent session not found")
                return True
        srv = self.server(on_setup=setup)
        self.session(srv)
        self.expect("ready")
        srv.say({"sessionResumptionUpdate": {"newHandle": "old", "resumable": True}})
        time.sleep(0.05)
        srv.hang_up(1011)
        self.expect("back")
        self.assertEqual([x["sessionResumption"] for x in srv.setups()], [{}, {"handle": "old"}, {}])

    def test_the_user_goes_on_speaking_over_a_broken_line(self):
        srv = self.server()
        s = self.session(srv)
        self.expect("ready")
        s.talk_start("[主人说话]")
        self.assertTrue(wait_for(lambda: srv.inputs("activityStart")))
        srv.hang_up()
        self.expect("back")
        s.talk_end()
        self.assertTrue(wait_for(lambda: srv.inputs("activityEnd", 2)))
        self.assertEqual(len(srv.inputs("activityStart", 2)), 1)

    def test_go_away_moves_on_quietly(self):
        srv = self.server()
        self.session(srv)
        self.expect("ready")
        srv.say({"sessionResumptionUpdate": {"newHandle": "h-2", "resumable": True}})
        srv.say({"goAway": {"timeLeft": "50s"}})
        self.expect("back")
        self.assertNotIn("reconnecting", self.kinds())
        self.assertEqual(srv.setups()[1]["sessionResumption"], {"handle": "h-2"})

    def test_gives_up_after_a_few_tries(self):
        async def setup(server, ws, n):
            await ws.close(code=1011, message=b"Internal error")
            return True
        srv = self.server(on_setup=setup)
        self.session(srv)
        self.assertEqual(self.closed()[0], "server")
        self.assertEqual(srv.connections, 4)
        self.assertNotIn("ready", self.kinds())

    def test_a_reason_lost_on_the_way_is_heard_at_the_next_try(self):
        """The line goes dead before the server's words arrive: she connects again, is told, and stops."""
        async def setup(server, ws, n):
            if n > 1:
                await ws.close(code=1011, message=b"You exceeded your current quota")
                return True
        srv = self.server(on_setup=setup)
        self.session(srv)
        self.expect("ready")
        srv.cut()
        self.assertEqual(self.closed()[0], "quota")
        self.assertEqual(srv.connections, 2)

    def test_what_cannot_get_better_is_not_tried_again(self):
        for code, reason, want in ((1007, b"API key not valid. Please pass a valid API key.", "key"),
                                   (1011, b"You exceeded your current quota", "quota"),
                                   (1008, b"models/x is not found for API version v1beta", "model"),
                                   (1007, b"User location is not supported for the API use.", "region")):
            async def setup(server, ws, n, code=code, reason=reason):
                await ws.close(code=code, message=reason)
                return True
            srv = self.server(on_setup=setup)
            self.session(srv)
            got, text = self.closed()
            self.assertEqual((got, srv.connections), (want, 1))
            self.assertTrue(text)
        srv = self.server(status=403)
        self.session(srv)
        self.assertEqual(self.closed()[0], "key")
        self.assertEqual(len(srv.headers), 1)

    def test_rejected_again_and_again_after_a_good_start(self):
        async def turn(server, ws, n):
            await ws.close(code=1007, message=b"Request contains an invalid argument.")
        srv = self.server(on_turn=turn)
        s = self.session(srv)
        self.expect("ready")
        for n in (1, 2):
            s.ask("x")
            self.expect("back", n)
        s.ask("x")
        self.assertEqual(self.closed()[0], "request")

    def test_the_key_is_in_no_message(self):
        async def setup(server, ws, n):
            await ws.close(code=1007, message=f"bad argument {KEY}".encode())
            return True
        self.session(self.server(on_setup=setup))
        self.assertNotIn(KEY, self.closed()[1])

    def test_no_server(self):
        srv = self.server()
        srv.close()
        self.session(srv, pauses=())                        # Windows takes two seconds to say that nobody is there
        self.assertEqual(self.closed()[0], "network")

    def test_a_quiet_line_stays_open(self):
        srv = self.server()
        self.session(srv, quiet_seconds=0.1)
        self.expect("ready")
        self.assertTrue(wait_for(lambda: len(srv.inputs("audio")) >= 2))
        self.assertFalse(any(base64.b64decode(srv.inputs("audio")[0]["data"])))

    def test_its_own_time_limit(self):
        s = self.session(self.server())
        self.expect("ready")
        s.allow(0.1)
        self.assertEqual(self.closed()[0], "limit")

    def test_text_that_gets_no_answer_goes_the_other_way(self):
        async def turn(server, ws, n):
            if n == 2:
                await server.answer(ws)
        srv = self.server(on_turn=turn)
        s = self.session(srv, answer_timeout=0.1)
        self.expect("ready")
        s.ask("打个招呼", must_answer=True)
        self.expect("turn_end")
        content = [m["clientContent"] for _, m in srv.got if "clientContent" in m]
        self.assertEqual(content, [{"turns": [{"role": "user", "parts": [{"text": "打个招呼"}]}], "turnComplete": True}])
        s.ask("[轮到你]")                                    # may stay unanswered: nothing is sent twice
        self.assertTrue(wait_for(lambda: srv.turns == 3))
        time.sleep(0.3)
        self.assertEqual(srv.turns, 3)

    def test_usage_after_the_turn(self):
        async def turn(server, ws, n):
            await server.send(ws, {"serverContent": {"turnComplete": True}})
            await server.send(ws, {"usageMetadata": {"promptTokenCount": n}})
        srv = self.server(on_turn=turn)
        s = self.session(srv)
        self.expect("ready")
        s.ask("1")
        self.expect("usage", 1)
        s.ask("2")
        self.expect("usage", 2)
        self.assertEqual([d["promptTokenCount"] for k, d in self.events if k == "usage"], [1, 2])


class Words(unittest.TestCase):
    def test_explain(self):
        for status, said, code, again in ((1006, "", "network", True), (0, "", "network", True), (503, "", "server", True),
                                          (429, "", "quota", False), (404, "", "model", False), (401, "", "key", False),
                                          (1008, "policy", "refused", False), (1007, "bad argument", "request", False)):
            e = ls.explain(status, said)
            self.assertEqual((e.code, e.again), (code, again), (status, said))
            self.assertTrue(e.text)

    def test_only_a_proxy_that_works(self):
        from unittest import mock
        with mock.patch("urllib.request.proxy_bypass", return_value=False):
            for found, want in (({"https": "http://127.0.0.1:7890"}, "http://127.0.0.1:7890"), ({"all": "socks5://127.0.0.1:1"}, None), ({}, None)):
                with mock.patch("urllib.request.getproxies", return_value=found):
                    self.assertEqual(ls.system_proxy(ls.LIVE_URL), want)
                    self.assertIsNone(ls.system_proxy("ws://127.0.0.1:1/x"))


if __name__ == "__main__":
    unittest.main()
