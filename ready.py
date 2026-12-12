#!/usr/bin/env python3
"""Is this computer ready? ./ready.py says what is missing and how to get it.

compose.py and generate.py run the same check first, step back so the computer stays usable,
and wait when memory is short: a long render on a full machine can freeze it.
"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MEMORY_MB = 1200      # free memory needed before a heavy step starts
GB_PER_HOUR = 0.8     # disk space for one hour of finished video, with room to spare


def free_memory():
    """MB that programs can still use, or None where Linux's /proc is missing."""
    try:
        return int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) // 1024
    except (OSError, TypeError):
        return None


def problems(hours=0):
    """What would stop a run, each with its fix. `hours` is how much video is still to be made."""
    out = []
    if sys.version_info < (3, 10):
        out.append("Python 3.10 or newer is needed")
    for module, package in (("numpy", "numpy"), ("PIL", "Pillow")):
        if not importlib.util.find_spec(module):
            out.append(f"{package} is missing: pip install -r requirements.txt")
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        out.append("FFmpeg is missing: install version 7 or newer from https://ffmpeg.org/download.html")
    else:
        text = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout
        version = re.match(r"ffmpeg version n?(\d+)\.", text)  # development builds have no such number: trust them
        if version and int(version[1]) < 7:
            out.append(f"FFmpeg {version[1]} is too old: version 7 or newer is needed, https://ffmpeg.org/download.html")
        if "--enable-libx264" not in text:
            out.append("this FFmpeg cannot write H.264 video: install a build with libx264")
    space, needed = shutil.disk_usage(ROOT).free / 1e9, 3 + hours * GB_PER_HOUR
    if space < needed:
        out.append(f"{space:.0f} GB of disk space is free, but about {needed:.0f} GB is needed")
    return out


def prepare(hours=0):
    """Stop with a clear message if something is missing, otherwise run at low priority."""
    if found := problems(hours):
        sys.exit("Not ready:\n" + "\n".join(f"  - {p}" for p in found))
    if hasattr(os, "nice"):
        os.nice(max(0, 10 - os.nice(0)))


def wait_for_memory():
    told = False
    while (free := free_memory()) is not None and free < MEMORY_MB:
        if not told:
            print(f"Waiting: only {free} MB of memory is free and {MEMORY_MB} MB is needed. Closing other programs helps.", flush=True)
            told = True
        time.sleep(15)


if __name__ == "__main__":
    found = problems()
    memory = free_memory()
    print("\n".join(f"  - {p}" for p in found) if found else "Ready. Python, packages, FFmpeg and disk space are fine.")
    if memory is not None and memory < MEMORY_MB:
        print(f"Only {memory} MB of memory is free right now: runs will wait until {MEMORY_MB} MB is.")
    sys.exit(1 if found else 0)
