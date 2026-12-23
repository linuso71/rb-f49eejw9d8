"""OmniVoice worker (runs in its own venv with torch CPU + omnivoice): voices lines by cloning a reference clip.

usage: python tools/omnivoice_worker.py jobs.json
jobs.json: [{"text": "<Hindi>", "ref": "/path/ref.wav", "ref_text": "<what the clip says>", "out": "/path/line.wav",
             "speed": 1.0}, ...]      Existing outputs are skipped, so an interrupted run continues.

or:    python tools/omnivoice_worker.py --plan PLAN_DIR SHARD COUNT        (GitHub, .github/workflows/gumnaam-3d.yml)
Voices this machine's share of a planned story (generate.py --plan-only) into out/_cache/voice/, under the file names the
normal pipeline looks for, so the final job finds every line ready. The voice comes from assets/voices/omni/refs.json.
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from omnivoice import OmniVoice


def ref_for(description):
    """Which reference voice stands in for an Indic Parler voice description."""
    d = description.lower()
    if d.startswith("divya"):
        return "narrator_f"
    if d.startswith("rani"):
        return "rani"
    if "narrat" in d:
        return "narrator_m"
    if "low pitch" in d or "speaks slowly" in d:
        return "aman_old"
    return "jatin"


def plan_jobs(plan, shard, count):
    root = Path(__file__).resolve().parent.parent
    refs = json.loads((root / "assets/voices/omni/refs.json").read_text(encoding="utf-8"))
    cache = root / "out/_cache/voice"
    cache.mkdir(parents=True, exist_ok=True)
    lines = json.loads((Path(plan) / "voice_jobs.json").read_text(encoding="utf-8"))
    lines.sort(key=lambda j: -len(j["text"]))           # so every machine gets a fair mix of long and short lines
    out = []
    for j in lines[shard::count]:
        r = refs[ref_for(j["description"])]
        out.append({"text": j["text"], "ref": str(root / r["ref"]), "ref_text": r["ref_text"], "out": str(cache / j["out"])})
    return out


def main(jobs):
    jobs = [j for j in jobs if not os.path.exists(j["out"])]
    if not jobs:
        return
    torch.set_num_threads(int(os.environ.get("OMNI_THREADS", 8)))
    model = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cpu", dtype=torch.float32)
    prompts = {}
    for n, j in enumerate(jobs, 1):
        t = time.time()
        if j["ref"] not in prompts:
            prompts[j["ref"]] = model.create_voice_clone_prompt(ref_audio=j["ref"], ref_text=j["ref_text"])
        with torch.no_grad():
            a = model.generate(text=j["text"], voice_clone_prompt=prompts[j["ref"]],
                               num_step=int(os.environ.get("OMNI_STEPS", 16)), speed=j.get("speed", 1.0))
        a = a[0] if isinstance(a, (list, tuple)) else a
        a = a.cpu().numpy() if hasattr(a, "cpu") else np.asarray(a)
        tmp = j["out"] + ".tmp.wav"
        sf.write(tmp, a.squeeze(), model.sampling_rate)
        os.replace(tmp, j["out"])
        print(f"[omnivoice] {n}/{len(jobs)} ({time.time() - t:.0f}s)", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--plan":
        main(plan_jobs(sys.argv[2], int(sys.argv[3]), int(sys.argv[4])))
    else:
        main(json.load(open(sys.argv[1])))
