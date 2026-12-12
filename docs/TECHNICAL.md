# Technical guide

New here? Start with the [README](../README.md). This page covers every script in detail.

Turn a folder of songs and artwork into **multi-hour YouTube videos**, **four Shorts per video**, and a
**pre-upload checklist** in one command. Built for sleep, meditation and frequency-music channels
(for example "3 hours of 528 Hz deep sleep music").

```
music/3hr-528hz-deepsleep.mp3  ─┐
images/3hr-528hz-deepsleep.png ─┴─▶  ./generate.py  ─▶  output/3hr-528hz-deepsleep.mp4         (3-hour video)
                                                       output/check/3hr-528hz-deepsleep.mp4   (6-min copyright test)
                                                       output/shorts/3hr-528hz-deepsleep/*.mp4 (4 vertical Shorts)
                                                       output/upload/3hr-528hz-deepsleep.md    (upload sheet + checks)
```

This repository holds **only the automation code**. Songs, artwork and rendered videos stay on your
machine and are ignored by git.

---

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Setup](#setup)
- [Folder layout and file naming](#folder-layout-and-file-naming)
- [Quick start](#quick-start)
- [The scripts](#the-scripts)
  - [compose.py: original music from the title sheet](#composepy-original-music-from-the-title-sheet)
  - [generate.py: the whole batch](#generatepy-the-whole-batch)
  - [render.py: long videos](#renderpy-long-videos)
  - [shorts.py: vertical Shorts](#shortspy-vertical-shorts)
  - [preflight.py: upload sheets and checks](#preflightpy-upload-sheets-and-checks)
  - [musicgen.py: local AI music (optional)](#musicgenpy-local-ai-music-optional)
- [How the seamless loop works](#how-the-seamless-loop-works)
- [Tuning](#tuning)
- [Tests](#tests)
- [Troubleshooting](#troubleshooting)
- [Licensing notes](#licensing-notes)

---

## Features

**Long videos (`render.py`)**
- Plays a song once, then loops it to any length (1 to 12 hours) with a seamless join. It finds the
  loop point by matching rhythm, harmony and loudness, then lines the waveforms up to the sample.
- Mixes an optional pure sine tone (528 Hz, 432 Hz, 7.83 Hz and so on) under the music. At its fullest it sits
  26 dB below the song's loudness. It rises and fades away every 30 seconds, so it never hums, and it is counted
  from the start of the video, so it never jumps at the loop point.
- Animates the artwork with a slow 1080p "breathing" zoom. The 60-second clip repeats without a visible jump.
- Can be stopped and resumed. Audio is saved in pieces of about 60 seconds, so an interrupted
  10-hour render continues where it stopped. If the song, image or settings change, it starts over.
- Files are written atomically (`.part` and then rename), so a half-written video never looks finished.
- `--preview` saves a 40-second WAV around each loop join so you can listen to it.
- `--check` makes a 6-minute test video to upload privately and run through YouTube's copyright check
  before you publish the long one.

**Shorts (`shorts.py`)**
- Four 1080×1920 Shorts per video, each built on a format that works for sleep content:
  1. **Breathe**: a glowing circle that grows and shrinks for 4 seconds in, 4 seconds out.
  2. **Question**: a prompt to comment, with a pulsing "Comment below" button.
  3. **Countdown**: a 20-second eyes-closed timer ring.
  4. **Unwind**: slow affirmations, one line at a time.
- Each Short ends on a card saying "The full N-hour version is linked above the title".
- Every Short is unique: its own part of the song, its own pan and zoom over the artwork, drifting
  gold particles, and an opening line that no other Short on the channel has used yet.
- Writes `shorts.json` with a ready-to-paste title and description for each Short.
- Renders one Short at a time, using about 0.6 GB of memory.

**Pre-upload checks (`preflight.py`)**
- Writes one editable Markdown upload sheet per video: title, description, tags, Shorts text and a
  checklist.
- Checks automatically:
  - format (1920×1080 H.264 + AAC), length against the file name, and YouTube's 12-hour limit
  - faststart (the index sits at the front of the file)
  - loudness (−20 to −9 LUFS), true peak (≤ −1 dB), and silent gaps
  - that the copyright test clip exists, and that each Short is vertical and 60 seconds or less
  - **channel-wide repetition**: artwork that looks the same, the same music under a new name, and
    reused titles. YouTube demonetizes repetitive "inauthentic content".
  - risky wording (health claims such as "cures", "detox", "treats anxiety") that gets videos limited
  - that the description says the music is AI-made, and that titles and tags fit YouTube's limits
- A video is **READY** when nothing fails and every checklist box is ticked `[x]`.
- Re-running only rewrites the status block, so your edits to the sheet are kept.

**Batch runner (`generate.py`)**
- Runs copyright test clips, long videos, Shorts and the upload check in that order.
- One song failing does not stop the rest of the batch.
- Safe to re-run: finished files are skipped and stopped renders resume.

---

## Requirements

| Tool | Version tested | Used by |
|---|---|---|
| Python | 3.13 | everything |
| FFmpeg + ffprobe | 7.1 (7 or newer needed) | everything (must be on `PATH`) |
| numpy | 2.x | render, shorts, preflight |
| Pillow | 13.x | shorts, preflight |
| torch, transformers, scipy | optional | musicgen.py only |

Fonts (optional): the Shorts look best with **Cinzel** and **Cormorant Garamond** installed in
`~/.local/share/fonts` or `/usr/share/fonts`. Without them they fall back to DejaVu.

Disk space: allow about 0.8 GB per hour of video (the specks of light and detailed pictures make files larger), and rendering needs about the same again for checkpoints.

---

## Setup

```bash
git clone https://github.com/<you>/<this-repo>.git
cd <this-repo>

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# optional, for musicgen.py (CPU build of torch):
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install transformers scipy

ffmpeg -version   # must work
mkdir -p music images
```

---

## Folder layout and file naming

```
.
├── compose.py         # original songs made with FFmpeg
├── titles.json        # the 50 titles compose.py can make (edit this)
├── TITLE_SHEET.md     # the same 50, explained: recipe, picture prompt, hooks
├── ready.py           # checks that this computer has what is needed
├── generate.py        # one command for the whole batch
├── render.py          # long looped videos
├── shorts.py          # 4 vertical Shorts per video
├── preflight.py       # upload sheets and checks
├── musicgen.py        # optional local AI music generator
├── test_compose.py    # self-test for the composer and animation loop
├── test_render.py     # end-to-end self-test (synthetic audio)
├── test_preflight.py  # self-test for the checks
├── music/             # your songs        (git-ignored)
├── images/            # your artwork      (git-ignored)
├── generated/         # musicgen output   (git-ignored)
└── output/            # everything made   (git-ignored)
    ├── check/         #   6-minute copyright test clips
    ├── preview/       #   loop-join WAVs (--preview)
    ├── shorts/<song>/ #   1-breathe.mp4 … 4-unwind.mp4 + shorts.json
    └── upload/        #   <song>.md upload sheets
```

**The name is the configuration.** Every song needs artwork with the **same name** (any extension):

```
<hours>hr-<hz>hz-<name>.<ext>
```

| File name | Result |
|---|---|
| `3hr-528hz-deepsleep.mp3` | 3 hours, 528 Hz tone |
| `2hr-7.83hz-Earth_Pulse.wav` | 2 hours, 7.83 Hz tone (decimals work) |
| `1hr-0hz-indianbasuri.mp3` | 1 hour, **no tone** |
| `10hr-432hz-rain.flac` + `10hr-432hz-rain.jpg` | 10 hours, 432 Hz |

- Audio: `.mp3 .wav .flac .m4a .aac .ogg .opus`
- Images: `.jpg .jpeg .png .webp`. 16:9 at 1920×1080 or larger works best, since it is cropped to fill the frame.
- Animations work instead of an image: `.mp4 .mov .webm .mkv .gif`, 2 seconds or longer (5 to 10 is ideal). The end is
  blended into the start so it loops without a jump. If both exist, the animation is used.
- Files with names that don't match are skipped with a message. If the image name is close but not
  exact, the message suggests the closest one.
- The `<name>` part becomes the default video title in the upload sheet (`deep_sleep` becomes "Deep Sleep").

---

## Quick start

```bash
source .venv/bin/activate
cp ~/Downloads/song.mp3  music/3hr-528hz-deepsleep.mp3
cp ~/Downloads/art.png   images/3hr-528hz-deepsleep.png

python3 render.py --preview   # optional: listen to output/preview/*.wav around the loop join
./generate.py                 # everything
```

Then for each video:
1. Upload `output/check/<song>.mp4` as **Private** and wait for YouTube Studio → Checks to say
   "No issues found".
2. Open `output/upload/<song>.md`, fix the title and description, and tick the boxes.
3. Run `python3 preflight.py` again until it says **READY**.
4. Publish the long video, then post one Short a day with **Related video** set to the long video.

---

## The scripts

### `compose.py`: original music from the title sheet

```bash
./compose.py 7               # title 7 → music/3hr-285hz-Amber_Dusk.flac (about 4 minutes to make)
./compose.py "moss garden"   # or by name
./compose.py --sheet         # rewrite TITLE_SHEET.md after editing titles.json
```

Python picks the notes; FFmpeg makes every sound from sine waves and filtered noise, so there are no samples,
recordings or AI music models involved. Every layer is made on its own, balanced by measured loudness, and mixed with
a shared reverb. Instruments take turns joining and resting, so a piece opens and closes quietly. Each song is 6 to 7 minutes long, at −16 LUFS, with its home note tuned to
the title's frequency. [TITLE_SHEET.md](../TITLE_SHEET.md) lists all 50 titles with their recipes.

From a title to finished videos:
1. `./compose.py 7`, then listen to the song.
2. Make the picture or animation from the prompt in the title sheet and save it in `images/` under the same name.
3. `./generate.py amber_dusk`

#### Make a title your own

Open [titles.json](../titles.json), edit a title, delete its old song from `music/` and compose it again.

| Setting | What it does | Choices |
|---|---|---|
| `hz`, `hours` | the frequency, and the length of the video | any |
| `mode` | the mood of the scale | `major` `lydian` `mixolydian` (brighter), `dorian` `minor` (darker) |
| `chords`, `chord_seconds` | the chord pattern, and how slowly it moves | scale steps such as `[1, 4, 1, 6]` |
| `pad`, `voices` | the two soft background layers | `warm` `glass` `strings` `choir` `hollow` |
| `lead`, `counter` | the melody, and the instrument that answers it | `piano` `harp` `guitar` `handpan` `kalimba` `celesta` `bell` `flute` `cello` `violin` `duduk` (the last four are for `lead` only) |
| `bowls`, `drone`, `nature` | extra colour, or `none` | `himalayan` `crystal`, `tanpura`, `ocean` `rain` `wind` `stream` |
| `brightness`, `space` | how dark or clear it sounds (Hz), and how large the room is (seconds) | about 1400 to 3400, 5 to 9 |

Run `./compose.py --sheet` afterwards to update the title sheet.

### `generate.py`: the whole batch

```bash
./generate.py                 # every song
./generate.py amber_dusk      # only songs with this in their name (the upload check still covers all)
```

Runs `render.py --check`, `render.py`, `shorts.py` and `preflight.py` in that order, then prints a
summary. Each step runs even if the one before it failed.

### `render.py`: long videos

```bash
python3 render.py            # render every song that has no video yet
python3 render.py --preview  # 40 s WAV around each loop join → output/preview/
python3 render.py --check    # 6-minute test video per song → output/check/
```

For each song it:
1. decodes it to 48 kHz stereo and trims silence at both ends (below −60 dB)
2. finds the best loop (see [below](#how-the-seamless-loop-works))
3. measures loudness (EBU R128) and sets the tone's peak 26 dB under it
4. renders 60 s of zooming artwork with drifting specks of light once (or one pass of your animation), at 24 fps with x264 CRF 21
5. encodes the audio as AAC 320k in pieces of about 60 s, saving each one as a checkpoint
6. joins the pieces, repeats the video clip to the full length, and muxes everything without
   re-encoding (`-c copy`, `+faststart`)

The last 3 seconds fade out. A video already in `output/` is skipped: delete it to render again.

### `shorts.py`: vertical Shorts

```bash
python3 shorts.py                  # every video in output/
python3 shorts.py deepsleep rain   # only videos whose name contains one of these words
```

Needs the finished `output/<song>.mp4` (its audio, tone included), plus the matching image and song.
Frames are drawn with Pillow and piped straight into FFmpeg (x264, 30 fps, AAC 192k).

Each Short takes its audio from a different part of the song, avoiding the first 5 and last 8 seconds.
The opening lines come from 10 options per format. Lines already used anywhere on the channel are
tracked through every `shorts.json`, so lines only repeat once all 10 are used. Titles from `titles.json` use
their own hooks instead, over a full-screen crop of the long video, and start where the music is already full. Delete a Short's
`.mp4` to render it again.

| Short | Length |
|---|---|
| 1-breathe | 38 s |
| 2-question | 32 s |
| 3-countdown | 32 s |
| 4-unwind | 44 s |

### `preflight.py`: upload sheets and checks

```bash
python3 preflight.py
```

Writes `output/upload/<song>.md` the first time it sees a song, then updates only the block between
`<!-- status -->` and `<!-- /status -->` on later runs. It prints one line per video:

```
READY     3hr-528hz-deepsleep  (0 fail, 1 warn, 0 to tick)
NOT READY 2hr-396hz-temple     (1 fail, 0 warn, 3 to tick)
   FAIL music matches 3hr-396hz-Unburdened_Sky: same song uploaded twice counts as repetitive
```

Loudness scans of long videos are cached in `output/upload/.scan.json` until the file changes.
It exits with 0 only when every video is READY, so you can use it in scripts.

### `musicgen.py`: local AI music (optional)

```bash
.venv/bin/python musicgen.py "ambient sleep violin, slow, soft" 120 violin-sleep
#                            prompt                             seconds  output name
```

Runs Meta's `facebook/musicgen-small` on the CPU and writes `generated/<name>.wav`. MusicGen makes at
most about 30 seconds at a time, so longer clips are built in 20-second steps, each continuing from
the last 10 seconds. The result is normalized and fades out over the last 3 seconds. If you like it,
rename it (for example `2hr-432hz-violin-sleep.wav`) and move it into `music/`.

> ⚠️ MusicGen weights are **CC-BY-NC 4.0, for non-commercial use only**. Don't use its output on a
> monetized channel.

---

## How the seamless loop works

`find_loop()` in `render.py`:

1. **Features** every ~21 ms (1024 samples):
   - *harmony*: a 12-bin chroma vector (220 Hz to 4 kHz), normalized and smoothed
   - *rhythm*: onset strength (spectral flux over 48 log-spaced bands from 55 Hz to 12 kHz)
2. **Search**: for each candidate start in the first 40 s and each candidate end after 60% of the
   track, it compares the 6 seconds leading into each point using FFT cross-correlation, so all ends
   are scored at once.
3. **Score** = average of the harmony and rhythm matches, minus a penalty for loudness mismatch
   (0.05 per dB) and for parts quieter than the song's median, so fades are never used. A small bonus
   goes to keeping more of the song.
4. **Sample alignment**: the chosen end is moved by up to ±1024 samples to the position where the
   waveforms line up best.
5. **Crossfade** (`build_loop()`): an equal-power cos/sin fade over 6 s, adjusted for how alike the
   two sections are, so the volume stays even.

The output is `intro (once) + [start:end] repeated`. Because `samples(first, count)` can work out any
range of output samples on its own, audio can be encoded in pieces and resumed.

---

## Tuning

Settings are constants at the top of each script.

| Setting | File | Default | Effect |
|---|---|---|---|
| `TONE_BELOW` | render.py | 26.0 dB | how far below the music the tone sits at its fullest |
| `TONE_SWELL` | render.py | 30 s | time for the tone to rise and fade once (0 = constant) |
| `MOTES` | render.py | 45 | specks of light over a still picture (0 = none) |
| `MELT` | render.py | 1.5 s | how long an animation's end blends into its start |
| `LENGTH` | compose.py | 400 s | length aimed for in a composed song |
| `MIX` | compose.py | per layer | loudness of each layer, and how much goes to the reverb |
| `MEMORY_MB` | ready.py | 1200 MB | free memory needed before a heavy step starts |
| `CROSSFADE` | render.py | 6.0 s | length of the blend at the loop point |
| `END_FADE` | render.py | 3.0 s | fade at the end of the video |
| `CHECK_MINUTES` | render.py | 6 | length of the copyright test clip |
| `ZOOM` | render.py | 0.04 | breathing zoom amount (0 = still image) |
| `FPS`, `VIDEO_SIZE` | render.py | 24, 1920:1080 | long-video frame rate and size |
| `AUDIO_BITRATE` | render.py | 320k | long-video audio quality |
| `WORKERS` | shorts.py | 1 | Shorts rendered at once (about 0.6 GB of RAM each) |
| `BREATHE`, `QUESTION`, `COUNTDOWN`, `UNWIND` | shorts.py | 10 lines each | opening lines for each Short format |
| `LOUDNESS` | preflight.py | (−20, −9) LUFS | accepted loudness range |
| `SAME_MUSIC`, `SAME_IMAGE` | preflight.py | 0.8, 6 bits | how close counts as "the same" |
| `RISKY` | preflight.py | regex | wording flagged as a health claim |
| `CHECKLIST` | preflight.py | 6 items | boxes to tick before upload |

Changing a `render.py` setting makes any unfinished render start over. Finished videos are not affected.

---

## Tests

```bash
python3 test_compose.py     # all 50 titles, one short composed song, and the animation loop
python3 test_render.py      # renders synthetic audio end to end and checks the loop, the tone and the length
python3 test_preflight.py   # duplicate music/artwork detection, faststart, risky wording, upload sheets, Shorts timing and unique opening lines
```

Each prints `ok` on success. They create temporary files only and don't touch your `music/` or `output/`.

---

## Troubleshooting

| Message | Fix |
|---|---|
| `SKIP x.mp3: name must look like 3hr-528hz-songname.mp3` | Rename the file to match the pattern. |
| `SKIP x.mp3: no image with the same name in images/ (closest image: …)` | The image name must match exactly. Watch for spaces such as `name -.png`. |
| `under 4 seconds of audio after trimming silence` | The file is silent or too short. |
| `the song, image or settings changed, so this video starts over` | Expected after editing an input or a setting. |
| `ModuleNotFoundError: PIL` | `pip install Pillow` in the Python you run the script with. |
| Shorts use the wrong font | Install Cinzel and Cormorant Garamond, then run `fc-cache -f`. |
| `loudness … outside -20 to -9` | Master the song louder or quieter, then render again. |

---

## Licensing notes

- **`compose.py` songs** use no samples, recordings or AI music models, so there is no third-party material to clear.
  Still run YouTube's private copyright check: automatic matching can flag original music by mistake.
- **Music**: the upload checklist assumes songs made with **Suno on a paid plan**, which gives a
  commercial license. Songs made on the free plan stay non-commercial.
- **MusicGen** output (`musicgen.py`) is for non-commercial use only (CC-BY-NC 4.0 weights).
- **YouTube**: tell YouTube the content is AI-made where its rules require it. Don't make health
  claims. Never re-upload the same song with new artwork. `preflight.py` checks for these, but it
  can't replace YouTube's own copyright check.
