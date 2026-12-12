#!/usr/bin/env python3
"""End-to-end check on synthetic audio. Run: python3 test_render.py"""
import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np

import render as r
from render import RATE, RAW, TONE_BELOW, TONE_SWELL, build_loop, find_loop, parse, render

BAR = 2 * RATE


def sh(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE),
                          "-f", "s16le", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.int16).astype(float)


def amplitude_at(pcm, hz):
    t = np.arange(len(pcm)) / RATE
    return 2 * abs(np.sum(pcm * np.exp(-2j * np.pi * hz * t))) / len(pcm)


def db(a, b):
    return 20 * np.log10(a / b)


def rms(x):
    return np.sqrt(np.mean(x ** 2))


def make_song():
    """36s of repeating 2s bars, with a 2s fade-in and a 6s fade-out."""
    rng = np.random.default_rng(7)
    t = np.arange(BAR) / RATE
    chord = sum(np.sin(2 * np.pi * f * t) for f in (110, 165, 220, 277)) / 8
    hits = np.zeros(BAR)
    for at in range(0, BAR, BAR // 4):
        length = RATE // 6
        hits[at:at + length] += rng.normal(0, 0.3, length) * np.exp(-np.arange(length) / 1500)
    mono = np.tile(chord + hits, 18)
    mono[:2 * RATE] *= np.linspace(0, 1, 2 * RATE)
    mono[-6 * RATE:] *= np.linspace(1, 0, 6 * RATE)
    return np.column_stack([mono, mono]).astype(np.float32)


assert parse("3hr-528hz-my song") == (3.0, 528.0)
assert parse("1.5HR-432Hz-x") == (1.5, 432.0)
assert parse("1hr-0hz-x") == (1.0, 0.0)
assert parse("3hr-song") is None and parse("0hr-528hz-x") is None

# The loop must avoid both fades and land on a whole number of bars.
song = make_song()
start, end, overlap, score = find_loop(song)
# (The last moments of the window barely count: the crossfade has already silenced them.)
assert end <= 31 * RATE, f"end {end / RATE:.2f}s is inside the fade-out"
assert start - overlap >= RATE, f"loop start {start / RATE:.2f}s uses the fade-in"
off_beat = min((end - start) % BAR, -(end - start) % BAR)
assert off_beat <= 2, f"loop is {off_beat} samples off the beat"
assert score > 0.9, f"score {score:.2f}"

# The blend must begin on the untouched song and finish where the loop restarts.
rng = np.random.default_rng(1)
noise = rng.normal(0, 0.2, (RATE * 20, 2)).astype(np.float32)
loop = build_loop(noise, RATE * 5, RATE * 15, RATE * 2)
assert len(loop) == RATE * 15
assert np.array_equal(loop[:RATE * 13], noise[:RATE * 13])
assert np.abs(loop[-1] - noise[RATE * 5 - 1]).max() < 0.001, "blend does not end on the loop start"
assert np.abs(loop[RATE * 13] - noise[RATE * 13]).max() < 0.02, "blend does not begin on the song"
assert abs(db(rms(loop[RATE * 13:]), rms(noise))) < 0.5, "volume changes across the blend"

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    # The song, wrapped in 1s of silence each side, which must get trimmed.
    wav, image = tmp / "song.wav", tmp / "image.png"
    padded = np.vstack([np.zeros((RATE, 2), np.float32), song, np.zeros((RATE, 2), np.float32)])
    subprocess.run(["ffmpeg", "-v", "error", *RAW, "-i", "-", "-c:a", "pcm_s24le", str(wav)],
                   input=padded.tobytes(), check=True)
    sh("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=navy:s=641x361", "-frames:v", "1", str(image))

    out = tmp / "seam.mp4"
    start, end = render(wav, image, out, 0.02, 528)
    info = sh("ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,duration",
              "-of", "csv=p=0", str(out))
    audio, video = sorted(info.split())
    assert abs(float(audio.split(",")[1]) - 72) < 0.1, info
    assert video.startswith("video,1920,1080"), info

    pcm = decode(out)
    repeat = end - start
    assert np.abs(pcm[:RATE // 4]).max() < np.abs(pcm[3 * RATE:4 * RATE]).max(), "song should fade in as written"
    first, second = pcm[end - RATE:end + RATE], pcm[end + repeat - RATE:end + repeat + RATE]
    assert np.corrcoef(first, second)[0, 1] > 0.98, "loop does not repeat exactly"
    around = pcm[end - RATE // 4:end + RATE // 4]
    steady = pcm[end - 3 * BAR:end - 2 * BAR]
    assert abs(db(rms(around), rms(steady))) < 1.5, "volume changes at the join"

    # Music with nothing near 528 Hz: whatever is there must be the tone.
    music = tmp / "low.wav"
    sh("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=100:d=8:r=48000", str(music))
    out = tmp / "tone.mp4"
    render(music, image, out, 0.005, 528)
    whole = decode(out)
    peak = round(TONE_SWELL / 2 * RATE)
    pcm = whole[peak - RATE:peak]  # the tone at its fullest
    relative = db(amplitude_at(pcm, 528), amplitude_at(pcm, 100))
    assert abs(relative + TONE_BELOW) < 2.5, f"tone is {relative:.1f} dB from the music"
    pcm = whole[RATE // 4:RATE * 3 // 4]  # and almost gone: it must breathe, not hum
    assert db(amplitude_at(pcm, 528), amplitude_at(pcm, 100)) < -TONE_BELOW - 25, "the tone does not fade away"

    # 0hz: same music, no tone.
    out = tmp / "none.mp4"
    render(music, image, out, 0.005, 0)
    pcm = decode(out)[2 * RATE:3 * RATE]
    assert db(amplitude_at(pcm, 528), amplitude_at(pcm, 100)) < -60, "0hz still has a tone"

    # Checkpoints: use ~2s pieces so several fit in a short render.
    r.CHUNK = 94
    piece = r.CHUNK * r.AAC_FRAME
    total = round(0.005 * 3600 * RATE)
    pieces = math.ceil(total / piece)
    whole = tmp / "whole.mp4"
    render(wav, image, whole, 0.005, 528)
    assert not (tmp / "whole.checkpoint").exists(), "checkpoint left behind after finishing"

    # Pieces must join without a glitch: error at each join no worse than mid-piece.
    samples, _ = r.prepare(wav, 528, total)
    exact = samples(0, total).mean(1) * 32768
    got = decode(whole)
    delay = max(range(4096), key=lambda d: np.dot(exact[RATE:2 * RATE], got[RATE + d:2 * RATE + d]))
    for b in range(piece // 4, total - 80000, piece):  # every piece sits at its exact position
        lags = (delay - r.AAC_FRAME, delay, delay + r.AAC_FRAME)
        best = max(lags, key=lambda d: np.dot(exact[b:b + 40000], got[b + d:b + d + 40000]))
        assert best == delay, f"piece at sample {b} is off by {best - delay} samples"
    error = got[delay:delay + total] - exact[:len(got) - delay]
    ratios = [rms(error[b - 1024:b + 1024]) / rms(error[b + 20000:b + 60000])
              for b in range(piece, total - 70000, piece)]
    assert max(ratios) < 3, f"glitch at a join: error {max(ratios):.1f}x normal"

    # Stop partway, then resume: only the missing pieces run and the result is identical.
    encode, calls = r.encode, []

    def power_cut_after_three(pcm):
        if len(calls) == 3:
            raise RuntimeError("power cut")
        calls.append(1)
        return encode(pcm)

    r.encode = power_cut_after_three
    cut = tmp / "cut.mp4"
    try:
        render(wav, image, cut, 0.005, 528)
        raise AssertionError("the simulated power cut did not happen")
    except RuntimeError:
        pass
    assert not cut.exists() and len(list((tmp / "cut.checkpoint").glob("*.aac"))) == 3

    calls.clear()
    r.encode = lambda pcm: calls.append(1) or encode(pcm)
    render(wav, image, cut, 0.005, 528)
    r.encode = encode
    assert len(calls) == pieces - 3, f"re-encoded {len(calls)} of {pieces} pieces"
    assert np.array_equal(decode(cut), decode(whole)), "resumed audio differs"

    # A changed checkpoint must not be mixed into a new render.
    render(wav, image, tmp / "again.mp4", 0.005, 528)
    stale = tmp / "fresh.checkpoint"
    stale.mkdir()
    (stale / "settings.json").write_text("{}")
    (stale / "000000.aac").write_bytes(b"not audio")
    render(wav, image, tmp / "fresh.mp4", 0.005, 528)
    assert np.array_equal(decode(tmp / "fresh.mp4"), decode(whole)), "old checkpoint was reused"

print("ok")
