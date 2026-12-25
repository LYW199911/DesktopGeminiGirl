import io
import base64
from typing import Optional, Tuple, Dict, Any
from PIL import Image
import mss
from config_manager import ConfigManager
from perception import private_view

_last_region: Optional[Dict[str, int]] = None


def last_capture_region() -> Optional[Dict[str, int]]:
    """Physical-pixel desktop rect of the latest capture (what the screenshot shows)."""
    return dict(_last_region) if _last_region else None


def looks_changed(jpeg: bytes, region: Dict[str, int], x: int, y: int, size: Tuple[int, int] = (200, 130)) -> bool:
    """Whether the screen around a physical point no longer shows what the screenshot of `region` did
    (scrolled, another tab, something opened over it). Unsure counts as changed."""
    try:
        shot = Image.open(io.BytesIO(jpeg)).convert("L")
        w, h = size
        left = max(region["left"], min(x - w // 2, region["left"] + region["width"] - w))
        top = max(region["top"], min(y - h // 2, region["top"] + region["height"] - h))
        kx, ky = shot.width / region["width"], shot.height / region["height"]
        old = shot.crop((int((left - region["left"]) * kx), int((top - region["top"]) * ky),
                         int((left + w - region["left"]) * kx), int((top + h - region["top"]) * ky)))
        with mss.mss() as sct:
            now = sct.grab({"left": left, "top": top, "width": w, "height": h})
        now = Image.frombytes("RGB", now.size, now.bgra, "raw", "BGRX").convert("L")
        small = (20, 13)
        a = old.resize(small, Image.Resampling.BOX).tobytes()
        b = now.resize(small, Image.Resampling.BOX).tobytes()
        return sum(abs(p - q) for p, q in zip(a, b)) / len(a) > 18
    except Exception as e:
        print(f"[ScreenCapture] cannot compare the screen: {e}", flush=True)
        return True


def enlarge(jpeg: bytes, region: Dict[str, int], x: int, y: int, part: Tuple[float, float] = (0.24, 0.2)) -> Tuple[str, Dict[str, float]]:
    """(base64 of the part of a screenshot around a physical point, twice as large; the part in physical pixels)."""
    img = Image.open(io.BytesIO(jpeg)).convert("RGB")
    kx, ky = img.width / region["width"], img.height / region["height"]
    w, h = max(60, int(img.width * part[0])), max(60, int(img.height * part[1]))
    left = int(max(0, min((x - region["left"]) * kx - w / 2, img.width - w)))
    top = int(max(0, min((y - region["top"]) * ky - h / 2, img.height - h)))
    buf = io.BytesIO()
    img.crop((left, top, left + w, top + h)).resize((w * 2, h * 2), Image.Resampling.BICUBIC).save(buf, format="JPEG", quality=90)
    return (base64.b64encode(buf.getvalue()).decode("utf-8"),
            {"left": region["left"] + left / kx, "top": region["top"] + top / ky, "width": w / kx, "height": h / ky})


def capture_screen_jpeg(
    max_width: int = 1440,
    quality: int = 82,
    crop_rect: Optional[Dict[str, int]] = None,
    allow: Optional[Tuple[str, str]] = None
) -> Optional[Tuple[bytes, str]]:
    """
    Capture the desktop screen according to user's capture_mode setting:
      - primary: Primary monitor (sct.monitors[1])
      - all_screens: All monitors combined (sct.monitors[0])
      - monitor_2: Secondary monitor if available
      - active_window: Crop to the active foreground window (across any monitor)
      - custom_region: Crop to user-selected [left, top, width, height]
    Private windows in it are blacked out (see private_view); `allow` is one the user asked her to look at anyway.
    Returns: (jpeg_bytes, base64_str), or None on failure or when next to nothing would be left to see.
    """
    try:
        cfg = ConfigManager()
        mode = cfg.get("capture_mode", "primary").strip()
        custom_rect = cfg.get("custom_capture_rect", [])

        with mss.mss() as sct:
            virtual_all = sct.monitors[0]

            if mode == "all_screens":
                box = virtual_all
            elif mode == "monitor_2" and len(sct.monitors) > 2:
                box = sct.monitors[2]
            elif mode == "custom_region" and isinstance(custom_rect, list) and len(custom_rect) == 4:
                lx, ty, rw, rh = [int(v) for v in custom_rect]
                if rw > 20 and rh > 20:
                    box = {"left": lx, "top": ty, "width": rw, "height": rh}
                else:
                    box = sct.monitors[1]
            elif mode == "active_window" and crop_rect and crop_rect.get("width", 0) > 100 and crop_rect.get("height", 0) > 100:
                left = max(virtual_all["left"], crop_rect["left"])
                top = max(virtual_all["top"], crop_rect["top"])
                right = min(virtual_all["left"] + virtual_all["width"], crop_rect["left"] + crop_rect["width"])
                bottom = min(virtual_all["top"] + virtual_all["height"], crop_rect["top"] + crop_rect["height"])
                w = right - left
                h = bottom - top
                if w > 80 and h > 80:
                    box = {"left": left, "top": top, "width": w, "height": h}
                else:
                    box = sct.monitors[1]
            else:
                # Default: primary monitor, or crop_rect if explicitly passed
                monitor = sct.monitors[1]
                if crop_rect and crop_rect.get("width", 0) > 200 and crop_rect.get("height", 0) > 200:
                    left = max(monitor["left"], crop_rect["left"])
                    top = max(monitor["top"], crop_rect["top"])
                    right = min(monitor["left"] + monitor["width"], crop_rect["left"] + crop_rect["width"])
                    bottom = min(monitor["top"] + monitor["height"], crop_rect["top"] + crop_rect["height"])
                    w = right - left
                    h = bottom - top
                    if w > 100 and h > 100:
                        box = {"left": left, "top": top, "width": w, "height": h}
                    else:
                        box = monitor
                else:
                    box = monitor

            blocklist = [str(w) for w in cfg.get("activity_blocklist", []) or []]
            before = private_view.windows_on_screen(blocklist, allow)       # (raises: then no picture at all)
            sct_img = sct.grab(box)
            after = private_view.windows_on_screen(blocklist, allow)        # one may just have come up, or moved
            global _last_region
            _last_region = {"left": int(sct_img.left), "top": int(sct_img.top),
                            "width": int(sct_img.width), "height": int(sct_img.height)}
            img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
            hidden = private_view.hide(img, box, before)
            if after != before:
                hidden = max(hidden, private_view.hide(img, box, after))
            if hidden > private_view.MOSTLY:
                return None

            # Downscale if wider than max_width to control latency
            if img.width > max_width:
                scale = max_width / float(img.width)
                new_size = (max_width, int(img.height * scale))
                img = img.resize(new_size, Image.Resampling.BILINEAR)

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            jpeg_bytes = buf.getvalue()
            b64_str = base64.b64encode(jpeg_bytes).decode("utf-8")
            return jpeg_bytes, b64_str
    except Exception as e:
        print(f"[ScreenCapture] Error capturing screen: {e}", flush=True)
        return None
