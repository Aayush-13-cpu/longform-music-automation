#!/usr/bin/env python3
"""Checks for preflight.py and shorts.py logic. Run: python3 test_preflight.py"""
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

import preflight as p
import shorts as s

# Music fingerprint: a song matches itself shifted in time, not a different song.
rng = np.random.default_rng(3)
song = rng.normal(size=(4000, 12))
other = rng.normal(size=(4000, 12))
assert p.similarity(song[500:3500], song) > 0.99
assert p.similarity(other, song) < 0.2

# Artwork fingerprint: same picture resized is a match; a different picture is not.
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    grad = np.add.outer(np.arange(400), np.arange(700)) % 256
    Image.fromarray(grad.astype(np.uint8)).save(tmp / "a.png")
    Image.fromarray(grad.astype(np.uint8)).resize((350, 200)).save(tmp / "a_small.png")
    Image.fromarray(rng.integers(0, 255, (400, 700)).astype(np.uint8)).save(tmp / "b.png")
    a, small, b = (p.dhash(tmp / n) for n in ("a.png", "a_small.png", "b.png"))
    assert np.sum(a != small) <= p.SAME_IMAGE and np.sum(a != b) > p.SAME_IMAGE

    # faststart: index before media or not.
    for flag, expect in (("+faststart", True), ("", False)):
        out = tmp / f"v{expect}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", "-c:a", "aac",
                        *(["-movflags", flag] if flag else []), str(out)], check=True)
        assert p.faststart(out) is expect

# Wording that gets videos limited, and wording that is fine.
assert p.RISKY.search("432Hz heals all damage, DNA repair") and p.RISKY.search("Cures insomnia")
assert not p.RISKY.search("calm music for sleep. It is not a medical treatment.")

# Sheet: new sheets parse back, start with every box open, and carry no risky wording.
sheet = p.new_sheet("8hr-432Hz-stillness", 8.0, 432.0, [{"file": "1-breathe.mp4", "title": "Breathe · 432 Hz #shorts",
                                                       "description": "Breathe\n#shorts"}])
parts = p.sections(sheet)
assert parts["Title"] == "Stillness · 432 Hz Deep Sleep & Calm | 8 Hours", parts["Title"]
assert "Title: Breathe · 432 Hz #shorts" in parts["Shorts"]
assert sheet.count("- [ ] ") == len(p.CHECKLIST) and p.STATUS.search(sheet)
assert not p.RISKY.search(sheet), p.RISKY.search(sheet)

# Shorts: audio slices never overlap and stay inside the song; lines are never reused while the pool lasts.
lengths = [length for _, length in s.KINDS.values()]
for song_seconds in (213.0, 280.0):
    starts = s.segments(song_seconds, lengths)
    assert all(a + n <= b for a, n, b in zip(starts, lengths, starts[1:])), starts
    assert starts[0] >= 5 and starts[-1] + lengths[-1] <= song_seconds - 8, starts
used = set()
for seed in range(len(s.BREATHE)):
    line = s.pick(s.BREATHE, used, seed * 7)
    assert line not in used
    used.add(line)
words = [s.hook_of(x) if isinstance(x, str) else " ".join([x[0], *(x[1] if isinstance(x[1], list) else [x[1]])])
         for pool in (s.BREATHE, s.QUESTION, s.COUNTDOWN, s.UNWIND) for x in pool]
assert not any(p.RISKY.search(w) for w in words), [w for w in words if p.RISKY.search(w)]

print("ok")
