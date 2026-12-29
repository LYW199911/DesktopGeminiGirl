import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from perception import agent_watch as aw
from perception.agent_watch import ANTIGRAVITY, ASK, CLAUDE, CODEX, DONE, STOP, WORK, AgentWatch

NOW = datetime(2026, 3, 4, 10, 0).timestamp()


def aw_write(path):
    with open(path, "wb") as f:
        f.write(b"no database")


def stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


def user(t, text="做这个", **more):
    return {"type": "user", "timestamp": stamp(t), "message": {"role": "user", "content": text}, **more}


def claude(t, stop="tool_use", tool=None, **more):
    parts = [{"type": "tool_use", "name": tool, "input": {}}] if tool else [{"type": "text", "text": "…"}]
    return {"type": "assistant", "timestamp": stamp(t), "message": {"role": "assistant", "stop_reason": stop, "content": parts}, **more}


def codex(t, kind):
    return {"type": "event_msg", "timestamp": stamp(t), "payload": {"type": kind}}


class States(unittest.TestCase):
    def test_claude_code(self):
        for want, d in ((WORK, user(0)), (WORK, claude(0, tool="Bash")), (DONE, claude(0, "end_turn")), (ASK, claude(0, tool="AskUserQuestion")),
                        (STOP, user(0, [{"type": "text", "text": "[Request interrupted by user]"}])), (STOP, claude(0, "end_turn", isApiErrorMessage=True)),
                        (WORK, user(0, [{"type": "tool_result", "content": "[Request interrupted"}])),
                        (None, user(0, "<command-name>/clear</command-name>")), (None, user(0, isMeta=True)), (None, claude(0, "end_turn", isSidechain=True)),
                        (None, {"type": "system"}), (None, {"type": "user", "message": None}), (None, {})):
            self.assertEqual(aw.claude_state(d), want, d)

    def test_codex(self):
        for want, kind in ((WORK, "task_started"), (DONE, "task_complete"), (STOP, "turn_aborted"), (None, "token_count")):
            self.assertEqual(aw.codex_state(codex(0, kind)), want)
        self.assertIsNone(aw.codex_state({"type": "response_item", "payload": []}))


class Home(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(tmp.name, "c"), "CODEX_HOME": os.path.join(tmp.name, "x")})
        p.start()
        self.addCleanup(p.stop)
        self.home = os.path.join(tmp.name, "g h#1")              # (a path that an address must have quoted)
        p = mock.patch.object(aw, "_gemini_home", lambda: self.home)
        p.start()
        self.addCleanup(p.stop)
        self.a = os.path.join(tmp.name, "c", "projects", "p", "a.jsonl")
        self.x = os.path.join(tmp.name, "x", "sessions", "2026", "03", "04", "rollout-1.jsonl")
        self.w = AgentWatch()
        self.now = NOW

    def write(self, path, *lines, end="\n"):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(d) for d in lines) + end)
        os.utime(path, (self.now, self.now))

    def look(self, later=13.0):
        self.now += later
        self.w.look(self.now)
        return [(n.kind, n.who, round(n.seconds)) for n in self.w.news()]


class Watching(Home):
    def test_from_the_order_to_the_end(self):
        self.write(self.a, user(NOW))
        self.assertEqual(self.look(), [])
        self.assertEqual(self.w.working(), (CLAUDE,))
        self.write(self.a, claude(NOW + 60, tool="Bash"), user(NOW + 80, [{"type": "tool_result"}]))
        self.assertEqual(self.look(3), [])
        self.now = NOW + 130
        self.write(self.a, claude(NOW + 120, "end_turn"))
        self.assertEqual(self.look(3), [(DONE, CLAUDE, 120)])
        self.assertEqual(self.w.working(), ())
        self.assertEqual(self.look(), [])

    def test_what_was_over_before_is_no_news(self):
        self.write(self.a, user(NOW - 300), claude(NOW - 10, "end_turn"))
        self.assertEqual(self.look(), [])
        self.write(self.a, user(NOW + 10))
        self.look(3)
        self.write(self.a, claude(NOW + 15, tool="ExitPlanMode"))
        self.assertEqual(self.look(3), [(ASK, CLAUDE, 5)])
        self.write(self.a, user(NOW + 17, [{"type": "tool_result"}]), claude(NOW + 18, "end_turn"))
        self.assertEqual(self.look(3), [(DONE, CLAUDE, 8)])

    def test_half_a_line_waits_for_its_end(self):
        self.write(self.a, user(NOW))
        self.look()
        whole = json.dumps(claude(NOW + 14, "end_turn"))
        with open(self.a, "a") as f:
            f.write(whole[:40])
        self.assertEqual(self.look(3), [])
        with open(self.a, "a") as f:
            f.write(whole[40:] + "\n")
        self.assertEqual(self.look(3), [(DONE, CLAUDE, 14)])

    def test_two_at_once_and_an_interruption(self):
        self.write(self.a, user(NOW))
        self.write(self.x, {"type": "session_meta", "payload": {"source": "cli"}}, codex(NOW, "task_started"))
        self.look()
        self.assertEqual(self.w.working(), (CLAUDE, CODEX))
        self.write(self.x, codex(NOW + 14, "turn_aborted"))
        self.write(self.a, user(NOW + 14, [{"type": "text", "text": "[Request interrupted by user for tool use]"}]))
        self.assertEqual(self.look(3), [])
        self.assertEqual(self.w.working(), ())

    def test_a_helper_of_codex_is_not_told_about(self):
        self.write(self.x, {"type": "session_meta", "payload": {"source": {"subagent": "review"}}}, codex(NOW, "task_started"))
        self.look()
        self.assertEqual(self.w.working(), ())

    def test_closed_in_the_middle(self):
        self.write(self.a, user(NOW))
        self.look()
        self.look(aw.FRESH + 60)
        self.assertEqual(self.w.working(), (CLAUDE,))          # a command that takes long
        self.look(aw.SILENT)
        self.assertEqual(self.w.working(), ())

    def test_a_long_record_and_rubbish(self):
        with mock.patch.object(aw, "TAIL", 400):
            self.write(self.a, *[user(NOW)] * 50)
            self.look()
        self.assertEqual(self.w.working(), (CLAUDE,))
        with open(self.a, "ab") as f:
            f.write(b"\xff\xfe{\n[1]\n\n3\n")
        self.assertEqual(self.look(3), [])
        os.remove(self.a)
        self.assertEqual(self.look(3), [])

    def antigravity(self, key, status, at, asked=NOW, waits=0, folder="antigravity-cli", source="", agent="", depth=0):
        path = os.path.join(self.home, folder, "conversation_summaries.db")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        text = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S.1234567+00:00")
        db = sqlite3.connect(path)
        db.execute("create table if not exists conversation_summaries (conversation_id text primary key, status, not_fully_idle, "
                   "has_waiting_steps, killed, last_modified_time, last_user_input_time, source, agent_name, nesting_depth)")
        db.execute("replace into conversation_summaries values (?,?,?,?,0,?,?,?,?,?)",
                   (key, f"CASCADE_RUN_STATUS_{status}", status == "RUNNING", waits, text(at), text(asked), source, agent, depth))
        db.commit()
        db.close()

    def test_antigravity(self):
        for folder in ("antigravity", "antigravity-cli"):
            self.antigravity(folder, "IDLE", NOW - 50, folder=folder)
            self.assertEqual(self.look(3), [])
            self.assertEqual(self.w.working(), ())
            asked = self.now
            self.antigravity(folder, "RUNNING", asked + 1, asked, folder=folder)
            self.assertEqual(self.look(3), [])
            self.assertEqual(self.w.working(), (ANTIGRAVITY,))
            self.antigravity(folder, "RUNNING", asked + 20, asked, 1, folder=folder)
            self.assertEqual(self.look(20), [(ASK, ANTIGRAVITY, 20)])
            self.assertEqual(self.w.working(), ())
            self.antigravity(folder, "RUNNING", asked + 30, asked, folder=folder)
            self.look(10)
            self.antigravity(folder, "IDLE", asked + 90, asked, folder=folder)
            self.assertEqual(self.look(60), [(DONE, ANTIGRAVITY, 90)])
            self.assertEqual(self.look(), [])

    def test_what_of_antigravity_is_not_told_about(self):
        self.antigravity("her own lines", "RUNNING", NOW, agent="hagemi")
        self.antigravity("a helper", "RUNNING", NOW, depth=1)
        self.antigravity("the copy", "RUNNING", NOW, folder="antigravity", source="CORTEX_TRAJECTORY_SOURCE_CLI")
        self.look()
        self.assertEqual(self.w.working(), ())
        self.antigravity("killed", "RUNNING", NOW)
        self.look()
        self.assertEqual(self.w.working(), (ANTIGRAVITY,))
        self.look(11 * 60)
        self.assertEqual(self.w.working(), ())

    def test_antigravity_of_another_version(self):
        path = os.path.join(self.home, "antigravity", "conversation_summaries.db")
        os.makedirs(os.path.dirname(path))
        for make in (lambda: aw_write(path), lambda: (os.remove(path), sqlite3.connect(path).close())):
            make()
            self.assertEqual(self.look(), [])

    def test_nobody_there(self):
        self.assertEqual(self.look(), [])


class Words(Home):
    """What it is about, only if the user wants to be told."""

    def said(self, *lines, path=None, words=True):
        path = path or self.a
        self.w.words = words
        first = user(NOW) if path == self.a else codex(NOW, "task_started")
        self.write(path, first)
        self.w.look(self.now)
        self.now += 13
        self.write(path, *lines)
        self.w.look(self.now)
        return [n.text for n in self.w.news()]

    @staticmethod
    def tool(name, given):
        d = claude(NOW + 5, tool=name)
        d["message"]["content"][0]["input"] = given
        return d

    @staticmethod
    def answer(text):
        d = claude(NOW + 9, "end_turn")
        d["message"]["content"][0]["text"] = text
        return d

    STEPS = {"items": [{"content": "看代码", "status": "in_progress"}, {"content": "改代码", "status": "pending"}, {"content": "测试", "status": "pending"}]}

    def test_a_question_with_its_choices(self):
        asked = {"questions": [{"question": "推到哪个分支？", "options": [{"label": "dev"}, {"label": "main"}]}]}
        self.assertEqual(self.said({"type": "custom-title", "customTitle": "修坐姿"}, self.tool("mcp__x__update_plan", self.STEPS),
                                   self.tool("mcp__x__update_plan", {"advance": True}), self.tool("AskUserQuestion", asked)),
                         ["任务：修坐姿\n进度：第 2/3 步「改代码」\n要你做：回答「推到哪个分支？」\n可选：dev / main"])

    def test_the_end_with_a_question(self):
        thinking = claude(NOW + 8, "end_turn")
        thinking["message"]["content"] = [{"type": "thinking", "thinking": ""}]
        todo = {"todos": [{"content": "a", "status": "completed"}, {"content": "b", "status": "in_progress"}]}
        self.assertEqual(self.said(self.tool("TodoWrite", todo), thinking, self.answer("**改好了**，见 [a.py](a.py)。还有别的。\n\n```\nx?\n```\n要我提交吗？")),
                         ["进度：2 步都做完了\n结果：改好了，见 a.py。\n要你做：回答「要我提交吗？」"])

    def test_steps_left_and_no_question(self):
        self.assertEqual(self.said(self.tool("update_plan", self.STEPS), self.answer("先到这里。")),
                         ["结果：先到这里。"])          # (steps not ticked: forgotten or left, that cannot be told)

    def test_a_new_order_forgets_the_old_plan(self):
        self.assertEqual(self.said(self.tool("update_plan", self.STEPS), user(NOW + 6, "另一件事"), self.answer("好了。")), ["结果：好了。"])

    def test_codex(self):
        call = {"type": "response_item", "timestamp": stamp(NOW + 3), "payload": {"type": "function_call", "name": "update_plan", "arguments": json.dumps(
            {"plan": [{"step": "a", "status": "completed"}, {"step": "b", "status": "completed"}]})}}
        end = codex(NOW + 9, "task_complete")
        end["payload"]["last_agent_message"] = "Fixed the bug in v1.2. All good.\nShall I commit it?"
        self.assertEqual(self.said(call, end, path=self.x), ["进度：2 步都做完了\n结果：Fixed the bug in v1.2.\n要你做：回答「Shall I commit it?」"])

    def test_keys_are_left_out_and_long_words_cut(self):
        key = "sk-" + "a1" * 12
        [text] = self.said(self.answer(f"用 {key} 试过了，" + "很长" * 80))
        self.assertNotIn("a1a1", text)
        self.assertLess(len(text), 90)

    def test_not_asked_for_nothing_is_kept(self):
        self.assertEqual(self.said({"type": "custom-title", "customTitle": "修坐姿"}, self.answer("好了。要提交吗？"), words=False), [""])


if __name__ == "__main__":
    unittest.main()
