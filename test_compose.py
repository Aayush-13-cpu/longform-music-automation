"""Run: .venv/bin/python test_compose.py (about 2 minutes; writes only to a temporary folder)"""
import json
import tempfile
from pathlib import Path

import numpy as np

import compose as c
import render

titles = json.loads(c.TITLES.read_text())
assert [t["number"] for t in titles] == list(range(1, 51))
assert len({c.stem_of(t) for t in titles}) == 50 == len({(t["hz"], t["mode"], *t["chords"]) for t in titles})
hooks = [h for t in titles for h in (t["hooks"]["breathe"], t["hooks"]["question"][0], t["hooks"]["countdown"], t["hooks"]["unwind"][0])]
assert len(set(hooks)) == 200 and max(map(len, hooks)) <= 46
for t in titles:
    assert render.parse(c.stem_of(t)) == (t["hours"], t["hz"]) and t["hours"] >= 2
    assert len(c.youtube_title(t)) <= 70, c.youtube_title(t)
    for degree in t["chords"]:
        c.chord(t, degree)  # raises if the chord has no pure fifth
assert c.SHEET.read_text() == c.sheet(titles), "run ./compose.py --sheet"

with tempfile.TemporaryDirectory(dir=render.ROOT) as tmp:
    tmp = Path(tmp)
    # Notes must sound when they were written, also the late ones and those in a later batch.
    t, seconds = titles[0], 60
    c.LAYERS["probe"] = lambda title, seconds, rng: (c.place([(at, c.ring(440, .01, ((1, 1, .3),), 0, .5, 2)) for at in (9, 20, 31, 47)]), "")
    c.BATCH = 3
    out, _ = c.make_layer(t, "probe", seconds, tmp)
    raw = render.subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True, check=True).stdout
    loud = np.abs(np.frombuffer(raw, np.float32))[:8000 * seconds].reshape(seconds, -1).max(1)
    assert [int(i) for i in np.flatnonzero(loud > .5 * loud.max())] == [9, 20, 31, 47], loud.round(2).tolist()
    del c.LAYERS["probe"]
    c.BATCH = 40

    # A short piece with every kind of layer: right length and loudness, no clipping, tuned to its title.
    t = {**titles[3], "lead": "flute", "chord_seconds": 8}
    c.shape = lambda t: (32, 6, 192)
    song = c.compose(t, tmp / "song.flac")
    raw = render.subprocess.run(["ffmpeg", "-v", "error", "-i", str(song), *render.RAW, "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, np.float32).reshape(-1, 2)
    assert len(audio) == 192 * render.RATE and np.abs(audio).max() < 0.9
    assert abs(render.loudness(audio) - c.LOUDNESS) < 1
    power, freqs = np.abs(np.fft.rfft(audio.sum(1))) ** 2, np.fft.rfftfreq(len(audio), 1 / render.RATE)
    near = (freqs > 170) & (freqs < 178)
    assert abs(freqs[near][power[near].argmax()] - 174) < 0.5, "home note is off its frequency"
    assert not list(tmp.glob(".*.parts"))

    # An animation that jumps from white to black: once looped, no step between frames is sudden.
    clip, loop = tmp / "clip.mp4", tmp / "loop.mp4"
    render.ffmpeg("-f", "lavfi", "-i", "color=white:s=640x360:r=30:d=6,fade=t=out:d=6", str(clip))
    render.picture(clip, loop)
    gray = render.subprocess.run(["ffmpeg", "-v", "error", "-stream_loop", "1", "-i", str(loop), "-vf", "scale=1:1,format=gray",
                                  "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    light = np.frombuffer(gray, np.uint8).astype(int)
    assert abs(len(light) - 2 * 24 * 4.5) <= 4, len(light)
    assert np.abs(np.diff(light)).max() < 20, np.abs(np.diff(light)).max()

# Drifting specks return to where they began, so the repeated minute has no jump.
frames = (np.frombuffer(f, np.uint8).astype(np.int16) for f in render.mote_frames(240))
first = last = next(frames)
steps = []
for frame in frames:
    steps.append(np.abs(frame - last).mean())
    last = frame
assert np.abs(first - last).mean() < 1.3 * max(steps), "the specks jump where the minute repeats"
print("ok")
