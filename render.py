#!/usr/bin/env python3
"""music/3hr-528hz-song.mp3 + images/3hr-528hz-song.png -> output/3hr-528hz-song.mp4

The picture can also be a short animation (images/3hr-528hz-song.mp4): its end is blended into
its start, so it loops without a jump for the whole video. If both exist, the animation is used.

Run: python3 render.py            render everything not rendered yet
     python3 render.py --preview  save a 40s clip around each loop join to output/preview/
     python3 render.py --check    save a short test video of each song to output/check/,
                                  to upload privately and pass YouTube's copyright check first
Add words to do only the songs whose names contain one of them: python3 render.py cradle
"""
import difflib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
MUSIC, IMAGES, OUTPUT = ROOT / "music", ROOT / "images", ROOT / "output"
PREVIEW = OUTPUT / "preview"
CHECK = OUTPUT / "check"
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
ANIMATION_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".gif"}
NAME = re.compile(r"(\d+(?:\.\d+)?)hr-(\d+(?:\.\d+)?)hz-.+", re.I)

# Knobs
TONE_BELOW = 26.0   # background tone, at its fullest, sits this many dB under the song's own loudness
TONE_SWELL = 30.0   # seconds for the tone to rise and fade away once: it breathes, so it never hums; 0 = constant
CROSSFADE = 6.0     # seconds blended at the loop point
END_FADE = 3.0      # seconds faded out at the very end of the output
CHECK_MINUTES = 6   # length of --check videos: a full pass of the song plus a loop join
SILENCE = "-60dB"   # quieter than this is trimmed from both ends of a track
RATE = 48000
FPS = 24            # smooth enough for the slow breathing zoom below
ZOOM = 0.04         # artwork slowly zooms in this much and back out every VIDEO_CHUNK; 0 = still picture
VIDEO_SIZE = "1920:1080"
MOTES = 45          # specks of warm light drifting over a still picture; 0 = none
MELT = 1.5          # seconds an animation's end blends into its start
AUDIO_BITRATE = "320k"

# Checkpoints: audio is saved piece by piece, so a stopped render resumes.
CHUNK = 2812        # AAC frames per saved piece (about 60 seconds)
AAC_FRAME = 1024    # samples per AAC frame
PRE_ROLL = 48       # frames encoded before each piece and thrown away, so pieces join cleanly
POST_ROLL = 8       # same, after each piece
VIDEO_CHUNK = 60    # seconds of picture encoded once and repeated

# Loop-point search
HOP = 1024          # analysis step in samples (about 21 ms)
NFFT = 4096
BANDS = 48
START_RANGE = 40.0  # seconds after the first crossfade to search for the loop start
LOUDNESS_PENALTY = 0.05  # score lost per dB of volume mismatch at the join
RAW = ("-f", "f32le", "-ar", str(RATE), "-ac", "2")


def parse(stem):
    """'3hr-528hz-song' -> (3.0, 528.0), or None if the name doesn't fit."""
    match = NAME.fullmatch(stem)
    if not match:
        return None
    hours, hz = float(match[1]), float(match[2])
    return (hours, hz) if hours > 0 else None  # 0hz means no tone


def ffmpeg(*args, **kwargs):
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True, **kwargs)


def read_audio(song):
    """Decode to float stereo with leading and trailing silence removed."""
    trim = f"silenceremove=start_periods=1:start_threshold={SILENCE}"
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(song), "-vn", "-af",
         f"aformat=channel_layouts=stereo,aresample={RATE},{trim},areverse,{trim},areverse", *RAW, "-"],
        check=True, stdout=subprocess.PIPE).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def loudness(audio):
    """Integrated loudness in LUFS."""
    log = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", *RAW, "-i", "-", "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
        input=audio.tobytes(), check=True, capture_output=True).stderr.decode()
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1])


def smooth(x, frames):
    """Moving average along time."""
    return np.apply_along_axis(np.convolve, 0, x, np.ones(frames) / frames, "same")


def features(mono):
    """Per-frame chords (12 pitch classes) and beat pattern (onset strength), one row per HOP."""
    freqs = np.fft.rfftfreq(NFFT, 1 / RATE)
    pitched = np.flatnonzero((freqs >= 220) & (freqs <= 4000))
    to_chroma = np.zeros((len(freqs), 12))
    to_chroma[pitched, np.round(12 * np.log2(freqs[pitched] / 440)).astype(int) % 12] = 1
    edges = np.geomspace(55, 12000, BANDS + 1)
    to_bands = ((freqs[:, None] >= edges[:-1]) & (freqs[:, None] < edges[1:])).astype(float)

    window = np.hanning(NFFT)
    frames = np.lib.stride_tricks.sliding_window_view(mono, NFFT)[::HOP]
    chroma, bands = [], []
    for chunk in np.array_split(frames, len(frames) // 2000 + 1):
        power = np.abs(np.fft.rfft(chunk * window)) ** 2
        chroma.append(power @ to_chroma)
        bands.append(power @ to_bands)
    chroma, bands = np.vstack(chroma), np.vstack(bands)

    chroma = smooth(chroma / (chroma.sum(1, keepdims=True) + 1e-12), 16)
    log_bands = np.log(bands + 1e-6 * bands.mean() + 1e-12)
    flux = np.diff(log_bands, axis=0, prepend=log_bands[:1]).clip(0).sum(1, keepdims=True)
    return chroma - chroma.mean(0), smooth(flux - smooth(flux, 47), 3)


def matcher(feats, span, size):
    """Returns match(s, ends): similarity of the span before frame s to the span before each end."""
    spectrum = np.fft.rfft(feats, size, axis=0)
    energy = np.r_[0, np.cumsum((feats ** 2).sum(1))]

    def match(s, ends):
        template = feats[s - span:s]
        slide = np.fft.irfft(spectrum * np.conj(np.fft.rfft(template, size, axis=0)), size, axis=0).sum(1)
        return slide[ends - span] / np.sqrt((energy[ends] - energy[ends - span]) * (template ** 2).sum() + 1e-9)

    return match


def find_loop(audio):
    """Pick where to loop: play audio[:start] once, then repeat audio[start:end].

    Looks for the two moments in the song whose preceding `overlap` samples
    match best in rhythm, harmony and volume, so fades at either end of the
    track never reach the join. Returns (start, end, overlap, score).
    """
    total = len(audio)
    mono = audio.mean(1)
    span = min(int(CROSSFADE * RATE), total // 8) // HOP
    overlap = span * HOP
    chroma, onset = features(mono)
    n = len(chroma)

    power = np.r_[0, np.cumsum(mono.astype(np.float64) ** 2)]
    frames_end = np.arange(span, n)
    levels = np.full(n, -200.0)
    levels[span:] = 10 * np.log10((power[frames_end * HOP] - power[(frames_end - span) * HOP]) / overlap + 1e-12)
    typical = np.median(levels[span:])

    harmony, rhythm = matcher(chroma, span, n + span), matcher(onset, span, n + span)
    best = (-np.inf, span, n - 1)
    last_start = min(span + int(START_RANGE * RATE / HOP), n // 4)
    for s in range(span, last_start + 1, int(0.25 * RATE / HOP)):
        ends = np.arange(max(int(n * 0.6), s + 2 * span), n)
        corr = 0.5 * (harmony(s, ends) + rhythm(s, ends))
        mismatch = (np.abs(levels[s] - levels[ends]) + max(typical - levels[s], 0)
                    + np.clip(typical - levels[ends], 0, None))
        shorter = 0.001 * (n - ends) * HOP / RATE  # all else equal, keep more of the song
        scores = corr - LOUDNESS_PENALTY * mismatch - shorter
        i = int(np.argmax(scores))
        if scores[i] > best[0]:
            best = (float(scores[i]), s, int(ends[i]))

    # Frames only get within 21 ms: slide the end point to line up the waveforms.
    score, s, e = best
    start, end = s * HOP, e * HOP
    head = mono[start - overlap:start]
    low, high = end - HOP, min(total, end + HOP)
    area = mono[low - overlap:high]
    size = len(area) + overlap
    slide = np.fft.irfft(np.fft.rfft(area, size) * np.conj(np.fft.rfft(head, size)), size)
    end = low + int(np.argmax(slide[:len(area) - overlap + 1]))
    return start, end, overlap, score


def build_loop(audio, start, end, overlap):
    """audio[:end] whose last `overlap` samples blend into the lead-up to `start`,
    so the sample after audio[end - 1] is exactly audio[start]."""
    outgoing, incoming = audio[end - overlap:end], audio[start - overlap:start]
    similarity = np.corrcoef(outgoing.mean(1), incoming.mean(1))[0, 1]
    similarity = float(np.clip(np.nan_to_num(similarity), 0, 1))
    t = ((np.arange(overlap) + 0.5) / overlap)[:, None]
    fade_out, fade_in = np.cos(np.pi * t / 2), np.sin(np.pi * t / 2)
    # Keep volume constant however alike the two sections are.
    balance = np.sqrt(1 + 2 * similarity * fade_out * fade_in)
    loop = audio[:end].copy()
    loop[end - overlap:end] = (outgoing * fade_out + incoming * fade_in) / balance
    return loop


def prepare(song, hz, total):
    """Work out the final audio. Returns (samples, info), where samples(first, count)
    gives exactly those output samples, so any part can be produced on its own."""
    audio = read_audio(song)
    if len(audio) < 4 * RATE:
        raise ValueError("under 4 seconds of audio after trimming silence")
    start, end, overlap, score = find_loop(audio)
    repeat = end - start
    tone = 10 ** ((loudness(audio) - TONE_BELOW) / 20) if hz else 0.0
    print(f"  loops {start / RATE:.1f}s to {end / RATE:.1f}s of {len(audio) / RATE:.1f}s, match score {score:.2f}")

    loop = build_loop(audio, start, end, overlap)
    # Turn down only if needed, so music plus tone can never clip.
    loop *= min(1.0, (0.98 - tone) / np.abs(loop).max())

    def samples(first, count):
        n = np.arange(first, first + count)
        # The intro plays once, then audio[start:end] repeats.
        out = loop[np.where(n < start, n, start + (n - start) % repeat)].astype(np.float64)
        if hz:
            # Counted from the start of the video, not the loop, so it never jumps.
            swell = 0.5 - 0.5 * np.cos(2 * np.pi * n / (TONE_SWELL * RATE)) if TONE_SWELL else 1.0
            out += (tone * swell * np.sin(2 * np.pi * hz * n / RATE))[:, None]
        return (out * np.clip((total - n) / (END_FADE * RATE), 0, 1)[:, None]).astype(np.float32)

    return samples, {"start": start, "end": end, "tone": tone, "swell": TONE_SWELL, "hz": hz, "total": total,
                     "audio_crc": zlib.crc32(loop.tobytes())}


def encode(pcm):
    return ffmpeg(*RAW, "-i", "-", "-c:a", "aac", "-b:a", AUDIO_BITRATE, "-f", "adts", "-",
                  input=pcm.tobytes(), stdout=subprocess.PIPE).stdout


def adts_frames(data):
    """Split an ADTS stream into its AAC frames."""
    frames, i = [], 0
    while i < len(data):
        length = ((data[i + 3] & 3) << 11) | (data[i + 4] << 3) | (data[i + 5] >> 5)
        frames.append(data[i:i + length])
        i += length
    return frames


def encode_chunk(samples, index, total):
    """AAC for piece `index`. Extra audio is encoded on both sides and dropped, so
    the encoder has settled and neighbouring pieces overlap cleanly when joined."""
    piece = CHUNK * AAC_FRAME
    lead = PRE_ROLL if index else 0
    begin = index * piece - lead * AAC_FRAME
    stop = min(total, (index + 1) * piece + POST_ROLL * AAC_FRAME)
    frames = adts_frames(encode(samples(begin, stop - begin)))
    if index == 0:  # keeps the encoder's one priming frame
        first, count = 0, CHUNK + 1
    else:
        first, count = lead + 1, CHUNK
    is_last = (index + 1) * piece >= total
    return b"".join(frames[first:] if is_last else frames[first:first + count])


def save(path, data):
    """Write so that a file only ever exists complete."""
    part = path.with_name(f"{path.name}.part")
    part.write_bytes(data)
    os.replace(part, path)


def artwork():
    """{song name: its picture, or its animation when there is one}"""
    files = sorted(IMAGES.iterdir(), key=lambda p: p.suffix.lower() in ANIMATION_EXTS)
    return {p.stem: p for p in files if p.suffix.lower() in IMAGE_EXTS | ANIMATION_EXTS}


def still(image):
    """A picture file for `image`: itself, or the first frame of an animation."""
    if image.suffix.lower() not in ANIMATION_EXTS:
        return image
    frame = OUTPUT / "stills" / f"{image.stem}.png"
    if not frame.exists() or frame.stat().st_mtime < image.stat().st_mtime:
        frame.parent.mkdir(exist_ok=True)
        ffmpeg("-i", str(image), "-frames:v", "1", "-update", "1", str(frame))
    return frame


def duration(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                check=True, capture_output=True, text=True).stdout)


def mote_frames(frames, w=960, h=540):
    """Soft specks rising and swaying, as RGB frames on black. The last frame leads back into the first."""
    rng = np.random.default_rng(7)
    specks = []
    for _ in range(MOTES):
        radius = int(rng.integers(3, 11))
        y, x = np.mgrid[-radius:radius + 1, -radius:radius + 1]
        glow = np.exp(-(x ** 2 + y ** 2) / (radius / 2.2) ** 2) * rng.uniform(.12, .5)
        specks.append((radius, glow[..., None] * (255, 226, 178), rng.uniform(0, w), rng.uniform(0, h), rng.uniform(5, 22),
                       rng.integers(1, 4), rng.uniform(0, 6.3), rng.integers(3, 9)))
    edge = 12  # specks leave the picture completely before they come back
    for i in range(frames):
        turn = 2 * np.pi * i / frames
        canvas = np.zeros((h + 4 * edge, w + 4 * edge, 3), np.float32)
        for radius, glow, x, y, sway, swings, phase, twinkles in specks:
            cx = int(np.clip(x + sway * np.sin(swings * turn + phase), -edge, w + edge - 1)) + 2 * edge
            cy = int((y - (h + 2 * edge) * i / frames) % (h + 2 * edge)) + edge
            canvas[cy - radius:cy + radius + 1, cx - radius:cx + radius + 1] += glow * (.6 + .4 * np.sin(twinkles * turn + phase))
        yield canvas[2 * edge:-2 * edge, 2 * edge:-2 * edge].clip(0, 255).astype(np.uint8).tobytes()


def picture(image, part):
    """The stretch of video that gets repeated for the whole length."""
    w, h = map(int, VIDEO_SIZE.split(":"))
    encoder = ("-c:v", "libx264", "-preset", "medium", "-crf", "21", "-g", str(FPS * 2), str(part))
    if image.suffix.lower() in ANIMATION_EXTS:
        length = duration(image)
        if length < 2:
            raise ValueError("the animation is under 2 seconds long")
        melt = min(MELT, length / 4)
        ffmpeg("-i", str(image), "-filter_complex",
               f"[0:v]fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1,"
               f"format=yuv420p,split[a][b];[a]trim=end={melt},setpts=PTS-STARTPTS,fps={FPS}[head];"
               f"[b]trim=start={melt},setpts=PTS-STARTPTS,fps={FPS}[body];"
               f"[body][head]xfade=duration={melt}:offset={length - 2 * melt}[v]",
               "-map", "[v]", "-an", *encoder)
        return
    frames = FPS * VIDEO_CHUNK
    # Cosine zoom over exactly one chunk, so repeated chunks join without a jump.
    # Zoompan works on a 2x canvas: its whole-pixel steps become half-pixels, no visible jitter.
    zoom = (f"[0:v]scale={2 * w}:{2 * h}:force_original_aspect_ratio=increase:flags=lanczos,crop={2 * w}:{2 * h},"
            f"zoompan=z='1+{ZOOM / 2}*(1-cos(2*PI*on/{frames}))':d={frames}:fps={FPS}:s={w}x{h}"
            ":x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2'")
    run = subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(image),
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "960x540", "-r", str(FPS), "-i", "-", "-filter_complex",
         f"{zoom},format=gbrp[a];[1:v]scale={w}:{h},format=gbrp[b];[a][b]blend=all_mode=screen,format=yuv420p[v]",
         "-map", "[v]", "-frames:v", str(frames), *encoder], stdin=subprocess.PIPE)
    try:
        for frame in mote_frames(frames):
            run.stdin.write(frame)
        run.stdin.close()
    except BrokenPipeError:
        pass  # ffmpeg stopped early: its exit code says why
    if run.wait():
        raise RuntimeError("ffmpeg could not make the picture")


def render(song, image, dest, hours, hz):
    """Render a video, resuming if a checkpoint exists, or a join preview when dest is a .wav."""
    total = round(hours * 3600 * RATE)
    samples, info = prepare(song, hz, total)

    if dest.suffix == ".wav":
        pcm = samples(max(0, info["end"] - 20 * RATE), 40 * RATE)
        part = dest.with_name(f"{dest.stem}.part.wav")
        ffmpeg(*RAW, "-i", "-", "-c:a", "pcm_s16le", str(part), input=pcm.tobytes())
        os.replace(part, dest)
        return info["start"], info["end"]

    checkpoint = dest.parent / f"{dest.stem}.checkpoint"
    settings = {**info, "image_size": image.stat().st_size, "image_time": image.stat().st_mtime_ns,
                "bitrate": AUDIO_BITRATE, "chunk": CHUNK, "fps": FPS, "video_size": VIDEO_SIZE, "zoom": ZOOM, "motes": MOTES}
    saved = checkpoint / "settings.json"
    if checkpoint.exists() and (not saved.exists() or json.loads(saved.read_text()) != settings):
        print("  the song, image or settings changed, so this video starts over")
        shutil.rmtree(checkpoint)
    checkpoint.mkdir(exist_ok=True)
    save(saved, json.dumps(settings).encode())

    video = checkpoint / "video.mp4"
    if not video.exists():
        part = checkpoint / "video.part.mp4"
        picture(image, part)
        os.replace(part, video)

    pieces = [checkpoint / f"{i:06}.aac" for i in range(math.ceil(total / (CHUNK * AAC_FRAME)))]
    done = sum(p.exists() for p in pieces)
    if done:
        print(f"  resuming: {done} of {len(pieces)} pieces already saved")
    for i, piece in enumerate(pieces):
        if not piece.exists():
            save(piece, encode_chunk(samples, i, total))
        print(f"\r  audio {i + 1}/{len(pieces)}", end="", flush=True)
    print()

    audio = checkpoint / "audio.aac"
    with open(audio, "wb") as joined:
        for piece in pieces:
            joined.write(piece.read_bytes())
    repeats = math.ceil(total / RATE / duration(video)) + 1
    # Relative names: the list file stays valid whatever characters the path has.
    (checkpoint / "list.txt").write_text("file 'video.mp4'\n" * repeats)
    part = checkpoint / "final.mp4"
    ffmpeg("-f", "concat", "-i", str(checkpoint / "list.txt"), "-i", str(audio),
           "-map", "0:v", "-map", "1:a", "-c", "copy", "-t", str(total / RATE),
           "-movflags", "+faststart", str(part))
    os.replace(part, dest)
    shutil.rmtree(checkpoint)
    return info["start"], info["end"]


def main():
    preview = "--preview" in sys.argv[1:]
    check = "--check" in sys.argv[1:]
    only = [word.lower() for word in sys.argv[1:] if not word.startswith("--")]
    for folder in (MUSIC, IMAGES, OUTPUT, PREVIEW, CHECK):
        folder.mkdir(exist_ok=True)
    images = artwork()
    failed = 0
    for song in sorted(MUSIC.iterdir()):
        if song.suffix.lower() not in AUDIO_EXTS or only and not any(word in song.stem.lower() for word in only):
            continue
        spec = parse(song.stem)
        dest = PREVIEW / f"{song.stem}.wav" if preview else (CHECK if check else OUTPUT) / f"{song.stem}.mp4"
        if not spec:
            print(f"SKIP {song.name}: name must look like 3hr-528hz-songname.mp3")
            failed += 1
        elif song.stem not in images:
            close = difflib.get_close_matches(song.stem, images, n=1)
            hint = f" (closest image: {close[0]})" if close else ""
            print(f"SKIP {song.name}: no image with the same name in images/{hint}")
            failed += 1
        elif dest.exists() and not preview:
            print(f"DONE {dest.name}: already rendered")
        else:
            hours = CHECK_MINUTES / 60 if check else spec[0]
            print(f"{'PREVIEW' if preview else 'CHECK' if check else 'RENDER'} {dest.name}: "
                  f"{hours:g}hr, tone: {f'{spec[1]:g}Hz' if spec[1] else 'none'}")
            try:
                render(song, images[song.stem], dest, hours, spec[1])
            except Exception as error:  # one bad track must not stop the batch
                print(f"FAILED {song.name}: {error}")
                failed += 1
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
