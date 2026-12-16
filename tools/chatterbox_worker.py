"""Chatterbox TTS worker (own venv: torch CPU + chatterbox-tts). English voices that sound human.

usage: python tools/chatterbox_worker.py jobs.json
jobs.json: [{"text": "...", "ref": "/path/voice.wav" | null, "out": "/path/line.wav",
             "exaggeration": 0.5, "cfg": 0.5, "temperature": 0.8, "seed": 7}, ...]
"ref" = a few seconds of the voice to copy (voice cloning); null = Chatterbox's default voice.
CHATTERBOX_MODEL=turbo (default: fast, understands [laugh] [chuckle] [sigh] tags) | standard (slower, has "exaggeration").
"""
import json
import os
import sys
import time

import torch
import torchaudio as ta

MODEL = os.environ.get("CHATTERBOX_MODEL", "turbo")


def main(path):
    jobs = json.load(open(path))
    cores = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 2)
    torch.set_num_threads(int(os.environ.get("CHATTERBOX_THREADS") or cores))
    t0 = time.time()
    if MODEL == "turbo":
        from chatterbox.tts_turbo import ChatterboxTurboTTS
        model = ChatterboxTurboTTS.from_pretrained(device="cpu")
    else:
        from chatterbox.tts import ChatterboxTTS
        model = ChatterboxTTS.from_pretrained(device="cpu")
    print(f"[chatterbox:{MODEL}] model loaded in {time.time() - t0:.0f}s, {len(jobs)} lines", flush=True)
    for k, j in enumerate(jobs):
        if os.path.exists(j["out"]):
            continue
        t = time.time()
        torch.manual_seed(int(j.get("seed", 7)))
        if MODEL == "turbo":
            wav = model.generate(j["text"], audio_prompt_path=j.get("ref") or None,
                                 temperature=float(j.get("temperature", 0.8)))
        else:
            wav = model.generate(j["text"], audio_prompt_path=j.get("ref") or None,
                                 exaggeration=float(j.get("exaggeration", 0.5)), cfg_weight=float(j.get("cfg", 0.5)),
                                 temperature=float(j.get("temperature", 0.8)))
        tmp = j["out"] + ".tmp.wav"
        ta.save(tmp, wav, model.sr)
        os.replace(tmp, j["out"])
        print(f"[chatterbox] {k + 1}/{len(jobs)} lines ({time.time() - t:.0f}s)", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
