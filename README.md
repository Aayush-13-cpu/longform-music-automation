# Long-form Ambient Music Automation

**Turn one picture into a calm music video that plays for hours.**

You pick a title and add a picture. Your computer composes the music, makes the long video, cuts four Shorts
and writes the YouTube title, description and tags. It is free and runs on your own computer, with no accounts.

## How it works

```
 pick a title   ─▶  music is composed  ─▶  you add a picture  ─▶  one command makes the rest
```

| Step | Who does it | What happens |
|---|---|---|
| 1. Pick a title | You | Choose one of 50 from the **[content sheet](TITLE_SHEET.md)** |
| 2. Compose | Computer | Makes an original song of about 6 minutes. Every sound is built from scratch, with no samples |
| 3. Add a picture | You | The content sheet has a ready-made picture prompt for each title |
| 4. Make the video | Computer | Loops the song smoothly for 2 to 8 hours while your picture slowly moves |
| 5. Make the extras | Computer | Cuts four Shorts and writes the upload text with a checklist |

## Set it up (once)

You need [Python](https://www.python.org/downloads/) 3.10 or newer and [FFmpeg](https://ffmpeg.org/download.html)
**7 or newer**. It was made and tested on Linux, not yet on Mac or Windows.

```bash
git clone https://github.com/Aayush-13-cpu/longform-music-automation.git
cd longform-music-automation
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
./ready.py
```

The last line checks your computer. If something is missing, it tells you what to install.

Each time you open a new terminal, go to this folder and run `source .venv/bin/activate` again.

## Make your first video

Let's make title 6, *Quiet Mending*, a 2-hour video.

**1. Compose the song** (about 4 minutes)

```bash
./compose.py 6
```

It appears as `music/2hr-285hz-Quiet_Mending.flac`. Have a listen.

**2. Add your picture**

Make a folder called `images` and put your picture in it. Give it **the same name as the song**:

```
music/2hr-285hz-Quiet_Mending.flac
images/2hr-285hz-Quiet_Mending.png
```

A short animation (`.mp4`, 5 to 10 seconds) works too.

**3. Make everything else** (about 35 minutes for this one, longer for longer videos)

```bash
./generate.py quiet
```

You can stop at any time. Run the same command again and it carries on.

**4. Collect your files**

| You get | Where |
|---|---|
| The long video | `output/` |
| Four Shorts | `output/shorts/` |
| Title, description, tags and checklist | `output/upload/` |
| A 6-minute clip for testing copyright | `output/check/` |

Upload the 6-minute clip to YouTube as **Private** first. If no copyright claim appears, upload the rest.

## Use your own song

The file name tells the computer what to do:

```
3hr-528hz-deep_sleep.mp3
 │    │       └── any name you like
 │    └────────── a soft tone to add (0hz = none)
 └─────────────── how long the video should be
```

Put the song in `music/`, a picture with the same name in `images/`, and run `./generate.py deep_sleep`.

## What does "528 Hz" mean?

It is the note the music is tuned to. You hear it as a crystal bowl and a quiet tone that fades in and out, so it
never hums all the time. These numbers come from sound-bath tradition. They are a theme, not a medical treatment,
so please don't promise healing in your videos.

## Stuck?

| You see | Do this |
|---|---|
| `Not ready:` and a list | Install what the list names |
| `NOT READY … 0 fail … 5 to tick` | This is normal. Your files are done; open the upload sheet and tick its boxes |
| `Waiting: only … MB of memory is free` | Close other programs, and it carries on by itself |
| `no image with the same name` | Make the picture's name match the song's name exactly |
| `No song named like …` | Check your spelling against the names in `music/` |

## Good to know

- Keep about 0.8 GB of disk space free for each hour of video. You don't need a graphics card.
- Anyone can make these same 50 songs. To make one your own, [change its instruments or chords](docs/TECHNICAL.md#make-a-title-your-own).
- Don't upload the same song twice with a new picture. YouTube may stop paying channels that repeat themselves.

Want every detail? Read the [technical guide](docs/TECHNICAL.md).
