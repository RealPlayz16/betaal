"""Private offline PCM producer. No microphone, desktop APIs or command handling."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile

os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", CUDA_VISIBLE_DEVICES="",
                  OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="1",
                  KMP_BLOCKTIME="0", OMP_WAIT_POLICY="PASSIVE")  # waiting threads sleep instead of spinning

import numpy as np

if __package__:
    from .stretch import stretch
else:  # stand-alone worker
    from stretch import stretch


def pocket(root):
    import torch
    import pocket_tts
    torch.set_num_threads(2)  # 4 doubles the CPU use and is no faster
    folder = root / "pocket"
    config = (Path(pocket_tts.__file__).parent / "config/english.yaml").read_text("utf8")
    # Replace all remote references before model construction, including the optional fallback.
    import re
    config = re.sub(r"hf://\S+/([^/ @]+)@\w+", lambda m: (folder / m[1]).as_posix(), config)
    if "hf://" in config:
        raise ValueError
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / "english.yaml"
        local.write_text(config, encoding="utf8")
        model = pocket_tts.TTSModel.load_model(config=local, temp=0.3)
    state = model.get_state_for_audio_prompt(str(folder / "stuart_bell.safetensors"))
    if model.sample_rate != 24000:
        raise ValueError

    def render(name, text, speed):
        frames = (f.detach().cpu().numpy().reshape(-1) for f in model.generate_audio_stream(state, text))
        yield from stretch(frames, speed)
    return render


def full_speed():
    """Windows runs windowless programs on the slow cores, where speech falls behind and stutters. Opt out."""
    import ctypes
    from ctypes import wintypes

    class State(ctypes.Structure):
        _fields_ = [("version", wintypes.ULONG), ("control", wintypes.ULONG), ("state", wintypes.ULONG)]
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetProcessInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    state = State(1, 1, 0)  # control execution speed: never throttle
    return bool(kernel.SetProcessInformation(kernel.GetCurrentProcess(), 4, ctypes.byref(state), ctypes.sizeof(state)))


def main():
    try:
        full_speed()
    except Exception:
        pass  # slower, still works
    root = Path(sys.argv[1]).resolve()
    output = sys.stdout.buffer
    sys.stdout = sys.stderr
    current = render = None
    for line in sys.stdin.buffer:
        name, text, speed = json.loads(line)
        factory = {"pocket": pocket}[name]
        if current != factory:
            render = factory(root)
            current = factory
        for samples in render(name, text, speed):
            pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
            if pcm:
                output.write(base64.b64encode(pcm) + b"\n")
                output.flush()
        output.write(b".\n")
        output.flush()


if __name__ == "__main__":
    main()
