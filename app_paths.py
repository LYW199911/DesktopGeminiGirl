import os
import sys

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if getattr(sys, 'frozen', False):
    APP_DIR = os.path.dirname(sys.executable)
    BASE_DIR = APP_DIR

    # macOS App Bundle Resource Detection
    # If running inside Contents/MacOS/, Resources may be at Contents/Resources/
    bundle_res_assets = os.path.join(APP_DIR, "..", "Resources", "assets")
    macos_app_dir_assets = os.path.join(APP_DIR, "assets")
    internal_assets = os.path.join(APP_DIR, "_internal", "assets")

    if IS_MAC and os.path.exists(bundle_res_assets):
        ASSETS_DIR = os.path.abspath(bundle_res_assets)
    elif os.path.exists(macos_app_dir_assets):
        ASSETS_DIR = macos_app_dir_assets
    elif os.path.exists(internal_assets):
        ASSETS_DIR = internal_assets
    else:
        ASSETS_DIR = macos_app_dir_assets
        os.makedirs(ASSETS_DIR, exist_ok=True)

    # On macOS, write configuration to ~/Library/Application Support/HaGemi
    # because /Applications is read-only for apps without root privileges.
    if IS_MAC:
        USER_DATA_DIR = os.path.expanduser("~/Library/Application Support/HaGemi")
        os.makedirs(USER_DATA_DIR, exist_ok=True)
        CONFIG_FILE = os.path.join(USER_DATA_DIR, "config.json")
        MEMORY_FILE = os.path.join(USER_DATA_DIR, "memory.json")
        USER_PROFILE_FILE = os.path.join(USER_DATA_DIR, "user_profile_skill.md")
        ACTIVITY_DB = os.path.join(USER_DATA_DIR, "activity.db")
        TOKEN_USAGE_DIR = os.path.join(USER_DATA_DIR, "token_usage")
    else:
        _win_data_dir = os.environ.get("HAGEMI_DATA_DIR", "").strip()
        if _win_data_dir:
            USER_DATA_DIR = os.path.abspath(_win_data_dir)
            os.makedirs(USER_DATA_DIR, exist_ok=True)
        else:
            USER_DATA_DIR = APP_DIR
        CONFIG_FILE = os.path.join(APP_DIR, "config.json")
        MEMORY_FILE = os.path.join(USER_DATA_DIR, "memory.json")
        USER_PROFILE_FILE = os.path.join(USER_DATA_DIR, "user_profile_skill.md")
        ACTIVITY_DB = os.path.join(USER_DATA_DIR, "activity.db")
        TOKEN_USAGE_DIR = os.path.join(USER_DATA_DIR, "token_usage")
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    ASSETS_DIR = os.path.join(BASE_DIR, "assets")
    _win_data_dir = os.environ.get("HAGEMI_DATA_DIR", "").strip() if IS_WIN else ""
    if _win_data_dir:
        USER_DATA_DIR = os.path.abspath(_win_data_dir)
        os.makedirs(USER_DATA_DIR, exist_ok=True)
    else:
        USER_DATA_DIR = BASE_DIR
    CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
    MEMORY_FILE = os.path.join(USER_DATA_DIR, "memory.json")
    USER_PROFILE_FILE = os.path.join(USER_DATA_DIR, "user_profile_skill.md")
    ACTIVITY_DB = os.path.join(USER_DATA_DIR, "activity.db")
    TOKEN_USAGE_DIR = os.path.join(USER_DATA_DIR, "token_usage")

TIMERS_FILE = os.path.join(USER_DATA_DIR, "timers.json")      # brain/timers.py
FRESH_NEWS_FILE = os.path.join(USER_DATA_DIR, "fresh_news.json")      # brain/fresh_news.py

ICON_PATH = os.path.join(ASSETS_DIR, "app_icon.ico")
if IS_MAC:
    mac_icns = os.path.join(ASSETS_DIR, "app_icon.icns")
    if os.path.exists(mac_icns):
        ICON_PATH = mac_icns
    elif not os.path.exists(ICON_PATH):
        ICON_PATH = os.path.join(ASSETS_DIR, "avatar_standing.png")
elif not os.path.exists(ICON_PATH):
    ICON_PATH = os.path.join(ASSETS_DIR, "avatar_standing.png")

def get_asset_path(filename: str) -> str:
    return os.path.join(ASSETS_DIR, filename)
