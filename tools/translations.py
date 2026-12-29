"""What is not translated yet, and what does not fit: python tools/translations.py [en|ja] [part of a file name]

Looks at the code only. A sentence is found where it is given to tr() or to one of the functions of ui/settings_kit.py,
or stands in one of the TABLES (they go through tr() where they are shown).
"""
from __future__ import annotations

import ast
import os
import re
import string
import sys
from typing import Dict, Iterator, List, Set, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

CHINESE = re.compile(r"[\u4e00-\u9fff]")
SHOWS = {"Card", "row", "slider", "note", "button", "hint_label", "page", "Combo", "Switch", "set_hint", "addItem", "__init__"}
FOR_AI = ("brain/pet_duo.py", "brain/relationship.py")        # their whole sentences are not shown but sent
TABLES = {
    "brain/activity_log.py": ["SCENE_TITLES"],
    "brain/live_watch.py": ["NOT_ENABLED", "NOT_GEMINI", "NO_KEY", "VOICES"],
    "brain/pet_duo.py": ["NAME", "CHARACTERS", "TALK"],
    "brain/relationship.py": ["DEFAULT", "KINDS"],
    "perception/desktop_actor.py": ["DEV_DISCLAIMER_TEXT", "WHAT_SHE_CAN_DO"],
    "ui/companion_page.py": ["NEVER"],
    "ui/dynamic_pet_widget.py": ["HEADWEAR_TITLES"],
    "ui/live2d_rig.py": ["SIGN_TEXTS"],
    "ui/live_watch_tab.py": ["MIC", "TALK", "CONSENT", "FREE", "FREE_LIMIT"],
    "ui/memory_dialog.py": ["PAGES", "EVERYTHING_CONSENT"],
    "ui/options_dialog.py": ["GRAVITY", "UPDATES"],
    "ui/palette_dialog.py": ["PRESETS"],
    "ui/pet_gravity.py": ["MODE_TITLES"],
    "ui/pet_widget.py": ["OUTFIT_LABELS"],
    "ui/screens.py": ["SIDES"],
    "ui/settings_window.py": ["LANGUAGE_HINT", "PERSONA_PRESETS", "SERVICES", "TTS_VOICES", "GEMINI_TTS_VOICES"],
    "ui/tags_tab.py": ["CONSENT", "RETENTION"],
    "ui/voice_model_row.py": ["MISSING"],
}


def files() -> Iterator[str]:
    for top in ("", "brain", "perception", "tts", "ui"):
        for name in sorted(os.listdir(os.path.join(ROOT, top))):
            if name.endswith(".py"):
                yield f"{top}/{name}".lstrip("/")


def _texts(node: ast.AST) -> Iterator[str]:
    """The sentences in `node`; f-strings are left out."""
    skip = {id(p) for n in ast.walk(node) if isinstance(n, ast.JoinedStr) for p in ast.walk(n)}
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip:
            yield n.value


def read() -> Tuple[Dict[str, List[str]], Set[str]]:
    """({file: what is shown and has to be translated}, every string in the code)"""
    shown: Dict[str, List[str]] = {}
    every: Set[str] = set()
    for path in files():
        with open(os.path.join(ROOT, path), encoding="utf-8-sig") as f:
            tree = ast.parse(f.read())
        every.update(_texts(tree))
        found: List[str] = []
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                name = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else ""
                if name in ("tr", "anyhow", "later", "entry") and n.args:
                    found += _texts(n.args[0])
                elif name in SHOWS:
                    for a in (*n.args, *(k.value for k in n.keywords)):
                        calls = {id(p) for c in ast.walk(a) if isinstance(c, ast.Call) for p in ast.walk(c)}
                        found += [t.value for t in ast.walk(a) if isinstance(t, ast.Constant) and isinstance(t.value, str) and id(t) not in calls]
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                names = [t.id for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)]
                if set(names) & set(TABLES.get(path, ())) and n.value is not None:
                    found += _texts(n.value)
        found = [t for t in dict.fromkeys(found) if CHINESE.search(t) and not (path in FOR_AI and t.endswith("。"))]
        if found:
            shown[path] = found
    return shown, every


def places(text: str) -> Set[str]:
    """The names in {}, without how they are written."""
    return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}


def problems(code: str, every: Set[str]) -> List[str]:
    """What is wrong with the file of a language."""
    from lang import _words
    out = []
    for key, text in _words(code).items():
        if key not in every:
            out.append(f"no longer in the code: {key!r}")
        try:
            if places(key) != places(text):
                out.append(f"other names in {{}}: {key!r} / {text!r}")
        except ValueError:
            if key != text and ("{" in key) != ("{" in text):
                out.append(f"braces: {key!r}")
        if not text.strip():
            out.append(f"empty: {key!r}")
    return out


def missing(code: str, shown: Dict[str, List[str]]) -> Dict[str, List[str]]:
    from lang import _words
    words = _words(code)
    left = {path: [t for t in texts if t not in words] for path, texts in shown.items()}
    return {path: texts for path, texts in left.items() if texts}


def main() -> None:
    from lang import LANGUAGES, ORIGINAL
    args = sys.argv[1:]
    codes = [a for a in args if a in LANGUAGES] or [c for c in LANGUAGES if c != ORIGINAL]
    part = next((a for a in args if a not in LANGUAGES), "")
    shown, every = read()
    for code in codes:
        for p in problems(code, every):
            print(f"{code}: {p}")
        left = {path: texts for path, texts in missing(code, shown).items() if part in path}
        for path, texts in left.items():
            print(f"\n{code}: {path}")
            for t in texts:
                print(f"    {t!r}")
        print(f"\n{code}: {sum(map(len, shown.values()))} sentences, {sum(map(len, left.values()))} not translated")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
