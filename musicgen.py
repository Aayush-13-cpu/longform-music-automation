#!/usr/bin/env python3
"""Local MusicGen-small (CPU) -> generated/<name>.wav

Run: .venv/bin/python musicgen.py "ambient sleep violin, slow, soft" 120 violin-sleep
MusicGen makes at most 30 s at once, so longer clips are built by continuing from the
last CONTEXT seconds of what exists so far. Output is not in music/: rename it to
<hours>hr-<hz>hz-<name> and move it there when you like it.
Note: MusicGen weights are CC-BY-NC 4.0 (non-commercial).
"""
import sys
from pathlib import Path

import numpy as np
import torch
from scipy.io import wavfile
from transformers import AutoProcessor, MusicgenForConditionalGeneration

MODEL = "facebook/musicgen-small"
STEP = 20      # new seconds per pass
CONTEXT = 10   # seconds of existing audio fed back so each pass continues the last
TOKENS_PER_SECOND = 50

prompt, seconds, name = sys.argv[1], float(sys.argv[2]), sys.argv[3]
torch.manual_seed(0)
processor = AutoProcessor.from_pretrained(MODEL)
model = MusicgenForConditionalGeneration.from_pretrained(MODEL)
rate = model.config.audio_encoder.sampling_rate

audio = np.zeros(0, np.float32)
while len(audio) < seconds * rate:
    tail = audio[-CONTEXT * rate:]
    inputs = processor(text=[prompt], audio=[tail] if len(tail) else None, sampling_rate=rate,
                       padding=True, return_tensors="pt")
    with torch.no_grad():
        out = model.generate(**inputs, do_sample=True, guidance_scale=3.0,
                             max_new_tokens=(STEP + (CONTEXT if len(tail) else 0)) * TOKENS_PER_SECOND)
    out = out[0, 0].numpy()
    audio = np.concatenate([audio, out[len(tail):]])  # output repeats the prompt audio first
    print(f"  {len(audio) / rate:.0f}/{seconds:g} s", flush=True)

audio = audio[:int(seconds * rate)]
fade = np.linspace(1, 0, 3 * rate)
audio[-len(fade):] *= fade
audio *= 0.9 / max(np.abs(audio).max(), 1e-9)
dest = Path(__file__).resolve().parent / "generated" / f"{name}.wav"
dest.parent.mkdir(exist_ok=True)
wavfile.write(dest, rate, (audio * 32767).astype(np.int16))
print(dest)
