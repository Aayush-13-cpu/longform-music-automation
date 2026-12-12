#!/usr/bin/env python3
"""Pre-upload check: is each video (and its Shorts) safe to publish without risking monetization?

Run after render.py, render.py --check and shorts.py:  python3 preflight.py
Writes output/upload/<song>.md, one upload sheet per video: title, description, tags and Shorts
text ready to copy, plus a checklist. Edit the sheet freely; each run only rewrites its status block
and re-checks what you wrote. A video is READY when nothing fails and every box is ticked [x].

Automatic checks: file format and length, loudness, dead air, Shorts format, uniqueness of artwork,
music and titles across the channel (YouTube's "inauthentic content" rule demonetizes repetitive
uploads), and wording that gets videos limited (health claims). Copyright can only be checked by
YouTube itself: upload the output/check/ clip privately first (see the checklist).
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from compose import catalogue, youtube_title
from render import AUDIO_EXTS, MUSIC, OUTPUT, RATE, CHECK, artwork, features, parse, read_audio, save, still

UPLOAD = OUTPUT / "upload"
SHORTS = OUTPUT / "shorts"
SCAN = UPLOAD / ".scan.json"
SAME_MUSIC = 0.8    # chroma match above this means two songs are the same music
SAME_IMAGE = 6      # artwork fingerprints this many bits apart or fewer look the same
LOUDNESS = (-20.0, -9.0)
STATUS = re.compile(r"<!-- status -->.*?<!-- /status -->", re.S)
# Wording that gets videos limited or removed (medical claims, misleading promises).
RISKY = re.compile(r"\b(cures?|cured|detox\w*|dna|miracle\w*|guarantee\w*|100 ?%|instantly|heals? (?:all|the body|"
                   r"damage|cells|disease|trauma)|(?:treats?|treatment for) (?:anxiety|depression|insomnia|pain|cancer)|"
                   r"eliminates?|removes? negative|kills?)\b", re.I)
BENEFIT = {174: "Deep Relaxation", 285: "Calm & Restoration", 396: "Release & Grounding", 417: "Letting Go",
           432: "Deep Sleep & Calm", 528: "Love & Renewal", 639: "Harmony & Connection", 741: "Clarity & Focus",
           852: "Intuition & Inner Calm", 963: "Meditation & Stillness"}
CHECKLIST = [
    "Copyright test passed: uploaded output/check/{stem}.mp4 as Private, and YouTube Studio > Checks "
    "says \"No issues found\" (wait until checks finish).",
    "This song was generated while I was subscribed to Suno Pro or Premier (songs made on the free plan "
    "stay non-commercial even after upgrading).",
    "This song is not registered for Content ID by me or a distributor (DistroKid, TuneCore...), "
    "or my channel is allow-listed there.",
    "The artwork is mine to use: no logos, no real people, nothing taken from another channel.",
    "Studio settings: Made for kids = No. Altered or synthetic content = Yes only if the artwork "
    "could pass for a real photo of a real person or event.",
    "The Shorts go up after the long video is public, each with Related video set to the long video.",
]


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True)


def probe(path):
    """{'v': (codec, w, h), 'a': codec, 'duration': seconds}"""
    data = json.loads(run("ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height:"
                          "format=duration", "-of", "json", str(path)).stdout)
    out = {"duration": float(data["format"]["duration"]), "v": None, "a": None}
    for s in data["streams"]:
        if s["codec_type"] == "video":
            out["v"] = (s["codec_name"], s.get("width"), s.get("height"))
        elif s["codec_type"] == "audio":
            out["a"] = s["codec_name"]
    return out


def faststart(path):
    """True if the index (moov) comes before the media (mdat), so YouTube can start processing early."""
    with open(path, "rb") as f:
        while header := f.read(8):
            if len(header) < 8:
                return False
            size, kind = int.from_bytes(header[:4], "big"), header[4:]
            if kind == b"moov":
                return True
            if kind == b"mdat":
                return False
            if size == 1:
                size = int.from_bytes(f.read(8), "big") - 8
            elif size == 0:
                return False
            f.seek(size - 8, 1)
    return False


def scan(path, cache):
    """Loudness, true peak and silent gaps over the whole audio; cached until the file changes."""
    stat = path.stat()
    key, mark = str(path), {"size": stat.st_size, "mtime": stat.st_mtime_ns}
    if cache.get(key, {}).get("size") == mark["size"] and cache[key].get("mtime") == mark["mtime"]:
        return cache[key]
    print(f"  scanning the audio of {path.name} (a few minutes for long videos, once)")
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                          "ebur128=peak=true:framelog=quiet,silencedetect=n=-50dB:d=2", "-f", "null", "-"],
                         check=True, capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", log)]
    result = {**mark, "lufs": float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1]),
              "peak": float(re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", log)[-1]),
              "silences": [[s, e] for s, e in zip(starts, ends + [None] * (len(starts) - len(ends)))]}
    cache[key] = result
    save(SCAN, json.dumps(cache, indent=1).encode())
    return result


def dhash(image):
    """64-bit fingerprint of how the artwork looks; near-identical pictures land a few bits apart."""
    px = np.asarray(Image.open(image).convert("L").resize((9, 8), Image.LANCZOS), dtype=float)
    return (px[:, 1:] > px[:, :-1]).flatten()


def similarity(a, b):
    """Best match (0..1) of a 30-second stretch of chroma `a` anywhere inside chroma `b`."""
    span = min(len(a), len(b), round(30 * RATE / 1024))
    t = a[len(a) // 2 - span // 2:][:span]
    size = len(b) + span
    slide = np.fft.irfft(np.fft.rfft(b, size, axis=0) * np.conj(np.fft.rfft(t, size, axis=0)), size, axis=0).sum(1)
    energy = np.r_[0, np.cumsum((b ** 2).sum(1))]
    windows = energy[span:] - energy[:-span]
    return float(np.max(slide[:len(windows)] / np.sqrt(windows * (t ** 2).sum() + 1e-9)))


def sections(sheet):
    """'## Heading' -> text under it."""
    out, name = {}, None
    for line in sheet.splitlines():
        if line.startswith("## "):
            name = line[3:].strip()
            out[name] = []
        elif name:
            out[name].append(line)
    return {k: "\n".join(v).strip() for k, v in out.items()}


def new_sheet(stem, hours, hz, shorts):
    name = stem.split("-", 2)[2].replace("_", " ").replace("-", " ").title()
    benefit = BENEFIT.get(round(hz), "Relaxation Music")
    title = f"{name} · {hz:g} Hz {benefit} | {hours:g} Hours"
    description = (f"{hours:g} hours of calm {hz:g} Hz music for sleep, meditation and deep rest.\n\n"
                   f"{name} pairs an original, slowly unfolding composition with a soft {hz:g} Hz tone that "
                   f"slowly rises and fades for the whole {hours:g} hours, so you can press play and let it carry you.\n\n"
                   "Good for:\n• Falling asleep and staying asleep\n• Meditation and breathwork\n"
                   "• Reading, studying or quiet focus\n\nListen at a low, comfortable volume.\n\n"
                   "Music: original composition made with Suno (paid plan, commercial license) and arranged for "
                   "this video.\nArtwork: AI-generated for this channel.\n"
                   "This music is for relaxation. It is not a medical treatment.\n\n"
                   f"#{hz:g}hz #sleepmusic #meditationmusic")
    checklist = CHECKLIST
    song = catalogue().get(stem)
    if song:  # composed here by compose.py, so say what it really is
        title = youtube_title(song)
        listen = "\n".join(f"• {line[0].upper()}{line[1:]}" for line in song["best_for"])
        description = (f"{song['story']}\n\n{hours:g} hours in {hz:g} Hz tuning, where the {hz:g} Hz note itself is rung on a crystal bowl "
                       f"and gently rises and fades underneath.\n\nGood for:\n{listen}\n\nListen at a low, comfortable volume.\n\n"
                       "Music: original composition made for this channel with AI-assisted composing software. Every sound is "
                       "synthesised: no samples, no loops, no recordings.\n"
                       "This music is for relaxation. It is not a medical treatment.\n\n"
                       f"#{hz:g}hz #ambientmusic #meditationmusic")
        checklist = [item for item in CHECKLIST if "Suno" not in item]
    tags = ", ".join([f"{hz:g}hz", f"{hz:g} hz music", f"{hz:g}hz sleep music", "sleep music",
                      f"{hours:g} hour sleep music", "meditation music", "relaxing music", "deep sleep music",
                      "calm music", "ambient music", "solfeggio frequency", name.lower()])
    parts = [f"# {stem}: upload sheet\n", "<!-- status -->\n<!-- /status -->\n",
             f"Video: output/{stem}.mp4  \nThumbnail: images/{stem} (the artwork)\n",
             f"## Title\n{title}\n", f"## Description\n{description}\n", f"## Tags\n{tags}\n",
             "## Shorts\nPublish the long video first. On each Short set Related video to it. Space them out: "
             "one Short a day works better than four at once.\n"]
    for s in shorts:
        parts.append(f"### {s['file']}\nFile: output/shorts/{stem}/{s['file']}  \nTitle: {s['title']}\n\n"
                     f"{s['description']}\n")
    parts.append("## Before you publish (change [ ] to [x])\n" +
                 "\n".join(f"- [ ] {item.format(stem=stem)}" for item in checklist) + "\n")
    parts.append("Note: never re-upload the same song with a new picture, or the same picture with a new "
                 "song title. YouTube counts that as repetitive content and it can demonetize the whole channel.\n")
    return "\n".join(parts)


def shorts_of(stem):
    sheet = SHORTS / stem / "shorts.json"
    return json.loads(sheet.read_text()) if sheet.exists() else []


def check(stem, hours, hz, sheet, cache, others):
    """[(level, message)] with level PASS / WARN / FAIL / TODO."""
    out = []
    add = lambda ok, level, good, bad: out.append(("PASS", good) if ok else (level, bad))

    video = OUTPUT / f"{stem}.mp4"
    if not video.exists():
        out.append(("FAIL", f"output/{stem}.mp4 not rendered yet: run render.py"))
    else:
        p = probe(video)
        add(p["v"] and p["v"][0] == "h264" and p["v"][1:] == (1920, 1080) and p["a"] == "aac", "FAIL",
            "1920x1080 H.264 with AAC audio", f"unexpected format {p['v']} / {p['a']}: re-render")
        add(abs(p["duration"] - hours * 3600) < 5, "FAIL", f"{p['duration'] / 3600:.2f} hours, as named",
            f"{p['duration'] / 3600:.2f} hours, but the name says {hours:g}: unfinished render?")
        add(p["duration"] <= 12 * 3600, "FAIL", "under YouTube's 12-hour limit", "over YouTube's 12-hour limit")
        add(faststart(video), "WARN", "streamable (faststart)", "not faststart: processing will be slower")
        s = scan(video, cache)
        add(LOUDNESS[0] <= s["lufs"] <= LOUDNESS[1], "WARN", f"loudness {s['lufs']:.1f} LUFS",
            f"loudness {s['lufs']:.1f} LUFS, outside {LOUDNESS[0]:g} to {LOUDNESS[1]:g}")
        add(s["peak"] <= -1.0, "WARN", f"true peak {s['peak']:.1f} dB", f"true peak {s['peak']:.1f} dB: may distort on YouTube")
        gaps = [g for g in s["silences"] if g[0] < p["duration"] - 6]
        add(not gaps, "FAIL", "no dead air", f"{len(gaps)} silent gap(s), first at {gaps[0][0] / 60:.1f} min" if gaps else "")
    add((CHECK / f"{stem}.mp4").exists(), "WARN", "copyright test clip ready in output/check/",
        "no copyright test clip: run render.py --check")

    shorts = sorted((SHORTS / stem).glob("[0-9]-*.mp4"))
    add(len(shorts) >= 3, "FAIL", f"{len(shorts)} Shorts", f"only {len(shorts)} Shorts: run shorts.py")
    for short in shorts:
        p = probe(short)
        if not (p["v"] and p["v"][1:] == (1080, 1920) and p["a"] and p["duration"] <= 60):
            out.append(("FAIL", f"{short.name}: needs 1080x1920 with audio, 60 s or less"))

    for other, (image, chroma, titles) in others.items():
        if other == stem:
            continue
        mine = others[stem]
        if mine[0] is not None and image is not None and np.sum(mine[0] != image) <= SAME_IMAGE:
            out.append(("FAIL", f"artwork looks the same as {other}: use different artwork"))
        if mine[1] is not None and chroma is not None and similarity(mine[1], chroma) > SAME_MUSIC:
            out.append(("FAIL", f"music matches {other}: same song uploaded twice counts as repetitive"))
        for title in mine[2] & titles:
            out.append(("FAIL", f"title also used by {other}: \"{title}\""))

    parts = sections(sheet)
    title, description, tags = parts.get("Title", ""), parts.get("Description", ""), parts.get("Tags", "")
    add(0 < len(title) <= 100, "FAIL", f"title {len(title)} characters", f"title is {len(title)} characters (1 to 100)")
    add(len(title) <= 70, "WARN", "title fits without being cut off", "title over 70 characters gets cut off in search")
    raw = stem.split("-", 2)[2].replace("_", " ").replace("-", " ")
    add(stem in catalogue() or raw.lower() not in title.lower(), "WARN", "title has a real name",
        f"title still uses the file name \"{raw}\": put the song's real name in the sheet")
    add(len(description) <= 5000, "FAIL", "description length ok", "description over 5000 characters")
    add(re.search(r"\bsuno\b|\bAI\b", description, re.I), "WARN", "AI music is disclosed in the description",
        "description does not say the music is AI-made: add it, YouTube asks for disclosure")
    add(len(tags) <= 500, "FAIL", "tags under 500 characters", f"tags are {len(tags)} characters (500 max)")
    shown = "\n".join([title, description, tags, parts.get("Shorts", "")])
    risky = sorted({m.group(0).lower() for m in RISKY.finditer(shown)})
    add(not risky, "WARN", "no health claims", f"risky wording {risky}: health claims get videos limited")

    open_boxes = re.findall(r"^- \[ \] (.+)$", parts.get("Before you publish (change [ ] to [x])", ""), re.M)
    out += [("TODO", item) for item in open_boxes]
    return out


def main():
    UPLOAD.mkdir(parents=True, exist_ok=True)
    cache = json.loads(SCAN.read_text()) if SCAN.exists() else {}
    songs = {p.stem: p for p in sorted(MUSIC.iterdir()) if p.suffix.lower() in AUDIO_EXTS and parse(p.stem)}
    images = {stem: still(p) for stem, p in artwork().items()}

    sheets, others = {}, {}
    for stem in songs:
        path = UPLOAD / f"{stem}.md"
        if not path.exists():
            save(path, new_sheet(stem, *parse(stem), shorts_of(stem)).encode())
        sheets[stem] = path.read_text()
        parts = sections(sheets[stem])
        titles = {parts.get("Title", "").strip()} | set(re.findall(r"^Title: (.+)$", parts.get("Shorts", ""), re.M))
        chroma, _ = features(read_audio(songs[stem]).mean(1))
        others[stem] = (dhash(images[stem]) if stem in images else None, chroma, titles - {""})

    ready = 0
    for stem, sheet in sheets.items():
        hours, hz = parse(stem)
        results = check(stem, hours, hz, sheet, cache, others)
        count = {level: sum(r[0] == level for r in results) for level in ("FAIL", "WARN", "TODO")}
        verdict = "READY" if not count["FAIL"] and not count["TODO"] else "NOT READY"
        ready += verdict == "READY"
        rows = "\n".join(f"| {level} | {message} |" for level, message in results if level != "TODO")
        block = (f"<!-- status -->\n**{verdict}**: {count['FAIL']} failed, {count['WARN']} warnings, "
                 f"{count['TODO']} boxes to tick (preflight.py rewrites this block)\n\n| | Check |\n|---|---|\n"
                 f"{rows}\n<!-- /status -->")
        save(UPLOAD / f"{stem}.md", STATUS.sub(lambda _: block, sheet, count=1).encode())
        print(f"{verdict:9} {stem}  ({count['FAIL']} fail, {count['WARN']} warn, {count['TODO']} to tick)")
        for level, message in results:
            if level in ("FAIL", "WARN"):
                print(f"   {level} {message}")
    print(f"\n{ready} of {len(sheets)} ready. Sheets: {UPLOAD}")
    sys.exit(0 if ready == len(sheets) else 1)


if __name__ == "__main__":
    main()
