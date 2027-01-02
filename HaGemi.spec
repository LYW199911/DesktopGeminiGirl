# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_all

BASE_DIR = os.path.abspath(SPECPATH)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
try:
    from version import VERSION
except Exception:
    VERSION = "1.5.2"

datas = [
    (os.path.join(BASE_DIR, 'config.example.json'), '.'),
    (os.path.join(BASE_DIR, 'THIRD_PARTY_NOTICES.md'), '.'),
    (os.path.join(BASE_DIR, 'LICENSE'), '.'),
]
# Windows: build_exe.bat puts the assets beside the exe, where the app looks first and updates replace
# them. A second copy in _internal would never be read.
_assets_root = os.path.join(BASE_DIR, 'assets')
for _root, _dirs, _files in (os.walk(_assets_root) if sys.platform != 'win32' else ()):
    _dirs[:] = [d for d in _dirs if d not in ('rig_parts', '_backup_ears')]
    for _fn in _files:
        _src = os.path.join(_root, _fn)
        _rel_dir = os.path.relpath(_root, BASE_DIR)
        datas.append((_src, _rel_dir))
sounddevice_datas, sounddevice_binaries, sounddevice_hiddenimports = collect_all('sounddevice')
datas += sounddevice_datas
# Speech recognition on this computer runs on this. Empty when it is not installed.
sherpa_datas, sherpa_binaries, sherpa_hiddenimports = collect_all('sherpa_onnx')
datas += sherpa_datas

hiddenimports = [
    'pynput',
    'sounddevice',
    *sounddevice_hiddenimports,
    *sherpa_hiddenimports,
    'edge_tts',
    'mss',
    'PIL',
    'PIL.Image',
    'requests',
    'aiohttp',
    'websockets',
    'PyQt6',
    'PyQt6.QtCore',
    'PyQt6.QtGui',
    'PyQt6.QtWidgets',
    'ctypes',
    'aiohttp',
    'asyncio',
    'config_manager',
    'antigravity_watch',
    'log_manager',
    'app_paths',
    'version',
    'brain.context_memory',
    'brain.gemini_client',
    'brain.live_session',
    'brain.live_watch',
    'brain.rate_limiter',
    'brain.token_tracker',
    'brain.user_profile',
    'perception.window_tracker',
    'perception.window_interaction',
    'perception.desktop_actor',
    'perception.screen_capture',
    'perception.hotkey_listener',
    'perception.focus_navigator',
    'perception.voice_controller',
    'perception.live_eyes',
    'perception.live_ears',
    'perception.system_audio',
    'perception.local_asr',
    'perception.tencent_asr',
    'numpy',
    'tts.edge_speaker',
    'tts.live_voice',
    'ui.live_watch',
    'ui.live_watch_tab',
    'ui.live_badge',
    'ui.dynamic_pet_widget',
    'ui.dynamic_bubble_widget',
    'ui.macos_window',
    'ui.screen_pointer_overlay',
    'ui.pet_widget',
    'ui.tray_icon',
    'ui.settings_window',
    'ui.interaction_dialog',
    'ui.bubble_widget',
    'ui.update_dialog',
    'ui.feedback_dialog',
    'ui.qq_group_dialog',
    'ui.mic_overlay',
    'ui.region_selector',
    'update_checker',
    'cryptography',
    'cryptography.hazmat.primitives',
    'cryptography.hazmat.primitives.asymmetric',
    'cryptography.hazmat.primitives.serialization',
]

if sys.platform == 'win32':
    hiddenimports += [
        'pynput.keyboard._win32',
        'pynput.mouse._win32',
        'winreg',
        'ctypes.wintypes',
    ]
elif sys.platform == 'darwin':
    hiddenimports += [
        'pynput.keyboard._darwin',
        'pynput.mouse._darwin',
    ]

try:
    import google.auth
    hiddenimports += ['google.auth', 'google.oauth2', 'google.oauth2.service_account']
except ImportError:
    pass

a = Analysis(
    [os.path.join(BASE_DIR, 'main.py')],
    pathex=[BASE_DIR],
    binaries=sounddevice_binaries + sherpa_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'scipy', 'faster_whisper', 'ctranslate2', 'av', 'tokenizers', 'huggingface_hub', 'hf_xet'],
    noarchive=False,
)

pyz = PYZ(a.pure)

icon_path = None
if sys.platform == 'win32':
    icon_path = os.path.join(BASE_DIR, 'assets', 'app_icon.ico')
elif sys.platform == 'darwin':
    icns = os.path.join(BASE_DIR, 'assets', 'app_icon.icns')
    if os.path.exists(icns):
        icon_path = icns

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Ha-Gemi',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=icon_path,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Ha-Gemi',
)

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='Ha-Gemi.app',
        icon=icon_path,
        bundle_identifier='com.lyw.hagemi',
        info_plist={
            'CFBundleName': 'Ha-Gemi',
            'CFBundleDisplayName': 'Ha-Gemi',
            'CFBundleIdentifier': 'com.lyw.hagemi',
            'CFBundleVersion': VERSION,
            'CFBundleShortVersionString': VERSION,
            'NSPrincipalClass': 'NSApplication',
            'NSAppleScriptEnabled': False,
            'NSHighResolutionCapable': True,
            'NSSupportsAutomaticGraphicsSwitching': True,
            'NSMicrophoneUsageDescription': '哈Gemi桌宠需要麦克风权限以支持语音互动与倾听。',
            'NSScreenCaptureUsageDescription': '哈Gemi桌宠需要屏幕录制权限以识别当前屏幕内容并进行傲娇互动吐槽。',
            'NSLocalNetworkUsageDescription': '哈Gemi桌宠需要连接同一个 Wi-Fi 里的手机，用来做面部捕捉。',
            'LSUIElement': False,
        },
    )
