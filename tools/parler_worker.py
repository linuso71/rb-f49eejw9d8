"""Indic Parler-TTS worker (runs in its own venv with torch CPU + parler-tts).

usage: python tools/parler_worker.py jobs.json
jobs.json: [{"text": "<Hindi>", "description": "<voice description>", "out": "/path/line.wav"}, ...]
Writes each wav (mono, model sample rate). Lines that share a description are batched for speed.
"""
import json
import os
import sys
import time

import soundfile as sf
import torch
from parler_tts import ParlerTTSForConditionalGeneration
from transformers import AutoTokenizer

MODEL = os.environ.get("PARLER_MODEL", "ai4bharat/indic-parler-tts")


def main(path):
    jobs = json.load(open(path))
    torch.set_num_threads(int(os.environ.get("PARLER_THREADS", 0)) or len(os.sched_getaffinity(0)) or 2)
    t0 = time.time()
    model = ParlerTTSForConditionalGeneration.from_pretrained(MODEL).eval()
    tok = AutoTokenizer.from_pretrained(MODEL)
    desc_tok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
    sr = model.config.sampling_rate
    print(f"[parler] model loaded in {time.time() - t0:.0f}s, {len(jobs)} lines", flush=True)
    todo = [j for j in jobs if not os.path.exists(j["out"])]
    # similar lengths together: a batch runs until its longest line is done, so this wastes less padding
    todo.sort(key=lambda j: (j["description"], len(j["text"])))
    # bigger batches are cheaper per line on CPU (batch 8 vs 4: ~10% faster); balanced, e.g. 12 lines = 6 + 6
    most = int(os.environ.get("PARLER_BATCH", "8"))
    batch = -(-len(todo) // -(-len(todo) // most)) if todo else 1
    for k in range(0, len(todo), batch):
        group = todo[k:k + batch]
        t = time.time()
        d = desc_tok([j["description"] for j in group], return_tensors="pt", padding=True)
        p = tok([j["text"] for j in group], return_tensors="pt", padding=True)
        with torch.no_grad():
            gen = model.generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                                 prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask,
                                 return_dict_in_generate=True)
        audios, lengths = gen.sequences, getattr(gen, "audios_length", None)
        for i, j in enumerate(group):
            a = audios[i].cpu().numpy().squeeze()
            if lengths is not None:
                a = a[: int(lengths[i])]
            sf.write(j["out"], a, sr)
        print(f"[parler] {k + len(group)}/{len(todo)} lines ({time.time() - t:.0f}s)", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
