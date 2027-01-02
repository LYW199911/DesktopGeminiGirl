"""Persistent zero-key `agy acp` hot-session desktop control brain (Skye-grade accuracy & speed).

Ported from Skye's `acp.rs` & `parser.rs` architecture:
- Spawns a persistent hidden `agy acp` JSON-RPC 2.0 child process (`CREATE_NO_WINDOW`).
- Keeps session warm across turns with `session/set_model` (`gemini-4-hydrogen-low` default) and
  rotates via `session/close` + `session/new` every 8 visual turns (~31ms) so context stays lean.
- Accepts both text commands and inline `audio/wav` (eliminating separate ASR latency).
- Pairs Windows UIA + Set-of-Mark (`[1][2][3]`) badges for pixel-exact `som_id` center clicks.
- Streams natural Chinese reply chunks while executing `<skydive_plan>` batches and re-grounding
  on fresh UIA + SoM screenshots when `continue_after: true`.
"""
from __future__ import annotations

import base64
import json
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import webbrowser
from typing import Callable, Dict, List, Optional, Tuple

from brain.full_control import (
    _ACTION_CN,
    _to_px,
    back_to_window,
    check_action_safety,
    clean_display_text,
    focus_window,
    launch_app,
    list_open_windows,
    may_not_read,
    window_for_model,
    open_web_page,
    stop_message,
    try_fast_local_action,
    try_focus_running_window,
)
from lang import tr
from perception.screen_capture import capture_screen_jpeg, last_capture_region
from perception.smooth_input import (
    HumanStopGuard,
    click_at,
    drag_to,
    long_press_at,
    press_hotkey,
    scroll_at,
    type_unicode,
)
from perception.uia_som import (
    UiElement,
    extract_foreground_elements,
    format_elements_manifest,
    lookup_som_center,
    render_som_jpeg,
)
from perception.window_tracker import get_foreground_window_info

DEFAULT_ACP_MODEL = "gemini-4-hydrogen-low"
VISUAL_TURNS_ROTATION_THRESHOLD = 8
MAX_ROUNDS = 8              # screenshots for one command
MAX_WARM_FAILS = 3          # then the regular way is used until the microphone is switched on again
CANCEL_GRACE = 1.0          # s for agy to end an answer she was stopped in
PLAN_OPEN_TAG = "<skydive_plan>"
PLAN_CLOSE_TAG = "</skydive_plan>"

ACP_SYSTEM_INSTRUCTION = """你是桌面宠物哈Gemi的「实时桌面操控接线员」（搭载 Skye UIA+SoM 精准定位引擎）。
铁律：极度简短自然（1 句 3~16 字中文短话），不要客服腔，不要在口语里夹 JSON；桌面任务不要调用你内置的文件/Shell工具，统一用 <skydive_plan> 直接控制键鼠软件。
静音或没听清时，严禁看屏猜测或输出 <skydive_plan>，只回复“没听清，再说一遍喵？”。
**先分清是提问还是指令**：主人只是提问、确认或聊天时（如“这是什么网站”“你现在用的是什么模型”），只用 1~2 句话直接回答，绝不输出 <skydive_plan>，也不要去点屏幕找答案；“能帮我打开……吗”这种请你动手的才算指令。答不上来就直说不知道。
语音转写纠偏：遇到同音字或模糊词（如“自顶→置顶”、人名/软件名），结合前台窗口与控件列表直接纠偏理解。

极速精准执行原则：
1. **能一步合并绝不拆多轮**：同一页面可见目标时把「点击 + 输入(+回车)」合并进同一个 `actions`；只有点开新页面/弹窗后还需要后续步骤时才设 `"continue_after": true`（纯开网页或提交搜索后必须 `false`）。
   - **优先用 `som_id`**：控件列表里有的按钮/输入框/标签页，直接用 `{"action":"click","som_id":3}` 精准命中正中心！
   - 控件列表里没有的目标（如视频画面、弹幕输入框内部、游戏/画布区域），再看图用 `"norm": true` 的 `0~1000` 相对坐标 `{"action":"click","at":[500,300]}`。
   - 严禁盲目按 `F5`/`Ctrl+R` 刷新正在加载的页面；页内搜索严禁用 `Ctrl+L` 输进浏览器地址栏。
2. **标准动作 JSON**：
   - 点击：`{"action":"click","som_id":3}` 或 `{"action":"click","at":[500,300]}`（可选 `"double":true` / `"button":"right"`）
   - 长按（如 B 站一键三连）：`{"action":"long_press","som_id":5,"seconds":3.0}` 或 `{"action":"long_press","at":[250,720],"seconds":3.0}`
   - 输入：`{"action":"type_text","text":"你好","press_enter":true}`
   - 滚屏：`{"action":"scroll","delta_x":0,"delta_y":-6}`（负下正上，建议 -4 ~ -10）
   - 快捷键：`{"action":"hotkey","keys":["ctrl","w"]}`（最小化 `["WindowMinimize"]`、最大化 `["WindowMaximize"]`、关闭 `["alt","f4"]`、桌面 `["win","d"]`、取消弹窗 `["esc"]`）
   - 切窗口：`{"action":"focus_window","title_contains":"微信"}`（「回到/切到某软件」一律用它，名字照「已打开的窗口」里写的填；不要去点任务栏图标。列表里没有才用 launch_app）
   - 开软件：`{"action":"launch_app","name":"chrome"}`
   - 开全新网页：`{"action":"open_url","url":"https://www.bilibili.com"}`（当前页已在该站点内时严禁新开标签页）
   - 媒体控制：`{"action":"media_control","command":"play_pause"}`（`play_pause`/`next`/`previous`/`volume_up`/`volume_down`/`mute`）
   - 拖拽：`{"action":"drag","from":[300,400],"to":[600,400]}`
   - 等待：`{"action":"wait","ms":500}`
3. 安全红线：普通发消息、关闭标签页、打开软件、保存一律 `"risk_hint":"safe"` 直接执行；仅涉及付款转账、关机重启、全部删除时口头确认，不输出动作。
4. 输出格式（先说 1 句短话，再另起一行输出 `<skydive_plan>`；语音 turn 可附 `"heard":"用户原话"`）：
这就点开。
<skydive_plan>
{"action_batch":{"intent":"点开第一个视频","risk_hint":"safe","norm":true,"actions":[{"action":"click","som_id":12}],"continue_after":false}}
</skydive_plan>"""


def discover_agy_binary(custom_path: str = "") -> Optional[str]:
    """Find local `agy` executable across custom path, env, PATH, and standard Windows install dirs."""
    candidates: List[str] = []
    for raw in (custom_path, os.environ.get("SKYDIVE_AGY_PATH", "")):
        p = (raw or "").strip().strip('"')
        if p:
            if os.path.isfile(p):
                return p
            if os.path.isdir(p):
                candidates.append(p)
    which = shutil.which("agy")
    if which and os.path.isfile(which):
        return which
    local = os.environ.get("LOCALAPPDATA", "")
    profile = os.environ.get("USERPROFILE", "")
    appdata = os.environ.get("APPDATA", "")
    for d in (
        os.path.join(local, "agy", "bin"),
        os.path.join(profile, ".local", "bin"),
        os.path.join(local, "Programs", "antigravity", "bin"),
        os.path.join(appdata, "npm"),
    ):
        if d:
            candidates.append(d)
    for d in candidates:
        for name in ("agy.exe", "agy.cmd", "agy.bat", "agy"):
            full = os.path.join(d, name)
            if os.path.isfile(full):
                return full
    return None


def pcm16_to_wav_bytes(pcm: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    """Wrap raw 16-bit mono PCM bytes with a standard 44-byte RIFF/WAVE header."""
    data_len = len(pcm)
    byte_rate = sample_rate * channels * 2
    block_align = channels * 2
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_len,
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        16,
        b"data",
        data_len,
    )
    return header + pcm


class StreamingReplyFilter:
    """Emits clean natural-language chunks while suppressing `<skydive_plan>` or raw JSON."""

    def __init__(self):
        self.pending = ""
        self.suppressing = False
        self.started_content = False

    def push(self, chunk: str) -> Optional[str]:
        if self.suppressing or not chunk:
            return None
        self.pending += chunk
        if not self.started_content:
            stripped = self.pending.lstrip()
            if not stripped:
                return None
            if stripped.startswith("{") or stripped.startswith("```"):
                self.suppressing = True
                self.pending = ""
                return None
            self.started_content = True

        for marker in (PLAN_OPEN_TAG, "```json", "```skydive", "```"):
            idx = self.pending.find(marker)
            if idx != -1:
                emit = self.pending[:idx].rstrip()
                self.suppressing = True
                self.pending = ""
                return emit or None

        # Hold back trailing '<' prefix that might become '<skydive_plan>'
        hold = 0
        for k in range(min(len(self.pending), len(PLAN_OPEN_TAG) - 1), 0, -1):
            if PLAN_OPEN_TAG.startswith(self.pending[-k:]):
                hold = k
                break
        if hold:
            emit = self.pending[:-hold]
            self.pending = self.pending[-hold:]
            return emit or None
        emit = self.pending
        self.pending = ""
        return emit or None

    def flush(self) -> Optional[str]:
        if self.suppressing or not self.pending:
            self.pending = ""
            return None
        emit = self.pending.strip()
        self.pending = ""
        return emit or None


def _extract_json_obj(text: str) -> Optional[dict]:
    s = (text or "").strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        a, b = s.find("{"), s.rfind("}")
        if a != -1 and b > a:
            try:
                obj = json.loads(s[a : b + 1])
                return obj if isinstance(obj, dict) else None
            except ValueError:
                return None
    return None


def parse_skydive_plan(full_text: str) -> dict:
    """Parse `<skydive_plan>...</skydive_plan>` or fenced JSON + natural spoken reply."""
    text = (full_text or "").strip()
    if not text:
        return {"reply": "", "heard": None, "action_batch": None}

    prose = ""
    raw_json = ""
    idx_open = text.find(PLAN_OPEN_TAG)
    if idx_open != -1:
        prose = text[:idx_open].strip()
        rest = text[idx_open + len(PLAN_OPEN_TAG) :]
        idx_close = rest.find(PLAN_CLOSE_TAG)
        raw_json = rest[:idx_close].strip() if idx_close != -1 else rest.strip()
    else:
        for fence in ("```json", "```skydive", "```"):
            fidx = text.find(fence)
            if fidx != -1:
                prose = text[:fidx].strip()
                rest = text[fidx + len(fence) :]
                eidx = rest.find("```")
                raw_json = rest[:eidx].strip() if eidx != -1 else rest.strip()
                break
        if not raw_json and text.startswith("{"):
            raw_json = text

    obj = _extract_json_obj(raw_json) if raw_json else None
    if not obj:
        return {
            "reply": clean_display_text(prose or text, fallback=""),
            "heard": None,
            "action_batch": None,
        }

    heard = str(obj.get("heard") or "").strip() or None
    reply = prose or clean_display_text(str(obj.get("reply") or ""), fallback="")
    batch = obj.get("action_batch")
    if not isinstance(batch, dict):
        if isinstance(obj.get("actions"), list) or obj.get("action"):
            batch = obj
        else:
            batch = None
    if isinstance(batch, dict) and batch.get("action") and not isinstance(batch.get("actions"), list):
        batch = {"actions": [batch], "intent": batch.get("label", ""), "norm": batch.get("norm", True)}
    if isinstance(batch, dict) and not heard and batch.get("heard"):
        heard = str(batch.get("heard") or "").strip() or None

    return {"reply": reply, "heard": heard, "action_batch": batch}


class _TurnCancelled(Exception):
    """Stopped while the model was thinking."""


class AcpControlSession:
    """Persistent `agy acp` JSON-RPC 2.0 hot-session controller with UIA + SoM."""

    def __init__(
        self,
        agy_path: str,
        model: str = DEFAULT_ACP_MODEL,
        cwd: Optional[str] = None,
        blocklist_fn: Optional[Callable[[], list]] = None,
        on_status: Optional[Callable[[str, bool], None]] = None,
        on_transcript: Optional[Callable[[str], None]] = None,
        on_highlight: Optional[Callable[[int, int, int, int, str], None]] = None,
        on_arrow: Optional[Callable[[int, int, int, int, str], None]] = None,
        on_trail: Optional[Callable[[int, int], None]] = None,
        on_clear: Optional[Callable[[], None]] = None,
        logger=None,
        memory_fn: Optional[Callable[[], str]] = None,
    ):
        self.memory_fn = memory_fn or (lambda: "")
        self._memory_sent = ""
        self.agy_path = agy_path
        self.model = model or DEFAULT_ACP_MODEL
        self.cwd = cwd or os.getcwd()
        self.blocklist_fn = blocklist_fn or (lambda: [])
        self.on_status = on_status or (lambda m, r: None)
        self.on_transcript = on_transcript or (lambda t: None)
        self.on_highlight = on_highlight or (lambda x, y, w, h, l: None)
        self.on_arrow = on_arrow or (lambda x1, y1, x2, y2, l: None)
        self.on_trail = on_trail
        self.on_clear = on_clear or (lambda: None)
        self.logger = logger

        self._proc: Optional[subprocess.Popen] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._rpc_lock = threading.Lock()
        self._state_lock = threading.RLock()    # process, session, epoch: held for moments only
        self._outbox: queue.Queue = queue.Queue()
        self._epoch = 0                         # goes up with every stop()
        self._warming = False
        self._warm_fails = 0
        self._missed = ""                       # what a batch could not find; the model is asked again
        self._blocked = False
        self._turn_lock = threading.Lock()
        self._pending: Dict[int, queue.Queue] = {}
        self._next_id = 1
        self._session_id: Optional[str] = None
        self._system_sent = False
        self._visual_turns = 0
        self._ready = False
        self._stopped = False
        self._running = False
        self._guard = HumanStopGuard(tolerance_px=38)
        self._recent_urls: Dict[str, float] = {}

        self._active_chunks: List[str] = []
        self._active_filter: Optional[StreamingReplyFilter] = None
        self._active_lock = threading.Lock()

    @property
    def is_ready(self) -> bool:
        proc = self._proc
        return bool(self._ready and proc is not None and proc.poll() is None and not self._stopped)

    @property
    def warming(self) -> bool:
        return self._warming and not self._stopped

    @property
    def running(self) -> bool:
        return self._running

    def _log(self, msg: str, level: str = "info"):
        if self.logger is None:
            return
        fn = getattr(self.logger, level, None) or getattr(self.logger, "info", None)
        if callable(fn):
            try:
                fn(f"[全程操控·ACP] {msg}")
            except Exception:
                pass

    def start(self) -> bool:
        if not self.agy_path or not os.path.isfile(self.agy_path):
            return False
        self._stopped = False
        self._warm_fails = 0
        self.ensure_warm()
        return True

    def ensure_warm(self):
        """Get the session ready in the background, also again after `agy` has gone; gives up after a few failures."""
        with self._state_lock:
            if self._stopped or self.is_ready or self._warming or self._warm_fails >= MAX_WARM_FAILS:
                return
            self._warming = True
        threading.Thread(target=self._warmup, name="AcpWarmup", daemon=True).start()

    # ---- the process ----
    def _spawn_process(self) -> bool:
        creationflags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
        cmd = [self.agy_path, "acp"]
        if sys.platform == "win32" and self.agy_path.lower().endswith((".cmd", ".bat")):
            cmd = ["cmd.exe", "/c", self.agy_path, "acp"]
        with self._state_lock:              # close() either sees this process or keeps it from starting
            if self._stopped:
                raise RuntimeError("acp closed")
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,      # (nobody reads it: a full pipe would stop agy for good)
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
            self._proc = proc
            self._outbox = outbox = queue.Queue()
            self._session_id = None
            self._system_sent = False
            self._visual_turns = 0
        self._reader_thread = threading.Thread(target=self._read_stdout, args=(proc, outbox), name="AcpStdoutReader", daemon=True)
        self._reader_thread.start()
        threading.Thread(target=self._write_stdin, args=(proc, outbox), name="AcpStdinWriter", daemon=True).start()
        return True

    @staticmethod
    def _write_stdin(proc, outbox: queue.Queue):
        """The only one who writes: lines never mix, and a hung `agy` blocks neither a turn nor the window."""
        try:
            while True:
                line = outbox.get()
                if line is None:
                    break
                proc.stdin.write(line + "\n")
                proc.stdin.flush()
        except (OSError, ValueError):
            pass
        finally:
            try:
                proc.stdin.close()
            except (OSError, ValueError):
                pass

    def _drop_process(self, only=None):
        """End `agy` and what it started. `only`: not if another one has taken its place."""
        with self._state_lock:
            proc = self._proc
            if proc is None or (only is not None and proc is not only):
                return
            self._proc = None
            self._ready = False
            self._session_id = None
            self._outbox.put(None)
        self._end_process(proc)

    @staticmethod
    def _end_process(proc):
        def reap():
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass

        try:
            if proc.poll() is not None:
                return
            if sys.platform == "win32":         # with its children: behind agy.cmd the real one is a child of cmd.exe
                subprocess.Popen(["taskkill", "/T", "/F", "/PID", str(int(proc.pid))], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
            else:
                proc.terminate()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        threading.Thread(target=reap, name="AcpReaper", daemon=True).start()

    def _read_stdout(self, proc, outbox: queue.Queue):
        try:
            for line in proc.stdout:
                try:
                    self._on_line(line, outbox)
                except Exception as exc:        # one odd line must not make her deaf to the rest
                    self._log(f"跳过无法处理的消息：{type(exc).__name__}", "warning")
        except (OSError, ValueError):
            pass
        finally:
            outbox.put(None)
            with self._state_lock:
                mine = self._proc is proc or self._proc is None
                if mine:                        # (it may still be ending: nobody is to write to it any more)
                    self._proc = None
                    self._ready = False
                    self._session_id = None
            self._end_process(proc)
            if mine:
                with self._rpc_lock:
                    waiting = list(self._pending.values())
                    self._pending.clear()
                for q in waiting:
                    q.put({"error": {"message": "acp_closed"}})
            try:
                proc.stdout.close()
            except (OSError, ValueError):
                pass

    def _on_line(self, line: str, outbox: queue.Queue):
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        method, rid = msg.get("method"), msg.get("id")
        if method and rid is not None:          # agy asks us: its ids have nothing to do with ours
            outbox.put(json.dumps({"jsonrpc": "2.0", "id": rid, **self._answer(str(method), msg.get("params"))}))
            return
        if rid is not None:
            with self._rpc_lock:
                q = self._pending.pop(rid, None) if isinstance(rid, int) else None
            if q is not None:
                q.put(msg)
            return
        if method != "session/update":
            return
        params = msg.get("params") or {}
        upd = params.get("update") or {}
        if upd.get("sessionUpdate") != "agent_message_chunk":
            return
        content = upd.get("content") or {}
        chunk = str(content.get("text") or "") if content.get("type") == "text" else ""
        if not chunk or params.get("sessionId") not in (None, self._session_id):    # (a session given up on)
            return
        with self._active_lock:
            if self._active_filter is None:     # late words of a turn that is over
                return
            self._active_chunks.append(chunk)
            said = self._active_filter.push(chunk)
        if said and not self._guard.triggered:
            self.on_status(said, True)

    @staticmethod
    def _answer(method: str, params) -> dict:
        """She only looks at the screen and says what to do: agy's own tools (files, commands) get no permission."""
        if method != "session/request_permission":
            return {"error": {"code": -32601, "message": "not supported"}}
        options = (params or {}).get("options") if isinstance(params, dict) else None
        for o in options if isinstance(options, list) else ():
            if isinstance(o, dict) and o.get("kind") == "reject_once":
                return {"result": {"outcome": {"outcome": "selected", "optionId": o.get("optionId")}}}
        return {"result": {"outcome": {"outcome": "cancelled"}}}

    def _rpc(self, method: str, params: dict, timeout: float = 45.0) -> dict:
        proc, outbox = self._proc, self._outbox
        if proc is None or proc.poll() is not None:
            raise RuntimeError("acp process not running")
        q: queue.Queue = queue.Queue()
        with self._rpc_lock:
            rid = self._next_id
            self._next_id += 1
            self._pending[rid] = q
        try:
            outbox.put(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}, ensure_ascii=False))
            until, asked = time.monotonic() + timeout, False
            while True:
                left = until - time.monotonic()
                if left <= 0:
                    raise _TurnCancelled() if asked else TimeoutError(f"acp timeout on {method}")
                try:
                    resp = q.get(timeout=min(0.1, left))
                    break
                except queue.Empty:
                    if proc.poll() is not None and q.empty():
                        raise RuntimeError("acp process ended")
                    if method == "session/prompt" and not asked and (self._stopped or self._guard.check()):
                        asked = True            # stopped while it thinks: a moment to end by itself, no more
                        self._notify("session/cancel", {"sessionId": params.get("sessionId")})
                        until = min(until, time.monotonic() + CANCEL_GRACE)
        finally:
            with self._rpc_lock:
                self._pending.pop(rid, None)
        if resp.get("error"):
            raise RuntimeError(str(resp["error"]))
        result = resp.get("result")
        return result if isinstance(result, dict) else {}

    def _notify(self, method: str, params: dict):
        proc, outbox = self._proc, self._outbox
        if proc is not None and proc.poll() is None:
            outbox.put(json.dumps({"jsonrpc": "2.0", "method": method, "params": params}, ensure_ascii=False))

    def _ensure_session(self) -> bool:
        if self.is_ready and self._session_id:
            if self._visual_turns < VISUAL_TURNS_ROTATION_THRESHOLD:
                return True
            try:
                self._rpc("session/close", {"sessionId": self._session_id}, timeout=3.0)
            except Exception:
                pass
            self._log("已热轮换新会话，保持上下文轻量")
        self._session_id = None
        self._system_sent = False
        self._visual_turns = 0
        try:
            if not self._proc or self._proc.poll() is not None:
                self._spawn_process()
                self._rpc("initialize", {"protocolVersion": 1, "clientCapabilities": {}}, timeout=15.0)
            session_id = None
            for attempt in range(3):
                res = self._rpc("session/new", {"cwd": self.cwd, "mcpServers": []}, timeout=15.0)
                sid = res.get("sessionId")
                models = res.get("models")
                models = models.get("availableModels") if isinstance(models, dict) else None
                if sid and (models or attempt == 2):
                    session_id = str(sid)
                    break
                time.sleep(0.25)
        except Exception:
            self._drop_process()                # half set up it is no use: the next try starts afresh
            raise
        if not session_id:
            self._ready = False
            return False
        for attempt in range(3):
            try:
                self._rpc("session/set_model", {"sessionId": session_id, "modelId": self.model}, timeout=8.0)
                break
            except Exception as exc:
                if attempt == 2:
                    self._log(f"没能切换到 {self.model}，用默认模型：{exc}", "warning")
                else:
                    time.sleep(0.25)
        with self._state_lock:
            if self._stopped or self._proc is None:
                return False
            self._session_id = session_id
            self._ready = True
        self._warm_fails = 0
        return True

    def _warmup(self):
        ok = False
        try:
            with self._turn_lock:
                ok = self._ensure_session()
                if ok:
                    self._log(f"热会话就绪 ({self.model})")
        except Exception as exc:
            if not self._stopped:
                self._log(f"预热失败：{exc}", "warning")
        finally:
            if not ok:
                self._warm_fails += 1
            self._warming = False

    def stop(self, reason: str = "manual"):
        with self._state_lock:
            self._epoch += 1                    # what was said before and still waits for its turn is off as well
            self._guard.triggered = True
            self._guard.reason = reason
            session_id = self._session_id
        if session_id and self._running:
            self._notify("session/cancel", {"sessionId": session_id})
        self.on_clear()

    def close(self):
        self._stopped = True
        self.stop("close")
        self._drop_process()

    def run_text(self, goal: str):
        goal = (goal or "").strip()
        if goal:
            threading.Thread(target=self._run_turn_loop, args=(goal, None, self._epoch), daemon=True).start()

    def run_voice_wav(self, wav_bytes: bytes):
        if wav_bytes:
            threading.Thread(target=self._run_turn_loop, args=(None, wav_bytes, self._epoch), daemon=True).start()

    def _fast_local(self, goal: str) -> bool:
        """Everyday commands that need no model (brain/full_control.py)."""
        fast = try_fast_local_action(goal)
        if fast is None:
            return False
        kind, info = fast[0], json.loads(fast[1])
        label = info.get("label", "")
        if kind == "hotkey":
            safe, why = check_action_safety({"action": "hotkey", "keys": info["keys"], "label": label},
                                            get_foreground_window_info(), self.blocklist_fn())
            if not safe:
                self._say_blocked(why)
                return True
            if not press_hotkey(info["keys"], guard=self._guard):
                self._say_stopped()
                return True
        elif kind == "app":
            if not launch_app(info["exe"]):
                raise OSError(tr("没能打开「{name}」", name=label))
        else:
            webbrowser.open(info["url"])
        self._log(f"本地极速命中：{label}")
        self.on_status(label, False)
        return True

    def _go_back_to(self, hwnd: int, title: str) -> bool:
        if not focus_window(hwnd):
            self._log("窗口没能切到前面，交给模型继续", "warning")
            return False
        self._log("已切换到主人说的窗口")
        self.on_status(tr("已切换到 {title}", title=title), False)
        self.on_clear()
        return True

    def _say_blocked(self, why: str):
        self._log(f"已拦截：{why}", "warning")
        self.on_status(tr("已拦截：{why}", why=tr(why)), False)
        self.on_clear()

    def _say_stopped(self):
        self._log(f"已停止（{self._guard.reason or 'failed'}）")
        self.on_status(stop_message(self._guard.reason) if self._guard.triggered else tr("这一步没有成功，已停止"), False)
        self.on_clear()

    def _run_turn_loop(self, user_text: Optional[str], wav_bytes: Optional[bytes], epoch: Optional[int] = None):
        with self._turn_lock:
            with self._state_lock:
                if self._stopped or (epoch is not None and epoch != self._epoch):
                    return                      # stopped while it waited
                self._guard.reset()
                self._running = True
            try:
                self._turn(user_text, wav_bytes)
            except _TurnCancelled:
                self._session_id = None         # it did not end in time: what it still says belongs to nobody
                self._ready = bool(self._proc)
                self._say_stopped()
            except Exception as exc:
                self._log(f"执行异常：{exc}", "warning")
                if isinstance(exc, TimeoutError):
                    self._drop_process()
                if self._guard.triggered:
                    self._say_stopped()
                else:
                    self.on_status(tr("执行出错：{exc}", exc=exc), False)
                    self.on_clear()
            finally:
                with self._active_lock:
                    self._active_filter = None
                self._running = False
                self._guard.expected = None
                self._guard.prev_expected = None

    def _turn(self, user_text: Optional[str], wav_bytes: Optional[bytes]):
        if user_text and self._fast_local(user_text):
            return
        if not self._ensure_session():
            self.on_status(tr("ACP 会话未就绪，请检查 agy 登录状态喵"), False)
            return
        last_click_rel: Optional[Tuple[float, float]] = None
        prompt_text = user_text
        audio_data = wav_bytes
        for rnd in range(MAX_ROUNDS):
            if self._stopped or self._guard.check():
                self._say_stopped()
                return

            win_info = get_foreground_window_info()
            safe, why = check_action_safety({"action": "observe"}, win_info, self.blocklist_fn())
            if not safe:                        # neither its picture nor the names of its controls leave the computer
                self._say_blocked(why)
                return
            cap = capture_screen_jpeg(max_width=1280, quality=76)
            if not cap:
                self._log("截屏失败，任务停止", "warning")
                self.on_status(tr("截屏失败，已停止喵"), False)
                self.on_clear()
                return
            # (after the capture: before it this is still the area of an earlier picture, perhaps another screen)
            region = last_capture_region() or {"left": 0, "top": 0, "width": 1920, "height": 1080}
            elements = [] if may_not_read(win_info) else extract_foreground_elements(
                hwnd=int(win_info.get("hwnd") or 0),
                region=region,
                timeout_ms=140,
                max_elements=80,
            )
            som_jpeg = render_som_jpeg(cap[0], elements, region=region, quality=76, last_click=last_click_rel)
            turn_prompt = self._build_prompt_text(prompt_text, win_info, region, elements, bool(audio_data))
            blocks = [{"type": "text", "text": turn_prompt},
                      {"type": "image", "mimeType": "image/jpeg", "data": base64.b64encode(som_jpeg).decode("ascii")}]
            if audio_data:
                blocks.append({"type": "audio", "mimeType": "audio/wav", "data": base64.b64encode(audio_data).decode("ascii")})
                audio_data = None  # only attach audio on round 0

            with self._active_lock:
                self._active_chunks = []
                self._active_filter = StreamingReplyFilter()
            self._visual_turns += 1
            self._rpc("session/prompt", {"sessionId": self._session_id, "prompt": blocks}, timeout=45.0)
            with self._active_lock:
                full_reply = "".join(self._active_chunks)
                self._active_filter = None
            if self._stopped or self._guard.check():
                self._say_stopped()
                return

            parsed = parse_skydive_plan(full_reply)
            if parsed["heard"] and rnd == 0:
                self._log(f"听清指令：{parsed['heard']}")
                self.on_transcript(parsed["heard"])
                back = back_to_window(parsed["heard"])
                if back and self._go_back_to(*back):    # sure and at once, whatever the model would click
                    return
            if parsed["reply"]:
                self.on_status(parsed["reply"], bool(parsed["action_batch"]))

            batch = parsed["action_batch"]
            if not batch or not isinstance(batch.get("actions"), list) or not batch["actions"]:
                self.on_status(parsed["reply"] or tr("已完成"), False)
                self.on_clear()
                return

            self._missed = ""
            ok, clicked_rel, had_nav = self._execute_batch(batch, elements, region, win_info)
            if clicked_rel is not None:
                last_click_rel = clicked_rel
            if not ok:
                if not self._missed:
                    if not self._blocked:
                        self._say_stopped()
                    return
                self._log(self._missed, "warning")
                prompt_text = f"{self._missed}。后面的动作都没有执行，请根据最新屏幕和控件编号重新给出动作。"
            elif not batch.get("continue_after"):
                self.on_status(parsed["reply"] or tr("已完成"), False)
                self.on_clear()
                return
            else:
                prompt_text = "上一步已完成，请根据最新屏幕和控件编号继续下一步；如已完成则直接简短回复，不再输出 <skydive_plan>。"
            time.sleep(0.38 if had_nav else 0.16)
        self._log(f"已达到最大轮数（{MAX_ROUNDS}），交还控制权")
        self.on_status(tr("已达到最大步数（{n} 步），已暂停", n=MAX_ROUNDS), False)
        self.on_clear()

    def _build_prompt_text(
        self,
        user_text: Optional[str],
        win_info: dict,
        region: dict,
        elements: List[UiElement],
        has_audio: bool,
    ) -> str:
        parts: List[str] = []
        if not self._system_sent:
            parts.append(ACP_SYSTEM_INSTRUCTION)
            parts.append(f"你现在由 {self.model} 驱动，经主人电脑上的 Antigravity（agy）调用，不是 Gemini Live API。")
            self._system_sent = True
            self._memory_sent = ""
        else:
            parts.append("[Skydive] 极简 1 句短话；主人只是提问或聊天就直接回答、不要输出动作；优先用 som_id，无控件再用 norm:true 坐标；回到/切到某软件用 {\"action\":\"focus_window\",\"title_contains\":\"软件名\"}，不要点任务栏；动作放 <skydive_plan>JSON</skydive_plan>。")

        memory = self.memory_fn()
        if memory and memory != self._memory_sent:          # once per session, and again when it has changed
            parts.append(memory)
            self._memory_sent = memory

        rw, rh = int(region.get("width", 1920)), int(region.get("height", 1080))
        title = window_for_model(str(win_info.get("process") or ""), str(win_info.get("title") or "(未知窗口)").strip(), self.blocklist_fn())
        manifest = format_elements_manifest(elements, max_elements=70)
        names = (window_for_model(p, t, self.blocklist_fn(), ":", 20) for _, p, t in list_open_windows()[:12])
        opened = "、".join(dict.fromkeys(names)) or "（无）"
        parts.append(
            f"[桌面上下文]\n前台窗口: {title} | 分辨率: {rw}x{rh} | 截图已附带: 是(含SoM编号)\n已打开的窗口: {opened}\n{manifest}"
        )
        if user_text:
            parts.append(f"[用户指令]\n{user_text}")
        elif has_audio:
            parts.append(
                "[用户指令]\n用户发来一段语音（已附带 audio/wav）。请直接听取：是指令就执行，只是提问或聊天就直接回答；输出 <skydive_plan> 时请附带 \"heard\": \"<用户语音原话>\"。若音频空白或听不清，严禁猜测，只回“没听清，再说一遍喵？”。"
            )
        return "\n\n".join(parts)

    def _resolve_xy(
        self,
        step: dict,
        elements: List[UiElement],
        region: dict,
        norm: bool,
    ) -> Optional[Tuple[int, int, Tuple[float, float]]]:
        ox, oy = int(region.get("left", 0)), int(region.get("top", 0))
        rw, rh = max(1, int(region.get("width", 1920))), max(1, int(region.get("height", 1080)))
        if "som_id" in step and step["som_id"] is not None:
            try:
                center = lookup_som_center(elements, int(step["som_id"]))
                if center is not None:
                    px, py = center
                    return (px, py, ((px - ox) / float(rw), (py - oy) / float(rh)))
            except Exception:
                pass
        at = step.get("at")
        if isinstance(at, (list, tuple)) and len(at) >= 2:
            vx, vy = float(at[0]), float(at[1])
            if norm or (0.0 <= vx <= 1.0 and 0.0 <= vy <= 1.0):
                if vx > 1.0:
                    vx /= 1000.0
                if vy > 1.0:
                    vy /= 1000.0
                px = _to_px(vx, ox, rw)
                py = _to_px(vy, oy, rh)
                return (px, py, (max(0.0, min(1.0, vx)), max(0.0, min(1.0, vy))))
            px, py = int(round(vx)), int(round(vy))
            return (px, py, ((px - ox) / float(rw), (py - oy) / float(rh)))
        if "x" in step and "y" in step:
            vx, vy = float(step["x"]), float(step["y"])
            if vx > 1.0 or vy > 1.0:
                vx = vx / 1000.0 if vx <= 1000.0 else vx / rw
                vy = vy / 1000.0 if vy <= 1000.0 else vy / rh
            px = _to_px(vx, ox, rw)
            py = _to_px(vy, oy, rh)
            return (px, py, (max(0.0, min(1.0, vx)), max(0.0, min(1.0, vy))))
        return None

    def _execute_batch(
        self,
        batch: dict,
        elements: List[UiElement],
        region: dict,
        win_info: dict,
    ) -> Tuple[bool, Optional[Tuple[float, float]], bool]:
        norm = bool(batch.get("norm", True))
        actions = batch.get("actions") or []
        clicked_rel: Optional[Tuple[float, float]] = None
        had_nav = False
        self._missed, self._blocked = "", False

        for step in actions:
            if self._stopped or self._guard.check():
                return (False, clicked_rel, had_nav)
            if not isinstance(step, dict):
                continue
            act = str(step.get("action") or "").lower()
            label = clean_display_text(str(step.get("label") or batch.get("intent") or ""), fallback=_ACTION_CN.get(act, "执行中"))
            if had_nav:                     # a step before may have brought another window to the front
                win_info = get_foreground_window_info()
            safe, why = check_action_safety(dict(step, action=act, label=label), win_info, self.blocklist_fn())
            if not safe:
                self._blocked = True
                self._say_blocked(why)
                return (False, clicked_rel, had_nav)

            ok = True
            if act not in ("click", "long_press"):      # (what is typed stays out of the log)
                self._log(f"执行 {act}")
            if act in ("click", "long_press"):
                pt = self._resolve_xy(step, elements, region, norm)
                if pt is None:              # (going on would type into whatever has the focus)
                    self._missed = f"没有找到要操作的控件（som_id={step.get('som_id')}）"
                    return (False, clicked_rel, had_nav)
                px, py, rel = pt
                clicked_rel = rel
                had_nav = True
                self._log(f"执行 {act} som={step.get('som_id', '-')} ({px},{py})")
                self.on_highlight(px - 24, py - 24, 48, 48, label)
                if act == "long_press":
                    ok = long_press_at(px, py, hold_seconds=float(step.get("seconds", 3.0)), on_point=self.on_trail, guard=self._guard)
                else:
                    btn = str(step.get("button") or "left").lower()
                    ok = click_at(px, py, button=btn, double=bool(step.get("double", False)), duration=0.14, on_point=self.on_trail, guard=self._guard)
            elif act == "type_text":
                ok = type_unicode(str(step.get("text") or ""), interval=0.01, guard=self._guard)
                if ok and step.get("press_enter"):
                    ok = press_hotkey(["enter"], guard=self._guard)
                    had_nav = True
            elif act == "hotkey":
                keys = [str(k) for k in (step.get("keys") or [])]
                if keys == ["WindowMinimize"]:
                    keys = ["win", "down"]
                elif keys == ["WindowMaximize"]:
                    keys = ["win", "up"]
                ok = press_hotkey(keys, guard=self._guard)
                had_nav = True
            elif act == "scroll":
                pt = self._resolve_xy(step, elements, region, norm)
                ox, oy = int(region.get("left", 0)), int(region.get("top", 0))
                rw, rh = int(region.get("width", 1920)), int(region.get("height", 1080))
                px, py = (pt[0], pt[1]) if pt else (ox + rw // 2, oy + rh // 2)
                dy = int(step.get("delta_y", step.get("delta", -6)))
                if abs(dy) > 24:
                    dy = max(-24, min(24, int(round(dy / 80.0))))
                ok = scroll_at(px, py, delta=dy, on_point=self.on_trail, guard=self._guard)
                had_nav = True
            elif act == "drag":
                fr = step.get("from")
                to = step.get("to")
                if isinstance(fr, (list, tuple)) and isinstance(to, (list, tuple)) and len(fr) >= 2 and len(to) >= 2:
                    p1 = self._resolve_xy({"at": fr}, elements, region, norm)
                    p2 = self._resolve_xy({"at": to}, elements, region, norm)
                    if p1 and p2:
                        self.on_arrow(p1[0], p1[1], p2[0], p2[1], label)
                        ok = drag_to(p1[0], p1[1], p2[0], p2[1], duration=0.25, on_point=self.on_trail, guard=self._guard)
            elif act == "focus_window":
                target = str(step.get("title_contains") or "")
                hit = try_focus_running_window(f"打开{target}")
                if hit:
                    ok = focus_window(hit[0])
                else:
                    low = target.strip().lower()
                    found = next((h for h, proc, title in list_open_windows() if low and (low in title.lower() or low in proc.lower())), 0)
                    if not found:
                        self._missed = f"没有找到标题包含「{target}」的窗口"
                        return (False, clicked_rel, had_nav)
                    ok = focus_window(found)
                if not ok and not (self._stopped or self._guard.check()):
                    self._missed = f"「{target}」的窗口没能切到前面"
                    return (False, clicked_rel, had_nav)
                had_nav = True
            elif act == "launch_app":
                name = str(step.get("name") or "").strip().lower()
                hit = try_focus_running_window(f"打开{name}")
                if hit:
                    ok = focus_window(hit[0])
                else:
                    if not launch_app(name):
                        self._missed = f"没能打开软件「{name[:40]}」"
                        return (False, clicked_rel, had_nav)
                had_nav = True
            elif act == "open_url":
                url = str(step.get("url") or "").strip()
                norm_url = url.rstrip("/").lower()
                now_ts = time.monotonic()
                if url and now_ts - self._recent_urls.get(norm_url, -1e9) >= 4.0:
                    if not open_web_page(url):
                        self._missed = "这个网址打不开（只能是 http 或 https 网页）"
                        return (False, clicked_rel, had_nav)
                    self._recent_urls[norm_url] = now_ts
                    had_nav = True
            elif act == "media_control":
                cmd = str(step.get("command") or "play_pause").lower()
                vk = {"play": "media_play_pause", "pause": "media_play_pause", "play_pause": "media_play_pause",
                      "next": "media_next", "previous": "media_prev", "volume_up": "volume_up",
                      "volume_down": "volume_down", "mute": "volume_mute"}.get(cmd, "media_play_pause")
                ok = press_hotkey([vk], guard=self._guard)
            elif act == "wait":
                until = time.monotonic() + max(0.05, min(3.0, float(step.get("ms", 400)) / 1000.0))
                while ok and time.monotonic() < until:
                    time.sleep(0.05)
                    ok = not (self._stopped or self._guard.check())

            if not ok:
                return (False, clicked_rel, had_nav)
            time.sleep(0.05)

        return (True, clicked_rel, had_nav)
