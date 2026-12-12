"""Run: .venv/bin/python test_musicgen.py (no model needed)"""
import numpy as np

import musicgen as m
import render

RATE = 32000
t = np.arange(40 * RATE) / RATE
pad = sum(np.sin(2 * np.pi * f * t) * (1 + 0.3 * np.sin(2 * np.pi * t / p)) / n
          for n, (f, p) in enumerate([(220, 9), (277.2, 11), (329.6, 13), (440, 7)], 1)) * 0.1
rng = np.random.default_rng(0)

drums = pad.copy()
for at in range(RATE, len(t) - RATE, RATE // 2):
    drums[at:at + 3200] += 0.4 * rng.standard_normal(3200) * np.exp(-np.arange(3200) / 600)
gap = pad.copy()
gap[10 * RATE:12 * RATE] *= 0.01
hiss = pad + 0.1 * rng.standard_normal(len(pad))

smooth = m.penalty(m.measure(pad, RATE))
assert smooth < 0.1, m.measure(pad, RATE)
for bad in (drums, gap, hiss):
    assert m.penalty(m.measure(bad, RATE)) > smooth + 1, m.measure(bad, RATE)

# The main note (A, 220 Hz) ends up on 528 Hz's note or a fifth below it, and never moves far.
out, ratio = m.master(pad, RATE, 30)
assert len(out) == 30 * render.RATE and np.abs(out).max() <= 0.9 + 1e-6
cents = 1200 * np.log2(220 * ratio / m.TUNE_HZ) % 1200
assert min(abs(cents - c) for c in (0, 500, 1200)) < 6, cents
assert 0.8 < ratio < 1.25
assert abs(render.loudness(out) - m.LOUDNESS) < 0.5
assert m.penalty(m.measure(out.mean(1), render.RATE)) < 0.5, m.measure(out.mean(1), render.RATE)
print("ok")
