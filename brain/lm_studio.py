"""LM Studio on this computer: starts its server, loads the model she talks with, and gives the graphics memory back.

LM Studio loads a model again as soon as somebody asks it something. After unload() she therefore asks nothing
(off() is true) until the model is loaded again, here or in LM Studio itself.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Iterable, List, NamedTuple, Tuple
from urllib.parse import urlsplit

import requests
from lang import sentences, tr

URL = "http://localhost:1234/v1"
CONTEXT = 8192                  # tokens
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

_unloaded = False
_loading = threading.Lock()


class State(NamedTuple):
    running: bool
    models: Tuple[str, ...] = ()        # those that can chat
    loaded: Tuple[str, ...] = ()


def find() -> str:
    """Its command line tool, or ""."""
    name = "lms.exe" if sys.platform == "win32" else "lms"
    for path in (os.path.expanduser(f"~/.lmstudio/bin/{name}"), os.path.expanduser(f"~/.cache/lm-studio/bin/{name}")):
        if os.path.isfile(path):
            return path
    return shutil.which("lms") or ""


def _port(url: str) -> int:
    """The port of an address on this computer, else 0."""
    try:
        parts = urlsplit(url if "//" in url else "//" + url)
        return (parts.port or 80) if parts.hostname in ("localhost", "127.0.0.1", "::1") else 0
    except ValueError:
        return 0


def is_here(url: str) -> bool:
    """Whether this is LM Studio's address (as far as that can be told without asking)."""
    port = _port(url)
    if port in (0, 1234):
        return port == 1234
    try:                                        # another port was chosen there
        with open(os.path.expanduser("~/.lmstudio/.internal/http-server-config.json"), encoding="utf-8") as f:
            return json.load(f).get("port") == port
    except (OSError, ValueError, AttributeError):
        return False


def state(url: str = URL) -> State:
    """Asks the server only: the command line tool would start LM Studio."""
    try:
        r = requests.get(f"http://127.0.0.1:{_port(url)}/api/v0/models", timeout=(0.6, 3))
        found = [m for m in r.json()["data"] if m.get("id")]
    except (requests.exceptions.RequestException, ValueError, LookupError, TypeError, AttributeError):
        return State(False)
    return State(True, tuple(m["id"] for m in found if m.get("type") != "embeddings"),
                 tuple(m["id"] for m in found if m.get("state") == "loaded"))


def _run(args: List[str], seconds: float) -> Tuple[bool, str]:
    try:
        r = subprocess.run([find(), *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=seconds, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return False, tr("等了太久没有反应")
    except OSError as e:
        return False, str(e)
    text = re.sub(r"\s+", " ", _ANSI.sub("", f"{r.stderr or ''} {r.stdout or ''}")).strip()
    return r.returncode == 0, text


def load(model: str, url: str = URL, instead_of: str = "") -> Tuple[bool, str]:
    """Server and model ready to talk; (whether they are, what to tell the user). Takes a while: not for the GUI thread.
    instead_of: the model she used so far, which makes room."""
    global _unloaded
    if not _loading.acquire(blocking=False):
        return False, tr("还在忙上一次的，稍等一下。")
    try:
        if not find():
            return False, tr("这台电脑上没找到 LM Studio。先安装并打开一次，再来点这里。")
        now = state(url)
        if not now.running:
            ok, said = _run(["server", "start", "--port", str(_port(url) or 1234)], 90)
            for _ in range(20):
                now = state(url)
                if now.running or not ok:
                    break
                time.sleep(1)
            if not now.running:
                return False, tr("LM Studio 的服务没能启动：{why}", why=said[-200:] or tr("没有说明原因"))
        if not model:
            return False, tr("先选一个模型。")
        if model not in now.loaded:
            if model not in now.models:
                return False, tr("LM Studio 里没有「{model}」。点「刷新」，从列表里选一个。", model=model)
            if instead_of in now.loaded:
                _run(["unload", instead_of], 60)
            ok, said = _run(["load", model, "--identifier", model, "--context-length", str(CONTEXT), "--parallel", "1", "--yes"], 300)
            if not ok or model not in state(url).loaded:
                short = re.search(r"memory|resource|guardrail|insufficient|allocat", said, re.I)
                return False, tr("显存或内存不够，先关掉游戏，或者换个小一点的模型。") if short else tr("没能加载：{why}", why=said[-200:] or tr("没有说明原因"))
        _unloaded = False
        others = [m for m in now.loaded if m not in (model, instead_of)]
        return True, sentences(tr("{model} 已经加载好了。", model=model), tr("另外还加载着 {other}，也占着显存。", other=others[0]) if others else "")
    finally:
        _loading.release()


def unload(models: Iterable[str], url: str = URL) -> Tuple[bool, str]:
    """Gives the graphics memory back; she does not ask for the model until it is loaded again."""
    global _unloaded
    if not _loading.acquire(blocking=False):
        return False, tr("还在忙上一次的，稍等一下。")
    try:
        _unloaded = True
        for model in set(models) & set(state(url).loaded):
            ok, said = _run(["unload", model], 60)
            if not ok:
                _unloaded = False
                return False, tr("没能卸载：{why}", why=said[-200:] or tr("没有说明原因"))
        return True, tr("已卸载，显存腾出来了。再点「启动并加载」之前，她用不了 AI。")
    finally:
        _loading.release()


def off(model: str, url: str = URL) -> bool:
    """Whether she had better not ask now: unloaded by the user, or still loading."""
    global _unloaded
    if not is_here(url) or not (_unloaded or _loading.locked()):
        return False
    if _unloaded and _loading.locked():
        return True
    if model in state(url).loaded:              # the user has loaded it in LM Studio
        _unloaded = False
        return False
    return True


def why_not(url: str = URL) -> str:
    """Her line when the model cannot be reached (speech_style.is_failure knows it by its beginning)."""
    if not is_here(url):
        return tr("[relieved] 喵呜~本机的模型没开，先把它的程序打开喵！")
    if _loading.locked():
        return tr("[relieved] 喵呜~本机模型还在加载，等一小会儿再叫本喵喵！")
    return tr("[relieved] 喵呜~本机模型没开，去设置中心「AI 模型」里点「启动并加载」喵！")

def load_at_start(config_mgr, logger) -> None:
    """In the background, if the user wants that and she talks through LM Studio."""
    url, model = str(config_mgr.get("custom_api_url", "") or ""), str(config_mgr.get("model", "") or "")
    if not config_mgr.get("lm_studio_autoload", False) or config_mgr.get("api_provider") != "openai_compatible" or not is_here(url):
        return

    def worker():
        ok, said = load(model, url)
        (logger.info if ok else logger.error)(f"LM Studio：{said}")
    threading.Thread(target=worker, daemon=True).start()
