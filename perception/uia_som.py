"""Hard-bounded Windows UI Automation (UIA) extractor + Set-of-Mark ([1][2][3]) badge renderer.

Ported from Skye's `uia.rs` & `som.rs` architecture using pure `ctypes` + `Pillow` (zero extra
pip dependencies):
1. Persistent warm MTA COM worker thread (`CUIAutomation` + `CreateCacheRequest`) so 6 properties
   (ControlType, Name, BoundingRectangle, IsOffscreen, IsEnabled, HasKeyboardFocus) are fetched
   in a single cross-process COM hop per node.
2. `DualLaneBfsQueue` prevents multi-tab browser chrome from starving inner web `Document` controls.
3. Cooperative inner deadline + outer `timeout_ms` fuse with partial flush every 8 elements so
   heavy Chromium/Electron apps always return controls within ~140ms.
4. Crisp role-colored `[1] [2] [3]` badges + built-in 5x7 pixel font drawn onto an in-memory JPEG.
"""
from __future__ import annotations

import io
import queue
import sys
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

@dataclass
class UiElement:
    som_id: int
    name: str
    role: str
    x: int
    y: int
    width: int
    height: int
    enabled: bool = True
    focused: bool = False

    @property
    def center(self) -> Tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)


class DualLaneBfsQueue:
    """Separates browser chrome vs inner `Document` subtrees so web page controls are never starved."""

    def __init__(self, max_visited: int = 650, collect_cap: int = 80):
        self.chrome: deque = deque()
        self.doc: deque = deque()
        self.doc_streak = 0
        self.chrome_visited = 0
        self.doc_visited = 0
        self.chrome_collected = 0
        self.doc_collected = 0
        self.max_visited = max_visited
        self.collect_cap = collect_cap

    def push(self, item, depth: int, in_document: bool):
        if in_document:
            self.doc.append((item, depth))
        else:
            self.chrome.append((item, depth))

    def record_visit(self, in_document: bool):
        if in_document:
            self.doc_visited += 1
        else:
            self.chrome_visited += 1

    def record_collect(self, in_document: bool):
        if in_document:
            self.doc_collected += 1
        else:
            self.chrome_collected += 1

    def total_visited(self) -> int:
        return self.chrome_visited + self.doc_visited

    def total_collected(self) -> int:
        return self.chrome_collected + self.doc_collected

    def budget_exhausted(self) -> bool:
        return self.total_visited() >= self.max_visited or self.total_collected() >= self.collect_cap

    def pop_next(self) -> Optional[Tuple[object, int, bool]]:
        if self.budget_exhausted():
            return None
        if self.doc and self.chrome:
            # Give Document lane 2 out of every 3 turns once discovered so web controls get priority.
            if self.doc_streak < 2:
                self.doc_streak += 1
                item, depth = self.doc.popleft()
                return (item, depth, True)
            self.doc_streak = 0
            item, depth = self.chrome.popleft()
            return (item, depth, False)
        if self.doc:
            item, depth = self.doc.popleft()
            return (item, depth, True)
        if self.chrome:
            item, depth = self.chrome.popleft()
            return (item, depth, False)
        return None


_CONTROL_ROLES: Dict[int, str] = {
    50000: "Button",
    50002: "CheckBox",
    50003: "ComboBox",
    50004: "Edit",
    50005: "Hyperlink",
    50007: "ListItem",
    50011: "MenuItem",
    50013: "RadioButton",
    50015: "Slider",
    50019: "TabItem",
    50024: "TreeItem",
    50029: "DataItem",
    50030: "Document",
    50031: "SplitButton",
    50033: "Pane",
}

_GLYPH_5X7: Dict[str, Tuple[int, ...]] = {
    "0": (0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110),
    "1": (0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "2": (0b01110, 0b10001, 0b00001, 0b00110, 0b01000, 0b10000, 0b11111),
    "3": (0b11110, 0b00001, 0b00001, 0b01110, 0b00001, 0b00001, 0b11110),
    "4": (0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010),
    "5": (0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110),
    "6": (0b01110, 0b10000, 0b11110, 0b10001, 0b10001, 0b10001, 0b01110),
    "7": (0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000),
    "8": (0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110),
    "9": (0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00010, 0b01100),
    "[": (0b01110, 0b01000, 0b01000, 0b01000, 0b01000, 0b01000, 0b01110),
    "]": (0b01110, 0b00010, 0b00010, 0b00010, 0b00010, 0b00010, 0b01110),
}


def _normalize_label(raw: str) -> str:
    s = " ".join((raw or "").split())
    return s if len(s) <= 80 else s[:77] + "..."


def _rects_nearly_equal(a: UiElement, b: UiElement, tol: int = 4) -> bool:
    return (
        abs(a.x - b.x) <= tol
        and abs(a.y - b.y) <= tol
        and abs(a.width - b.width) <= tol
        and abs(a.height - b.height) <= tol
    )


def _finalize_candidates(candidates: List[UiElement], max_elements: int) -> List[UiElement]:
    kept: List[UiElement] = []
    for cand in candidates:
        dup = False
        for i, existing in enumerate(kept):
            if _rects_nearly_equal(cand, existing, tol=4):
                dup = True
                if (cand.name and not existing.name) or (cand.focused and not existing.focused):
                    kept[i] = cand
                break
        if not dup:
            kept.append(cand)
    kept.sort(key=lambda e: (e.y // 16, e.x, e.y))
    kept = kept[:max_elements]
    for idx, el in enumerate(kept, 1):
        el.som_id = idx
    return kept


def lookup_som_element(elements: List[UiElement], som_id: int) -> Optional[UiElement]:
    for el in elements:
        if el.som_id == som_id:
            return el
    return None


def lookup_som_center(elements: List[UiElement], som_id: int) -> Optional[Tuple[int, int]]:
    el = lookup_som_element(elements, som_id)
    return el.center if el is not None else None


def format_elements_manifest(elements: List[UiElement], max_elements: int = 70) -> str:
    if not elements:
        return "可见交互控件: (无，请依据画面视觉坐标定位)"
    lines = ["可见交互控件（可用 som_id 引用）:"]
    for el in elements[:max_elements]:
        flags = ""
        if el.focused:
            flags += " [focused]"
        if not el.enabled:
            flags += " [disabled]"
        clean_name = el.name.replace("\n", " ").replace("\r", "")
        if el.role in ("Document", "Pane"):
            lines.append(
                f'[{el.som_id}] {el.role} "{clean_name}" @({el.x},{el.y},{el.width}x{el.height}){flags}'
            )
        else:
            lines.append(f'[{el.som_id}] {el.role} "{clean_name}"{flags}')
    if len(elements) > max_elements:
        lines.append(f"...(其余 {len(elements) - max_elements} 个控件已省略)")
    return "\n".join(lines)


def _role_accent_color(role: str) -> Tuple[int, int, int]:
    if role in ("Edit", "Document", "ComboBox", "Slider"):
        return (0, 128, 224)
    if role in ("CheckBox", "RadioButton", "TabItem"):
        return (16, 152, 92)
    if role == "Hyperlink":
        return (138, 63, 212)
    return (220, 44, 56)


def _overlaps_any(boxes: List[Tuple[int, int, int, int]], x: int, y: int, w: int, h: int) -> bool:
    for ox, oy, ow, oh in boxes:
        if x < ox + ow and x + w > ox and y < oy + oh and y + h > oy:
            return True
    return False


def render_som_jpeg(
    jpeg_bytes: bytes,
    elements: List[UiElement],
    region: Optional[dict] = None,
    quality: int = 76,
    last_click: Optional[Tuple[float, float]] = None,
) -> bytes:
    """Draw role-colored `[1] [2] [3]` Set-of-Mark badges and optional last-click crosshair onto JPEG."""
    if not jpeg_bytes:
        return jpeg_bytes
    try:
        from PIL import Image, ImageDraw

        base = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
        w, h = base.size
        reg = region or {"left": 0, "top": 0, "width": w, "height": h}
        ox = int(reg.get("left", 0))
        oy = int(reg.get("top", 0))
        rw = max(1, int(reg.get("width", w)))
        rh = max(1, int(reg.get("height", h)))
        sx = w / float(rw)
        sy = h / float(rh)

        draw = ImageDraw.Draw(base)
        placed: List[Tuple[int, int, int, int]] = []
        glyph_scale = 2
        char_w = 5 * glyph_scale
        char_h = 7 * glyph_scale
        spacing = glyph_scale
        pad_x, pad_y = 4, 3

        for el in elements:
            if el.role in ("Document", "Pane"):
                continue
            rx = int(round((el.x - ox) * sx))
            ry = int(round((el.y - oy) * sy))
            ew = max(4, int(round(el.width * sx)))
            eh = max(4, int(round(el.height * sy)))
            if rx + ew < 0 or ry + eh < 0 or rx >= w or ry >= h:
                continue
            col = _role_accent_color(el.role)
            draw.rectangle([max(0, rx), max(0, ry), min(w - 1, rx + ew), min(h - 1, ry + eh)], outline=col, width=1)

            label = f"[{el.som_id}]"
            badge_w = len(label) * (char_w + spacing) - spacing + pad_x * 2
            badge_h = char_h + pad_y * 2
            bx = max(1, min(w - badge_w - 1, rx))
            by = max(1, min(h - badge_h - 1, ry - badge_h // 2))
            for _ in range(4):
                if not _overlaps_any(placed, bx, by, badge_w, badge_h):
                    break
                try_down = min(h - badge_h - 1, by + badge_h + 2)
                if not _overlaps_any(placed, bx, try_down, badge_w, badge_h):
                    by = try_down
                    break
                try_right = min(w - badge_w - 1, bx + badge_w + 2)
                if not _overlaps_any(placed, try_right, by, badge_w, badge_h):
                    bx = try_right
                    break
                by = try_down
            placed.append((bx, by, badge_w, badge_h))

            draw.rectangle([bx - 1, by - 1, bx + badge_w, by + badge_h], outline=(18, 18, 22))
            draw.rectangle([bx, by, bx + badge_w - 1, by + badge_h - 1], fill=col, outline=(255, 255, 255))
            cx_txt = bx + pad_x
            cy_txt = by + pad_y
            for ch in label:
                glyph = _GLYPH_5X7.get(ch)
                if glyph:
                    for row_idx, bits in enumerate(glyph):
                        for col_idx in range(5):
                            if bits & (1 << (4 - col_idx)):
                                px0 = cx_txt + col_idx * glyph_scale
                                py0 = cy_txt + row_idx * glyph_scale
                                draw.rectangle(
                                    [px0, py0, px0 + glyph_scale - 1, py0 + glyph_scale - 1],
                                    fill=(255, 255, 255),
                                )
                cx_txt += (5 + 1) * glyph_scale

        if last_click is not None:
            try:
                fx, fy = float(last_click[0]), float(last_click[1])
                if 0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0:
                    cx = int(round(w * fx))
                    cy = int(round(h * fy))
                    draw.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], outline=(0, 0, 0), width=3)
                    draw.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], outline=(0, 255, 220), width=2)
                    draw.line([(cx - 14, cy), (cx + 14, cy)], fill=(0, 0, 0), width=3)
                    draw.line([(cx, cy - 14), (cx, cy + 14)], fill=(0, 0, 0), width=3)
                    draw.line([(cx - 14, cy), (cx + 14, cy)], fill=(0, 255, 220), width=2)
                    draw.line([(cx, cy - 14), (cx, cy + 14)], fill=(0, 255, 220), width=2)
            except Exception:
                pass

        buf = io.BytesIO()
        base.save(buf, format="JPEG", quality=max(45, min(95, int(quality))))
        return buf.getvalue()
    except Exception:
        return jpeg_bytes


# ── Pure-ctypes Windows UIA MTA Worker ────────────────────────────────────────
_UIA_QUEUE: Optional[queue.Queue] = None
_UIA_LOCK = threading.Lock()


def _start_uia_worker() -> Optional[queue.Queue]:
    global _UIA_QUEUE
    if sys.platform != "win32":
        return None
    with _UIA_LOCK:
        if _UIA_QUEUE is not None:
            return _UIA_QUEUE
        q: queue.Queue = queue.Queue(maxsize=4)

        def _worker():
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", wintypes.DWORD),
                    ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8),
                ]

                @classmethod
                def from_str(cls, s: str):
                    u = uuid.UUID(s)
                    return cls(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))

            def vcall(obj_ptr, idx: int, *argtypes):
                vt = ctypes.cast(
                    ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vt[idx])

            def release(ptr):
                if ptr and getattr(ptr, "value", ptr):
                    try:
                        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
                            ctypes.cast(
                                ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
                                ctypes.POINTER(ctypes.c_void_p),
                            )[2]
                        )(ptr)
                    except Exception:
                        pass

            ole32 = ctypes.windll.ole32
            oleaut32 = ctypes.windll.oleaut32
            user32 = ctypes.windll.user32
            ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED

            iid = GUID.from_str("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")
            uia = ctypes.c_void_p()
            hr = -1
            for clsid in ("{E22AD333-B25F-460C-83D0-0581107395C9}",     # CUIAutomation8: its time limits can be set
                          "{FF48DBA4-60EF-4201-AA87-54103EEF594E}"):
                hr = ole32.CoCreateInstance(ctypes.byref(GUID.from_str(clsid)), None, 1, ctypes.byref(iid), ctypes.byref(uia))
                if hr == 0 and uia.value:
                    break
            if hr != 0 or not uia.value:
                while True:
                    job = q.get()
                    if job is None:
                        break
                    job["done"].set()
                return

            # A program that hangs must not keep the worker for the 20 s UIA waits by default
            uia2, iid2 = ctypes.c_void_p(), GUID.from_str("{34723AFF-0C9D-49D0-9896-7AB52DF8CD8A}")
            if vcall(uia, 0, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(uia, ctypes.byref(iid2), ctypes.byref(uia2)) == 0 and uia2.value:
                vcall(uia2, 61, wintypes.DWORD)(uia2, 500)      # put_ConnectionTimeout
                vcall(uia2, 63, wintypes.DWORD)(uia2, 1000)     # put_TransactionTimeout
                release(uia2)

            cache = ctypes.c_void_p()
            vcall(uia, 20, ctypes.POINTER(ctypes.c_void_p))(uia, ctypes.byref(cache))
            for prop in (30003, 30005, 30001, 30022, 30010, 30008):
                vcall(cache, 3, ctypes.c_int)(cache, prop)

            walker = ctypes.c_void_p()
            vcall(uia, 14, ctypes.POINTER(ctypes.c_void_p))(uia, ctypes.byref(walker))

            fn_elem_hwnd_bc = vcall(uia, 10, wintypes.HWND, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
            fn_first_child_bc = vcall(walker, 10, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
            fn_next_sib_bc = vcall(walker, 12, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))

            while True:
                job = q.get()
                if job is None:
                    break
                if job["cancel"].is_set():      # nobody waits for it any more
                    job["done"].set()
                    continue
                hwnd = job["hwnd"] or user32.GetForegroundWindow()
                deadline = job["deadline"]
                cancel: threading.Event = job["cancel"]
                partial: List[UiElement] = job["partial"]
                reg = job["region"]
                max_elements = job["max_elements"]
                done_ev: threading.Event = job["done"]

                scr_x = int(reg.get("left", 0))
                scr_y = int(reg.get("top", 0))
                scr_w = int(reg.get("width", 1920))
                scr_h = int(reg.get("height", 1080))

                root = ctypes.c_void_p()
                bfs = DualLaneBfsQueue(max_visited=650, collect_cap=max_elements + 20)
                local_buf: List[UiElement] = []
                try:
                    if not hwnd or fn_elem_hwnd_bc(uia, hwnd, cache, ctypes.byref(root)) != 0 or not root.value:
                        done_ev.set()
                        continue

                    bfs.push(root, 0, False)

                    while not cancel.is_set() and time.monotonic() < deadline:
                        nxt = bfs.pop_next()
                        if nxt is None:
                            break
                        elem, depth, in_doc = nxt
                        try:
                            bfs.record_visit(in_doc)
                            off = wintypes.BOOL()
                            vcall(elem, 70, ctypes.POINTER(wintypes.BOOL))(elem, ctypes.byref(off))
                            if off.value and depth > 0:
                                continue

                            ct_val = ctypes.c_int(0)
                            vcall(elem, 53, ctypes.POINTER(ctypes.c_int))(elem, ctypes.byref(ct_val))
                            ct = ct_val.value
                            child_in_doc = in_doc or (ct == 50030)

                            role = _CONTROL_ROLES.get(ct)
                            if role is not None and depth > 0:
                                rc = wintypes.RECT()
                                if vcall(elem, 75, ctypes.POINTER(wintypes.RECT))(elem, ctypes.byref(rc)) == 0:
                                    ew = rc.right - rc.left
                                    eh = rc.bottom - rc.top
                                    if ew >= 6 and eh >= 6 and rc.right > scr_x and rc.bottom > scr_y and rc.left < scr_x + scr_w and rc.top < scr_y + scr_h:
                                        bstr = ctypes.c_void_p()
                                        vcall(elem, 55, ctypes.POINTER(ctypes.c_void_p))(elem, ctypes.byref(bstr))
                                        name = ""
                                        if bstr.value:
                                            try:
                                                name = _normalize_label(ctypes.wstring_at(bstr.value))
                                            finally:
                                                oleaut32.SysFreeString(bstr)
                                        keep = (role not in ("Document", "Pane")) or bool(name)
                                        if keep and (name or role in ("Edit", "ComboBox", "Slider", "Button", "CheckBox")):
                                            foc = wintypes.BOOL()
                                            vcall(elem, 58, ctypes.POINTER(wintypes.BOOL))(elem, ctypes.byref(foc))
                                            en = wintypes.BOOL()
                                            vcall(elem, 60, ctypes.POINTER(wintypes.BOOL))(elem, ctypes.byref(en))
                                            cx = max(scr_x, rc.left)
                                            cy = max(scr_y, rc.top)
                                            cw = min(scr_x + scr_w, rc.right) - cx
                                            ch = min(scr_y + scr_h, rc.bottom) - cy
                                            if cw >= 6 and ch >= 6:
                                                local_buf.append(
                                                    UiElement(
                                                        som_id=0,
                                                        name=name,
                                                        role=role,
                                                        x=cx,
                                                        y=cy,
                                                        width=cw,
                                                        height=ch,
                                                        enabled=bool(en.value),
                                                        focused=bool(foc.value),
                                                    )
                                                )
                                                bfs.record_collect(in_doc)
                                                if len(local_buf) >= 8:
                                                    partial.extend(local_buf)
                                                    local_buf.clear()

                            if depth < 16 and not bfs.budget_exhausted():
                                child = ctypes.c_void_p()
                                if fn_first_child_bc(walker, elem, cache, ctypes.byref(child)) == 0 and child.value:
                                    sib_count = 0
                                    cur = child
                                    while cur.value:
                                        bfs.push(cur, depth + 1, child_in_doc)      # (the queue owns it from here on)
                                        sib_count += 1
                                        if sib_count >= 60 or cancel.is_set() or time.monotonic() >= deadline:
                                            break
                                        nxt_sib = ctypes.c_void_p()
                                        if fn_next_sib_bc(walker, cur, cache, ctypes.byref(nxt_sib)) != 0 or not nxt_sib.value:
                                            break
                                        cur = nxt_sib
                        finally:
                            release(elem)

                except Exception:
                    pass
                finally:
                    partial.extend(local_buf)
                    done_ev.set()               # (the caller need not wait for the clearing up)
                    for lane in (bfs.doc, bfs.chrome):
                        while lane:
                            release(lane.popleft()[0])

        def _guarded():
            try:
                _worker()
            except Exception as exc:            # without UIA she still has the picture
                print(f"[UIA] not available: {type(exc).__name__}: {exc}", flush=True)
                while True:
                    job = q.get()
                    if job is None:
                        break
                    job["done"].set()

        t = threading.Thread(target=_guarded, name="UiaSomWorker", daemon=True)
        t.start()
        _UIA_QUEUE = q
        return _UIA_QUEUE


def extract_foreground_elements(
    hwnd: int = 0,
    region: Optional[dict] = None,
    timeout_ms: int = 140,
    max_elements: int = 80,
) -> List[UiElement]:
    """Extract interactive UIA controls from the foreground window within `timeout_ms`."""
    q = _start_uia_worker()
    if q is None:
        return []
    reg = region or {"left": 0, "top": 0, "width": 1920, "height": 1080}
    partial: List[UiElement] = []
    cancel = threading.Event()
    done = threading.Event()
    job = {
        "hwnd": int(hwnd or 0),
        "region": reg,
        "max_elements": max_elements,
        "deadline": time.monotonic() + max(0.04, timeout_ms / 1000.0),
        "cancel": cancel,
        "partial": partial,
        "done": done,
    }
    try:
        q.put_nowait(job)
    except queue.Full:
        return []
    done.wait(timeout=max(0.05, (timeout_ms + 20) / 1000.0))
    cancel.set()
    snapshot = list(partial)
    return _finalize_candidates(snapshot, max_elements)
