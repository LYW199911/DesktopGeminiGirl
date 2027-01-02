import os
import sys
import json
import shutil
from typing import Dict, Any, List, Tuple
from app_paths import BASE_DIR, CONFIG_FILE

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_WIN:
    import winreg
    RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
else:
    winreg = None
    RUN_KEY = ""

APP_NAME = "GeminiDesktopPet_HaGemi"
MAC_LAUNCH_AGENT = os.path.expanduser("~/Library/LaunchAgents/com.lyw.hagemi.plist")
CYBER_WHALE_CONFIG = os.path.expanduser("~/.gemini/cyber-whale/ai_config.json")

DEFAULT_CONFIG: Dict[str, Any] = {
    "language": "zh",                  # what she shows, says and hears: a key of lang.LANGUAGES
    "pet_mode": "dynamic",  # "dynamic" or "static"
    "api_provider": "gemini",  # "gemini", "vertex", "antigravity", or "openai_compatible"
    "api_key": "",
    "custom_api_url": "https://openrouter.ai/api/v1",
    "vertex_project_id": "",
    "vertex_location": "global",
    "vertex_credentials_file": "",
    "model": "gemini-3.8-flash",
    "antigravity_cli_path": "",
    "web_search_enabled": True,        # looks questions up on the web (Antigravity only); sends the question, no screenshot
    "antigravity_quick": True,         # think little before her own short lines
    "cache_autoclear": False,          # delete agy's old talks and screenshots while she has nothing to do
    "tencent_secret_id": "",
    "tencent_secret_key": "",
    "asr_provider": "local_asr",       # free and without a key; its model is downloaded with one click
    "models_by_provider": {},          # the model last used with each provider or address
    "lm_studio_autoload": False,       # LM Studio's server and her model at the start of the pet
    "asr_language": "zh",              # "zh": Chinese only, in simplified characters; "auto": whatever is spoken
    "voice_hotkey": "Ctrl+F1",
    "picture_hotkey": "Ctrl+Alt+S",       # ui/ask_picture.py: hold the screen still and ask about it; "": none
    "capture_mode": "primary",
    "custom_capture_rect": [],
    "wandering_enabled": True,
    "walk_enabled": True,
    "jetpack_fly_enabled": False,
    "gravity_mode": "normal",         # "normal": dropped in the air she falls; "anti": she stands there
    "roam_screens": False,            # with several screens: now and then she visits another one by herself
    "second_pet_enabled": False,      # ui/second_pet.py: another pet beside her
    "second_pet_name": "小Gemi",
    "second_pet_look": "rig",         # "rig": the drawn character in second_pet_palette; "picture": second_pet_picture
    "second_pet_palette": {"hair": "#ff9ec4", "eye_R": "#ff7ab8", "eye_L": "#ff7ab8", "clothes": "#b03050"},
    "second_pet_picture": "",         # a file in the folder second_pet
    "second_pet_size": 100,           # % of the main pet
    "second_pet_character": "sunny",  # brain/pet_duo.py CHARACTERS; "custom": second_pet_character_text
    "second_pet_character_text": "",
    "second_pet_talk": "some",        # brain/pet_duo.py TALK: how often she joins in; "local": without the AI
    "neighbour_enabled": True,        # ui/neighbour.py: she greets the desktop pets of other programs
    "neighbour_program": "",          # which program is one ("mypet", without .exe); "": those known by name
    "move_locked": False,             # 右键「禁止移动」：漫步和飞行都已取消勾选，并且原地不动
    "move_restore": None,             # 上次开着的 [漫步, 飞行]，右键「恢复移动」时还原
    "dev_desktop_agent_enabled": False,
    "dev_agent_disclaimer_accepted": False,
    "dev_agent_permission_level": "observe_only",  # "observe_only", "confirm_each", "trusted_auto"
    "full_control_enabled": False,         # brain/full_control.py: independent multi-step autonomous mode with stop bar
    "full_control_engine": "auto",         # auto (agy, else Live, else the regular model) | hydrogen | live | regular
    "full_control_ptt_key": "right_alt",   # held down to talk while the control bar is open; "" = none
    "full_control_memory": "none",         # none (fastest) | recent | long | both: brain/control_memory.py
    "code_ideas_enabled": False,      # brain/code_ideas.py: off, and not in the settings
    "code_folder": "",                # the project whose code she may read, and change after a yes to each change
    "window_interaction_enabled": False,
    "window_carry_enabled": False,
    "ai_intent_enabled": True,        # the model chooses where she looks / goes / what she does
    "ai_idle_think_enabled": False,   # now and then she decides on her own (extra text-only calls)
    "ai_idle_think_minutes": 8,
    "api_timeout": 35,
    "token_price_mode": "auto",
    "token_price_currency": "USD",
    "token_custom_input_price": 0.15,
    "token_custom_output_price": 0.60,
    "token_budget_rmb": 50.0,
    "temperature": 0.88,
    "cooldown_seconds": 45,
    "bubble_duration": 8,
    "bubble_scale": 100,
    "bubble_font_size": 11,
    "enable_tts": True,
    "enable_bubble": True,
    "quick_replies_enabled": True,     # a few answers to click under her line
    "enable_pet_sprite": True,
    "touch_reactions_enabled": True,   # ui/touch.py: clicked or stroked somewhere she reacts, and says something now and then
    "tts_engine": "edge_tts",
    "tts_voice": "zh-CN-XiaoyiNeural",
    "tts_rate": "+10%",
    "tts_pitch": "+10Hz",
    "tts_volume": 100,
    "tts_api_url": "",
    "tts_api_key": "",
    "tts_model": "",
    "gemini_tts_voice": "Aoede",
    "gemini_tts_model": "gemini-3.8-flash-tts",
    "hachimic_url": "http://127.0.0.1:8794",
    "hachimic_voice": "kimi",
    "hachimic_speed": 1.0,
    "hachimic_dir": "",
    "ronova_tts_dir": "",
    "dynamic_fps": 15,
    "dynamic_low_memory_mode": True,
    "dynamic_idle_style": "live2d_rt",
    "pet_headwear": "",
    "pet_scarf": False,
    "pet_palette": {},
    "live2d_gaze_follow": True,
    "auto_mode": True,
    "target_height": 250,
    "comment_on_games": True,
    "comment_on_videos": True,
    "comment_on_work": True,
    "smart_talk_enabled": True,        # comment less while nothing is new, and not while the user is away
    "enable_persistent_memory": True,
    "memory_everything_enabled": False,  # also note what she sees (teams, videos, creators) and private things she is told
    "activity_log_enabled": False,     # "我的标签": log what is in the foreground and for how long (local only)
    "activity_retention_days": 90,     # keep the details this long (0 = for ever); older ones become monthly totals
    "activity_blocklist": [],          # never log windows whose title or program contains one of these
    "activity_intro_shown": False,     # she has announced the feature once
    "face_capture_ip": "",             # the phone that tracks the user's face (right-click menu 面部捕捉)
    "face_capture_mirror": True,
    "fullscreen_step_back": False,     # no pet and no bubble while a full-screen game is in front (right-click menu)
    # 陪看 (ui/live_watch.py): real time with the Gemini Live API; never starts by itself
    "live_watch_enabled": False,
    "live_watch_model": "gemini-live-1",
    "live_watch_voice": "Aoede",
    "live_watch_system_audio": True,   # she hears what the computer plays
    "live_watch_microphone": True,
    "live_watch_mic_mode": "auto",     # "auto": listens for the user's voice; "key": only while the voice key is on
    "live_watch_talk_seconds": 45,     # how often she gets a turn without being spoken to (0 = never)
    "live_watch_frame_seconds": 5,
    "live_watch_session_minutes": 20,
    "live_watch_daily_minutes": 60,
    "live_watch_away_minutes": 15,     # no input and no word for this long: she asks, then stops
    "auto_check_update": True,
    "auto_update_mode": "download_prompt",
    "show_qq_group_popup": True,
    "remind_water": False,             # brain/reminders.py; the minutes count only at the computer
    "remind_water_minutes": 60,
    "remind_sit": True,                # the one gentle reminder that is on from the start
    "remind_sit_minutes": 90,
    "remind_eyes": False,
    "remind_eyes_minutes": 40,
    "remind_sleep": False,
    "remind_sleep_at": "23:30",
    "remind_quiet_from": "23:00",      # nothing but bedtime until remind_quiet_to; "": no quiet hours
    "remind_quiet_to": "08:00",
    "music_intro_shown": False,        # the first time she swayed she said why, and where to switch it off
    "new_look_offered": True,          # asked once whether to change to the live drawing (only those who came from an older version)
    "remind_intro_shown": False,       # her first reminder said where to switch them off
    "agent_watch_enabled": False,      # perception/agent_watch.py: works along with Claude Code / Codex / Antigravity, says when they are done, and in the bubble what it is about
    "music_sway_enabled": True,        # perception/music_beat.py: sways with the music the computer plays (Windows)
    "weekly_notice": True,             # on Mondays she says that last week's summary is ready (only while recording)
    "weekly_announced": "",            # the Monday she last said so
    "focus_minutes": 25,               # the length last chosen under 专注模式 → 自定义时长
    "relationship": "master",          # brain/relationship.py: master, friend, family, lover or custom
    "relationship_custom": "",         # the user's own words for "custom"
    "user_address": "",                # what she calls the user; "": as usual for the relationship (主人)
    "pet_name": "哈Gemi",
    "catchphrases": ["喵~", "喵？！", "哼~", "盯——"],
    "persona_style": "元气毒舌",
    "custom_system_prompt": "",
    "outfits": {
        "confident": "avatar_standing.png",
        "curious": "avatar_bust.png",
        "shocked": "avatar_shocked.png",
        "relieved": "avatar_relieved.png"
    }
}

# What a config.json from an older version goes by where it says nothing: new defaults are for new users only
OLD_DEFAULTS: Dict[str, Any] = {"asr_provider": "tencent", "wandering_enabled": False, "walk_enabled": False, "music_sway_enabled": False,
                                "dynamic_idle_style": "classic", "music_intro_shown": True, "new_look_offered": False}


class ConfigManager:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init()
        return cls._instance

    def _init(self):
        self.config = dict(DEFAULT_CONFIG)
        self._disk: Dict[str, Any] = {}         # config.json as last read or written here
        self._stamp = None
        self.load()
        # The lock used to leave walking and flying ticked in the settings
        if self.config.get("move_locked") and any(self.move_settings()):
            self._switch_move(False)

    def load(self) -> Dict[str, Any]:
        # 1. Fallback / inherit API key from cyber-whale if empty
        inherited_key = ""
        inherited_model = "gemini-3.8-flash"
        if os.path.exists(CYBER_WHALE_CONFIG):
            try:
                with open(CYBER_WHALE_CONFIG, "r", encoding="utf-8") as f:
                    cw = json.load(f)
                    inherited_key = cw.get("api_key", "").strip()
                    inherited_model = cw.get("model", "gemini-3.8-flash").strip()
            except Exception:
                pass

        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
                    loaded = json.load(f)
                    self.config.update({**OLD_DEFAULTS, **loaded})
                self._remember(loaded)
            except Exception as e:
                print(f"[ConfigManager] Error reading config: {e}")

        # If still no api_key, use inherited
        if not self.config.get("api_key") and inherited_key:
            self.config["api_key"] = inherited_key
        if not self.config.get("model") and inherited_model:
            self.config["model"] = inherited_model

        return self.config

    @staticmethod
    def _stat():
        try:
            return os.stat(CONFIG_FILE).st_mtime_ns
        except OSError:
            return None

    def _remember(self, data: Dict[str, Any]):
        self._disk, self._stamp = json.loads(json.dumps(data)), self._stat()

    def take_edits(self) -> List[str]:
        """Takes over what was changed in config.json by hand since it was last read or written here, and
        returns the names. A file that is no longer valid JSON is kept as config.broken.json."""
        if self._stat() in (None, self._stamp):
            return []
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("not a list of settings")
        except (OSError, ValueError) as e:
            print(f"[ConfigManager] config.json cannot be read, kept as config.broken.json: {e}")
            try:
                shutil.copyfile(CONFIG_FILE, os.path.join(os.path.dirname(CONFIG_FILE), "config.broken.json"))
            except OSError:
                pass
            self._stamp = self._stat()
            return []
        edited = {k: v for k, v in data.items() if k not in self._disk or self._disk[k] != v}
        self.config.update(edited)
        self._remember(data)
        return list(edited)

    def save(self, new_config: Dict[str, Any] = None) -> List[str]:
        """Writes config.json. Returns the names of settings edited there by hand meanwhile: those are kept."""
        edited = self.take_edits()
        if new_config:
            self.config.update(new_config)
        try:
            os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
            self._remember(self.config)
            print("[ConfigManager] Settings saved to config.json")
        except Exception as e:
            print(f"[ConfigManager] Failed to save config: {e}")
        return edited

    def get(self, key: str, default: Any = None) -> Any:
        return self.config.get(key, default)

    def set(self, key: str, value: Any):
        self.config[key] = value

    def move_settings(self) -> Tuple[bool, bool]:
        """(walk, fly) as chosen in the settings."""
        legacy = bool(self.get("wandering_enabled", False))
        return bool(self.get("walk_enabled", legacy)), bool(self.get("jetpack_fly_enabled", legacy))

    def _switch_move(self, on: bool):
        was = self.move_settings()
        if any(was):
            self.config["move_restore"] = list(was)
        last = self.get("move_restore")
        if not (isinstance(last, (list, tuple)) and len(last) == 2 and any(last)):
            last = (True, False)                # never been on: walking only
        walk, fly = (bool(last[0]), bool(last[1])) if on else (False, False)
        self.config.update(walk_enabled=walk, jetpack_fly_enabled=fly, wandering_enabled=walk or fly, move_locked=not on)

    def set_moving(self, on: bool):
        """The menu's 禁止移动 / 恢复移动: unticks walking and flying in the settings, or ticks again what was on."""
        self._switch_move(on)
        self.save()

    def move_modes(self) -> Tuple[bool, bool]:
        """(walk, fly) she may use right now: neither while movement is locked."""
        return (False, False) if self.get("move_locked", False) else self.move_settings()

    # Startup Management (Windows Registry / macOS LaunchAgent)
    def is_autostart_enabled(self) -> bool:
        if IS_WIN and winreg:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
                    val, _ = winreg.QueryValueEx(key, APP_NAME)
                    return bool(val)
            except (FileNotFoundError, OSError):
                return False
        elif IS_MAC:
            return os.path.exists(MAC_LAUNCH_AGENT)
        return False

    def set_autostart(self, enable: bool) -> bool:
        if IS_WIN and winreg:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                    if enable:
                        if getattr(sys, 'frozen', False):
                            exe_path = f'"{sys.executable}"'
                        else:
                            exe_path = f'"{os.path.abspath(os.path.join(BASE_DIR, "start_pet.bat"))}"'
                        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, exe_path)
                        print(f"[ConfigManager] Autostart enabled -> {exe_path}")
                    else:
                        try:
                            winreg.DeleteValue(key, APP_NAME)
                            print("[ConfigManager] Autostart disabled")
                        except FileNotFoundError:
                            pass
                return True
            except Exception as e:
                print(f"[ConfigManager] Failed to set Windows autostart: {e}")
                return False
        elif IS_MAC:
            try:
                if enable:
                    os.makedirs(os.path.dirname(MAC_LAUNCH_AGENT), exist_ok=True)
                    target_cmd = sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(os.path.join(BASE_DIR, "start_pet.sh"))
                    plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.lyw.hagemi</string>
    <key>ProgramArguments</key>
    <array>
        <string>{target_cmd}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <false/>
</dict>
</plist>"""
                    with open(MAC_LAUNCH_AGENT, "w", encoding="utf-8") as f:
                        f.write(plist_content)
                    print(f"[ConfigManager] macOS LaunchAgent enabled -> {MAC_LAUNCH_AGENT}")
                else:
                    if os.path.exists(MAC_LAUNCH_AGENT):
                        os.remove(MAC_LAUNCH_AGENT)
                        print("[ConfigManager] macOS LaunchAgent disabled")
                return True
            except Exception as e:
                print(f"[ConfigManager] Failed to set macOS autostart: {e}")
                return False
        return False
