#!/usr/bin/env python3
"""One command for the whole batch: ./generate.py
Only some songs, by any word in their file names: ./generate.py cradle moss_garden

Copyright test clips -> long videos -> 4 Shorts each -> upload sheets.
Every step runs even if one song fails, so the rest of the batch still gets made.
Safe to re-run: finished videos and Shorts are skipped, a stopped render resumes.
"""
import subprocess
import sys
from pathlib import Path

import ready

ROOT = Path(__file__).resolve().parent
STEPS = [("copyright test clips", "render.py", "--check"),
         ("long videos", "render.py"),
         ("shorts", "shorts.py"),
         ("upload check", "preflight.py")]

ready.prepare()
import render  # noqa: E402  needs the packages checked above

wanted = [word.lower() for word in sys.argv[1:]]
made = [*render.MUSIC.glob("*"), *render.OUTPUT.glob("*.mp4")]
if not any(p.suffix.lower() in render.AUDIO_EXTS | {".mp4"} and (not wanted or any(w in p.stem.lower() for w in wanted)) for p in made):
    sys.exit(f"No song {'named like ' + ' or '.join(sys.argv[1:]) if wanted else 'yet'} in {render.MUSIC}. Make one with ./compose.py 5")
images = render.artwork() if render.IMAGES.exists() else {}
todo = [p.stem for p in render.MUSIC.glob("*") if p.stem in images and render.parse(p.stem) and p.suffix.lower() in render.AUDIO_EXTS
        and not (render.OUTPUT / f"{p.stem}.mp4").exists() and (not wanted or any(w in p.stem.lower() for w in wanted))]
ready.prepare(sum(render.parse(stem)[0] for stem in todo))

results = []
for name, *cmd in STEPS:
    if cmd[0] != "preflight.py":  # the upload check compares every song with every other
        cmd += sys.argv[1:]
    print(f"\n=== {name} ===", flush=True)
    ready.wait_for_memory()
    code = subprocess.run([sys.executable, str(ROOT / cmd[0]), *cmd[1:]], cwd=ROOT).returncode
    results.append((name, code))

print("\n=== summary ===")
for name, code in results:
    print(f"  {'ok  ' if code == 0 else 'see above'}  {name}")
print(f"Videos: {ROOT / 'output'}   Shorts: {ROOT / 'output/shorts'}   Upload sheets: {ROOT / 'output/upload'}")
