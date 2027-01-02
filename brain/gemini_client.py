import os
import re
import json
import time
import base64
import shutil
import tempfile
import subprocess
import sys
import threading

IS_WIN = sys.platform == "win32"
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0
try:
    import requests
except ImportError:
    requests = None

# Google answers 5xx when the model is overloaded ("This model is currently experiencing high
# demand", 503) or briefly unwell. That passes in seconds, so wait and try again before giving up.
BUSY_STATUS = (500, 502, 503, 504)


def _post_busy_retry(url: str, waits=(2.0, 5.0), **kwargs):
    """requests.post, retried after each wait in `waits` while the server answers BUSY_STATUS."""
    for wait in (*waits, None):
        r = requests.post(url, **kwargs)
        if r.status_code not in BUSY_STATUS or wait is None:
            return r
        print(f"[GeminiEngine] server busy ({r.status_code}), retrying in {wait:.0f}s", flush=True)
        time.sleep(wait)


_verbatim = threading.local()       # .on: this thread asks for code, which must come back as it was written


_must_see = threading.local()       # .on: this thread asks about a picture; an answer without having seen it is worth nothing


def is_local_url(url: str) -> bool:
    """A model server on this computer (Ollama, LM Studio, …): most of them know no key."""
    from urllib.parse import urlsplit
    try:
        return (urlsplit(url if "//" in url else "//" + url).hostname or "") in ("localhost", "127.0.0.1", "::1")
    except ValueError:
        return False


def _once(text: str, endless: bool = False) -> str:
    """Up to where it begins to say the same again: small models can go round in circles. endless: it was cut off."""
    second = re.match(r"((?:\s*\[[a-z_]+\])*[^\[]*\w.*?)\s*\[[a-z_]+\]", text, flags=re.S)
    if second:                                  # a second feeling begins a second line: only the first is hers
        text = second.group(1) + "".join(re.findall(r"\s*\[REPLIES[^\]]*\]", text[second.end():])[-1:])
    parts, said = re.split(r"(?<=[。！？!?~\n])", text), set()
    for i, part in enumerate(parts):
        words = re.sub(r"\W", "", part)
        if len(words) >= 5 and words in said:
            return "".join(parts[:i]).strip()
        said.add(words)
    return "".join(parts[:2]).strip()[:120] if endless else text


def _tidy(text: str) -> str:
    """Her line without quotation marks around or in it."""
    if getattr(_verbatim, "on", False):
        return text.strip()
    return text.replace('"', '').replace('“', '').replace('”', '').strip()


def _gemini_config(model: str, temperature: float) -> dict:
    """Generation settings for one short line. Thinking counts against maxOutputTokens: a model that
    cannot switch it off needs room for it, or it ends with the line still unsaid."""
    m = model.lower()
    if "flash" in m or "2.5" in m or "3.8" in m:
        thinking = {"thinkingBudget": 0}
    else:
        thinking = {"thinkingLevel": "low"}
    return {"temperature": temperature, "maxOutputTokens": 8192, "thinkingConfig": thinking}


def _post_gemini(url: str, payload: dict, **kwargs):
    """_post_busy_retry, once more without the thinking setting if this model does not know it."""
    r = _post_busy_retry(url, json=payload, **kwargs)
    if r.status_code == 400 and "thinking" in r.text.lower():
        config = {k: v for k, v in payload["generationConfig"].items() if k != "thinkingConfig"}
        r = _post_busy_retry(url, json={**payload, "generationConfig": config}, **kwargs)
    return r


def _why_empty(result: dict) -> str:
    """Why a Gemini answer holds no text, for the log."""
    blocked = (result.get("promptFeedback") or {}).get("blockReason")
    if blocked:
        return f"请求被 Google 的安全过滤拦下了 ({blocked})"
    candidates = result.get("candidates") or [{}]
    reason = candidates[0].get("finishReason") or "没有说明原因"
    if reason == "MAX_TOKENS":
        thought = (result.get("usageMetadata") or {}).get("thoughtsTokenCount") or 0
        return f"输出额度用完了，其中思考占了 {thought} tokens (MAX_TOKENS)"
    return f"结束原因: {reason}"


class Busy(str):
    """What a test of the connection says when nothing is wrong here: the model has too many visitors."""


def _busy_test_message(service: str, model: str, r) -> str:
    return Busy(tr("{service} 暂时繁忙 ({status_code})：这是 Google 那边该模型 ({model}) 的临时高峰，"
                   "不是 API Key 或网络的问题。稍等一两分钟再测试，或先换一个模型。\n详情: {x}",
                   service=service, status_code=r.status_code, model=model, x=r.text[:140]))
from typing import Optional, Tuple, Dict, Any, List
import app_paths
from config_manager import ConfigManager
from lang import tr
from log_manager import get_log_manager
from .prompts import get_system_prompt, build_scene_prompt, build_interactive_prompt, in_language
from .context_memory import ContextMemoryManager
from .user_profile import SECRET_ITEM, UserProfileManager, without_secrets
from .intent import intent_prompt, idle_think_prompt, strip_intent
from . import chat_api, code_ideas, desktop_want, fresh_news, lm_studio, long_memory, pet_duo, picture_edit, picture_talk, quick_reply, relationship, speech_style, timers, web_search
from .emotions import EMOTIONS, split_emotion
from .agy_session import AgySession, NotWanted, Unsupported, list_models

def is_valid_gemini_key(key: str) -> bool:
    """校验 Google Gemini API Key 是否符合规范 (支持传统 AIza 开头与新版 AQ. 授权密钥)"""
    if not key:
        return False
    k = key.strip()
    return bool(re.match(r"^(AIza[A-Za-z0-9_-]{20,}|AQ\.[A-Za-z0-9_-]{15,}|AQ[\w.-]{15,})$", k))

# When nothing is chosen. The settings page asks agy for the real list; these stand in until then.
DEFAULT_AGY_MODEL = "gemini-4-hydrogen"
AGY_MODELS = ("gemini-4-neon", "gemini-4-carbon", "gemini-helium", "gemini-4-hydrogen",
              "claude-opus-5-5", "claude-sonnet-5-5")


class AntigravityEngineHelper:
    """Google Antigravity SDK & agy CLI 调度器 (直接消耗用户的 Antigravity 会员订阅算力)"""
    def __init__(self, config_mgr=None, logger=None):
        self.config_mgr = config_mgr
        self.logger = logger
        self._agy_bin = self._find_agy_binary()
        self.session = AgySession(logger)

    def reload(self):
        self._agy_bin = self._find_agy_binary()

    def _find_agy_binary(self, custom_path: Optional[str] = None) -> Optional[str]:
        # 0. 优先检查显式传入或配置的自定义 CLI 路径（必须是文件，且绝不接受 GUI 客户端 Antigravity.exe）
        def _resolve_user_path(raw: Optional[str]) -> Optional[str]:
            p = (raw or "").strip()
            if not p:
                return None
            is_gui = os.path.basename(p).lower() == "antigravity.exe"
            if os.path.isfile(p) and not is_gui:
                return p
            # 指向 GUI 可执行文件或目录时，在其所在目录/该目录下查找 CLI
            if is_gui:
                base_dir = os.path.dirname(p)
            elif os.path.isdir(p):
                base_dir = p
            else:
                return None
            for rel in ("bin/agy.exe", "resources/bin/agy.exe", "bin/agy.cmd", "resources/app/bin/agy.cmd"):
                cand = os.path.join(base_dir, *rel.split("/"))
                if os.path.isfile(cand):
                    return cand
            return None

        resolved = _resolve_user_path(custom_path)
        if resolved:
            return resolved
        if self.config_mgr:
            resolved = _resolve_user_path(self.config_mgr.get("antigravity_cli_path"))
            if resolved:
                return resolved

        # 1. 检查系统环境变量 PATH（仅匹配 CLI，严禁误匹配 GUI 客户端 Antigravity.exe）
        for binary in ("agy.exe", "agy.cmd", "agy.bat", "agy"):
            found = shutil.which(binary)
            if found and os.path.exists(found):
                return found

        # 2. Windows 常见安装与运行目录（仅 CLI 路径，排除 Electron GUI 的 Antigravity.exe）
        win_candidates = [
            os.path.expanduser("~/.gemini/bin/agy.exe"),
            os.path.expanduser("~/.gemini/bin/agy.cmd"),
            os.path.expanduser("~/.gemini/antigravity/bin/agy.exe"),
            os.path.expanduser("~/.gemini/antigravity/bin/agy.cmd"),
            os.path.expanduser("~/.antigravity/bin/agy.exe"),
            os.path.expanduser("~/.antigravity/bin/agy.cmd"),
            os.path.expanduser("~/AppData/Local/agy/bin/agy.exe"),
            os.path.expanduser("~/AppData/Local/Programs/antigravity/bin/agy.exe"),
            os.path.expanduser("~/AppData/Local/Programs/antigravity/bin/agy.cmd"),
            os.path.expanduser("~/AppData/Local/Programs/Antigravity/bin/agy.exe"),
            os.path.expanduser("~/AppData/Local/Programs/Antigravity/bin/agy.cmd"),
            os.path.expanduser("~/AppData/Local/Programs/antigravity/resources/bin/agy.exe"),
            os.path.expanduser("~/AppData/Local/Programs/antigravity/resources/app/bin/agy.cmd"),
            os.path.expanduser("~/AppData/Roaming/Antigravity/bin/agy-node.cmd"),
            os.path.expanduser("~/AppData/Roaming/npm/agy.cmd"),
        ]
        # 动态读取 Program Files 目录（含 x86），生成 Antigravity CLI 路径（exe 优先于 cmd）
        program_dirs = [d for d in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")) if d]
        if not program_dirs:
            program_dirs = [r"C:\Program Files"]
        for base in program_dirs:
            for sub in (("Antigravity", "bin"), ("Google", "Antigravity", "bin")):
                bin_dir = os.path.join(base, *sub)
                win_candidates.append(os.path.join(bin_dir, "agy.exe"))
                win_candidates.append(os.path.join(bin_dir, "agy.cmd"))
        # 去重并保持原有顺序
        _seen = set()
        _deduped = []
        for _c in win_candidates:
            _key = os.path.normcase(os.path.normpath(_c))
            if _key not in _seen:
                _seen.add(_key)
                _deduped.append(_c)
        win_candidates = _deduped

        # 3. macOS 与 Linux 常见安装路径
        posix_candidates = [
            os.path.expanduser("~/.gemini/bin/agy"),
            os.path.expanduser("~/.antigravity/bin/agy"),
            "/usr/local/bin/agy",
            "/opt/homebrew/bin/agy",
            "/usr/bin/agy",
            os.path.expanduser("~/.local/bin/agy"),
            "/Applications/Antigravity.app/Contents/Resources/app/bin/agy",
            "/Applications/Antigravity.app/Contents/Resources/bin/agy",
        ]

        candidates = win_candidates if IS_WIN else (posix_candidates + win_candidates)
        for p in candidates:
            if not p or os.path.basename(p).lower() == "antigravity.exe":
                continue
            if os.path.isfile(p):
                return p
        return None

    def list_models(self, custom_path: Optional[str] = None) -> List[str]:
        """The models agy offers this account now. Raises when it cannot tell."""
        agy = self._find_agy_binary(custom_path) if custom_path else self._agy_bin
        if not agy:
            raise RuntimeError(tr("没有找到 agy 命令行，请先在上面指定路径。"))
        return list_models(agy)

    def is_available(self) -> bool:
        try:
            import google.antigravity
            return True
        except ImportError:
            pass
        return self._agy_bin is not None and os.path.exists(self._agy_bin)

    def test_connection(self, model: str = DEFAULT_AGY_MODEL) -> Tuple[bool, str]:
        if not self.is_available():
            return False, tr("未检测到 Antigravity 运行环境 (未找到 agy 命令行或 google-antigravity SDK)。")
        try:
            text = self.chat(
                sys_prompt="You are a helpful assistant.",
                user_prompt="Say 'ping' in one word.",
                image_b64=None,
                model=model,
                timeout=60
            )
            if text and self.session.replaced(model):
                return True, (tr("连接成功！不过 Antigravity 已经没有 {model} 这个模型，会改用它的默认模型。"
                              "点一下「刷新模型」，再从列表里换一个。", model=model))
            if text:
                return True, tr("连接成功！Google Antigravity 订阅算力通道 ({model}) 响应正常，已使用您的本地会员订阅配额！", model=model)
            return False, tr("Antigravity 服务未返回内容。")
        except Exception as e:
            return False, tr("Antigravity 连接失败: {e}", e=e)

    def chat(
        self,
        sys_prompt: str,
        user_prompt: str,
        image_b64: Optional[str] = None,
        model: str = DEFAULT_AGY_MODEL,
        timeout: int = 75,
        quick: bool = False,
        wanted=lambda: True
    ) -> str:
        """quick: think little, for the pet's own short lines. wanted: see AgySession.ask."""
        if getattr(_verbatim, "on", False):         # someone's code goes only to the way that has no tools and keeps line breaks
            if not (self._agy_bin and os.path.exists(self._agy_bin)):
                raise RuntimeError("未检测到已安装的 Antigravity (agy) 命令行。")
            return self.session.ask(self._agy_bin, model, f"【系统人设与角色准则】\n{sys_prompt}\n\n{user_prompt}", image_b64, timeout, quick)

        # 1. 优先尝试使用官方 google-antigravity Python SDK
        try:
            import asyncio
            from google.antigravity import Agent, LocalAgentConfig, types
            return self._call_sdk(sys_prompt, user_prompt, image_b64, model)
        except ImportError:
            pass

        # 2. 降级使用 Antigravity 原生 CLI (agy) 进行系统级桥接
        if self._agy_bin and os.path.exists(self._agy_bin):
            prompt = f"【系统人设与角色准则】\n{sys_prompt}\n\n【用户与桌面场景】\n{user_prompt}"
            try:
                return self.session.ask(self._agy_bin, model, prompt, image_b64, timeout, quick, wanted)
            except Unsupported:
                if self.logger:
                    self.logger.warning("这个版本的 Antigravity CLI 较旧，改用较慢的方式调用。运行 agy update 更新后会更快、也更安全。")
            return self._call_cli(sys_prompt, user_prompt, image_b64, model, timeout=timeout)

        raise RuntimeError("未检测到已安装的 Antigravity (agy) 命令行或 google-antigravity SDK。")

    def warm(self, model: str, quick: bool):
        """Gets agy going while the user is still typing."""
        if self._agy_bin and os.path.exists(self._agy_bin):
            self.session.warm(self._agy_bin, model, quick)

    def can_search(self) -> bool:
        return bool(self._agy_bin and os.path.exists(self._agy_bin))

    def search(self, prompt: str, model: str, timeout: int, quick: bool) -> Tuple[str, bool]:
        """Only by the way that can be kept to searching: neither the SDK nor an old agy will do."""
        return self.session.search(self._agy_bin, model, prompt, timeout, quick)

    def _call_sdk(self, sys_prompt: str, user_prompt: str, image_b64: Optional[str], model: str) -> str:
        import asyncio
        from google.antigravity import Agent, LocalAgentConfig, types

        temp_img_path = None
        if image_b64:
            temp_dir = tempfile.gettempdir()
            temp_img_path = os.path.join(temp_dir, f"hagemi_screen_{int(time.time() * 1000)}.jpg")
            with open(temp_img_path, "wb") as f:
                f.write(base64.b64decode(image_b64))

        async def _run():
            config = LocalAgentConfig(
                system_instructions=sys_prompt,
                model=model
            )
            async with Agent(config) as agent:
                prompt_items = [user_prompt]
                if temp_img_path and os.path.exists(temp_img_path):
                    prompt_items.append(types.Image.from_file(temp_img_path))
                resp = await agent.chat(prompt_items)
                return await resp.text()

        try:
            return asyncio.run(_run())
        finally:
            if temp_img_path and os.path.exists(temp_img_path):
                try:
                    os.remove(temp_img_path)
                except Exception:
                    pass

    def _call_cli(self, sys_prompt: str, user_prompt: str, image_b64: Optional[str], model: str, timeout: int = 75) -> str:
        temp_img_path = None
        try:
            full_prompt = f"【系统人设与角色准则】\n{sys_prompt}\n\n【用户与桌面场景】\n{user_prompt}"
            if image_b64:
                temp_dir = tempfile.gettempdir()
                temp_img_path = os.path.join(temp_dir, f"hagemi_screen_{int(time.time() * 1000)}.jpg")
                with open(temp_img_path, "wb") as f:
                    f.write(base64.b64decode(image_b64))
                full_prompt += f"\n\n当前桌面截屏画面：@{temp_img_path}"

            use_shell = False
            if IS_WIN and self._agy_bin.lower().endswith((".cmd", ".bat")):
                use_shell = True
                # cmd.exe 会在换行处截断后续参数（如 --model），并展开 %VAR%，需清理
                full_prompt = full_prompt.replace("\r\n", "  ").replace("\n", "  ").replace("%", "%%")

            cmd = [
                self._agy_bin,
                "--print", full_prompt,
                "--model", model,
                "--disable-slash-commands",
                "--dangerously-skip-permissions"
            ]
            r = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                shell=use_shell,
                creationflags=CREATE_NO_WINDOW
            )
            if r.returncode == 0:
                out = r.stdout.strip()
                # 过滤可能夹带的 cli 内部日志或 thinking 标签
                own_tag = re.compile(r"\[\s*(" + "|".join(EMOTIONS) + r"|relieved|SILENT|INTENT|REPLIES|REMEMBER|FORGET|POINT|CLICK|DANMU|OPEN|WANT|SEARCH|BUDDY|BACK|CARRY_WINDOW)\b", re.I)
                lines = [l for l in out.splitlines()
                         if (not l.startswith("[") or own_tag.match(l)) and not l.startswith("Thinking:")]
                clean_text = "\n".join(lines).strip() or out
                return clean_text
            else:
                err_msg = r.stderr.strip() or r.stdout.strip()
                raise RuntimeError(f"agy 执行失败 (code {r.returncode}): {err_msg[:160]}")
        finally:
            if temp_img_path and os.path.exists(temp_img_path):
                try:
                    os.remove(temp_img_path)
                except Exception:
                    pass


class VertexAuthHelper:
    """Google Cloud Vertex AI 认证与 Token 调度器
    支持:
    1. Service Account JSON 密钥文件 (优先 google-auth，降级使用 cryptography 自签名 JWT)
    2. 本地 gcloud CLI 或 ADC 自动凭据 (免配置文件)
    3. 直接输入 Bearer Access Token (ya29...) 或 Vertex Express Mode API Key (AQ... / AIzaSy...)
    """
    def __init__(self, logger=None):
        self.logger = logger
        self._cached_token = None
        self._token_expiry = 0
        self._cached_project = None

    def get_auth(
        self,
        creds_file: Optional[str] = None,
        project_id: Optional[str] = None,
        api_key: Optional[str] = None
    ) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
        now = time.time()
        raw_key = (api_key or "").strip()

        # 1. 直接提供 OAuth2 Bearer Access Token (通常以 ya29. 开头)
        if raw_key.startswith("ya29."):
            proj = project_id or self._detect_gcloud_project()
            return raw_key, proj, None, None

        # 2. 传入了 Vertex Express Mode 或 GCP API Key (通常以 AIzaSy 或 AQ 开头)
        if raw_key and (raw_key.startswith("AIzaSy") or raw_key.startswith("AQ")):
            proj = project_id or self._detect_gcloud_project()
            return None, proj, raw_key, None

        # 3. 检查已缓存且尚未过期的 Bearer Token (留出 60s 缓冲)
        if self._cached_token and now < (self._token_expiry - 60):
            proj = project_id or self._cached_project or self._detect_gcloud_project()
            return self._cached_token, proj, None, None

        # 4. 指定了服务账号 JSON 密钥文件
        target_file = creds_file.strip() if creds_file else ""
        if target_file and os.path.exists(target_file):
            token, sa_proj, err = self._token_from_service_account(target_file)
            if token:
                self._cached_token = token
                self._token_expiry = now + 3500
                self._cached_project = sa_proj or project_id
                resolved_proj = project_id or sa_proj or self._cached_project
                return token, resolved_proj, None, None
            if err:
                return None, project_id, None, err

        # 5. 尝试通过 google-auth 读取本地 ADC (Application Default Credentials)
        token, adc_proj = self._token_from_adc()
        if token:
            self._cached_token = token
            self._token_expiry = now + 3500
            self._cached_project = adc_proj or project_id
            return token, (project_id or adc_proj), None, None

        # 6. 尝试通过 本地 gcloud CLI 自动获取 Access Token
        token, gc_proj = self._token_from_gcloud()
        if token:
            self._cached_token = token
            self._token_expiry = now + 3000
            self._cached_project = gc_proj or project_id
            return token, (project_id or gc_proj), None, None

        return None, project_id, None, (
            tr("未找到有效的 Vertex AI 凭据。请在控制台指定 Service Account JSON 密钥文件、"
            "在终端通过 'gcloud auth login' 登录，或填入 API Key。")
        )

    def _token_from_service_account(self, creds_file: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        try:
            with open(creds_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            sa_proj = data.get("project_id")

            # 优先尝试 google.oauth2.service_account 官方库
            try:
                from google.oauth2 import service_account
                import google.auth.transport.requests
                creds = service_account.Credentials.from_service_account_info(
                    data,
                    scopes=["https://www.googleapis.com/auth/cloud-platform"]
                )
                creds.refresh(google.auth.transport.requests.Request())
                return creds.token, sa_proj or getattr(creds, "project_id", None), None
            except ImportError:
                pass
            except Exception as e:
                if self.logger:
                    self.logger.warning(f"google-auth 解析服务账号失败，尝试内置签名降级: {e}")

            # 降级：利用 cryptography 库自签名 JWT 并向 Google OAuth2 端点兑换 Access Token
            try:
                from cryptography.hazmat.primitives import hashes
                from cryptography.hazmat.primitives.asymmetric import padding
                from cryptography.hazmat.primitives.serialization import load_pem_private_key

                client_email = data.get("client_email")
                private_key_pem = data.get("private_key", "").encode("utf-8")
                token_uri = data.get("token_uri", "https://oauth2.googleapis.com/token")

                if not client_email or not private_key_pem:
                    return None, sa_proj, tr("服务账号 JSON 格式不完整 (缺少 client_email 或 private_key)。")

                now = int(time.time())
                header = {"alg": "RS256", "typ": "JWT"}
                payload = {
                    "iss": client_email,
                    "scope": "https://www.googleapis.com/auth/cloud-platform",
                    "aud": token_uri,
                    "exp": now + 3600,
                    "iat": now
                }

                def b64url(b: bytes) -> str:
                    return base64.urlsafe_b64encode(b).decode("utf-8").rstrip("=")

                sig_input = f"{b64url(json.dumps(header).encode('utf-8'))}.{b64url(json.dumps(payload).encode('utf-8'))}".encode("utf-8")
                pkey = load_pem_private_key(private_key_pem, password=None)
                signature = pkey.sign(sig_input, padding.PKCS1v15(), hashes.SHA256())
                signed_jwt = f"{sig_input.decode('utf-8')}.{b64url(signature)}"

                r = requests.post(
                    token_uri,
                    data={
                        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                        "assertion": signed_jwt
                    },
                    timeout=12
                )
                if r.status_code == 200:
                    token_data = r.json()
                    return token_data.get("access_token"), sa_proj, None
                else:
                    return None, sa_proj, tr("向 Google 兑换 OAuth Token 失败 ({status_code}): {x}", status_code=r.status_code, x=r.text[:120])
            except ImportError:
                return None, sa_proj, tr("未安装 google-auth 或 cryptography 依赖库，无法解析服务账号密钥。")
            except Exception as e:
                return None, sa_proj, tr("服务账号自签名异常: {e}", e=e)

        except Exception as e:
            return None, None, tr("读取服务账号 JSON 文件异常: {e}", e=e)

    def _token_from_adc(self) -> Tuple[Optional[str], Optional[str]]:
        try:
            import google.auth
            import google.auth.transport.requests
            creds, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            creds.refresh(google.auth.transport.requests.Request())
            return creds.token, project
        except Exception:
            return None, None

    def _token_from_gcloud(self) -> Tuple[Optional[str], Optional[str]]:
        try:
            cmd = "gcloud.cmd auth print-access-token" if os.name == "nt" else "gcloud auth print-access-token"
            r = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=CREATE_NO_WINDOW
            )
            if r.returncode == 0:
                token = r.stdout.strip()
                if token and not token.startswith("ERROR"):
                    proj = self._detect_gcloud_project()
                    return token, proj
        except Exception:
            pass
        return None, None

    def _detect_gcloud_project(self) -> Optional[str]:
        try:
            cmd = "gcloud.cmd config get-value project" if os.name == "nt" else "gcloud config get-value project"
            r = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=6,
                creationflags=CREATE_NO_WINDOW
            )
            p = r.stdout.strip()
            if p and "(unset)" not in p and not p.startswith("ERROR"):
                return p
        except Exception:
            pass
        return None


class GeminiCritiqueEngine:
    watching: Optional[desktop_want.Watching] = None    # what the user let her open

    def __init__(self):
        self.config_mgr = ConfigManager()
        self.context_memory = ContextMemoryManager()
        self.user_profile = UserProfileManager()
        self.long_memory = long_memory.LongMemory.instance()
        self.logger = get_log_manager()
        self.vertex_auth = VertexAuthHelper(logger=self.logger)
        self.antigravity_helper = AntigravityEngineHelper(config_mgr=self.config_mgr, logger=self.logger)

    @property
    def provider(self) -> str:
        prov = self.config_mgr.get("api_provider", "").strip().lower()
        if prov in ("antigravity", "agy", "google_antigravity"):
            return "antigravity"
        if prov in ("vertex", "vertex_ai", "google_cloud", "gcp"):
            return "vertex"
        if prov in ("gemini", "google"):
            return "gemini"
        if prov in ("openai_compatible", "openai", "openrouter"):
            return "openai_compatible"

        # 兜底识别
        key = self.api_key
        if key.startswith("AIza") or key.startswith("AQ"):
            return "gemini"
        if key.startswith("sk-"):
            return "openai_compatible"
        return "gemini"

    @property
    def api_key(self) -> str:
        key = self.config_mgr.get("api_key", "").strip()
        if not key and str(self.config_mgr.get("api_provider", "")).strip().lower() == "openai_compatible" and is_local_url(self.custom_url):
            return "local"
        return key

    @property
    def model(self) -> str:
        if self.provider == "antigravity":
            default_model = DEFAULT_AGY_MODEL
        elif self.provider == "vertex":
            default_model = "gemini-4-argon"
        else:
            default_model = "gemini-3.8-flash"
        return self.config_mgr.get("model", default_model).strip()

    @property
    def custom_url(self) -> str:
        return self.config_mgr.get("custom_api_url", "https://openrouter.ai/api/v1").strip()

    @property
    def vertex_project_id(self) -> str:
        return self.config_mgr.get("vertex_project_id", "").strip()

    @property
    def vertex_location(self) -> str:
        return self.config_mgr.get("vertex_location", "global").strip()

    @property
    def vertex_credentials_file(self) -> str:
        return self.config_mgr.get("vertex_credentials_file", "").strip()

    @property
    def timeout(self) -> int:
        try:
            return max(5, int(self.config_mgr.get("api_timeout", 35)))
        except (ValueError, TypeError):
            return 35

    def test_connection(
        self,
        key: Optional[str] = None,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        custom_url: Optional[str] = None,
        vertex_location: Optional[str] = None,
        vertex_project_id: Optional[str] = None,
        vertex_creds_file: Optional[str] = None,
        timeout: Optional[int] = None
    ) -> Tuple[bool, str]:
        """测试各渠道的算力可用性。"""
        req_timeout = timeout or self.timeout
        test_prov = (provider or self.provider).strip().lower()
        test_key = key.strip() if key is not None else self.api_key
        test_model = (model or self.model).strip()
        test_url = (custom_url or self.custom_url).strip()

        if test_prov in ("antigravity", "agy", "google_antigravity"):
            self.antigravity_helper.reload()
            return self.antigravity_helper.test_connection(model=test_model)

        if test_prov in ("vertex_ai", "google_cloud", "gcp"):
            test_prov = "vertex"

        if test_prov == "openai_compatible":
            if not test_key and not is_local_url(test_url):
                return False, tr("API Key 不能为空！")
            test_key = test_key or "local"
            endpoint = chat_api.base(test_url) + "/chat/completions"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {test_key}",
                "HTTP-Referer": "https://github.com/LYW199911/DesktopGeminiGirl",
                "X-Title": "HaGemi Desktop Pet"
            }
            payload = {
                "model": chat_api.model_name(test_model, test_url),
                "messages": [{"role": "user", "content": "ping"}],
                "temperature": float(self.config_mgr.get("temperature", 0.88)),      # as in a real request: a model may refuse it
                "max_tokens": 16
            }
            try:
                r = chat_api.post(endpoint, payload, headers, req_timeout, local=is_local_url(test_url))
                if r.status_code == 200:
                    return True, tr("连接成功！{test_model} 算力响应正常。", test_model=test_model)
                else:
                    return False, chat_api.trouble(r.status_code, r.text, test_url, test_key, test_model)
            except Exception as e:
                return False, tr("网络连接超时或错误: {e}", e=e)

        elif test_prov == "vertex":
            loc = (vertex_location or self.vertex_location).strip() or "global"
            creds_f = vertex_creds_file if vertex_creds_file is not None else self.vertex_credentials_file
            proj = (vertex_project_id if vertex_project_id is not None else self.vertex_project_id).strip()

            token, resolved_proj, auth_key, err = self.vertex_auth.get_auth(
                creds_file=creds_f,
                project_id=proj,
                api_key=test_key
            )
            if not token and not auth_key:
                return False, err or tr("未能获取有效的 Vertex AI 认证凭据！")
            if not resolved_proj:
                return False, tr("未能识别到 Google Cloud 项目 ID (Project ID)！请在输入框中填入 GCP Project ID。")

            host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
            url = f"https://{host}/v1beta1/projects/{resolved_proj}/locations/{loc}/publishers/google/models/{test_model}:generateContent"
            if auth_key and not token:
                url += f"?key={auth_key}"

            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            if auth_key and not token:
                headers["x-goog-api-key"] = auth_key

            payload = {
                "contents": [{"role": "user", "parts": [{"text": "ping"}]}],
                "generationConfig": {"maxOutputTokens": 10}
            }
            try:
                r = _post_busy_retry(url, waits=(2.0,), json=payload, headers=headers, timeout=req_timeout)
                if r.status_code == 200:
                    return True, tr("连接成功！Google Cloud Vertex AI ({test_model}) [项目: {resolved_proj}, 区域: {loc}] 响应正常！", test_model=test_model, resolved_proj=resolved_proj, loc=loc)
                else:
                    err_text = r.text[:180]
                    if r.status_code == 403:
                        return False, tr("Vertex AI 权限受限 (403): 请检查该服务账号是否具备 roles/aiplatform.user 权限并已关联有效结算账户。\n详情: {err_text}", err_text=err_text)
                    elif r.status_code == 404:
                        return False, tr("Vertex AI 资源未找到 (404): 模型 {test_model} 可能在该区域暂未上线，推荐将区域调整为 global。\n详情: {err_text}", test_model=test_model, err_text=err_text)
                    elif r.status_code in BUSY_STATUS:
                        return False, _busy_test_message("Vertex AI", test_model, r)
                    return False, tr("Vertex AI 返回错误 ({status_code}): {err_text}", status_code=r.status_code, err_text=err_text)
            except Exception as e:
                return False, tr("Vertex AI 网络连接超时或错误: {e}", e=e)

        else:
            # Google Gemini AI Studio native (对照官方 AQ. 开头密钥标准 cURL 格式)
            if not test_key:
                return False, tr("API Key 不能为空！")

            # 兼容转换：若配置中残留了已下线的旧版模型或 Antigravity 专属后缀，自动修正为现行主力模型
            if any(tag in test_model for tag in ("2.5", "2.0", "1.5")) or test_model.startswith("gemini-3.8-flash-"):
                test_model = "gemini-3.8-flash"

            url = f"https://generativelanguage.googleapis.com/v1beta/models/{test_model}:generateContent?key={test_key}"
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": test_key
            }
            payload = {
                "contents": [
                    {
                        "parts": [
                            {"text": "ping"}
                        ]
                    }
                ]
            }
            try:
                r = _post_busy_retry(url, waits=(2.0,), json=payload, headers=headers, timeout=req_timeout)
                if r.status_code == 200:
                    return True, tr("连接成功！Google Gemini ({test_model}) 算力响应正常。", test_model=test_model)
                elif r.status_code == 404:
                    return False, tr("模型未找到 (404): AI Studio 暂不支持该模型 ({test_model})，请在设置中选择 'gemini-3.8-flash' 或 'gemini-4-argon'！\n详情: {x}", test_model=test_model, x=r.text[:140])
                elif r.status_code == 429:
                    return False, tr("算力超限/服务器繁忙 (429): Google AI Studio 免费额度已达限额 (每分钟 10~15 次) 或高峰期算力繁忙。建议稍后重试或切换至 Antigravity 订阅通道！\n详情: {x}", x=r.text[:140])
                elif r.status_code == 400:
                    return False, tr("参数或密钥错误 (400): 请检查 API Key 是否准确无误。\n详情: {x}", x=r.text[:140])
                elif r.status_code == 403:
                    return False, tr("权限或地区受限 (403): 请检查该 API Key 是否启用，或当前网络节点是否支持 Google AI Studio。\n详情: {x}", x=r.text[:140])
                elif r.status_code in BUSY_STATUS:
                    return False, _busy_test_message("Gemini", test_model, r)
                else:
                    return False, tr("Gemini API 返回错误 ({status_code}): {x}", status_code=r.status_code, x=r.text[:140])
            except Exception as e:
                return False, tr("网络连接超时或错误: {e}", e=e)

    def _dev_agent_on(self) -> bool:
        return bool(self.config_mgr.get("dev_desktop_agent_enabled", False)
                    and self.config_mgr.get("dev_agent_disclaimer_accepted", False))

    def may_click(self) -> bool:
        """Whether the user lets her open things at all (each click is still judged on its own)."""
        return (IS_WIN and self._dev_agent_on()
                and self.config_mgr.get("dev_agent_permission_level", "observe_only") != "observe_only")

    def _append_dev_agent_prompt(self, sys_prompt: str, scene: str = "", with_screenshot: bool = False,
                                 wish: bool = False, title: str = "") -> str:
        """wish: she is looking around by herself, and may say what she would like to open."""
        if not self._dev_agent_on():
            return sys_prompt
        lines = ["【Dev 桌面互动指令（可选，仅在确实需要时附在回复末尾，不要解释标签本身）】"]
        if with_screenshot:
            lines.append("- 若你想指出画面上的具体位置/按钮/报错，可在回复末尾附带 `[POINT:x,y,简短标签]`（x 和 y 为截图上 0~1000 的坐标）。")
        if bool(self.config_mgr.get("window_carry_enabled", False)):
            lines.append("- 若你想调皮地扛起/挪动当前非最大化窗口，可在回复末尾附带 `[CARRY_WINDOW]`（仅在互动有趣时偶尔使用）。")
        if len(lines) == 1:
            lines = []
        if wish and self.config_mgr.get("code_ideas_enabled", False) and self.config_mgr.get("code_folder", "") and (scene == "work" or code_ideas.code_in_title(title)):
            lines.append(code_ideas.OFFER_PROMPT)
        if scene == "game":
            lines.append(desktop_want.GAME_PROMPT)
        elif wish and with_screenshot and self.may_click():
            lines.append(desktop_want.WANT_PROMPT)
        return "\n\n".join([sys_prompt] + (["\n".join(lines)] if lines else []))

    def _watching_prompt(self, window_title: str) -> str:
        w = self.watching
        if w is None:
            return ""
        here = w.going_on(window_title)
        if not here and w.over():
            self.watching = None
        return w.prompt() if here else ""

    def _intent_flags(self):
        cfg = self.config_mgr
        walk, fly = cfg.move_modes()
        dev = bool(cfg.get("dev_desktop_agent_enabled", False)) and bool(cfg.get("dev_agent_disclaimer_accepted", False))
        win = dev and bool(cfg.get("window_interaction_enabled", False))
        push = dev and bool(cfg.get("window_carry_enabled", False))
        return walk, fly, win, push

    def _append_intent_prompt(self, sys_prompt: str, with_screenshot: bool) -> str:
        """Lets the model choose where she looks / goes / what she does (config: ai_intent_enabled)."""
        if not bool(self.config_mgr.get("ai_intent_enabled", True)):
            return sys_prompt
        if self.config_mgr.get("pet_mode", "dynamic") != "dynamic":
            return sys_prompt
        walk, fly, win, push = self._intent_flags()
        return sys_prompt + "\n\n" + intent_prompt(with_screenshot, walk, fly, win, push)

    @staticmethod
    def _vary(text: str, recent, custom_prompt: str, keep: str = "") -> str:
        """No repeated opener; a persona the user wrote may want one, so that is left alone."""
        return text if (custom_prompt or "").strip() else speech_style.drop_repeated_opener(text, recent, keep)

    def _persona_prompt(self, pet_name: str) -> str:
        """The user's own prompt as it is, or the preset with what she has learned to be like."""
        custom = self.config_mgr.get("custom_system_prompt", "") or ""
        catchphrases = self.config_mgr.get("catchphrases", ["喵~", "喵？！", "哼~", "盯——"])
        style = self.config_mgr.get("persona_style", "元气毒舌 (默认)")
        prompt = get_system_prompt(pet_name, catchphrases, custom, persona_style=style)
        grown = "" if custom.strip() else self.long_memory.persona_prompt()
        return "\n\n".join(x for x in (prompt, self._bond_prompt(), grown) if x)

    def _bond_prompt(self) -> str:
        custom = str(self.config_mgr.get("custom_system_prompt", "") or "")
        return relationship.prompt(self.config_mgr.get, custom_persona=bool(custom.strip()))

    def _addressed(self, sys_prompt: str, user_prompt: str, *keep: str) -> Tuple[str, str]:
        """Both prompts with what she calls the user in place of 「主人」 (brain/relationship.py).
        keep: words of others in them, which stay as they are."""
        get = self.config_mgr.get
        keep = (get("custom_system_prompt", "") or "", self._bond_prompt()) + keep
        return in_language(relationship.reword(sys_prompt, get, keep), relationship.reword(user_prompt, get, keep), get)

    # ---- the second pet (brain/pet_duo.py) ----
    partner = None                              # pet_duo.Partner while there is one

    def _partner_prompt(self, comment: str = "") -> str:
        return self.partner.prompt(comment) if self.partner and not self.at_home() else ""

    def _with_partner(self, text: str, comment: str = "") -> str:
        """A model on this computer is asked for the other pet's words by themselves, like for the quick replies."""
        p, line = self.partner, re.sub(r"\[[^\]]*\]|【[^】]*】", "", text or "").strip()
        if not p or not line or not self.at_home() or not p.due(comment):
            return text
        happened = f"{p.a}刚对主人说：{line}\n抓住她说的某一点接一句，可以反驳她、替主人说话。"
        return f"{text} {self._small_line(p.b, pet_duo.about(self.config_mgr, p.a), p.a, happened, line)}".strip()

    def _small_line(self, me: str, about: str, other: str, happened: str, *keep: str) -> str:
        """「[BUDDY: …]」 with what one of the two says to it, from a model on this computer; "" without an answer."""
        said = self._ask_small(*self._addressed(pet_duo.ask_line(me, about, other), happened, *keep), 1.0)
        emotion, words = split_emotion(pet_duo.split(said.strip().split("\n")[0])[0])
        return f"[BUDDY: {emotion}|{words}]" if words else ""

    def _words(self, sys_prompt: str, user_prompt: str) -> str:
        """A short text without a picture; "" if the AI could not be reached. Not for the GUI thread."""
        if self.provider not in ("vertex", "antigravity") and not self.api_key:
            return ""
        name = self.config_mgr.get("pet_name", "哈Gemi")
        if self.provider == "antigravity":
            text = self._call_antigravity(sys_prompt, user_prompt, None, name, quick=self._quick())
        else:
            text = {"openai_compatible": self._call_openai_compatible, "vertex": self._call_vertex_ai}.get(
                self.provider, self._call_gemini_native)(sys_prompt, user_prompt, None, name)
        return "" if speech_style.is_failure(text) or speech_style.not_set_up(text) else text or ""

    def second_reply(self, comment: str) -> str:
        """The second pet answers the user: 「[emotion] words」, perhaps with what the main one adds; "" without an answer."""
        p, cfg = self.partner, self.config_mgr
        before = [h.get("text", "") for h in self.context_memory.history[-6:] if time.time() - float(h.get("time", 0) or 0) < 1800]
        kind = p.overhears(comment)
        to = {"secret": f"悄悄对{p.b}说，{p.a}没听见", "caught": f"悄悄对{p.b}说，被{p.a}听见了"}.get(kind, f"对{p.b}说")
        self.context_memory.record_user_comment("general", "", f"（{to}）{comment}", with_second=True)
        user = "\n".join((["刚才的对话："] + before + [""] if before else []) + [f"主人对你说：{comment}"])
        small = self.at_home()
        ask = pet_duo.ask_answer(cfg, p.a, pet_duo.main_about(cfg), p.b, {"caught": "secret", "secret": "secret"}.get(kind, "") if small else kind)
        text = self._words(*self._addressed(ask, user, comment, str(cfg.get("second_pet_character_text", "") or "")))
        if small and text and kind in ("caught", "gossip"):
            what = "以为你听不见，其实你全听见了" if kind == "caught" else "话里提到了你"
            text += " " + self._small_line(p.a, pet_duo.main_about(cfg), p.b, f"主人对{p.b}说：{comment}\n{what}。你插一句嘴。", comment)
        return text

    def pet_talk(self, title: str, day: str = "", b_first: bool = True) -> tuple:
        """A short talk between the two (pet_duo.read_talk); () without an answer."""
        p, cfg = self.partner, self.config_mgr
        ask = pet_duo.ask_talk(cfg, p.a, pet_duo.main_about(cfg), p.b, b_first)
        said = [h.get("text", "") for h in self.context_memory.history[-4:]]
        user = "\n".join(x for x in (f"现在是{day}。" if day else "", f"主人开着的窗口：{title}。可以聊它，也可以不聊。" if title else "",
                                     "最近说过的话（别重复）：" + " / ".join(said) if said else "", "写吧。") if x)
        _verbatim.on = True                     # several lines, each with a feeling
        try:
            return pet_duo.read_talk(self._words(*self._addressed(ask, user, title, str(cfg.get("second_pet_character_text", "") or ""))))
        finally:
            _verbatim.on = False

    def _reply_prompt(self) -> str:
        on = self.config_mgr.get("quick_replies_enabled", True) and self.config_mgr.get("enable_bubble", True)
        return quick_reply.PROMPT if on and not self.at_home() else ""

    def at_home(self) -> bool:
        return self.provider == "openai_compatible" and is_local_url(self.custom_url)

    def _ask_small(self, system: str, words: str, temperature: float) -> str:
        """One short question to a model on this computer; "" if it does not answer."""
        payload = {"model": self.model, "temperature": temperature, "max_tokens": 80, "reasoning_effort": "none",
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": words}]}
        try:
            r = chat_api.post(chat_api.base(self.custom_url) + "/chat/completions", payload,
                              {"Authorization": f"Bearer {self.api_key}"}, (3, 8), local=True)
            return (r.json()["choices"][0]["message"].get("content") or "") if r.status_code == 200 else ""
        except (requests.exceptions.RequestException, ValueError, LookupError, TypeError, AttributeError):
            return ""

    def _orders(self, comment: str, menu: str, status: str) -> tuple:
        """(the tags for what the user wants done to the computer, what she is told about it). Only a model on this
        computer is asked beforehand; the others get the whole list and decide while they answer."""
        if not self.at_home() or not menu:
            return "", desktop_want.system_prompt(menu, status)
        said = self._ask_small(desktop_want.ORDER_PROMPT.format(menu=menu, status=status), f"主人说：{comment}", 0) \
            if desktop_want.may_order(comment) else "[NONE]"
        if not said:
            return "", desktop_want.system_prompt(menu, status)
        from perception import system_actions
        todo = system_actions.pick(desktop_want.parse_tags(said)[1].get("sys"))
        tags = "".join(f"[SYS: {k}]" if n is None else f"[SYS: {k}={n}]" for k, n in todo)
        return tags, desktop_want.ordered_prompt("，".join(system_actions.title(k, n) for k, n in todo), status)

    def _with_replies(self, text: str, comment: str = "") -> str:
        """A model on this computer is asked for the quick replies by themselves: better ones, for less than a second."""
        on = self.config_mgr.get("quick_replies_enabled", True) and self.config_mgr.get("enable_bubble", True)
        line = re.sub(r"\[[^\]]*\]|【[^】]*】", "", text or "").strip()
        if not on or not line or not self.at_home() or quick_reply.parse_replies(text)[1]:
            return text
        said = self._ask_small(*in_language(relationship.reword(quick_reply.OWN_PROMPT, self.config_mgr.get),
                                            (f"（主人刚才说：{comment}）\n" if comment else "") + line, self.config_mgr.get), 1.0)
        replies = quick_reply.parse_replies(said)[1]
        return f"{quick_reply.strip_replies(text)} [REPLIES: {'|'.join(replies)}]" if replies else text

    def generate_idle_thought(self, ctx: dict) -> str:
        """Her own free time: a cheap text-only call deciding what she wants to do next."""
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")
        if self.provider not in ("vertex", "antigravity") and not self.api_key:
            return ""
        sys_prompt = self._persona_prompt(pet_name)
        walk, fly, win, push = self._intent_flags()
        sys_prompt = sys_prompt + "\n\n" + intent_prompt(False, walk, fly, win, push)
        sys_prompt, user_prompt = self._addressed(sys_prompt, idle_think_prompt(ctx, pet_name), str(ctx.get("title", "") or ""))
        if self.provider == "openai_compatible":
            return self._call_openai_compatible(sys_prompt, user_prompt, None, pet_name)
        if self.provider == "vertex":
            return self._call_vertex_ai(sys_prompt, user_prompt, None, pet_name)
        if self.provider == "antigravity":
            return self._call_antigravity(sys_prompt, user_prompt, None, pet_name, quick=self._quick())
        return self._call_gemini_native(sys_prompt, user_prompt, None, pet_name)

    def remark_on(self, task: str) -> str:
        """Her words about what `task` tells her, with their emotion tag; "" if the AI could not be reached.
        Nothing else is sent: no picture, no window, no history. Not for the GUI thread."""
        if self.provider not in ("vertex", "antigravity") and not self.api_key:
            return ""
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")
        call = {"openai_compatible": self._call_openai_compatible, "vertex": self._call_vertex_ai,
                "antigravity": self._call_antigravity}.get(self.provider, self._call_gemini_native)
        text = call(*self._addressed(self._persona_prompt(pet_name), task), None, pet_name)
        failed = speech_style.is_failure(text) or speech_style.not_set_up(text)
        return "" if failed else strip_intent(desktop_want.strip_tags(quick_reply.strip_replies(text)))

    def locate_button(self, image_b64: str, what: str):
        """(x, y) in 0..1 of a small button on an enlarged piece of the screen, or None. Not for the GUI thread."""
        call = {"openai_compatible": self._call_openai_compatible, "vertex": self._call_vertex_ai,
                "antigravity": self._call_antigravity}.get(self.provider, self._call_gemini_native)
        text = call("你负责在截图里找按钮的准确位置，只按要求的格式回答。", desktop_want.LOCATE_PROMPT.format(what=what), image_b64,
                    self.config_mgr.get("pet_name", "哈Gemi"))
        spot = desktop_want.parse_tags(text)[1].get("point")
        return spot[:2] if spot else None

    PICTURE_TITLE = "主人框给她看的图"           # what the talk about them is remembered under

    def ask_about_picture(self, image_b64: str, size: Tuple[int, int], question: str = "", turns=(),
                          wanted=lambda: True, whole: bool = False, edited: bool = False) -> "picture_talk.Answer":
        """What she says about the still screen, or (not `whole`) the piece framed of it, and her marks on it, or how it is to be
        changed. One request. turns: picture_talk.Turn, earlier questions about the same picture. edited: she has changed it
        before. Not for the GUI thread."""
        if self.provider not in ("vertex", "antigravity") and not self.api_key:
            return picture_talk.Answer(tr("[curious] 喵？还没有填 API Key，我没法看图。到设置的「AI 模型」里填上再问我~"), (), True)
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")
        call = {"openai_compatible": self._call_openai_compatible, "vertex": self._call_vertex_ai,
                "antigravity": self._call_antigravity}.get(self.provider, self._call_gemini_native)
        prompts = self._addressed(self._persona_prompt(pet_name), picture_talk.prompt(size, question, turns, whole, edited), question,
                                  *(w for t in turns for w in (t.question, t.said, t.edit)))
        how = {"quick": self._quick(), "wanted": wanted} if self.provider == "antigravity" else {}       # (as expect_reply has got it ready)
        _must_see.on = True
        try:
            text = call(*prompts, image_b64, pet_name, **how)
        finally:
            _must_see.on = False
        if speech_style.is_failure(text):
            return picture_talk.Answer(text, (), True)
        answer = picture_talk.read(text)
        if answer.edit and not question:            # nobody has asked for it, whatever the picture says
            answer = answer._replace(edit="")
        elif answer.edit:
            why_not = self.cannot_edit()
            answer = answer._replace(text=why_not or answer.text or tr("[happy] 我来改，稍等喵~"), edit="" if why_not else answer.edit)
        if not answer.text and not answer.marks:
            return picture_talk.Answer(self._nothing_said("回答里没有话也没有标记"), (), True)
        if not answer.failed and wanted():          # the words alone: neither the picture nor the marks are kept
            self.context_memory.record_user_comment("general", self.PICTURE_TITLE, question or "（定住屏幕给她看，没说话）")
            self.context_memory.record_critique("general", self.PICTURE_TITLE, split_emotion(answer.text)[1], pet_name=pet_name)
        return answer

    def cannot_edit(self) -> str:
        """What she says if the service that is set up makes no pictures, else ""."""
        way = picture_edit.way(self.provider, self.custom_url)
        return "" if way and (way != "antigravity" or self.antigravity_helper.can_search()) else picture_edit.UNABLE

    def edit_picture(self, img, wish: str, wanted=lambda: True):
        """The picture changed as she has put the user's wish. One request, no second try. Raises picture_edit.Trouble.
        Not for the GUI thread: it takes from 20 seconds to a few minutes."""
        way, start = picture_edit.way(self.provider, self.custom_url), time.time()
        if not way:
            raise picture_edit.Trouble(picture_edit.UNABLE)
        picture, wish, used = picture_edit.pack(img), f"{wish}\n{picture_edit.KEEP}", {}
        large, model = max(img.size) > picture_edit.FINE, picture_edit.MODELS.get(way, "antigravity")
        if way == "antigravity":
            try:
                data = self.antigravity_helper.session.edit_picture(self.antigravity_helper._agy_bin, self.model or DEFAULT_AGY_MODEL,
                                                                    picture, wish, picture_edit.TIMEOUT, wanted)
            except Unsupported as e:
                raise picture_edit.Trouble(picture_edit.OLD_AGY, str(e)) from None
            except TimeoutError as e:
                raise picture_edit.Trouble(picture_edit.SLOW, str(e)) from None
            except NotWanted:
                raise
            except (RuntimeError, OSError) as e:
                raise picture_edit.Trouble(picture_edit.judge(str(e)), str(e)) from None
        elif way == "gemini":
            data, used = picture_edit.google(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                             {"x-goog-api-key": self.api_key}, self.api_key, picture, wish, large)
        elif way == "vertex":
            loc = self.vertex_location or "global"
            token, project, key, err = self.vertex_auth.get_auth(creds_file=self.vertex_credentials_file, project_id=self.vertex_project_id,
                                                                 api_key=self.api_key)
            if not project or not (token or key):
                raise picture_edit.Trouble(picture_edit.NO_KEY, f"Vertex AI 凭据未就绪：{err or '没有项目 ID'}")
            host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
            data, used = picture_edit.google(f"https://{host}/v1/projects/{project}/locations/{loc}/publishers/google/models/{model}:generateContent",
                                             {"Authorization": f"Bearer {token}"} if token else {"x-goog-api-key": key},
                                             token or key, picture, wish, large)
        else:
            data, used = picture_edit.openai_style(way, chat_api.base(self.custom_url), self.api_key, picture, img.size, wish)
        try:
            from brain.token_tracker import TokenTracker
            a, b = picture_edit.USD_PER_MILLION.get(way, (0.0, 0.0))
            usd = used.get("usd")
            TokenTracker().record(used.get("in", 0), used.get("out", 0), model, way, self.config_mgr.config,
                                  cost_usd=usd if usd is not None else (used.get("in", 0) * a + used.get("out", 0) * b) / 1e6)
        except Exception:
            pass
        made = picture_edit.unpack(data)
        self.logger.info(f"图改好了，用了 {time.time() - start:.0f} 秒（{model}，{made.width} × {made.height}）。")
        return made

    def suggest_code(self, folder: str, title: str = "", words: str = "", avoid=()):
        """What she would change in the user's code: (code_ideas.Idea or None, why not).
        Not for the GUI thread."""
        path = code_ideas.pick_file(folder, title, words)
        source = code_ideas.read(path, folder) if path else None
        if source is None:
            return None, "那个文件夹里没找到能看的代码"
        if code_ideas.unsaved(title, path):
            return None, relationship.say(f"{source.name} 还没保存，主人先保存一下", self.config_mgr.get)
        if self.provider not in ("vertex", "antigravity") and not self.api_key:
            return None, "还没有填 API Key"
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")
        sys_prompt = self._persona_prompt(pet_name)
        first, code = code_ideas.excerpt(source, words)
        call = {"openai_compatible": self._call_openai_compatible, "vertex": self._call_vertex_ai,
                "antigravity": self._call_antigravity}.get(self.provider, self._call_gemini_native)
        why = ""
        for _ in range(2):
            _verbatim.on = True
            try:
                text = call(*self._addressed(sys_prompt, code_ideas.prompt(source, first, code, words, avoid, why), code, words), None, pet_name)
            finally:
                _verbatim.on = False
            if speech_style.is_failure(text) or speech_style.not_set_up(text):
                return None, "没连上 AI，等会儿再试"
            idea, why = code_ideas.parse(source, text)
            if idea:
                said = strip_intent(desktop_want.strip_tags(quick_reply.strip_replies(idea.line)))
                return idea._replace(line=said), ""
            self.logger.warning(f"她对 {source.name} 的改法没法用：{why}。")
        return None, "想出来的改法不能用"

    def generate_critique(
        self,
        scene: str,
        window_title: str,
        process_name: str,
        image_b64: Optional[str] = None,
        silence: str = "never",
        opened: str = "",
        wanted=lambda: True
    ) -> str:
        """opened: what she has just clicked on, with the user's leave.
        silence: "never", "allowed" (she may answer SILENT when there is nothing new) or "over"
        (she was quiet long enough and should pick a new subject). Silent → speech_style.split_silent.
        wanted: False once nobody will hear it; then it is not remembered as said."""
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")

        if self.provider not in ("vertex", "antigravity") and not self.api_key:
            return relationship.say(tr("[curious] 喵？主人还没有在控制台配置 API Key 喵！快去填上密钥~"), self.config_mgr.get)

        custom_prompt = self.config_mgr.get("custom_system_prompt", "")
        persona_style = self.config_mgr.get("persona_style", "元气毒舌 (默认)")
        taught = self.long_memory.persona_words()

        history_context = self.context_memory.get_recent_context(scene, window_title, max_items=6)
        if history_context:
            self.logger.memory(f"提取到 {len(history_context)} 条前情记忆承接上下文: \"{history_context[-1][:20]}...\"")

        sys_prompt = self._persona_prompt(pet_name)
        profile_snippet = self.user_profile.get_prompt_snippet()
        if profile_snippet:
            sys_prompt = f"{sys_prompt}\n\n{profile_snippet}"
        watching = self._watching_prompt(window_title)
        sys_prompt = self._append_dev_agent_prompt(sys_prompt, scene, bool(image_b64), wish=not (watching or opened), title=window_title)
        sys_prompt = self._append_intent_prompt(sys_prompt, bool(image_b64))
        hist = self.context_memory.visible_history() if hasattr(self.context_memory, "visible_history") else self.context_memory.history
        recent = speech_style.pet_lines(hist if isinstance(hist, list) else self.context_memory.history)
        extra = [speech_style.style_hint(recent, history_context, custom=bool((custom_prompt or "").strip()), keep=taught)]
        extra.append({"allowed": speech_style.SILENT_RULE, "over": speech_style.SPEAK_RULE}.get(silence, ""))
        extra.append(self._reply_prompt())
        extra.append(self._partner_prompt())
        extra.append(watching)
        if opened:
            extra.append(desktop_want.OPENED_PROMPT.format(what=opened))
        elif window_title == "Program Manager" and image_b64 and self.may_click():
            extra.append(desktop_want.ON_DESKTOP_PROMPT)
        reminder, note = self.long_memory.nudge(window_title)
        extra.append(reminder)
        if image_b64:
            extra.append(self.long_memory.seen_prompt(process_name, window_title))
        user_prompt = build_scene_prompt(
            scene, window_title, process_name,
            pet_name=pet_name,
            persona_style=persona_style,
            history_context=history_context,
            extra="\n".join(x for x in extra if x)
        )
        sys_prompt, user_prompt = self._addressed(sys_prompt, user_prompt, window_title, process_name, opened)

        if self.provider == "openai_compatible":
            text = self._call_openai_compatible(sys_prompt, user_prompt, image_b64, pet_name)
        elif self.provider == "vertex":
            text = self._call_vertex_ai(sys_prompt, user_prompt, image_b64, pet_name)
        elif self.provider == "antigravity":
            text = self._call_antigravity(sys_prompt, user_prompt, image_b64, pet_name, quick=self._quick(), wanted=wanted)
        else:
            text = self._call_gemini_native(sys_prompt, user_prompt, image_b64, pet_name)

        # What is on the screen can only add to what she has seen, never to what the user told her
        text, seen = self.long_memory.take_seen(text, process_name, window_title)
        for what in seen:
            self.logger.memory(f"看到并记下：{what}")
        if silence != "never" and speech_style.split_silent(text)[0]:
            return text                         # nothing said: nothing to remember
        if speech_style.is_failure(text):
            return text                         # not something she said, so not remembered either
        text = self._vary(speech_style.split_silent(text)[1], recent, custom_prompt, taught)
        if text and wanted():
            self.long_memory.mentioned(note, text)
            said = desktop_want.strip_tags(quick_reply.strip_replies(strip_intent(text)))
            self.context_memory.record_critique(scene, window_title, said, pet_name=pet_name)
            self.user_profile.record_observation(scene, window_title, process_name, said, client=self)

        return self._with_replies(self._with_partner(text))

    def generate_interactive_reply(
        self,
        scene: str,
        window_title: str,
        process_name: str,
        user_comment: str,
        image_b64: Optional[str] = None,
        reply_to: str = "",
        want: Optional[desktop_want.Want] = None,
        may_click: bool = False,
        may_danmu: bool = False,
        desktop=(),
        system: tuple = (),
        wanted=lambda: True
    ) -> str:
        """reply_to: her line the user is answering; it may belong to another window's history.
        want: what she said she would like to open. may_click: she may ask for a click this time.
        may_danmu: she may propose a bullet comment. desktop: the things there that she may open.
        system: (list, state) of what she may do to the computer itself. wanted: as in generate_critique."""
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")

        if self.provider not in ("vertex", "antigravity") and not self.api_key:
            return relationship.say(tr("[curious] 喵？主人还没有在控制台配置 API Key 喵！快去填上密钥~"), self.config_mgr.get)

        custom_prompt = self.config_mgr.get("custom_system_prompt", "")
        persona_style = self.config_mgr.get("persona_style", "元气毒舌 (默认)")
        taught = self.long_memory.persona_words()

        self.context_memory.record_user_comment(scene, window_title, user_comment)
        history_context = self.context_memory.get_recent_context(scene, window_title, max_items=8)
        self.logger.memory(f"主人在气泡吐槽: \"{without_secrets(user_comment)}\" (上下文记忆 {len(history_context)} 条)")

        sys_prompt = self._persona_prompt(pet_name)
        profile_snippet = self.user_profile.get_prompt_snippet()
        if profile_snippet:
            sys_prompt = f"{sys_prompt}\n\n{profile_snippet}"
        sys_prompt = self._append_dev_agent_prompt(sys_prompt, scene, bool(image_b64))
        sys_prompt = self._append_intent_prompt(sys_prompt, bool(image_b64))
        hist = self.context_memory.visible_history() if hasattr(self.context_memory, "visible_history") else self.context_memory.history
        recent = speech_style.pet_lines(hist if isinstance(hist, list) else self.context_memory.history)
        orders, about_system = self._orders(user_comment, *system) if system else ("", "")
        user_prompt = build_interactive_prompt(
            scene, window_title, process_name,
            user_comment=user_comment,
            pet_name=pet_name,
            persona_style=persona_style,
            history_context=history_context,
            extra="\n".join(x for x in (
                speech_style.style_hint(recent, history_context, custom=bool((custom_prompt or "").strip()), angle=False, keep=taught),
                self._reply_prompt(),
                self._partner_prompt(user_comment),
                self._watching_prompt(window_title),
                desktop_want.reply_prompt(want, may_click, may_danmu) if image_b64 else "",
                desktop_want.desktop_prompt(desktop, want),
                about_system,
                timers.TAG_PROMPT if timers.maybe(user_comment) else "",
                desktop_want.HONEST_PROMPT,
                web_search.offer(user_comment) if self.may_search() and not SECRET_ITEM.search(user_comment) else "",
                self.fresh.prompt(user_comment) if self.config_mgr.get("web_search_enabled", True) else "",
                self.long_memory.reply_prompt(f"{user_comment} {reply_to}", persona=not (custom_prompt or "").strip(),
                                              process=process_name, title=window_title)) if x),
            reply_to=reply_to
        )
        sys_prompt, user_prompt = self._addressed(sys_prompt, user_prompt, window_title, process_name, user_comment,
                                                  want.what if want else "", *(i.name for i in desktop))

        if self.provider == "openai_compatible":
            text = self._call_openai_compatible(sys_prompt, user_prompt, image_b64, pet_name)
            if orders and not speech_style.is_failure(text):
                text = f"{text} {orders}"
        elif self.provider == "vertex":
            text = self._call_vertex_ai(sys_prompt, user_prompt, image_b64, pet_name)
        elif self.provider == "antigravity":
            text = self._call_antigravity(sys_prompt, user_prompt, image_b64, pet_name, quick=self._quick(), wanted=wanted)
        else:
            text = self._call_gemini_native(sys_prompt, user_prompt, image_b64, pet_name)

        text, kept, dropped = self.long_memory.take(text, persona=not (custom_prompt or "").strip())
        for what in kept:
            self.logger.memory(f"记住了：{what}")
        for what in dropped:
            self.logger.memory(f"忘掉了：{what}")
        if speech_style.is_failure(text):
            return text
        look_up = web_search.wanted(text) if self.may_search() else ""
        text = self._vary(web_search.without_tag(text), recent, custom_prompt, taught)
        if text and wanted():
            said = desktop_want.strip_tags(quick_reply.strip_replies(strip_intent(text)))
            self.context_memory.record_critique(scene, window_title, said, pet_name=pet_name)
            self.user_profile.record_observation(scene, window_title, process_name, said, client=self)

        text = self._with_replies(self._with_partner(text, user_comment), user_comment)
        return f"{text} [SEARCH: {look_up}]" if look_up else text

    def can_search(self) -> bool:
        return self.provider == "antigravity" and self.antigravity_helper.can_search()

    @property
    def fresh(self) -> "fresh_news.FreshNews":
        if self._fresh is None:
            self._fresh = fresh_news.FreshNews(app_paths.FRESH_NEWS_FILE)
        return self._fresh

    _fresh = None

    def learn_news(self) -> int:
        """Looks up what is new; how much of it she kept. The question is the same for everybody."""
        self.fresh.trying()
        asked = fresh_news.question(web_search.today())
        answer, searched = self.antigravity_helper.search(asked, self.model or DEFAULT_AGY_MODEL, 90, False)
        notes = fresh_news.read(answer) if searched else []
        self.fresh.keep(notes)
        self._count_search(asked, answer)
        return len(notes)

    def _count_search(self, asked: str, answer: str):
        try:
            from brain.token_tracker import TokenTracker
            TokenTracker().record(int(len(asked) * 0.8) + 1500, int(len(answer) * 0.8), self.model or "antigravity", "antigravity",
                                  self.config_mgr.config)
        except Exception:
            pass

    def may_search(self) -> bool:
        return bool(self.config_mgr.get("web_search_enabled", True)) and self.can_search()

    def look_up(self, question: str, before: str, info: dict, timeout: int = 60, what: str = "",
                said: str = "", wanted=lambda: True) -> "web_search.Found":
        """Answers from the web. What she knows of the user and the screenshot stay out of it.
        what: her own words for what to look up, after generate_interactive_reply."""
        get = self.config_mgr.get
        name = get("pet_name", "哈Gemi")
        persona = get_system_prompt(name, get("catchphrases", None), get("custom_system_prompt", "") or "",
                                    persona_style=get("persona_style", "元气毒舌 (默认)"))
        persona, asked = in_language(persona, web_search.prompt(question, before, what=what, said=said), get)
        asked = f"【系统人设与角色准则】\n{persona}\n\n{asked}"
        self.logger.info("上网搜索：" + (f"「{without_secrets(what)}」，" if what else "") + "不带截图和记忆。")
        answer, searched = self.antigravity_helper.search(asked, self.model or DEFAULT_AGY_MODEL, timeout, self._quick())
        found = web_search.read(answer, searched)
        self._count_search(asked, answer)
        if found.note:
            self.fresh.learn(found.note)
        scene, title = info.get("scene", "general"), info.get("title", "")
        if not what:
            self.context_memory.record_user_comment(scene, title, question)
        if found.text and wanted():
            self.context_memory.record_critique(scene, title, found.text, pet_name=name)
        return found

    def _quick(self) -> bool:
        return bool(self.config_mgr.get("antigravity_quick", True))

    def expect_reply(self):
        """The user is about to say something: get ready, so that the answer comes sooner."""
        if self.provider == "antigravity":
            self.antigravity_helper.warm(self.model or DEFAULT_AGY_MODEL, self._quick())

    def _call_antigravity(self, sys_prompt: str, user_prompt: str, image_b64: Optional[str], pet_name: str,
                          quick: bool = False, wanted=lambda: True) -> str:
        try:
            text = self.antigravity_helper.chat(
                sys_prompt=sys_prompt,
                user_prompt=user_prompt,
                image_b64=image_b64,
                model=self.model or DEFAULT_AGY_MODEL,
                timeout=max(self.timeout, 60),
                quick=quick,
                wanted=wanted
            )
            if text:
                text = _tidy(text)
                try:
                    from brain.token_tracker import TokenTracker
                    est_in = int((len(sys_prompt) + len(user_prompt)) * 0.8) + (258 if image_b64 else 0)
                    est_out = int(len(text) * 0.8)
                    TokenTracker().record(est_in, est_out, self.model or "antigravity", "antigravity", self.config_mgr.config)
                except Exception:
                    pass
                return text
            return self._nothing_said("Antigravity 返回了空内容")
        except NotWanted:
            return tr("[relieved] 喵呜，这句不用回了~")        # (nobody gets to hear it)
        except Exception as e:
            print(f"[AntigravityEngine] Request failed: {e}", flush=True)
            self.logger.error(f"Antigravity 订阅通道调用异常: {e}")
            return tr("[relieved] 喵呜~Antigravity 本地订阅算力连接超时或受到干扰喵！")

    def _record_timeout_estimate(self, sys_prompt: str, user_prompt: str, image_b64: Optional[str], model: str, provider: str):
        """Conservatively records estimated input tokens when a request times out after sending payload."""
        try:
            from brain.token_tracker import TokenTracker
            text_chars = len(sys_prompt or "") + len(user_prompt or "")
            est_prompt = max(10, int(text_chars / 1.6)) + (258 if image_b64 else 0)
            TokenTracker().record(est_prompt, 0, model, provider, self.config_mgr.config)
            self.logger.info(f"[Token] 请求超时，已保守估算记录输入约 {est_prompt} tokens")
        except Exception:
            pass

    def _nothing_said(self, why: str) -> str:
        """The model answered without a line. She says so, and the log says why."""
        self.logger.warning(f"模型 {self.model} 这次没有给出台词：{why}")
        return tr("[relieved] 喵呜！这次想了半天，话没说出来喵…原因写在日志里了~")

    def _read_gemini(self, result: dict, sys_prompt: str, user_prompt: str, image_b64: Optional[str],
                     model: str, provider: str) -> str:
        """Her line out of a generateContent answer; what it used is counted either way."""
        candidates = result.get("candidates") or [{}]
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text") or "" for p in parts if not p.get("thought"))
        text = _tidy(text)
        try:
            from brain.token_tracker import TokenTracker
            um = result.get("usageMetadata") or {}
            pin = um.get("promptTokenCount") or (int((len(sys_prompt) + len(user_prompt)) * 0.8) + (258 if image_b64 else 0))
            # Thinking is billed as output
            pout = (um.get("candidatesTokenCount") or int(len(text) * 0.8)) + (um.get("thoughtsTokenCount") or 0)
            TokenTracker().record(pin, pout, model, provider, self.config_mgr.config)
        except Exception:
            pass
        return text or self._nothing_said(_why_empty(result))

    def _call_gemini_native(self, sys_prompt: str, user_prompt: str, image_b64: Optional[str], pet_name: str) -> str:
        model = self.model
        if any(tag in model for tag in ("2.5", "2.0", "1.5")) or model.startswith("gemini-3.8-flash-"):
            model = "gemini-3.8-flash"

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={self.api_key}"

        parts = []
        if image_b64:
            parts.append({
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": image_b64
                }
            })
        parts.append({"text": user_prompt})

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": parts
                }
            ],
            "system_instruction": {
                "parts": [
                    {"text": sys_prompt}
                ]
            },
            "generationConfig": _gemini_config(model, float(self.config_mgr.get("temperature", 0.88)))
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key
        }

        try:
            resp = _post_gemini(url, payload, headers=headers, timeout=(10, self.timeout))
            if resp.status_code == 200:
                return self._read_gemini(resp.json(), sys_prompt, user_prompt, image_b64, model, "gemini")
            else:
                print(f"[GeminiEngine] API Error {resp.status_code}: {resp.text}", flush=True)
                if resp.status_code in BUSY_STATUS:
                    return tr("[relieved] 喵呜~Gemini 那边现在太多人在用了，等一会儿再来找我聊喵~")
                return tr("[relieved] 喵呜！网络信号刚才抖了一下，算力连接稍有延迟喵~")
        except requests.exceptions.Timeout:
            self._record_timeout_estimate(sys_prompt, user_prompt, image_b64, model, "gemini")
            print(f"[GeminiEngine] API Timeout ({self.timeout}s)", flush=True)
            return tr("[relieved] 喵呜~API 请求连接超时了({timeout}秒)，可在设置中心将超时时间调大试试喵！", timeout=self.timeout)
        except Exception as e:
            print(f"[GeminiEngine] Request failed: {e}", flush=True)
            return tr("[relieved] 喵呜~刚才星轨通讯受到干扰，本{pet_name}正在重新调谐天线！", pet_name=pet_name)

    def _call_vertex_ai(self, sys_prompt: str, user_prompt: str, image_b64: Optional[str], pet_name: str) -> str:
        loc = self.vertex_location.strip() or "global"
        token, proj_id, auth_key, err = self.vertex_auth.get_auth(
            creds_file=self.vertex_credentials_file,
            project_id=self.vertex_project_id,
            api_key=self.api_key
        )
        if not token and not auth_key:
            return tr("[curious] 喵？Vertex AI 凭据未就绪：{x}喵！", x=err or tr("请在控制台设置密钥"))
        if not proj_id:
            return tr("[curious] 喵？未识别到 Google Cloud Project ID，快去控制台填上喵~")

        host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
        url = f"https://{host}/v1beta1/projects/{proj_id}/locations/{loc}/publishers/google/models/{self.model}:generateContent"
        if auth_key and not token:
            url += f"?key={auth_key}"

        parts = []
        if image_b64:
            parts.append({
                "inlineData": {
                    "mimeType": "image/jpeg",
                    "data": image_b64
                }
            })
        parts.append({"text": user_prompt})

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": parts
                }
            ],
            "systemInstruction": {
                "parts": [
                    {"text": sys_prompt}
                ]
            },
            "generationConfig": _gemini_config(self.model, float(self.config_mgr.get("temperature", 0.88)))
        }
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if auth_key and not token:
            headers["x-goog-api-key"] = auth_key

        try:
            resp = _post_gemini(url, payload, headers=headers, timeout=(10, self.timeout))
            if resp.status_code == 200:
                return self._read_gemini(resp.json(), sys_prompt, user_prompt, image_b64, self.model, "vertex")
            else:
                print(f"[VertexEngine] API Error {resp.status_code}: {resp.text}", flush=True)
                self.logger.error(f"Vertex AI API 错误 ({resp.status_code}): {resp.text[:180]}")
                if resp.status_code == 403:
                    return tr("[relieved] 喵呜！Vertex AI 权限受限 (403)，请确认服务账号有 roles/aiplatform.user 权限并已激活结算喵！")
                elif resp.status_code == 404:
                    return tr("[relieved] 喵呜！模型 {model} 在区域 {loc} 未找到 (404)，推荐将区域设为 global 试试喵~", model=self.model, loc=loc)
                elif resp.status_code in BUSY_STATUS:
                    return tr("[relieved] 喵呜~Gemini 那边现在太多人在用了，等一会儿再来找我聊喵~")
                return tr("[relieved] 喵呜！Vertex API 返回了错误 ({status_code})，快去日志查看详情喵~", status_code=resp.status_code)
        except requests.exceptions.Timeout:
            self._record_timeout_estimate(sys_prompt, user_prompt, image_b64, self.model, "vertex")
            print(f"[VertexEngine] Request timeout ({self.timeout}s)", flush=True)
            self.logger.error(f"Vertex AI 网络请求超时 ({self.timeout}秒)")
            return tr("[relieved] 喵呜~Vertex 云端连接超时啦({timeout}秒)，可在控制台把超时时间改大一点喵！", timeout=self.timeout)
        except Exception as e:
            print(f"[VertexEngine] Request failed: {e}", flush=True)
            self.logger.error(f"Vertex AI 网络请求异常: {e}")
            return tr("[relieved] 喵呜~Vertex 云端连接超时或网络受阻，请检查网络配置喵！")

    def _call_openai_compatible(self, sys_prompt: str, user_prompt: str, image_b64: Optional[str], pet_name: str) -> str:
        endpoint = chat_api.base(self.custom_url) + "/chat/completions"

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "HTTP-Referer": "https://github.com/LYW199911/DesktopGeminiGirl",
            "X-Title": "HaGemi Desktop Pet"
        }

        user_content = []
        if image_b64:
            user_content.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{image_b64}"
                }
            })
        user_content.append({
            "type": "text",
            "text": user_prompt
        })

        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_content}
        ]

        payload = {
            "model": chat_api.model_name(self.model, self.custom_url),
            "messages": messages,
            "temperature": float(self.config_mgr.get("temperature", 0.88)),
            "max_tokens": 4000 if getattr(_verbatim, "on", False) else 1500
        }

        local = is_local_url(self.custom_url)
        small = local and not getattr(_verbatim, "on", False)
        if small:                               # a small model may never come to an end by itself
            payload["max_tokens"] = 700 if getattr(_must_see, "on", False) else 300       # (her lines take about 100)
            payload["reasoning_effort"] = "none"        # thinking aloud would use all of that up before she says a word

        try:
            resp = chat_api.post(endpoint, payload, headers, (10, self.timeout), local=local,
                                 words=user_prompt if image_b64 and not getattr(_must_see, "on", False) else None)
            if resp.status_code == 200:
                result = resp.json()
                choices = result.get("choices", [])
                if choices:
                    text = ((choices[0].get("message") or {}).get("content") or "").strip()
                    text = _tidy(re.sub(r"^.*</think>|^\s*<think>.*", "", text, flags=re.S))       # (some local models think aloud)
                    text = _once(text, choices[0].get("finish_reason") == "length") if small else text
                    try:
                        from brain.token_tracker import TokenTracker
                        u = result.get("usage", {})
                        pin = u.get("prompt_tokens") or (int((len(sys_prompt) + len(user_prompt)) * 0.8) + (258 if image_b64 else 0))
                        pout = u.get("completion_tokens") or int(len(text) * 0.8)
                        TokenTracker().record(pin, pout, self.model, "openai_compatible", self.config_mgr.config)
                    except Exception:
                        pass
                    return text or self._nothing_said(f"结束原因: {choices[0].get('finish_reason') or '没有说明原因'}")
                return self._nothing_said("接口没有返回任何候选")
            else:
                why = chat_api.trouble(resp.status_code, resp.text, self.custom_url, self.api_key, self.model)
                print(f"[OpenAIEngine] {why}", flush=True)
                if getattr(self, "logger", None):
                    self.logger.error(why.replace("\n\n", " "))
                if getattr(_must_see, "on", False) and chat_api.cannot_see(resp.text):
                    return picture_talk.CANNOT_SEE
                return tr("[relieved] 喵呜！API 服务端返回了错误 ({status_code})，快检查下模型和密钥喵~", status_code=resp.status_code)
        except requests.exceptions.Timeout:
            self._record_timeout_estimate(sys_prompt, user_prompt, image_b64, self.model, "openai_compatible")
            print(f"[OpenAIEngine] Request timeout ({self.timeout}s)", flush=True)
            return tr("[relieved] 喵呜~自定义 API 连接超时了({timeout}秒)，可在控制台把超时时间改大一点喵！", timeout=self.timeout)
        except Exception as e:
            print(f"[OpenAIEngine] Request failed: {e}", flush=True)
            if local and isinstance(e, requests.exceptions.ConnectionError):
                return lm_studio.why_not(self.custom_url)
            return tr("[relieved] 喵呜~网络连接异常，请检查 API 接口配置喵！")

    def ask_raw_vision(self, sys_prompt: str, user_prompt: str, image_b64: Optional[str] = None,
                       wanted=lambda: True) -> str:
        """Send a direct vision/text prompt through the currently configured AI provider."""
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")
        prov = self.provider
        prev = getattr(_verbatim, "on", False)
        _verbatim.on = True
        try:
            if prov == "antigravity":
                return self._call_antigravity(sys_prompt, user_prompt, image_b64, pet_name, quick=True, wanted=wanted)
            if prov == "vertex":
                return self._call_vertex_ai(sys_prompt, user_prompt, image_b64, pet_name)
            if prov == "openai_compatible":
                return self._call_openai_compatible(sys_prompt, user_prompt, image_b64, pet_name)
            return self._call_gemini_native(sys_prompt, user_prompt, image_b64, pet_name)
        finally:
            _verbatim.on = prev

    def summarize_release_notes(self, tag: str, release_body: str) -> str:
        """Summarizes GitHub release notes into 1-2 short, cute sentences using the configured AI."""
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")
        clean_body = (release_body or "").strip()[:1500]
        if not clean_body:
            return ""
        if self.provider not in ("vertex", "antigravity") and not self.api_key:
            return ""
        sys_p = f"你是桌面宠物{pet_name}，语气可爱简练。请把下面新版本更新日志总结成1到2句极简口语（总字数不超过50字，不要markdown符号和表情）。"
        sys_p, user_p = in_language(sys_p, f"新版本 {tag} 更新内容：\n{clean_body}", self.config_mgr.get)
        try:
            if self.provider == "openai_compatible":
                res = self._call_openai_compatible(sys_p, user_p, None, pet_name)
            elif self.provider == "vertex":
                res = self._call_vertex_ai(sys_p, user_p, None, pet_name)
            elif self.provider == "antigravity":
                res = self._call_antigravity(sys_p, user_p, None, pet_name)
            else:
                res = self._call_gemini_native(sys_p, user_p, None, pet_name)
            if res and not res.startswith("[relieved]") and not res.startswith("[curious]"):
                return res.strip()
        except Exception:
            pass
        return ""
