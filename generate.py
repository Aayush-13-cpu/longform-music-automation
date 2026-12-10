#!/usr/bin/env python3
"""One command for the whole batch: ./generate.py

Copyright test clips -> long videos -> 4 Shorts each -> upload sheets.
Every step runs even if one song fails, so the rest of the batch still gets made.
Safe to re-run: finished videos and Shorts are skipped, a stopped render resumes.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STEPS = [("copyright test clips", "render.py", "--check"),
         ("long videos", "render.py"),
         ("shorts", "shorts.py"),
         ("upload check", "preflight.py")]

results = []
for name, *cmd in STEPS:
    print(f"\n=== {name} ===", flush=True)
    code = subprocess.run([sys.executable, str(ROOT / cmd[0]), *cmd[1:]], cwd=ROOT).returncode
    results.append((name, code))

print("\n=== summary ===")
for name, code in results:
    print(f"  {'ok  ' if code == 0 else 'see above'}  {name}")
print(f"Videos: {ROOT / 'output'}   Shorts: {ROOT / 'output/shorts'}   Upload sheets: {ROOT / 'output/upload'}")
