"""Your own voice against every speech recognition: read some sentences aloud, see what each of them hears.

    python tests/voice_check.py            record, then compare
    python tests/voice_check.py --again    compare the last recordings again
    add --local to send nothing to Google

The recordings stay in voice_check/ in the project, which git does not see. Not a unit test.
"""
import os
import sys
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FOLDER = os.path.join(ROOT, "voice_check")
SENTENCES = ("停一下", "把音量调到三十五", "二十分钟后提醒我去收衣服", "把声音输出切到显示器", "帮我把这个窗口往左边推一点",
             "对面打野一直在下路蹲我，我该怎么办", "你看一下这个 bug 是不是昨天那个改动引起的", "上海到北京的高铁最早一班是几点",
             "昨天看的那部电影结局我没看懂，你能给我讲讲吗", "你刚才说的那个办法我试了，还是不行，它提示权限不足")
WAYS = (("本机", "local_asr"), ("Gemini", "gemini_audio"))


def record(path: str) -> None:
    import sounddevice as sd
    chunks = []
    with sd.InputStream(samplerate=16000, channels=1, dtype="int16", callback=lambda data, *_: chunks.append(data.copy().tobytes())):
        input("    正在录音… 读完按回车")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"".join(chunks))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    import numpy as np
    from config_manager import ConfigManager
    from perception.voice_controller import recogniser
    os.makedirs(FOLDER, exist_ok=True)
    with open(os.path.join(FOLDER, ".gitignore"), "w") as f:
        f.write("*\n")
    files = [os.path.join(FOLDER, f"{i}.wav") for i in range(len(SENTENCES))]
    if "--again" not in sys.argv:
        print(f"一共 {len(SENTENCES)} 句，用平时跟桌宠说话的距离和语气读就行。\n")
        for i, (text, path) in enumerate(zip(SENTENCES, files), 1):
            input(f"[{i}/{len(SENTENCES)}] {text}\n    按回车开始录音")
            record(path)
    cfg = dict(ConfigManager().config)
    sounds = []
    for path in files:
        with wave.open(path) as w:
            sounds.append(w.readframes(w.getnframes()))
    lines = [f"[{i}] {text}" for i, text in enumerate(SENTENCES, 1)]
    for i, pcm in enumerate(sounds):
        peak = int(np.abs(np.frombuffer(pcm, np.int16).astype(np.int32)).max(initial=0)) * 100 // 32768
        lines[i] += f"\n    音量峰值 {peak}%" + ("，太小了" if peak < 5 else "，太大，有破音" if peak >= 99 else "")
    for name, way in WAYS:
        if way == "gemini_audio" and "--local" in sys.argv:
            continue
        print(f"{name} 识别中…", flush=True)
        hear = recogniser({**cfg, "asr_provider": way})
        for i, pcm in enumerate(sounds):
            start = time.time()
            try:
                text = hear(pcm) if hear else "（没有配置）"
            except Exception as e:
                text = f"（出错：{type(e).__name__}）"
            lines[i] += f"\n    {name}：{text or '（没听清）'}  {time.time() - start:.1f} 秒"
    result = "\n".join(lines)
    with open(os.path.join(FOLDER, "result.txt"), "w", encoding="utf-8") as f:
        f.write(result + "\n")
    print(f"\n{result}\n\n结果也存在 {os.path.join(FOLDER, 'result.txt')}")


if __name__ == "__main__":
    main()
