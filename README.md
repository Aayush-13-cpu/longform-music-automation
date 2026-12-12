# Long-form Ambient Music Automation

Make calm, hours-long music videos for YouTube on your own computer.

You choose a title and add one picture. The scripts compose the music, loop it into a video of 2 to 8 hours,
cut four vertical Shorts from it, and write an upload sheet with the title, description and tags.

Everything runs locally and free: no accounts, no cloud, no AI music service.

## How it works

```
 1. PICK A TITLE          2. ADD A PICTURE           3. RUN ONE COMMAND
 ./compose.py 5           images/<same name>.png     ./generate.py moss_garden
       │                  (or a short animation)            │
       ▼                         │                          ▼
 an original song  ──────────────┴─────────▶   long video (2 to 8 hours)
 in music/                                     6-minute copyright test clip
                                               4 vertical Shorts
                                               upload sheet with a checklist
```

1. **Composing.** Python chooses the notes: chords, a melody, a second instrument, bowls and nature sounds.
   FFmpeg then builds every sound from simple waves and noise. There are no samples or recordings, so there is
   nothing borrowed in the music.
2. **Looping.** The script listens for two moments in the song that sound alike and blends them together, so six
   minutes of music can play for hours without an obvious restart.
3. **Filming.** Your picture slowly zooms while specks of light drift past. If you give it a short animation
   instead, its end is blended into its start so it loops smoothly.
4. **Shorts and upload sheet.** Four Shorts are cut from the long video, each with its own opening line. The
   upload sheet checks the files and tells you what is left to do.

### About the frequencies

Each title has a frequency, such as 174 Hz or 528 Hz. You hear it in three gentle ways, never as a constant hum:

- the whole song is tuned to it
- a crystal bowl rings that exact note each time the chords come home
- a very quiet tone at that pitch rises and fades away every 30 seconds

These frequencies are a tradition in sound baths and relaxation music. They are a theme, not a medical treatment.

## What you need

| | |
|---|---|
| Computer | 4 GB of free memory is comfortable, no graphics card needed. Tested on Linux with a 4-core, 7 GB laptop |
| [Python](https://www.python.org/downloads/) | 3.10 or newer |
| [FFmpeg](https://ffmpeg.org/download.html) | **7 or newer**, with `ffmpeg` and `ffprobe` on your PATH |
| Disk space | about 0.8 GB for each hour of video |

## Install

```bash
git clone https://github.com/Aayush-13-cpu/longform-music-automation.git
cd longform-music-automation
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
./ready.py
```

`./ready.py` tells you if anything is missing and how to fix it.

## Make your first video

**1. Pick a title.** [TITLE_SHEET.md](TITLE_SHEET.md) has 50, each with its story, music recipe, picture prompt
and Shorts lines. Compose one by its number (about 4 minutes):

```bash
./compose.py 5
```

**2. Listen.** The song is in `music/`. Happy with it? Carry on.

**3. Add a picture.** Use the picture prompt from the title sheet in any image tool, or use your own picture. Save it
in `images/` with **exactly the same name as the song**:

```
music/3hr-285hz-Moss_Garden_Rain.flac
images/3hr-285hz-Moss_Garden_Rain.png      ← a picture, or
images/3hr-285hz-Moss_Garden_Rain.mp4      ← an animation of 5 to 10 seconds
```

**4. Run it.**

```bash
./generate.py moss_garden
```

An hour of video takes roughly 10 minutes to render on a 4-core laptop. You can stop at any time: run the same
command again and it continues where it left off.

**5. Find your files.**

| What | Where |
|---|---|
| Long video | `output/` |
| Copyright test clip | `output/check/` |
| Four Shorts | `output/shorts/<name>/` |
| Upload sheet | `output/upload/<name>.md` |

Upload the test clip as **Private** first and wait for YouTube's checks to pass. Then follow the upload sheet.

## Use your own music

Already have a song? Skip the composer. Put it in `music/` and name it like this:

```
<hours>hr-<frequency>hz-<name>.mp3        for example   3hr-528hz-deep_sleep.mp3
```

That means 3 hours long with a soft 528 Hz tone that comes and goes. Use `0hz` for no tone. Add a picture with the
same name and run `./generate.py deep_sleep`.

## Change the music

Open [titles.json](titles.json), edit a title, delete its old song from `music/` and compose it again.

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

## If something goes wrong

| You see | Do this |
|---|---|
| `Not ready: …` | Follow the fix in the message. |
| `Waiting: only … MB of memory is free` | Close other programs. It continues by itself. |
| `No song named like …` | Check the word you typed against the file names in `music/`. |
| `no image with the same name` | The picture's name must match the song's name exactly. |
| It stopped halfway | Run the same command again. Finished parts are kept. |

## Before you publish

- Don't promise healing or medical results. YouTube limits such videos, and the upload sheet warns you about risky wording.
- Don't upload the same music twice with a new picture. YouTube can stop a whole channel from earning for repetitive content.
- Anyone can compose these same 50 titles, so change a few settings to make the music your own.
- Original music can still be flagged by mistake, so always do the private copyright check first.

## More detail

[docs/TECHNICAL.md](docs/TECHNICAL.md) explains every script, setting and check, and how the seamless loop is found.
