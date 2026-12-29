import base64
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import agy_session
from brain.agy_session import AgySession, Unsupported, _Process

# Stands in for agy: knows one model, "good", which has no efforts but "low".
FAKE = r'''
import json, os, re, sys
a = sys.argv[1:]
def opt(n): return a[a.index(n) + 1] if n in a else ""
def out(**e): print(json.dumps(e), flush=True)
def fail(m): out(event="result", result={"status": "ERROR", "error": m}); sys.exit(1)
model, effort = opt("--model"), opt("--effort")
TALK = "00000000-1111-2222-3333-444444444444"
if model == "ancient": sys.exit("flag provided but not defined: -input-format")
if model == "gone": fail("invalid model selection: gone is not recognized as a known model")
if model == "plain" and effort: fail("invalid model selection: --effort is not supported")
out(event="init", conversation_id=TALK, init={})
line = sys.stdin.readline()
if not line: sys.exit(0)
text = json.loads(line)["message"]["content"]
if "HANG" in text: import time; time.sleep(30)
if "STUCK" in text:
    try: open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "stuck"), "x").close()
    except FileExistsError: pass
    else: import time; time.sleep(30)
if "QUOTA" in text: fail("quota exceeded")
if "SLOWLY" in text:
    import time
    for i in range(8): time.sleep(0.5); out(event="step_update", step_update={"step_index": i, "state": "ACTIVE"})
if "ImagePaths" in text:
    def step(i, state): out(event="step_update", step_update={"step_index": i, "state": state, "step_type": "tool", "tool_name": "generate_image"})
    source = re.search(r"ImagePaths: (\S+)", text).group(1)
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "brain", TALK)
    os.makedirs(folder)
    step(3, "ACTIVE")
    if "REFUSE" in text: step(3, "ERROR"); step(5, "ACTIVE"); import time; time.sleep(30)
    with open(os.path.join(folder, "edited_1.jpg"), "wb") as f: f.write(open(source, "rb").read() + b"+" + str(sorted(os.listdir("."))).encode())
    step(3, "DONE")
    import time; time.sleep(30)
m = re.search(r"@(\S+\.jpg)", text)
seen = open(m.group(1), "rb").read().decode() if m else "-"
out(event="result", result={"status": "SUCCESS", "response": "|".join([str(os.getpid()), model, effort, seen]) + "\n"})
'''


class Session(AgySession):
    def __init__(self, script):
        super().__init__(root=os.path.dirname(script))
        self.script, self.starts, self.agents = script, [], []

    def _start(self, agy, choice, agent="hagemi", folder=""):
        self.starts.append(choice)
        self.agents.append(agent)
        args = [x for n, v in zip(("--model", "--effort"), choice) if v for x in (n, v)]
        return _Process([sys.executable, self.script] + args, folder or self._dir())


class Ask(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)     # a process may still be leaving it
        self.addCleanup(d.cleanup)
        path = os.path.join(d.name, "fake.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(FAKE)
        self.s = Session(path)
        self.addCleanup(self.s.close)

    def ask(self, model="good", prompt="喵", **k):
        return self.s.ask("agy", model, prompt, **k).split("|")

    def test_effort(self):
        self.assertEqual(self.ask(quick=True)[1:3], ["good", "low"])
        self.assertEqual(self.ask()[1:3], ["good", ""])
        self.assertEqual(self.ask("good-high", quick=True)[1:3], ["good-high", ""])

    def test_picture_is_read_then_removed(self):
        self.assertEqual(self.ask(image_b64=base64.b64encode(b"pixels").decode())[3], "pixels")
        self.assertFalse([f for f in os.listdir(self.s._dir()) if f.endswith(".jpg")])

    def test_unknown_model_or_effort_is_settled_once(self):
        self.assertEqual(self.ask("plain", quick=True)[1:3], ["plain", ""])
        self.assertEqual(self.ask("gone", quick=True)[1:3], ["", "low"])
        self.assertEqual([self.s.replaced(m) for m in ("plain", "gone")], [False, True])
        n = len(self.s.starts)
        self.ask("plain", quick=True)
        self.ask("gone", quick=True)
        self.assertEqual(len(self.s.starts), n + 2)

    def wait_warm(self):
        end = time.time() + 5
        while not self.s._warm and time.time() < end:
            time.sleep(0.01)
        return self.s._warm[1]

    def test_warm_process_answers_once(self):
        self.s.warm("agy", "good")
        pid = str(self.wait_warm().p.pid)
        self.s.warm("agy", "good")
        time.sleep(0.1)
        self.assertEqual(len(self.s.starts), 1)
        first = self.ask(quick=True)[0]
        self.assertEqual(len(self.s.starts), 1)
        self.assertNotEqual(self.ask(quick=True)[0], first)
        if sys.prefix == sys.base_prefix:           # a venv's python starts another one
            self.assertEqual(first, pid)

    def test_warm_process_ends(self):
        old, agy_session.WARM_SECONDS = agy_session.WARM_SECONDS, 0.3
        self.addCleanup(setattr, agy_session, "WARM_SECONDS", old)
        self.s.warm("agy", "good")
        proc = self.wait_warm()
        proc.p.wait(5)
        self.assertIsNone(self.s._warm)

    def test_failures(self):
        with self.assertRaises(Unsupported):
            self.ask("ancient")
        with self.assertRaisesRegex(RuntimeError, "quota"):
            self.ask(prompt="QUOTA")
        t = time.time()
        with self.assertRaises(TimeoutError):
            self.ask(prompt="HANG", timeout=1)
        self.assertLess(time.time() - t, 3)

    def test_stuck_answer_is_asked_once_more(self):
        self.s.logger = mock.Mock()
        with mock.patch.object(agy_session, "STALL_SECONDS", 1.5):
            picture = base64.b64encode(b"pixels").decode()
            self.assertEqual(self.ask(prompt="STUCK", quick=True, timeout=15, image_b64=picture)[3], "pixels")
            self.assertEqual(len(self.s.starts), 2)
            self.s.logger.warning.assert_called_once()

            t = time.time()
            with self.assertRaisesRegex(TimeoutError, " 3 "):       # only once, and never past the timeout
                self.ask(prompt="HANG", quick=True, timeout=3)
            self.assertLess(time.time() - t, 5)
            self.assertEqual(len(self.s.starts), 4)

    def test_slow_is_not_stuck(self):
        with mock.patch.object(agy_session, "STALL_SECONDS", 3):          # longer than that in all, but there is always something
            self.ask(prompt="SLOWLY", quick=True, timeout=15)
        self.assertEqual(len(self.s.starts), 1)

    def test_nobody_waits(self):
        t = time.time()
        with mock.patch.object(agy_session, "STALL_SECONDS", 3), self.assertRaises(agy_session.NotWanted):
            self.ask(prompt="HANG", quick=True, timeout=15, wanted=lambda: time.time() - t < 0.5)
        self.assertLess(time.time() - t, 2)
        self.assertEqual(len(self.s.starts), 1)

    def test_a_second_try_leaves_the_warm_one_alone(self):
        with mock.patch.object(agy_session, "STALL_SECONDS", 1.5), mock.patch.object(self.s, "_take", side_effect=lambda key: self.s._start(*key)) as take:
            self.ask(prompt="STUCK", quick=True, timeout=15)
        take.assert_called_once()

    def test_editing_a_picture(self):
        root = os.path.dirname(self.s.script)
        with mock.patch.object(agy_session, "TALKS", os.path.join(root, "brain")), mock.patch.object(agy_session.subprocess, "Popen", wraps=agy_session.subprocess.Popen) as run:
            made = self.s.edit_picture("agy-that-is-not-there", "good", b"pixels", "加滤镜")
            self.assertEqual(made, b"pixels+['.agents', 'picture.jpg']")        # nothing else was in its folder
            self.assertEqual(self.s.agents, [agy_session.PAINTER])
            self.assertEqual(run.call_args.args[0][1:], ["conversations", "clean", "--yes", "00000000-1111-2222-3333-444444444444"])
            self.assertEqual([f for f in os.listdir(root) if f.startswith("hagemi_edit")] + os.listdir(os.path.join(root, "brain")), [])
            t = time.time()
            with self.assertRaises(RuntimeError):           # a second try of agy's own is not paid for
                self.s.edit_picture("agy-that-is-not-there", "good", b"pixels", "REFUSE")
            self.assertLess(time.time() - t, 15)
        self.assertEqual([f for f in os.listdir(root) if f.startswith("hagemi_edit")] + os.listdir(os.path.join(root, "brain")), [])
        self.assertEqual(self.s._talk_dir("..\\.."), "")

    def test_the_painter_may_only_paint(self):
        head = agy_session.PAINT_AGENT.split("---")[1]
        self.assertEqual([x.strip() for x in head.split("tools:")[1].split("\n") if x.strip()], ["- generate_image"])
        self.assertIn("excludeDefaultComponents: true", head)

    def test_long_thinking_is_not_cut_short(self):
        with mock.patch.object(agy_session, "STALL_SECONDS", 0.3):
            for model, quick in (("good", False), ("good-high", True)):
                self.s.starts.clear()
                with self.assertRaises(TimeoutError):
                    self.ask(model, "HANG", quick=quick, timeout=1)
                self.assertEqual(len(self.s.starts), 1)

    def test_agent_may_only_read(self):
        with open(os.path.join(self.s._dir(), ".agents", "agents", "hagemi.md"), encoding="utf-8") as f:
            head = f.read().split("---")[1]
        self.assertEqual([x.strip() for x in head.split("tools:")[1].split("\n") if x.strip()], ["- read_file"])
        self.assertIn("excludeDefaultComponents: true", head)


class Models(unittest.TestCase):
    OUT = ("Fetching available models...\r\ngemini-9-x-high\tGemini X (High)\r\ngemini-9-x-low\tGemini X (Low)\r\n"
           "orchestrator\tOrchestrator\r\nsolo-high\tSolo (High)\r\n")

    def test_parse(self):
        self.assertEqual(agy_session.parse_models(self.OUT),
                         ["gemini-9-x", "gemini-9-x-high", "gemini-9-x-low", "orchestrator", "solo-high"])
        self.assertEqual(agy_session.parse_models("Please sign in first.\n"), [])

    def test_list(self):
        def ran(code, out, err=""):
            return mock.patch.object(agy_session.subprocess, "run", return_value=mock.Mock(
                returncode=code, stdout=out, stderr=err))
        with ran(0, self.OUT) as run:
            self.assertIn("orchestrator", agy_session.list_models("agy"))
            self.assertEqual(run.call_args[0][0], ["agy", "models"])
        with ran(1, "", "error: not signed in"), self.assertRaisesRegex(RuntimeError, "not signed in"):
            agy_session.list_models("agy")
        with ran(0, ""), self.assertRaises(RuntimeError):
            agy_session.list_models("agy")


if __name__ == "__main__":
    unittest.main()
