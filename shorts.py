#!/usr/bin/env python3
"""Four vertical Shorts for every finished video, each sending viewers to that video.

Run after render.py:  python3 shorts.py                  (every video)
                      python3 shorts.py secondsong thirdsong   (only these)
Reads  output/<song>.mp4 (audio, tone included), images/<song>.png (artwork), music/<song>.mp3 (length)
Writes output/shorts/<song>/1-breathe.mp4 2-question.mp4 3-countdown.mp4 4-unwind.mp4 + shorts.json

Formats follow what works for sleep/meditation Shorts: do-it-with-me breathing, a comment
question, an eyes-closed countdown, slow affirmations. Each ends on "full version linked above".
Songs from titles.json get their own hooks, a full-screen moving picture cut from the long video,
a line that moves with the music, and a start point where the music is already full.
Every Short is unique: its own slice of the song, its own camera move over the artwork, and an
opening line no other Short on the channel has used (tracked through every shorts.json).
"""
import json
import math
import os
import subprocess
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from compose import catalogue
from render import AUDIO_EXTS, MUSIC, OUTPUT, artwork, duration, ffmpeg, parse, save, still

SHORTS = OUTPUT / "shorts"
W, H, FPS = 1080, 1920, 30
GOLD, CREAM = (236, 200, 132), (252, 245, 232)
FADE = 0.7          # seconds for text to fade in or out
CTA = 5.5           # seconds of end card ("full version is linked above")
WORKERS = 1         # Shorts rendered at once; each takes about 0.6 GB of memory
TOP, CARD, BOTTOM = 420, 960, 1430  # centre y of hook text, artwork card, captions
CARD_H = 720
FONTS = [Path.home() / ".local/share/fonts", Path("/usr/share/fonts")]

# Opening lines. Each one is used once across the whole channel, then the next is taken.
# Wording stays on calm and rest: health claims get videos limited or removed.
BREATHE = ["Breathe with me for 30 seconds", "Can you slow your breath to this?",
           "Match the circle. Just 4 breaths.", "Follow the light. In, and out.",
           "Stressed? Try this before you scroll", "Breathe in the light, breathe out the day",
           "Your 30-second calm-down", "Let this circle set your pace",
           "Four slow breaths. That's all.", "Sync your breath with the glow"]
QUESTION = [("What's on your mind tonight?", "Type it below. Then let it go."),
            ("Rate your stress right now, 1 to 10", "Listen, then comment your new number."),
            ("Where are you listening from?", "Drop your city in the comments."),
            ("What time is it for you right now?", "Night owls, check in below."),
            ("One word for how you feel right now", "Comment it. No one's judging."),
            ("Who needs to hear this tonight?", "Send it to them."),
            ("What helps you sleep: rain, silence or music?", "Tell me in the comments."),
            ("What are you letting go of today?", "Write it below. Leave it here."),
            ("Morning or night: when do you listen?", "Answer below."),
            ("How many hours did you sleep last night?", "Be honest in the comments.")]
COUNTDOWN = ["Close your eyes when the timer starts", "20 seconds. Eyes closed. Go.",
             "Can you sit still for 20 seconds?", "Don't scroll. Just 20 seconds.",
             "Drop your shoulders. 20 seconds.", "Unclench your jaw. Close your eyes.",
             "20 seconds of nothing. Try it.", "Phone down. Eyes closed. 20 seconds.",
             "Give yourself 20 quiet seconds", "Rest your eyes until the circle closes"]
UNWIND = [("If you found this tonight, it's a sign to rest",
           ["You did enough today.", "Nothing needs you right now.", "Let your body get heavy."]),
          ("Read this slowly", ["Unclench your jaw.", "Lower your shoulders.", "Let the next breath be longer."]),
          ("For the one who can't switch off", ["The day is over.", "Tomorrow can wait.", "You're allowed to rest."]),
          ("A quiet reminder", ["You are safe in this moment.", "Let thoughts drift past.", "Just listen."]),
          ("Save this for the nights you can't sleep", ["Lie still.", "Breathe out slowly.", "Let the sound hold you."]),
          ("POV: you finally stopped overthinking", ["The noise fades.", "Your breath slows.", "Everything softens."]),
          ("Your sign to slow down", ["Rushing can wait.", "This moment is enough.", "So are you."]),
          ("Before you sleep, read this", ["You handled today.", "Rest is not a reward.", "It's a need."]),
          ("This is your permission to pause", ["No tasks.", "No messages.", "Only this sound."]),
          ("Let tonight be gentle", ["Soften your face.", "Loosen your hands.", "Let go of the day."])]
ENDINGS = {"breathe": "Feel calmer? Save this for later.",
           "question": "Your answer might help someone.",
           "countdown": "How do you feel now? One word below.",
           "unwind": "Save this for tonight."}
KINDS = {"breathe": (BREATHE, 38), "question": (QUESTION, 32), "countdown": (COUNTDOWN, 32), "unwind": (UNWIND, 44)}
# Camera moves over the artwork: (start x, end x, start zoom, end zoom), x from 0 (left) to 1 (right).
MOVES = [(0.15, 0.85, 1.0, 1.05), (0.85, 0.2, 1.08, 1.0), (0.5, 0.5, 1.0, 1.28), (0.35, 0.65, 1.3, 1.02)]


def move_for(seed):
    """One of MOVES, randomly nudged per Short so no two songs share the exact same camera path."""
    rng = np.random.default_rng(seed)
    x0, x1, z0, z1 = MOVES[seed % len(MOVES)]
    j = rng.uniform(-0.1, 0.1, 2)
    return (float(np.clip(x0 + j[0], 0, 1)), float(np.clip(x1 + j[1], 0, 1)),
            z0 + float(rng.uniform(0, 0.04)), z1 + float(rng.uniform(0, 0.04)))


assert move_for(1) == move_for(1) and move_for(1) != move_for(5)


def hook_of(line):
    return line if isinstance(line, str) else line[0]


@lru_cache(None)
def font_file(*patterns):
    for folder in FONTS:
        for pattern in patterns:
            found = sorted(folder.rglob(pattern))
            if found:
                return str(found[0])
    return None


def font(kind, size):
    """'title' = Cinzel, 'body' = Cormorant Garamond italic, falling back to DejaVu."""
    patterns = {"title": ("Cinzel*.ttf", "DejaVuSerif-Bold.ttf", "DejaVuSans-Bold.ttf"),
                "body": ("CormorantGaramond-Italic*.ttf", "DejaVuSerif-Italic.ttf", "DejaVuSans.ttf")}[kind]
    path = font_file(*patterns)
    if not path:
        return ImageFont.load_default(size)
    f = ImageFont.truetype(path, size)
    try:
        f.set_variation_by_axes([600 if kind == "title" else 500])
    except OSError:
        pass  # not a variable font
    return f


def text(words, kind, size, fill=CREAM, width=860):
    """Centered, wrapped text with a soft shadow, as a tight RGBA image."""
    f = font(kind, size)
    lines, line = [], ""
    for word in words.split():
        trial = f"{line} {word}".strip()
        if line and f.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    step, pad = round(size * 1.25), 40
    img = Image.new("RGBA", (width + 2 * pad, step * len(lines) + 2 * pad), (0, 0, 0, 0))
    shadow = img.copy()
    for i, l in enumerate(lines):
        x = (img.width - f.getlength(l)) / 2
        ImageDraw.Draw(shadow).text((x, pad + i * step), l, font=f, fill=(0, 0, 0, 220))
        ImageDraw.Draw(img).text((x, pad + i * step), l, font=f, fill=fill)
    return Image.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)), img)


def fade(img, k):
    if k >= 1:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda a: round(a * k)))
    return out


def envelope(t, start, end):
    """0..1 visibility for something shown from start to end, with fades."""
    return max(0.0, min(1.0, (t - start) / FADE, (end - t) / FADE))


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def plan(kind, line, hours, hz, name=""):
    """What a Short shows: (length, timed texts [(start, end, image, center y)], extra drawing per frame)."""
    _, length = KINDS[kind]
    end = length - CTA
    badge = f"{name} · {hz:g} Hz" if name else f"{hz:g} Hz"
    texts = [(-1, length + 1, text(badge, "title", 40 if name else 46, GOLD), 190)]  # for the whole Short
    draw = None

    if kind == "breathe":
        texts += [(-1, 4.6, text(line, "title", 70), TOP)]
        disc = Image.new("RGBA", (720, 720), (0, 0, 0, 0))
        ImageDraw.Draw(disc).ellipse((58, 58, 662, 662), fill=GOLD + (70,))
        disc = disc.filter(ImageFilter.GaussianBlur(28))
        ImageDraw.Draw(disc).ellipse((58, 58, 662, 662), outline=CREAM + (230,), width=6)
        inhale, exhale = text("Breathe in", "body", 72), text("Breathe out", "body", 72)

        def draw(frame, t):
            k = envelope(t, 4.3, end)
            if not k:
                return
            phase = (t - 4.6) % 8 / 4  # 4 seconds in, 4 out
            grow = smooth(phase) if phase < 1 else 1 - smooth(phase - 1)
            size = round(360 + 360 * grow)
            frame.alpha_composite(fade(disc.resize((size, size), Image.BILINEAR), k), (W // 2 - size // 2, CARD - size // 2))
            label = inhale if phase < 1 else exhale
            k *= min(1.0, (phase % 1) * 4, (1 - phase % 1) * 4)
            frame.alpha_composite(fade(label, k), (W // 2 - label.width // 2, CARD - label.height // 2))

    elif kind == "question":
        hook, follow = line
        texts += [(-1, end, text(hook, "title", 74), TOP), (3.5, end, text(follow, "body", 64), BOTTOM)]
        pill = Image.new("RGBA", (520, 120), (0, 0, 0, 0))
        ImageDraw.Draw(pill).rounded_rectangle((4, 4, 516, 116), 58, fill=(20, 14, 6, 150), outline=GOLD + (255,), width=4)
        word = text("Comment below", "title", 44)
        pill.alpha_composite(word, (260 - word.width // 2, 60 - word.height // 2))

        def draw(frame, t):
            k = envelope(t, 6, end)
            if k:
                pulse = 1 + 0.05 * math.sin(2 * math.pi * t / 1.6)
                size = (round(520 * pulse), round(120 * pulse))
                frame.alpha_composite(fade(pill.resize(size, Image.BILINEAR), k), (W // 2 - size[0] // 2, CARD - size[1] // 2))

    elif kind == "countdown":
        texts += [(-1, 5, text(line, "title", 70), TOP), (5, end, text("eyes closed, just listen", "body", 60), BOTTOM)]
        numbers = [text(str(n), "title", 170) for n in range(21)]

        def draw(frame, t):
            k = envelope(t, 5, end)
            if not k:
                return
            left = max(0.0, 20 - (t - 5) * 20 / (end - 5.3))
            ring = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
            d = ImageDraw.Draw(ring)
            d.ellipse((10, 10, 490, 490), fill=(10, 8, 4, 120), outline=CREAM + (60,), width=6)
            d.arc((10, 10, 490, 490), -90, -90 + 360 * left / 20, fill=GOLD + (255,), width=10)
            n = numbers[math.ceil(left)]
            ring.alpha_composite(n, (250 - n.width // 2, 250 - n.height // 2 - 20))
            frame.alpha_composite(fade(ring, k), (W // 2 - 250, CARD - 250))

    else:  # unwind
        hook, lines = line
        texts += [(-1, 6, text(hook, "title", 66), TOP)]
        span = (end - 6) / len(lines)
        texts += [(6 + i * span, 6 + (i + 1) * span, text(l, "body", 84), BOTTOM) for i, l in enumerate(lines)]

    texts += [(end, length, text(ENDINGS[kind], "body", 66), TOP),
              (end + 0.4, length, text(f"The full {hours:g}-hour version", "title", 56), BOTTOM - 40),
              (end + 0.8, length, text("is linked above the title", "body", 58, GOLD), BOTTOM + 50)]
    return length, texts, draw


def background(image, move):
    """Returns frame(t, length): a blurred, darkened copy of the artwork filling the screen, with the
    artwork itself as a slowly panning/zooming card in the middle, so text never sits on its own lettering."""
    src = Image.open(image).convert("RGB")
    cover = max(W / src.width, H / src.height)
    back = src.resize((round(src.width * cover), round(src.height * cover)), Image.LANCZOS)
    back = back.crop(((back.width - W) // 2, (back.height - H) // 2, (back.width + W) // 2, (back.height + H) // 2))
    back = Image.blend(back.filter(ImageFilter.GaussianBlur(40)), Image.new("RGB", (W, H)), 0.55).convert("RGBA")
    scale = CARD_H * 1.12 / src.height
    big = src.resize((round(src.width * scale), round(src.height * scale)), Image.LANCZOS)
    mask = Image.new("L", (W - 60, CARD_H))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, CARD_H - 1), 30, fill=255)
    rim = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    ImageDraw.Draw(rim).rounded_rectangle((0, 0, mask.width - 1, CARD_H - 1), 30, outline=GOLD + (150,), width=3)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((30, CARD - CARD_H // 2 + 14, W - 30, CARD + CARD_H // 2 + 14), 30, fill=(0, 0, 0, 170))
    back = Image.alpha_composite(back, shadow.filter(ImageFilter.GaussianBlur(24)))
    x0, x1, z0, z1 = move
    cw, top = mask.width, CARD - CARD_H // 2

    def frame(t, length):
        p = smooth(t / length)
        z = z0 + (z1 - z0) * p
        vw, vh = cw / z, CARD_H / z
        cx = vw / 2 + (big.width - vw) * (x0 + (x1 - x0) * p)
        view = big.transform((cw, CARD_H), Image.AFFINE, (1 / z, 0, cx - vw / 2, 0, 1 / z, big.height / 2 - vh / 2), Image.BILINEAR)
        out = back.copy()
        out.paste(view, (30, top), mask)
        out.alpha_composite(rim, (30, top))
        return out

    return frame


def immersive(picture, length, move):
    """Returns frame(t, length): the long video itself, filling the screen, slowly panning, darkened
    where text sits. Frames come in order, so call it once per frame."""
    x0, x1 = (0.5 + 0.3 * (x - 0.5) for x in move[:2])  # stay near the middle, where the subject is
    reader = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-threads", "1", "-filter_threads", "1", "-i", str(picture), "-vf",
         f"fps={FPS},scale=-2:{H}:flags=lanczos,crop={W}:{H}:x='(iw-ow)*({x0}+({x1 - x0})*t/{length})'",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    y = np.linspace(0, 1, H)
    dark = 40 + 150 * np.clip(1 - y / 0.36, 0, 1) ** 0.8 + 170 * np.clip((y - 0.62) / 0.38, 0, 1) ** 0.8
    shade = Image.new("RGBA", (W, H), (6, 8, 16, 0))
    shade.putalpha(Image.fromarray(np.repeat(dark[:, None], W, 1).clip(0, 215).astype(np.uint8)))
    size, last = W * H * 3, [None]

    def frame(t, length):
        data = reader.stdout.read(size)
        if len(data) == size:
            last[0] = data
        if last[0] is None:
            raise RuntimeError("could not read the long video")
        return Image.alpha_composite(Image.frombytes("RGB", (W, H), last[0]).convert("RGBA"), shade)

    frame.close = lambda: (reader.kill(), reader.communicate())  # it always has a spare second left to send
    return frame


def music_line(sound, length, bars=33):
    """Returns draw(frame, t): a small row of bars that follows the music, low notes in the middle."""
    rate = 8000
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(sound), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"], check=True, capture_output=True).stdout
    sound, half = np.pad(np.frombuffer(raw, np.float32), 2048), bars // 2 + 1
    freqs, edges = np.fft.rfftfreq(4096, 1 / rate), np.geomspace(90, 1600, half + 1)
    levels = []
    for i in range(round(length * FPS)):
        at = round(i * rate / FPS)
        power = np.abs(np.fft.rfft(np.pad(sound[at:at + 4096], (0, max(0, 4096 - len(sound) + at))) * np.hanning(4096))) ** 2
        levels.append([10 * np.log10(power[(freqs >= a) & (freqs < b)].max() + 1e-9) for a, b in zip(edges, edges[1:])])
    levels = np.array(levels)
    low, high = np.percentile(levels, [15, 99.5], axis=0)
    levels = ((levels - low) / (high - low + 1e-6)).clip(0, 1)
    for i in range(1, len(levels)):  # rise gently, fall slowly
        levels[i] = levels[i - 1] + (levels[i] - levels[i - 1]) * np.where(levels[i] > levels[i - 1], 0.3, 0.1)
    step, tall = 17, 84

    def draw(frame, t):
        row = levels[min(len(levels) - 1, round(t * FPS))]
        strip = Image.new("RGBA", (bars * step, tall), (0, 0, 0, 0))
        pen = ImageDraw.Draw(strip)
        for b in range(bars):
            away = abs(b - bars // 2)
            size = 6 + (tall - 6) * row[away] * (1 - 0.6 * away / half)
            pen.rounded_rectangle((b * step + 5, (tall - size) / 2, b * step + 11, (tall + size) / 2), 3, fill=GOLD + (round(210 - 130 * away / half),))
        frame.alpha_composite(strip, (W // 2 - strip.width // 2, 1245))

    return draw


def particles(seed, count=34):
    """Gold motes drifting upward: returns draw(frame, t)."""
    rng = np.random.default_rng(seed)
    dots = []
    for _ in range(count):
        size = int(rng.integers(10, 30))
        dot = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(dot).ellipse((size * .3, size * .3, size * .7, size * .7), fill=GOLD + (int(rng.integers(90, 200)),))
        dots.append((dot.filter(ImageFilter.GaussianBlur(size / 8)), rng.uniform(0, W), rng.uniform(0, H),
                     rng.uniform(15, 45), rng.uniform(10, 40), rng.uniform(0, 6.3)))

    def draw(frame, t):
        for dot, x, y, speed, sway, phase in dots:
            px = int(x + sway * math.sin(t * 0.7 + phase))
            py = int((y - speed * t) % (H + 40)) - 20
            if 0 <= px <= W - dot.width and 0 <= py <= H - dot.height:
                frame.alpha_composite(dot, (px, py))

    return draw


def segments(song_seconds, lengths):
    """Non-overlapping start times, one per Short, spread through one pass of the song and clear
    of its first 5 and last 8 seconds. ponytail: takes each slot's middle, not its loudest part."""
    first, last = 5.0, max(5.0 + sum(lengths), song_seconds - 8.0)
    slot = (last - first) / len(lengths)
    return [round(first + i * slot + max(0.0, (slot - length) / 2), 2) for i, length in enumerate(lengths)]


def fullest(song, starts, lengths):
    """Move each start, within its own slot, to where the next four seconds are loudest: a Short that opens quietly gets skipped."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(song), "-ac", "1", "-ar", "2000", "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    loud = np.sqrt((np.frombuffer(raw, np.float32)[:len(raw) // 4 // 2000 * 2000].reshape(-1, 2000) ** 2).mean(1))
    out = []
    for i, (start, length) in enumerate(zip(starts, lengths)):
        first = math.ceil(out[-1] + lengths[i - 1]) if out else 5
        last = max(first, int((starts[i + 1] if i + 1 < len(starts) else len(loud) - 8) - length))
        out.append(max(range(first, last + 1), key=lambda s: loud[s:s + 4].mean()))
    return out


def render_one(video, image, kind, line, hours, hz, move, seed, start, dest, name=""):
    length, texts, draw = plan(kind, line, hours, hz, name)
    # Cut the slice out first: opening a video of many hours costs each FFmpeg about 100 MB.
    sound, picture = dest.with_name(f"{dest.stem}.part.wav"), dest.with_name(f"{dest.stem}.part.mkv")
    ffmpeg("-ss", str(start), "-t", str(length + 1), "-i", str(video), "-vn", str(sound))
    if name:
        ffmpeg("-ss", str(start), "-t", str(length + 4), "-i", str(video), "-an", "-c", "copy", str(picture))
    bg, motes = (immersive(picture, length, move) if name else background(image, move)), particles(seed, 16 if name else 34)
    bars = music_line(sound, length) if name and kind in ("question", "unwind") else None
    part = dest.with_name(f"{dest.stem}.part.mp4")
    # No -shortest: it holds back 10 s of raw frames (about 1 GB), and both inputs already have the same length.
    enc = subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-t", str(length), "-i", str(sound), "-map", "0:v", "-map", "1:a",
         "-af", f"afade=t=in:d=0.8,afade=t=out:st={length - 2}:d=2",
         "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(part)],
        stdin=subprocess.PIPE)
    try:
        for i in range(round(length * FPS)):
            t = i / FPS
            frame = bg(t, length)
            motes(frame, t)
            if bars:
                bars(frame, t)
            if draw:
                draw(frame, t)
            for begin, end, img, cy in texts:
                k = envelope(t, begin, end)
                if k:
                    rise = round(24 * (1 - smooth((t - begin) / FADE)))
                    frame.alpha_composite(fade(img, k), (W // 2 - img.width // 2, cy - img.height // 2 + rise))
            enc.stdin.write(frame.tobytes())
    finally:
        enc.stdin.close()
        if name:
            bg.close()
        sound.unlink()
        picture.unlink(missing_ok=True)
        code = enc.wait()
    if code:
        raise RuntimeError(f"ffmpeg failed on {dest.name}")
    os.replace(part, dest)


def used_lines(skip):
    """Opening lines already used by other videos' Shorts."""
    return {s["hook"] for sheet in SHORTS.glob("*/shorts.json") if sheet.parent.name != skip
            for s in json.loads(sheet.read_text())}


def pick(pool, used, seed):
    """First unused line from a per-video offset. Repeats only once a pool of 10 runs out."""
    order = pool[seed % len(pool):] + pool[:seed % len(pool)]
    return next((line for line in order if hook_of(line) not in used), order[0])


def make(video, image, song, hours, hz):
    """Render whichever of the video's four Shorts are missing; returns their paths."""
    folder = SHORTS / video.stem
    folder.mkdir(parents=True, exist_ok=True)
    sheet = folder / "shorts.json"
    done = {s["file"]: s for s in json.loads(sheet.read_text())} if sheet.exists() else {}
    seed = zlib.crc32(video.stem.encode())
    used = used_lines(video.stem) | {s["hook"] for s in done.values()}
    lengths = [length for _, length in KINDS.values()]
    starts = segments(duration(song), lengths)
    title = catalogue().get(video.stem)
    if title:
        starts = fullest(song, starts, lengths)

    jobs = []
    for i, (kind, (pool, _)) in enumerate(KINDS.items()):
        dest = folder / f"{i + 1}-{kind}.mp4"
        if dest.exists() and dest.name in done:
            continue
        line = title["hooks"][kind] if title else pick(pool, used, seed + i)
        used.add(hook_of(line))
        jobs.append((dest, line, (video, image, kind, line, hours, hz, move_for(seed + i),
                                  seed + i, starts[i], dest, title["title"] if title else "")))
    if jobs:
        print(f"  rendering {len(jobs)} of {len(KINDS)} shorts")
        with ProcessPoolExecutor(WORKERS) as workers:
            list(workers.map(render_one, *zip(*[args for *_, args in jobs])))
        for dest, line, _ in jobs:
            hook = hook_of(line)
            extra = f"{line[1]}\n" if isinstance(line, tuple) and isinstance(line[1], str) else ""
            done[dest.name] = {"file": dest.name, "hook": hook, "title": f"{hook} · {hz:g} Hz #shorts",
                               "description": f"{hook}\n{extra}\nThe full {hours:g}-hour {hz:g} Hz version is "
                                              f"linked above the title.\n\n#shorts #{hz:g}hz #sleepmusic #meditation"}
        save(sheet, json.dumps(sorted(done.values(), key=lambda s: s["file"]), indent=2).encode())
    return [folder / name for name in sorted(done)]


def find(folder, stem, exts):
    return next((p for p in sorted(folder.glob(f"{stem}.*")) if p.suffix.lower() in exts), None)


def main():
    """python3 shorts.py                       every video in output/
       python3 shorts.py secondsong thirdsong  only videos whose name contains one of these words"""
    failed, only = 0, [word.lower() for word in sys.argv[1:]]
    images = artwork()
    for video in sorted(OUTPUT.glob("*.mp4")):
        if only and not any(word in video.stem.lower() for word in only):
            continue
        spec = parse(video.stem)
        image, song = images.get(video.stem), find(MUSIC, video.stem, AUDIO_EXTS)
        if not (spec and image and song):
            print(f"SKIP {video.name}: needs a matching image in images/ and song in music/")
            failed += 1
            continue
        print(f"SHORTS {video.stem}")
        try:
            make(video, still(image), song, *spec)
        except Exception as error:  # one bad video must not stop the batch
            print(f"FAILED {video.name}: {error}")
            failed += 1
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
