import os
import re
import time
import threading
from typing import Dict, List
from app_paths import USER_PROFILE_FILE
from config_manager import ConfigManager
from .activity_log import is_private
from .speech_style import is_failure

# Lines that must never stay in the profile: it is sent to the AI with every critique and reply.
SENSITIVE_ITEM = re.compile(
    r"信用卡|银行卡|储蓄卡|卡号|会员号|签证|在留|护照|身份证|驾照|住址|(?<!IP)(?<!网络)地址|电话(?!会议)|手机号|邮箱|报销|"
    r"工资|薪水|收入|存款|贷款|欠款|负债|生病|疾病|诊断|吃药|住院|密码(?!学)|账号|(?<![百老])姓(?=[\u4e00-\u9fff])|名叫|"
    r"真名|\bvisa\b|passport|credit card|salary", re.I)


def clean_items(items: List[str]) -> List[str]:
    """Profile lines without personal identifiers, money, documents or health."""
    return [x for x in items if x and not SENSITIVE_ITEM.search(x) and not is_private("", x)]



# Never written down, however much she may remember: these files are plain text and go to the AI.
SECRET_ITEM = re.compile(
    r"密码(?!学)|口令|验证码|动态码|卡号|\bcvv|身份证号|护照号|助记词|私钥|password|passcode|api[ _-]?key|access token|"
    r"verification code|card number|social security|passport number|private key|seed phrase|"
    r"パスワード|暗証番号|認証コード|カード番号|マイナンバー|秘密鍵|"
    r"\bsk-\w|AIza|(?:\d[ -]?){12,}", re.I)


def may_keep(text: str, everything: bool = False) -> bool:
    """everything: the user agreed to "让她记事" (settings) keeping everything, so only secrets are left out."""
    return not SECRET_ITEM.search(text) if everything else bool(clean_items([text])) and not SECRET_ITEM.search(text)


def without_secrets(comment: str, everything: bool = False) -> str:
    """What the user said, as it may be written to a file (the chat memory, the log)."""
    return comment if may_keep(comment, everything) else "（一句涉及隐私的话，没有记下）"


DEFAULT_SKILL_HEADER = """---
name: user-profile
description: 哈Gemi 通过长期观察屏幕与对话自动归纳的主人用户画像技能（基本信息、喜好兴趣、技能习惯、时间段行为规律）。
---

# 主人用户画像 (Auto-Learned User Profile Skill)
"""


class UserProfileManager:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init()
        return cls._instance

    def _init(self):
        self.config_mgr = ConfigManager()
        self.profile_file = USER_PROFILE_FILE
        self._lock = threading.RLock()
        self._obs_count = 0
        self._refining = False
        self.sections: Dict[str, List[str]] = {
            "基本信息与身份特征": [],
            "喜好与兴趣": [],
            "技能与工具习惯": [],
            "时间段行为规律": [],
        }
        self._slot_counts: Dict[str, Dict[str, int]] = {}
        self.load()

    @staticmethod
    def _get_time_bucket(hour: int) -> str:
        if 0 <= hour < 6:
            return "凌晨(00-06点)"
        if 6 <= hour < 12:
            return "上午(06-12点)"
        if 12 <= hour < 18:
            return "下午(12-18点)"
        if 18 <= hour < 23:
            return "晚上(18-23点)"
        return "深夜(23-24点)"

    def load(self):
        if not self.config_mgr.get("enable_persistent_memory", True):
            return
        if not os.path.exists(self.profile_file):
            self.save()
            return
        try:
            with open(self.profile_file, "r", encoding="utf-8") as f:
                text = f.read()
            current_sec = None
            loaded = {k: [] for k in self.sections}
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if line.startswith("## "):
                    sec_name = line[3:].strip()
                    current_sec = sec_name if sec_name in loaded else None
                elif current_sec and line.startswith("- "):
                    item = line[2:].strip()
                    if item and item != "暂无记录":
                        loaded[current_sec].append(item)
            dropped = sum(len(v) for v in loaded.values())
            loaded = {k: clean_items(v) for k, v in loaded.items()}
            dropped -= sum(len(v) for v in loaded.values())
            with self._lock:
                self.sections = loaded
            if dropped:
                print(f"[UserProfile] Removed {dropped} sensitive line(s) from the profile", flush=True)
                self.save()
        except Exception as e:
            print(f"[UserProfile] Error loading {self.profile_file}: {e}", flush=True)

    def save(self):
        if not self.config_mgr.get("enable_persistent_memory", True):
            return
        try:
            os.makedirs(os.path.dirname(self.profile_file), exist_ok=True)
            lines = [DEFAULT_SKILL_HEADER.rstrip(), ""]
            for sec, items in self.sections.items():
                lines.append(f"## {sec}")
                if items:
                    for item in items[:12]:
                        lines.append(f"- {item}")
                else:
                    lines.append("- 暂无记录")
                lines.append("")
            lines.append(f"_最后更新: {time.strftime('%Y-%m-%d %H:%M:%S')}_")
            with open(self.profile_file, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except Exception as e:
            print(f"[UserProfile] Error saving {self.profile_file}: {e}", flush=True)

    def get_prompt_snippet(self) -> str:
        """Returns a compact summary of the learned user profile for system/user prompt injection."""
        if not self.config_mgr.get("enable_persistent_memory", True):
            return ""
        parts = []
        with self._lock:
            for sec, items in self.sections.items():
                if items:
                    parts.append(f"{sec}: {'；'.join(items[:4])}")
        if not parts:
            return ""
        return "【主人画像参考】" + " | ".join(parts)

    def record_observation(self, scene: str, window_title: str, process_name: str, critique_text: str, client=None):
        """Records lightweight local time/app patterns immediately and periodically refines profile via AI."""
        if not self.config_mgr.get("enable_persistent_memory", True):
            return

        blocklist = self.config_mgr.get("activity_blocklist", []) or []
        if is_private(process_name or "", window_title or "", blocklist if isinstance(blocklist, list) else []):
            return                              # mail, banking, documents, private windows: not part of the profile

        now_tm = time.localtime()
        bucket = self._get_time_bucket(now_tm.tm_hour)
        proc_clean = (process_name or "").replace(".exe", "").strip()
        scene_label = {"coding": "写代码/开发", "game": "打游戏", "video": "看视频/娱乐", "general": "日常浏览/聊天"}.get(scene, scene)

        with self._lock:
            # Update time-slot heuristic rule
            slot_key = f"{bucket}常在{scene_label}"
            if proc_clean:
                slot_line = f"{bucket}常使用 {proc_clean}（{scene_label}）"
            else:
                slot_line = slot_key

            time_items = self.sections["时间段行为规律"]
            # Keep at most one summary line per time bucket + top recent app
            time_items = [x for x in time_items if not x.startswith(bucket)]
            time_items.insert(0, slot_line)
            self.sections["时间段行为规律"] = time_items[:8]

            if proc_clean and scene == "coding":
                skill_hint = f"常用开发工具: {proc_clean}"
                if skill_hint not in self.sections["技能与工具习惯"]:
                    self.sections["技能与工具习惯"].insert(0, skill_hint)
                    self.sections["技能与工具习惯"] = self.sections["技能与工具习惯"][:10]

            self._obs_count += 1
            should_refine = (self._obs_count % 5 == 0) and (client is not None) and (not self._refining)
            self.save()

        if should_refine:
            self._refine_with_ai_async(scene, window_title, proc_clean, critique_text, client)

    def _refine_with_ai_async(self, scene: str, window_title: str, proc_clean: str, critique_text: str, client):
        self._refining = True

        def worker():
            try:
                curr_md = self.get_prompt_snippet() or "暂无历史画像"
                prompt = (
                    "请根据最新一次桌面观察与已有画像，提炼并更新用户画像（严格简洁，每类最多4条短句，每条不超过18字）。\n"
                    "只记录兴趣、爱好、常用工具和作息。严禁写入姓名或姓氏、证件与签证、银行卡和信用卡、收入与报销、"
                    "住址、电话、邮箱、账号、健康状况等个人隐私，即使画面里出现也不要写。\n"
                    f"已有画像：{curr_md}\n"
                    f"最新观察：场景={scene}, 进程={proc_clean}, 窗口={window_title[:60]}, 锐评={critique_text[:80]}\n"
                    "请严格按如下4行格式输出（没有新增就保留已有内容或写暂无）：\n"
                    "基本信息: 条目1；条目2\n"
                    "喜好兴趣: 条目1；条目2\n"
                    "技能习惯: 条目1；条目2\n"
                    "时间规律: 条目1；条目2"
                )
                sys_p = "你是用户画像归纳助手，只输出要求格式的4行中文摘要，不要任何多余解释。"
                if client.provider == "openai_compatible":
                    res = client._call_openai_compatible(sys_p, prompt, None, "画像归纳")
                elif client.provider == "vertex":
                    res = client._call_vertex_ai(sys_p, prompt, None, "画像归纳")
                elif client.provider == "antigravity":
                    res = client._call_antigravity(sys_p, prompt, None, "画像归纳")
                else:
                    res = client._call_gemini_native(sys_p, prompt, None, "画像归纳")

                if not res or is_failure(res):
                    return

                mapping = {
                    "基本信息": "基本信息与身份特征",
                    "喜好兴趣": "喜好与兴趣",
                    "技能习惯": "技能与工具习惯",
                    "时间规律": "时间段行为规律",
                }
                with self._lock:
                    for line in res.splitlines():
                        clean = re.sub(r'^[\-\*\s]+', '', line).strip()
                        for prefix, sec in mapping.items():
                            if clean.startswith(prefix + ":") or clean.startswith(prefix + "："):
                                vals_raw = clean.split(":", 1)[1] if ":" in clean else clean.split("：", 1)[1]
                                items = clean_items([v.strip() for v in re.split(r'[；;、,]', vals_raw) if v.strip() and v.strip() != "暂无"])
                                if items:
                                    self.sections[sec] = items[:8]
                    self.save()
            except Exception as e:
                print(f"[UserProfile] AI refine failed: {e}", flush=True)
            finally:
                self._refining = False

        threading.Thread(target=worker, daemon=True).start()
