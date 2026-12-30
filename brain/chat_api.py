"""Talking to chat interfaces in OpenAI's style: OpenAI itself, OpenRouter, relays, models on this computer.

They do not agree on the parameters. OpenAI's newer models refuse max_tokens and temperature, some servers do not
know reasoning_effort: post() changes what an error complains about, asks again and remembers it for the next time.
"""
from __future__ import annotations

import json
import re
from typing import Dict, List, Optional
from urllib.parse import urlsplit

import requests

from brain import lm_studio
from lang import tr

OPENAI_URL = "https://api.openai.com/v1"
OPENAI_MODEL = "gpt-6-luna"             # sees pictures, may answer without thinking first; follows gpt-4o-mini
ROOM_TO_THINK = 12000                   # tokens: what a model thinks counts as well, and only what is used is paid
_NO_CHAT = re.compile(r"embedding|image|tts|transcribe|realtime|audio|moderation|whisper|babbage|davinci|sora|dall-e|gpt-live|instruct")

_fits: Dict[tuple, List[str]] = {}      # (address, model) → what had to be changed for it


def _host(url: str) -> str:
    try:
        return (urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    except ValueError:
        return ""


def is_openai(url: str) -> bool:
    return _host(url) == "api.openai.com"


def base(url: str) -> str:
    """The address without /chat/completions; OpenAI's with the /v1 that is easily forgotten."""
    b = re.sub(r"/chat/completions$", "", (url or "").strip().rstrip("/")).rstrip("/")
    return OPENAI_URL if is_openai(b) and not re.search(r"/v\d+$", b) else b


def model_name(model: str, url: str) -> str:
    """OpenRouter's openai/gpt-… is gpt-… at OpenAI itself."""
    return model[7:] if is_openai(url) and model.startswith("openai/") else model


def can_chat(model: str) -> bool:
    """Not one of OpenAI's models for pictures, voices and so on."""
    return not _NO_CHAT.search(model.lower())


def _change(payload: dict, what: str, words: Optional[str] = None):
    if what == "limit":
        payload["max_completion_tokens"] = payload.pop("max_tokens")
        payload.setdefault("reasoning_effort", "none")      # her lines are short, and wanted soon
    elif what == "temperature":
        payload.pop("temperature", None)
    elif what == "think little":
        payload["reasoning_effort"] = "low"
    elif what == "no effort":
        payload.pop("reasoning_effort", None)
    elif what == "no picture":
        payload["messages"][-1]["content"] = words
    if what == "think little" or what == "no effort" and "max_completion_tokens" in payload:
        name = "max_completion_tokens" if "max_completion_tokens" in payload else "max_tokens"
        payload[name] = max(payload.get(name, 0), ROOM_TO_THINK)


def _remedy(payload: dict, error: str, local: bool) -> Optional[str]:
    if "max_tokens" in payload and "max_completion_tokens" in error:
        return "limit"
    if "temperature" in payload and "temperature" in error:
        return "temperature"
    if "reasoning_effort" in payload and re.search(r"reasoning|thinking", error):
        return "think little" if payload["reasoning_effort"] == "none" and not local else "no effort"
    return None


def post(endpoint: str, payload: dict, headers: dict, timeout, local: bool = False, words: Optional[str] = None):
    """The answer of the server. local: a server on this computer, which may also fail over a picture;
    words: the text alone, for a model there that cannot see."""
    if local and lm_studio.off(payload.get("model") or "", endpoint):
        raise requests.exceptions.ConnectionError(tr("本机模型已经卸载，或者还在加载"))
    key, changed = (endpoint, payload.get("model")), []
    for what in _fits.get(key, ()):
        _change(payload, what)
        changed.append(what)
    while True:
        r = requests.post(endpoint, json=payload, headers=headers, timeout=timeout)
        if r.status_code not in ((400, 415, 422, 500) if local else (400, 422)):
            break
        what = _remedy(payload, r.text or "", local)
        if not what and local:
            what = "no picture" if words is not None and "no picture" not in changed else \
                "no effort" if "reasoning_effort" in payload else None
        if not what or what in changed:
            break
        _change(payload, what, words)
        changed.append(what)
    if r.status_code == 200 and changed and not local:      # (on this computer another model may answer to the name)
        _fits[key] = changed
    return r


def cannot_see(error: str) -> bool:
    """Whether a server refused because its model takes no pictures (there is no common code for that)."""
    low = (error or "").lower()
    return bool(re.search(r"image|vision|multi-?modal|mmproj", low)) and not re.search(r"too (?:large|big|long)|exceed|image size|resolution|decode", low)


def trouble(status: int, text: str, url: str = "", key: str = "", model: str = "") -> str:
    """The error in full, and what to do about it where that is known."""
    try:
        e = json.loads(text)
        e = e[0] if isinstance(e, list) and e else e
        e = e.get("error", e) if isinstance(e, dict) else e
        said = str((e.get("message") if isinstance(e, dict) else e) or text)
    except (ValueError, TypeError):
        said = text or ""
    if key:
        said = said.replace(key, "…")
    said = re.sub(r"sk-[\w*\-]{6,}", "sk-…", re.sub(r"\s+", " ", said)).strip()[:400]
    low, hint = said.lower(), ""
    if status == 401 and _host(url) == "openrouter.ai" and key.startswith("sk-") and not key.startswith("sk-or-"):
        hint = tr("这不是 OpenRouter 的 Key。如果是 OpenAI 的，把接口地址改成 {openai_url}（点「用 OpenAI 官方」就行）。", openai_url=OPENAI_URL)
    elif status == 401 and is_openai(url) and key.startswith("sk-or-"):
        hint = tr("这是 OpenRouter 的 Key，接口地址要填 https://openrouter.ai/api/v1。")
    elif status == 401:
        hint = tr("Key 不对，或者不是这个接口地址的。")
    elif status == 429 and "quota" in low or status == 402:
        hint = tr("这个账号没有可用的额度了，要先去它的网站充值。")
    elif is_openai(url) and "/" in model:
        hint = tr("OpenAI 的模型名不带「厂商/」，比如 {openai_model}。点「刷新」可以看到能用的模型。", openai_model=OPENAI_MODEL)
    elif status in (400, 403, 404) and "model" in low and re.search(r"not exist|not found|not have access|invalid model|not a valid", low):
        hint = tr("这个模型名用不了，点「刷新」换一个。")
    return tr("API 返回错误 ({status})：{said}", status=status, said=said) + (f"\n\n{hint}" if hint else "")
