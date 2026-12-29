import os
import json
import datetime
import threading
import requests
from typing import Dict, Optional, Tuple
from app_paths import TOKEN_USAGE_DIR
from lang import tr

USAGE_DIR = TOKEN_USAGE_DIR

# Built-in reference pricing (USD per 1M tokens)
REFERENCE_PRICING_USD: Dict[str, Tuple[float, float]] = {
    "gemini-3.8-flash": (0.15, 0.60),
    "gemini-3.7-flash": (0.15, 0.60),
    "gemini-3-flash": (0.15, 0.60),
    "gemini-flash-latest": (0.15, 0.60),
    "gemini-4-hydrogen": (1.25, 5.00),
    "gemini-4-argon": (1.25, 5.00),
    "gemini-4-carbon": (1.25, 5.00),
    "gemini-4-neon": (0.30, 1.20),
    "claude-sonnet": (3.00, 15.00),
    "claude-opus": (15.00, 75.00),
    "gpt-oss-120b": (0.40, 1.60),
    "gpt-6-luna": (0.10, 0.50),
}


_ONLINE_PRICE_CACHE: Dict[str, Tuple[float, float, str]] = {}


def get_reference_unit_price(model: str, provider: str = "gemini") -> Tuple[float, float]:
    """Returns (input_usd_per_1m, output_usd_per_1m) based on model and provider."""
    if provider == "antigravity":
        return (0.0, 0.0)
    m = (model or "").lower().strip()
    if m in _ONLINE_PRICE_CACHE:
        pin, pout, _ = _ONLINE_PRICE_CACHE[m]
        return (pin, pout)
    for key, pair in REFERENCE_PRICING_USD.items():
        if key in m:
            return pair
    if "pro" in m or "argon" in m or "hydrogen" in m or "opus" in m:
        return (1.25, 5.00)
    return (0.15, 0.60)


def fetch_online_unit_price(model: str) -> Tuple[float, float, str]:
    """
    Fetches live public per-1M-token pricing from OpenRouter's public models API.
    Returns (input_usd_per_1m, output_usd_per_1m, matched_model_id).
    """
    r = requests.get("https://openrouter.ai/api/v1/models", timeout=10)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    target = (model or "").lower().split("/")[-1]
    best = None
    for item in r.json().get("data", []):
        mid = item.get("id", "")
        mid_low = mid.lower()
        if target and (mid_low == target or mid_low.endswith("/" + target) or target in mid_low):
            pricing = item.get("pricing", {})
            pin = float(pricing.get("prompt", 0) or 0) * 1_000_000
            pout = float(pricing.get("completion", 0) or 0) * 1_000_000
            best = (round(pin, 4), round(pout, 4), mid)
            if mid_low.endswith("/" + target) or mid_low == target:
                break
    if best:
        _ONLINE_PRICE_CACHE[(model or "").lower().strip()] = best
        return best
    in_p, out_p = get_reference_unit_price(model)
    res = (in_p, out_p, f"{model} (内置官方参考价)")
    _ONLINE_PRICE_CACHE[(model or "").lower().strip()] = res
    return res


def fetch_provider_balance(provider: str, api_key: str, custom_api_url: str = "") -> Dict:
    """
    Queries live account balance/credits when supported by the provider (OpenRouter or compatible relays).
    Returns dict with keys: supported (bool), message (str), remaining_usd (optional float).
    """
    prov = (provider or "").strip().lower()
    key = (api_key or "").strip()
    url_low = (custom_api_url or "").strip().lower()

    if prov in ("gemini", "vertex", "antigravity"):
        return {
            "supported": False,
            "message": tr("Google 官方 / Vertex / Antigravity 暂不提供 API Key 余额查询接口（请参考月度预算统计）"),
        }
    if not key:
        return {"supported": False, "message": tr("请先填写 API Key 再查询余额")}

    headers = {"Authorization": f"Bearer {key}"}
    # 1. OpenRouter
    if "openrouter.ai" in url_low or key.startswith("sk-or-"):
        try:
            r = requests.get("https://openrouter.ai/api/v1/credits", headers=headers, timeout=8)
            if r.status_code == 200:
                data = r.json().get("data", {})
                total_credits = float(data.get("total_credits", 0) or 0)
                total_usage = float(data.get("total_usage", 0) or 0)
                rem = max(0.0, total_credits - total_usage)
                return {
                    "supported": True,
                    "remaining_usd": rem,
                    "message": tr("OpenRouter 剩余额度: ${rem:.4f} (约 ¥{rem2:.2f} | 已用 ${total_usage:.4f} / 总额 ${total_credits:.4f})", rem=rem, rem2=rem * 7.25, total_usage=total_usage, total_credits=total_credits),
                }
        except Exception:
            pass
        r2 = requests.get("https://openrouter.ai/api/v1/key", headers=headers, timeout=8)
        if r2.status_code == 200:
            kd = r2.json().get("data", {})
            limit = kd.get("limit")
            usage = float(kd.get("usage", 0) or 0)
            if limit is not None:
                rem = max(0.0, float(limit) - usage)
                return {
                    "supported": True,
                    "remaining_usd": rem,
                    "message": tr("OpenRouter Key 剩余: ${rem:.4f} (约 ¥{rem2:.2f} | 已用 ${usage:.4f})", rem=rem, rem2=rem * 7.25, usage=usage),
                }
            return {"supported": True, "message": tr("OpenRouter Key 累计已用: ${usage:.4f} (无限额限制)", usage=usage)}
        raise RuntimeError(tr("OpenRouter 返回 HTTP {status_code}", status_code=r2.status_code))

    # 2. Generic OpenAI-compatible / OneAPI / NewAPI billing subscription endpoint
    if custom_api_url:
        base = custom_api_url.split("/v1/")[0].split("/chat/")[0].rstrip("/")
        for sub_path in ("/v1/dashboard/billing/subscription", "/dashboard/billing/subscription"):
            try:
                r = requests.get(base + sub_path, headers=headers, timeout=8)
                if r.status_code == 200:
                    d = r.json()
                    hard = d.get("hard_limit_usd")
                    if hard is not None:
                        hard_f = float(hard)
                        rem = None
                        try:
                            import datetime
                            end_d = datetime.date.today() + datetime.timedelta(days=1)
                            start_d = end_d - datetime.timedelta(days=99)
                            ur = requests.get(
                                f"{base}/v1/dashboard/billing/usage?start_date={start_d}&end_date={end_d}",
                                headers=headers, timeout=8,
                            )
                            if ur.status_code == 200:
                                used_usd = float(ur.json().get("total_usage", 0) or 0) / 100.0
                                rem = max(0.0, hard_f - used_usd)
                        except Exception:
                            pass
                        if rem is not None:
                            return {
                                "supported": True,
                                "remaining_usd": rem,
                                "message": tr("中转接口剩余: ${rem:.4f} (约 ¥{rem2:.2f} | 总额度 ${hard_f:.2f})", rem=rem, rem2=rem * 7.25, hard_f=hard_f),
                            }
                        return {"supported": True, "message": tr("中转接口总额度: ${hard_f:.2f}", hard_f=hard_f)}
            except Exception:
                continue

    return {"supported": False, "message": tr("当前中转接口未开放标准余额查询（已以本地预算估算为准）")}


class TokenTracker:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init()
        return cls._instance

    def _init(self):
        self._file_lock = threading.Lock()
        os.makedirs(USAGE_DIR, exist_ok=True)

    @staticmethod
    def _empty_stats() -> Dict:
        return {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "requests": 0,
            "estimated_cost_usd": 0.0,
        }

    @staticmethod
    def _day_file(dt: datetime.date) -> str:
        return os.path.join(USAGE_DIR, str(dt.year), f"{dt.month}月", f"{dt.day}.json")

    @staticmethod
    def _read_json(path: str) -> Dict:
        if not os.path.exists(path):
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    @classmethod
    def _accumulate_into(cls, acc: Dict, item: Dict):
        acc["prompt_tokens"] += int(item.get("prompt_tokens", 0) or 0)
        acc["completion_tokens"] += int(item.get("completion_tokens", 0) or 0)
        acc["total_tokens"] += int(item.get("total_tokens", 0) or 0)
        acc["requests"] += int(item.get("requests", 0) or 0)
        acc["estimated_cost_usd"] += float(item.get("estimated_cost_usd", 0.0) or 0.0)

    def get_usage_dir(self) -> str:
        os.makedirs(USAGE_DIR, exist_ok=True)
        return USAGE_DIR

    def record(self, prompt_tokens: int, completion_tokens: int, model: str, provider: str, cfg: dict,
               cost_usd: Optional[float] = None):
        """cost_usd: what it cost, where sound and pictures have prices of their own."""
        p_tok = max(0, int(prompt_tokens))
        c_tok = max(0, int(completion_tokens))
        if cfg.get("token_price_mode", "auto") == "custom":
            in_price = float(cfg.get("token_custom_input_price", 0.15))
            out_price = float(cfg.get("token_custom_output_price", 0.60))
            if str(cfg.get("token_price_currency", "USD")).upper() in ("CNY", "RMB"):
                in_price /= 7.25
                out_price /= 7.25
        else:
            in_price, out_price = get_reference_unit_price(model, provider)

        cost = (p_tok / 1_000_000.0) * in_price + (c_tok / 1_000_000.0) * out_price if cost_usd is None else float(cost_usd)
        today = datetime.date.today()
        path = self._day_file(today)
        with self._file_lock:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            day_data = self._empty_stats()
            day_data.update({k: v for k, v in self._read_json(path).items() if k in day_data})
            day_data["prompt_tokens"] += p_tok
            day_data["completion_tokens"] += c_tok
            day_data["total_tokens"] += (p_tok + c_tok)
            day_data["requests"] += 1
            day_data["estimated_cost_usd"] += cost
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(day_data, f, indent=2, ensure_ascii=False)
            except Exception:
                pass

    def get_summary(self, scope: str = "day") -> Dict:
        today = datetime.date.today()
        acc = self._empty_stats()
        with self._file_lock:
            if scope == "day":
                self._accumulate_into(acc, self._read_json(self._day_file(today)))
            elif scope == "month":
                month_dir = os.path.join(USAGE_DIR, str(today.year), f"{today.month}月")
                if os.path.isdir(month_dir):
                    for fn in os.listdir(month_dir):
                        if fn.endswith(".json"):
                            self._accumulate_into(acc, self._read_json(os.path.join(month_dir, fn)))
            else:
                if os.path.isdir(USAGE_DIR):
                    for root, _, files in os.walk(USAGE_DIR):
                        for fn in files:
                            if fn.endswith(".json"):
                                self._accumulate_into(acc, self._read_json(os.path.join(root, fn)))
        return acc
