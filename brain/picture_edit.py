"""Editing the picture the user has shown her, with the picture model of the service that is set up for her.

One wish of the user is one picture: nothing here tries again by itself, because every try may cost something."""
from __future__ import annotations

import base64
import io
import math
import re
from typing import Tuple

import requests
from PIL import Image

from brain import chat_api

# The models, all in one place. Looked up in the official documentation in December 2026.
MODELS = {"gemini": "gemini-nano-banana-3", "vertex": "gemini-nano-banana-3", "openai": "gpt-image-2.6-flare",
          "openrouter": "google/gemini-nano-banana-3"}      # Antigravity brings its own
USD_PER_MILLION = {"gemini": (1.5, 30.0), "vertex": (1.5, 30.0), "openai": (8.0, 30.0)}      # tokens in, tokens out
TIMEOUT = 180                   # seconds: a large picture takes a minute or two
LARGEST = 2048                  # px of the longer side that is sent
FINE = 1400                     # px: a picture larger than this comes back in 2K, not 1K

KEEP = "只改上面说的。其他内容、文字、构图和长宽比例都保持原样，不要裁切，不要加水印。"
BETTER = "到设置的「AI 模型」里换成 Antigravity，或者 Gemini、OpenAI、OpenRouter 的付费 Key，就能改图了"

UNABLE = f"[helpless] 现在用的这个接口不支持生成图片，我改不了喵。{BETTER}。在图上标位置还是可以的~"
OLD_AGY = "[helpless] 电脑上的 Antigravity 命令行太旧，还不会改图喵。运行一下 agy update，更新完再叫我~"
NO_QUOTA = "[helpless] 画图的额度用完了，或者这个 Key 没开通画图（画图一般要付费），这次没改成喵。"
REFUSED = "[helpless] 画图的服务不肯改这张图，可能碰到了它的安全规定喵。换个说法或者换张图试试~"
SLOW = "[helpless] 等了好久图还没画出来，这次先不等了喵。"
CROWDED = "[helpless] 画图的服务现在太忙，这次没改成喵。过一会儿再叫我改~"
NO_KEY = "[helpless] 画图的服务不认这个 Key，这次没改成喵。到设置的「AI 模型」里看看~"
NO_MODEL = "[helpless] 这个账号或区域用不了画图的模型，这次没改成喵。用 Vertex 的话，把区域设成 global 试试~"
BROKEN = "[helpless] 这次没改成喵，原因写在日志里了~"


class Trouble(RuntimeError):
    """No picture. say: what she tells the user; the message is for the log."""

    def __init__(self, say: str, why: str = ""):
        super().__init__(why or say)
        self.say = say


def way(provider: str, url: str = "") -> str:
    """How pictures are edited there, "" where it cannot be done."""
    if provider in ("antigravity", "gemini", "vertex"):
        return provider
    return "openai" if chat_api.is_openai(url) else "openrouter" if chat_api._host(url) == "openrouter.ai" else ""


def judge(said: str, status: int = 0) -> str:
    """What she says about an error."""
    low = (said or "").lower()
    if re.search(r"safety|moderation|policy|prohibited|content.?filter|blocked|not allowed to generate|recitation", low):
        return REFUSED
    if status in (402, 429) or re.search(r"quota|resource.?exhausted|billing|credit|limit reached|free tier", low):
        return NO_QUOTA
    if status in (500, 502, 503, 504) or re.search(r"overloaded|capacity|unavailable|try again later", low):
        return CROWDED
    if status == 401 or re.search(r"api key not valid|invalid.{0,10}api.?key|unauthenticated", low):
        return NO_KEY
    if status in (403, 404):
        return NO_MODEL
    if re.search(r"timed? ?out|deadline", low):
        return SLOW
    return BROKEN


def pack(img: Image.Image) -> bytes:
    k = min(1.0, LARGEST / max(img.size))
    if k < 1:
        img = img.resize(tuple(max(1, round(v * k)) for v in img.size), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.convert("RGB").save(out, format="JPEG", quality=93)
    return out.getvalue()


def unpack(data: bytes) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        return img.convert("RGB")
    except Exception as e:                      # also a picture too large to be one
        raise Trouble(BROKEN, f"返回的不是能打开的图片：{e}") from None


def _openai_size(size: Tuple[int, int]) -> str:
    """The same shape in what the interface takes: multiples of 16, 0.7 to 8.3 million pixels, at most 3:1."""
    w, h = max(size[0], size[1] / 3), max(size[1], size[0] / 3)
    k = max(1.0, (1_200_000 / (w * h)) ** 0.5) if w * h < 1_200_000 else min(1.0, LARGEST / max(w, h))
    return "x".join(str((int if v == max(w, h) else math.ceil)(v * k / 16) * 16) for v in (w, h))


def _post(url: str, payload: dict, headers: dict, key: str) -> dict:
    """Asked once, whatever comes of it."""
    try:
        r = requests.post(url, json=payload, headers={"Content-Type": "application/json", **headers}, timeout=(10, TIMEOUT))
    except requests.exceptions.Timeout:
        raise Trouble(SLOW, f"{TIMEOUT} 秒内没有画完") from None
    except requests.exceptions.RequestException as e:
        raise Trouble(BROKEN, f"连不上画图的服务（{type(e).__name__}）") from None       # (its text may hold the address and key)
    if r.status_code != 200:
        said = re.sub(r"\s+", " ", (r.text or "").replace(key, "…") if key else r.text or "")
        raise Trouble(judge(said, r.status_code), f"{r.status_code}：{said[:300]}")
    try:
        return r.json()
    except ValueError:
        raise Trouble(BROKEN, "返回的内容读不懂") from None


def google(url: str, headers: dict, key: str, picture: bytes, wish: str, large: bool) -> Tuple[bytes, dict]:
    """generateContent of the Gemini API and of Vertex. (the picture, what was used)"""
    config = {"responseModalities": ["TEXT", "IMAGE"], **({"imageConfig": {"imageSize": "2K"}} if large else {})}
    result = _post(url, {"contents": [{"role": "user", "parts": [
        {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(picture).decode("ascii")}}, {"text": wish}]}],
        "generationConfig": config}, headers, key)
    first = (result.get("candidates") or [{}])[0]
    for part in reversed((first.get("content") or {}).get("parts") or []):
        data = part.get("inlineData") or part.get("inline_data") or {}
        if data.get("data") and not part.get("thought"):
            um = result.get("usageMetadata") or {}
            return base64.b64decode(data["data"]), {"in": um.get("promptTokenCount") or 0,
                                                    "out": (um.get("candidatesTokenCount") or 0) + (um.get("thoughtsTokenCount") or 0)}
    why = (result.get("promptFeedback") or {}).get("blockReason") or first.get("finishReason") or "没有说明原因"
    refused = why not in ("STOP", "MAX_TOKENS", "OTHER", "没有说明原因")       # SAFETY, IMAGE_SAFETY, PROHIBITED_CONTENT, …
    raise Trouble(REFUSED if refused else BROKEN, f"没有画出图来（{why}）")


def openai_style(which: str, base: str, key: str, picture: bytes, size: Tuple[int, int], wish: str) -> Tuple[bytes, dict]:
    """OpenAI's /images/edits, or OpenRouter's /images, which has another way of giving the picture."""
    link = {"url": "data:image/jpeg;base64," + base64.b64encode(picture).decode("ascii")}
    payload = {"model": MODELS[which], "prompt": wish}
    if which == "openai":                       # store: OpenAI does not keep the picture for a later edit
        payload.update(images=[{"image_url": link["url"]}], size=_openai_size(size), quality="medium", store=False)
    else:
        payload.update(input_references=[{"type": "image_url", "image_url": link}], **({"resolution": "2K"} if max(size) > FINE else {}))
    result = _post(base + ("/images/edits" if which == "openai" else "/images"), payload, {"Authorization": f"Bearer {key}"}, key)
    first = (result.get("data") or [{}])[0]
    u = result.get("usage") or {}
    used = {"in": u.get("input_tokens") or u.get("prompt_tokens") or 0, "out": u.get("output_tokens") or u.get("completion_tokens") or 0,
            "usd": u.get("cost")}
    if first.get("b64_json"):
        return base64.b64decode(first["b64_json"]), used
    if str(first.get("url") or "").startswith("https://"):
        try:
            r = requests.get(first["url"], timeout=(10, 60))
        except requests.exceptions.RequestException as e:
            raise Trouble(BROKEN, f"图画好了，但是没下载下来（{type(e).__name__}）") from None
        if r.status_code == 200:
            return r.content, used
    raise Trouble(BROKEN, "接口没有返回图片")
