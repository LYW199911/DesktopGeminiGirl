"""The files of the speech recognition on this computer: SenseVoiceSmall by Alibaba's FunAudioLLM (FunASR Model License 1.1),
converted for sherpa-onnx. They are not in the package: the settings page downloads them into the folder of the pet."""
import hashlib
import os
import threading

import requests

import app_paths

FOLDER = os.path.join(app_paths.USER_DATA_DIR, "models", "SenseVoiceSmall")
_REPO, _VERSION = "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17", "2365baeacb507f821a0c8120fcee3d484dba7a07"
PAGE = f"https://huggingface.co/{_REPO}/tree/{_VERSION}"
SITES = ("https://huggingface.co", "https://hf-mirror.com")         # the second can be reached from mainland China
FILES = {"tokens.txt": (315894, "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc"),
         "model.int8.onnx": (239233841, "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51")}
TOTAL = sum(size for size, _ in FILES.values())


class Stopped(Exception):
    """The user has had enough of the download."""


def path(name: str) -> str:
    return os.path.join(FOLDER, name)


def _size(file: str) -> int:
    try:
        return os.path.getsize(file)
    except OSError:
        return 0


def ready() -> bool:
    """Whether both files are there, downloaded here or put there by hand."""
    return all(_size(path(name)) == size for name, (size, _) in FILES.items())


def _sha256(file: str) -> str:
    with open(file, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _fetch(url: str, part: str, size: int, told, stop: threading.Event) -> None:
    """Into `part`, going on where an earlier try has ended."""
    have = _size(part)
    if have > size:
        have = 0
    if have < size:
        with requests.get(url, headers={"Range": f"bytes={have}-"} if have else {}, stream=True, timeout=(10, 30)) as r:
            r.raise_for_status()
            if r.status_code != 206:            # it sends the whole file
                have = 0
            with open(part, "ab" if have else "wb") as f:
                for chunk in r.iter_content(1 << 18):
                    if stop.is_set():
                        raise Stopped
                    f.write(chunk)
                    have += len(chunk)
                    told(have)
    if have != size:
        raise OSError(f"{have} of {size} bytes")


def download(progress, stop: threading.Event) -> None:
    """Fetches what is missing; progress(bytes so far of TOTAL). Raises Stopped, or the last site's error."""
    os.makedirs(FOLDER, exist_ok=True)
    done = 0
    for name, (size, digest) in FILES.items():
        if _size(path(name)) != size:
            part, error = path(name) + ".part", None
            for site in SITES:
                try:
                    _fetch(f"{site}/{_REPO}/resolve/{_VERSION}/{name}", part, size, lambda n, before=done: progress(before + n), stop)
                    if _sha256(part) != digest:
                        os.remove(part)
                        raise OSError("not the file it should be")
                    os.replace(part, path(name))
                    break
                except (requests.RequestException, OSError) as e:
                    print(f"[VoiceModel] {site}: {type(e).__name__}: {e}", flush=True)
                    error = e
            else:
                raise error
        done += size
        progress(done)
