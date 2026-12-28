"""Where somebody speaks in 16 kHz sound: Silero VAD (https://github.com/snakers4/silero-vad, MIT), in assets/silero_vad_v6.onnx.
Fed the way faster-whisper does it (https://github.com/SYSTRAN/faster-whisper, MIT)."""
import functools

import app_paths

STEP, BEFORE = 512, 64              # samples: it judges steps, and hears the end of the step before along with each
SPEECH, SILENCE = 0.5, 0.35         # speech begins above the first and goes on until it is below the second
LONG = 2 * 16000                    # samples of silence that end it
ROOM = 3200                         # samples left around it


@functools.lru_cache
def _model():
    import onnxruntime
    how = onnxruntime.SessionOptions()
    how.inter_op_num_threads = how.intra_op_num_threads = 1
    how.enable_cpu_mem_arena = False
    return onnxruntime.InferenceSession(app_paths.get_asset_path("silero_vad_v6.onnx"), how, providers=["CPUExecutionProvider"])


def _chances(sound):
    """How likely it is speech, for every step of int16 samples."""
    import numpy as np
    steps = np.pad(sound.astype(np.float32) / 32768.0, (0, STEP - len(sound) % STEP)).reshape(-1, STEP)
    before = np.roll(steps[:, -BEFORE:], 1, 0)
    before[0] = 0
    nothing = np.zeros((1, 1, 128), np.float32)
    return _model().run(None, {"input": np.concatenate([before, steps], 1), "h": nothing, "c": nothing})[0]


def span(sound):
    """(start, end) from the first word to the last, or None when nobody speaks."""
    first = quiet = end = None      # quiet: where a silence began that may be the end
    speaking = False
    for i, chance in enumerate(_chances(sound)):
        if chance >= SPEECH:
            speaking, quiet = True, None
            first = i if first is None else first
        elif chance < SILENCE and speaking:
            quiet = i if quiet is None else quiet
            if (i - quiet) * STEP >= LONG:
                speaking, end = False, quiet * STEP
                quiet = None
    if first is None:
        return None
    return max(0, first * STEP - ROOM), min(len(sound), (len(sound) if speaking else end) + ROOM)
