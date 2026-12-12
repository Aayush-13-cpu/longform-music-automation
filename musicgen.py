#!/usr/bin/env python3
"""Local MusicGen-small (CPU) -> generated/<name>.wav, smooth enough to loop for hours

Run: .venv/bin/python musicgen.py "soft singing bowls, warm pads" 120 bowls [seed]
MusicGen makes at most 30 s at once, so longer clips are built by continuing from the
last CONTEXT seconds of what exists so far. Every pass makes TAKES versions and keeps the
smoothest. The result is tuned so its main note fits TUNE_HZ, softened and given a stereo
reverb. Needs about 4 GB of free RAM; .github/workflows/musicgen.yml runs it on GitHub.
Output is not in music/: rename it to <hours>hr-<hz>hz-<name> and move it there when you
like it. render.py adds the background tone.
Note: MusicGen weights are CC-BY-NC 4.0 (non-commercial).
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

import render

MODEL = "facebook/musicgen-small"
WINDOW = 30    # seconds MusicGen was trained on; context plus new audio must fit in it
CONTEXT = 15   # seconds of existing audio fed back so each pass continues the last
JOIN = 1.0     # seconds blended where a pass takes over from the last
TAKES = 4      # versions made per pass, the smoothest is kept
TOKENS_PER_SECOND = 50
TEMPERATURE = 0.85  # under 1 = calmer, more predictable

TUNE_HZ = 528.0     # the music's main note is moved so this is its root or fifth
LOUDNESS = -18.0    # LUFS
SOFT_ABOVE = 5000   # Hz, highs roll off from here
REVERB = 5.0        # seconds to fade by 60 dB
REVERB_MIX = 0.25

# What counts as soothing: (worst acceptable value, penalty per unit beyond it)
LIMITS = {"attack": (4.0, 1.0),    # dB jump within 60 ms at the sharpest 1% of moments
          "harsh": (-24.0, 0.3),   # dB of 4-12 kHz relative to 80-4000 Hz
          "dropout": (12.0, 0.5),  # dB the quietest second sits under the typical one
          "drift": (6.0, 0.5),     # dB between loud and quiet 5 s stretches
          "noise": (0.15, 20.0)}   # 0 = pure notes, 1 = hiss


def spectrum(mono, rate, size=4096, hop=1024):
    freqs, _, z = signal.stft(mono, rate, nperseg=size, noverlap=size - hop, boundary=None, padded=False)
    return freqs, np.abs(z) ** 2


def chroma(mono, rate, reference=440.0):
    """Share of energy in each of 12 notes; note 0 is `reference`."""
    freqs, power = spectrum(mono, rate, 16384, 4096)
    use = (freqs >= 100) & (freqs <= 2000)
    notes = np.round(12 * np.log2(freqs[use] / reference)).astype(int) % 12
    total = np.bincount(notes, np.sqrt(power[use]).sum(1), 12)
    return total / (total.sum() + 1e-12)


def measure(mono, rate):
    """Numbers that stand in for ears; see LIMITS."""
    freqs, power = spectrum(mono, rate)
    floor = 1e-12

    def band(low, high):
        return power[(freqs >= low) & (freqs < high)].sum(0)

    step = 2  # about 60 ms at 32 kHz
    edges = [80, 300, 1200, 5000, 12000]
    level = band(80, 12000)
    loud = np.median(level) + floor
    # A strike in any band counts, weighted down when that band is inaudible next to the rest.
    rises = [np.diff(10 * np.log10(band(a, b) + 0.02 * loud), n=1) for a, b in zip(edges, edges[1:])]
    rises = [np.convolve(r, np.ones(step), "valid") for r in rises]
    second = round(rate / 1024)

    def stretches(seconds):
        n = max(1, seconds * second)
        return 10 * np.log10(np.convolve(level, np.ones(n) / n, "valid") + floor)

    mid = power[(freqs >= 200) & (freqs <= 5000)] + floor
    return {"attack": float(np.percentile(np.max(rises, axis=0), 99)),
            "harsh": float(10 * np.log10((band(4000, 12000).sum() + floor) / (band(80, 4000).sum() + floor))),
            "dropout": float(np.median(stretches(1)) - stretches(1).min()),
            "drift": float(np.ptp(np.percentile(stretches(5), [5, 95]))),
            "noise": float(np.median(np.exp(np.log(mid).mean(0)) / mid.mean(0)))}


def penalty(values):
    """0 = inside every limit."""
    return sum(max(0.0, values[k] - limit) * weight for k, (limit, weight) in LIMITS.items())


def generate(prompt, seconds, seed):
    import torch
    from transformers import AutoProcessor, MusicgenForConditionalGeneration

    torch.manual_seed(seed)
    processor = AutoProcessor.from_pretrained(MODEL)
    model = MusicgenForConditionalGeneration.from_pretrained(MODEL)
    rate = model.config.audio_encoder.sampling_rate
    blend = int(JOIN * rate)

    audio = np.zeros(0, np.float32)
    while len(audio) < seconds * rate:
        tail = audio[-CONTEXT * rate:]
        inputs = processor(text=[prompt] * TAKES, audio=[tail] * TAKES if len(tail) else None,
                           sampling_rate=rate, padding=True, return_tensors="pt")
        with torch.inference_mode():
            # max_new_tokens does not include the audio fed back
            out = model.generate(**inputs, do_sample=True, guidance_scale=3.0, temperature=TEMPERATURE,
                                 max_new_tokens=(WINDOW - (CONTEXT if len(tail) else 0)) * TOKENS_PER_SECOND)
        takes = out[:, 0].float().numpy()
        scores = []
        for take in takes:
            # Judged with the audio it continues, so a jump at the join counts too.
            score = penalty(measure(take, rate))
            if len(tail):
                before, after = chroma(tail, rate), chroma(take[len(tail):], rate)
                score += 5 * (1 - before @ after / np.sqrt((before @ before) * (after @ after)))
            scores.append(score)
        best = takes[int(np.argmin(scores))]
        if len(tail):  # output repeats the audio fed back first: blend over its last second
            fade = np.linspace(0, 1, blend, dtype=np.float32)
            join = len(tail) - blend
            best = best[join:].copy()
            best[:blend] = best[:blend] * fade + audio[-blend:] * (1 - fade)
            audio = audio[:-blend]
        audio = np.concatenate([audio, best])
        print(f"  {len(audio) / rate:.0f}/{seconds:g} s, takes {' '.join(f'{s:.2f}' for s in scores)}", flush=True)
    return audio, rate


def retune_ratio(mono, rate):
    """Playback speed that makes TUNE_HZ the root or fifth of the music's main note."""
    freqs, power = spectrum(mono, rate, 32768, 16384)
    use = np.flatnonzero((freqs >= 100) & (freqs <= 1500))
    strength = np.sqrt(power[use]).sum(1)
    cents = 1200 * np.log2(freqs[use] / TUNE_HZ) % 1200
    spots = np.arange(0, 1200, 5)
    away = (cents[:, None] - spots + 600) % 1200 - 600
    main = spots[np.argmax(strength @ np.exp(-0.5 * (away / 15) ** 2))]
    # 0 = TUNE_HZ's own note, 500 = the note a fifth below it
    shift = min(((target - main + 600) % 1200 - 600 for target in (0, 500)), key=abs)
    return 2 ** (shift / 1200)


def master(mono, rate, seconds):
    """Tune, soften, widen and level. Returns stereo at render.RATE."""
    ratio = retune_ratio(mono, rate)
    rate_out = render.RATE
    length = int(len(mono) * rate_out / rate / ratio)
    mono = signal.resample(mono.astype(np.float64), length)
    mono = signal.sosfilt(signal.butter(2, 35, "high", fs=rate_out, output="sos"), mono)
    mono = signal.sosfilt(signal.butter(2, SOFT_ABOVE, "low", fs=rate_out, output="sos"), mono)

    # Slow levelling, 3 dB at most: pull each moment halfway to the typical volume, over about 4 s.
    window = signal.windows.hann(4 * rate_out)
    level = np.sqrt(signal.fftconvolve(mono ** 2, window / window.sum(), "same").clip(1e-10))
    mono = mono * np.clip(np.median(level) / level, 0.5, 2) ** 0.5

    # Reverb: fading noise, different in each ear, which also turns mono into stereo.
    t = np.arange(int(REVERB * rate_out)) / rate_out
    tail = np.random.default_rng(0).standard_normal((len(t), 2)) * (10 ** (-3 * t / REVERB) * np.minimum(t / 0.08, 1))[:, None]
    tail = signal.sosfilt(signal.butter(2, [180, 3500], "band", fs=rate_out, output="sos"), tail, axis=0)
    wet = signal.fftconvolve(mono[:, None], tail, axes=0)[:len(mono)]
    wet *= mono.std() / wet.std()
    out = (1 - REVERB_MIX) * mono[:, None] + REVERB_MIX * wet

    out = out[int(0.5 * rate_out):][:int(seconds * rate_out)]
    out[:2 * rate_out] *= np.linspace(0, 1, 2 * rate_out)[:, None]  # render.py fades the end
    out = out.astype(np.float32)
    out *= 10 ** ((LOUDNESS - render.loudness(out)) / 20)
    return out * min(1.0, 0.9 / np.abs(out).max()), ratio


def main():
    prompt, seconds, name = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    # Tuning can speed the music up by as much as 22%, so make spare.
    raw, rate = generate(prompt, seconds * 1.24, seed)
    dest = render.ROOT / "generated" / f"{name}.wav"
    dest.parent.mkdir(exist_ok=True)
    wavfile.write(dest.with_suffix(".raw.wav"), rate, raw)  # to redo master() without generating again
    audio, ratio = master(raw, rate, seconds)
    values = measure(audio.mean(1), render.RATE)
    wavfile.write(dest, render.RATE, (audio * 32767).astype(np.int16))
    report = {"name": name, "prompt": prompt, "seed": seed, "speed": round(ratio, 4), "penalty": round(penalty(values), 3),
              **{k: round(v, 3) for k, v in values.items()}, "raw_penalty": round(penalty(measure(raw, rate)), 3)}
    dest.with_suffix(".json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report), dest, sep="\n")


if __name__ == "__main__":
    main()
