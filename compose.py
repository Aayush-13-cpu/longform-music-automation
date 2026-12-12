#!/usr/bin/env python3
"""titles.json entry -> music/<hours>hr-<hz>hz-<Title>.flac, an original ambient piece made with FFmpeg

Run: ./compose.py 7                compose title 7 (several numbers are fine)
     ./compose.py "moss garden"    find it by name instead
     ./compose.py --sheet          rewrite TITLE_SHEET.md from titles.json
Then put a picture or animation with the same name in images/ and run ./generate.py.

This file only decides the notes. FFmpeg makes every sound from sine waves and filtered noise:
no samples, loops, recordings or AI music models. The title's number seeds every random choice,
so a title always gives the same piece, and no two titles share key, mode and chords.
"""
import json
import math
import random
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ready
import render

TITLES = render.ROOT / "titles.json"
SHEET = render.ROOT / "TITLE_SHEET.md"
LENGTH = 400      # seconds aimed for, rounded to whole turns of the chords; render.py loops it
LOUDNESS = -16.0  # LUFS
WORKERS = 3       # layers made at once, about 100 MB each
BATCH = 40        # notes put together at once, which keeps memory low
TAU = "6.2831853"

MODES = {"major": (0, 2, 4, 5, 7, 9, 11), "lydian": (0, 2, 4, 6, 7, 9, 11), "mixolydian": (0, 2, 4, 5, 7, 9, 10),
         "dorian": (0, 2, 3, 5, 7, 9, 10), "minor": (0, 2, 3, 5, 7, 8, 10)}
# Pure (just) ratio for each interval in semitones: chords tuned this way ring without beating.
PURE = (1, 16 / 15, 9 / 8, 6 / 5, 5 / 4, 4 / 3, 45 / 32, 3 / 2, 8 / 5, 5 / 3, 9 / 5, 15 / 8)

# Strength of each overtone: what makes one pad sound different from another.
PADS = {"warm": (1, .4, .2, .1, .05), "glass": (1, .08, .3, .03, .12, .02, .05), "strings": (1, .55, .38, .28, .21, .16, .12, .09, .07, .05),
        "choir": (1, .6, .45, .34, .24, .18, .15, .13, .1, .08), "hollow": (1, .04, .34, .03, .15, .02, .07)}
FORMANTS = "equalizer=f=620:t=q:w=2:g=6,equalizer=f=1050:t=q:w=3:g=4,equalizer=f=2600:t=q:w=3:g=5,"  # an open "ah" for the choir
# Bowls: (ratio, strength, seconds to fade). Ratios sit in the ranges measured on real ones.
BOWLS = {"himalayan": (.12, ((1, 1, 6), (2.76, .4, 3.5), (5.2, .12, 1.6))),
         "crystal": (.5, ((1, 1, 7), (2.0, .1, 4), (2.9, .05, 2)))}
# Struck and plucked instruments: (attack, knock, ((ratio, strength, seconds to fade), ...))
PLUCKS = {"harp": (.014, 0, ((1, 1, 2.6), (2, .45, 1.7), (3, .2, 1.1), (4, .08, .7))),
          "piano": (.022, .05, ((1, 1, 3.2), (2.001, .4, 2.0), (3.004, .15, 1.2), (4.01, .05, .7))),
          "guitar": (.012, .04, ((1, 1, 2.1), (2, .55, 1.4), (3, .3, .9), (4, .14, .6), (5, .06, .4))),
          "handpan": (.014, .05, ((1, 1, 1.9), (2, .5, 1.5), (3, .28, 1.0), (4.1, .05, .4))),
          "kalimba": (.012, .03, ((1, 1, 2.2), (2, .12, 1.2), (5.4, .05, .25))),
          "celesta": (.012, 0, ((1, 1, 2.0), (3, .1, .7), (4, .12, .6))),
          "bell": (.06, 0, ((1, 1, 4.5), (2, .3, 3), (3.01, .12, 1.8)))}
# Sustained instruments: (attack, release, vibrato depth, breath noise, overtones)
SINGERS = {"flute": (.35, .7, .004, .012, (1, .22, .07, .02)), "cello": (.6, .9, .003, 0, (1, .6, .35, .2, .1)),
           "violin": (.7, 1.0, .0035, .003, (1, .45, .3, .16, .1, .05)), "duduk": (.4, .8, .003, .008, (1, .1, .42, .06, .16, .03))}
LOWEST = {"flute": 264, "cello": 132, "violin": 264, "duduk": 198, "harp": 264, "piano": 220, "guitar": 165, "handpan": 165,
          "kalimba": 300, "celesta": 396, "bell": 400}
# Short tunes as (scale steps moved, beats held).
MOTIFS = [((0, 2), (1, 1), (-1, 3)), ((0, 3), (-1, 1), (-1, 3)), ((0, 2), (2, 2), (-1, 3)), ((0, 1), (1, 1), (1, 4)),
          ((0, 4), (-2, 3)), ((0, 1), (2, 2), (-1, 1), (-1, 3)), ((0, 2), (-1, 1), (2, 3)), ((0, 3), (1, 4))]

# Broken-chord patterns for the second instrument: 0 is the lowest chord note.
PATTERNS = [(0, 2, 1, 3, 2, 1), (0, 1, 2, 3, 2, 1), (0, 2, 3, 2), (3, 2, 1, 0), (0, 3, 1, 2), (0, 1, 3), (2, 0, 3, 1, 2)]
# Who joins in each turn of the chords. The first and last turn are always pads and bowls alone.
FORMS = [(("lead",), ("counter", "voices"), ("lead", "counter"), ("lead", "voices")),
         (("counter",), ("lead", "voices"), ("lead", "counter"), ("lead", "voices", "counter")),
         (("lead",), ("lead", "counter"), ("voices",), ("lead", "counter", "voices"))]

# Loudness of each layer against the others, and how much goes to the reverb.
MIX = {"pad": (-2, .4), "voices": (-6, .6), "shimmer": (-15, .8), "bass": (-10, 0), "tone": (-7, .6), "bowls": (-5, .5),
       "lead": (0, .5), "counter": (-5, .5), "drone": (-11, .35), "nature": (-12, 0)}


def fold(hz, low):
    """Same note, moved by octaves into low..2*low."""
    while hz >= 2 * low:
        hz /= 2
    while hz < low:
        hz *= 2
    return hz


def chord(title, degree):
    """(root, third, fifth, colour) in Hz, octave not yet decided. The colour note is a soft 9th or 7th."""
    scale = MODES[title["mode"]]
    root = scale[degree - 1]
    steps = [(scale[(degree - 1 + up) % 7] - root) % 12 for up in (0, 2, 4, 1, 6)]
    if steps[2] != 7:
        raise ValueError(f"chord {degree} in {title['mode']} has no pure fifth: choose another")
    tonic = fold(title["hz"], 55)
    colour = steps[3] if steps[3] == 2 else steps[4]
    return [tonic * PURE[root] * PURE[s] for s in (*steps[:3], colour)]


def shape(title):
    """(seconds per turn of the chords, turns, total seconds)"""
    turn = len(title["chords"]) * title["chord_seconds"]
    turns = max(6, round(LENGTH / turn))
    return turn, turns, turn * turns


def joins(title, layer):
    """Turns of the chords in which `layer` plays."""
    turns, form = shape(title)[1], FORMS[title["number"] % len(FORMS)]
    return [i for i in range(1, turns - 1) if layer in form[(i - 1) % len(form)]]


def gate(title, layer):
    """Expression: 1 in the turns where `layer` plays, with slow fades."""
    turn = shape(title)[0]
    return "(" + "+".join(f"clip((t-{i * turn})/7,0,1)*clip(({(i + 1) * turn}-t)/7,0,1)" for i in joins(title, layer)) + ")"


def tones(hz, strengths, rng):
    """One voice for each ear: same pitch, with the timing between them wandering slowly. That sounds wide
    without the volume flutter of two detuned voices cancelling each other. High overtones glow and fade."""
    wander = f".7*sin({TAU}*t/{rng.uniform(6, 15):.2f}+{rng.uniform(0, 6):.2f})"
    glow = f"(.55+.45*sin({TAU}*t/{rng.uniform(11, 29):.2f}+{rng.uniform(0, 6):.2f}))"
    starts = [rng.uniform(0, 6) for _ in strengths]
    out = []
    for sign in ("", "-"):
        waves = [f"{s:.3f}*sin({TAU}*{hz * n:.4f}*t+{start:.2f}+ld(2))" for n, (s, start) in enumerate(zip(strengths, starts), 1)]
        bright = f"+{glow}*({'+'.join(waves[2:])})" if waves[2:] else ""
        out.append(f"st(2,{sign}{wander});{'+'.join(waves[:2])}{bright}")
    return out


def source(left, right, seconds, rate=24000):
    # Each side keeps a share of the other, so phone speakers (mono) do not lose notes.
    return f"aevalsrc=exprs='{left}|{right}':s={rate}:d={seconds},pan=stereo|c0=.69*c0+.31*c1|c1=.31*c0+.69*c1"


def window(title, index):
    """Expression: chord `index` swelling up, then sinking as the next one rises, so the pads breathe instead of humming."""
    hold, turn = title["chord_seconds"], shape(title)[0]
    melt = .55 * hold
    return (f"st(0,mod(t-{index * hold}+{melt / 2:.3f}+{turn},{turn}));(.2+.8*sin(PI*min(1,ld(0)/{hold + melt:.3f})))*"
            f"if(lt(ld(0),{melt:.3f}),pow(sin(PI/2*ld(0)/{melt:.3f}),2),"
            f"if(lt(ld(0),{hold}),1,if(lt(ld(0),{hold + melt:.3f}),pow(cos(PI/2*(ld(0)-{hold})/{melt:.3f}),2),0)))")


def held(title, voices_of, seconds, rng, when="1", sway=.15):
    """One source per chord, summed: silent chords cost nothing because the window is checked first.
    `sway` is how far each voice sinks and returns on its own; at .5 it fades out completely."""
    parts = []
    for i, degree in enumerate(title["chords"]):
        sides = ([], [])
        for hz, level, strengths in voices_of(chord(title, degree)):
            drift = f"{level}*({1 - sway}+{sway}*sin({TAU}*t/{rng.uniform(9, 23):.2f}+{rng.uniform(0, 6):.2f}))"
            for side, tone in zip(sides, tones(hz, strengths, rng)):
                side.append(f"{drift}*({tone})")
        left, right = (f"st(1,{when}*({window(title, i)}));if(gt(ld(1),0),.06*ld(1)*({'+'.join(side)}),0)" for side in sides)
        parts.append(source(left, right, seconds, 16000))
    return parts


def spread(notes):
    """Open voicing: root, fifth, third, colour, each clear above the last. Low notes close together would buzz."""
    root = fold(notes[0], 110)
    fifth = fold(notes[2], 1.3 * root)
    third = fold(notes[1], 1.2 * fifth)
    return root, fifth, third, fold(notes[3], 1.2 * third)


def pad(title, seconds, rng):
    strengths = PADS[title["pad"]]

    def voices_of(notes):
        return [(hz, level, strengths) for hz, level in zip(spread(notes), (1, .8, .7, .4))]

    return held(title, voices_of, seconds, rng), FORMANTS if title["pad"] == "choir" else ""


def voices(title, seconds, rng):
    """A second pad with a different character, higher up, that joins for some turns."""
    strengths = PADS[title["voices"]]

    def voices_of(notes):
        fifth = fold(notes[2], 264)
        return [(fifth, 1, strengths), (fold(notes[1], 1.15 * fifth), .8, strengths), (fold(notes[0], 1.5 * fifth), .5, strengths[:3])]

    return held(title, voices_of, seconds, rng, gate(title, "voices")), FORMANTS if title["voices"] == "choir" else ""


def shimmer(title, seconds, rng):
    """The chord again, far above and very faint, like light on water. Keeps soft music from sounding dull.
    Each voice comes and goes: a high note held through several chords would turn into a whine."""
    return held(title, lambda notes: [(fold(hz, low), level, (1, .3, .12)) for hz, low, level in
                                      ((notes[0], 560, 1), (notes[2], 800, .8), (notes[3], 1120, .5))], seconds, rng, sway=.5), ""


def ring(hz, attack, partials, split, level, seconds, knock=0, pan=0.0):
    """One struck note. `split` Hz between the two sides is the slow wobble of a real bowl or a pair of strings,
    `knock` the soft thump of felt or finger, `pan` its place from -1 (left) to 1 (right). Softer notes are darker."""
    body = lambda side: "+".join(f"{s * min(1, 4 * level) ** (ratio - 1):.4f}*exp(-t/{fade})*sin({TAU}*{hz * ratio + side * split / 2:.4f}*t)"
                                 for ratio, s, fade in partials if hz * ratio < 4000)
    thump = f"+{knock}*(random(0)-.5)*exp(-t/.025)" if knock else ""
    return source(*(f"{level * (1 + side * pan):.4f}*(1-exp(-t/{attack}))*min(1,({seconds}-t)/.5)*({body(side)}{thump})"
                    for side in (-1, 1)), seconds)


def bass(title, seconds, rng):
    """A soft low note under each chord that fades away by itself: warmth without a constant hum."""
    hold = title["chord_seconds"]
    partials = ((1, 1, .4 * hold), (2, .4, .3 * hold), (3, .12, .2 * hold))
    return place([(i * hold + .3, ring(fold(chord(title, title["chords"][i % len(title["chords"])])[0], 55), .9, partials, 0, .25, hold + 4))
                  for i in range(round(seconds / hold))]), ""


def tone(title, seconds, rng):
    """The title's exact frequency, rung on a pure crystal bowl each time the chords come home."""
    turn, turns, _ = shape(title)
    home = title["chords"].index(1) * title["chord_seconds"]
    return place([(i * turn + home + 1.5, ring(title["hz"], .9, ((1, 1, 6), (2, .05, 3)), .25, .2, 22)) for i in range(turns)]), ""


def place(events):
    """[(start seconds, source)] -> sources that start there"""
    return [f"{note},adelay={round(at * 1000)}:all=1" for at, note in events]


def bowls(title, seconds, rng):
    attack, partials = BOWLS[title["bowls"]]
    hold, events = title["chord_seconds"], []
    for i in range(int(seconds / hold) - 1):
        root, _, fifth, _ = chord(title, title["chords"][i % len(title["chords"])])
        hits = [(rng.uniform(.05, .15), root, 1)]
        if i % 2:
            hits.append((rng.uniform(.5, .65), fifth, .55))
        for at, note, level in hits:
            low = 132 if title["bowls"] == "himalayan" and rng.random() < .4 else 264
            events.append(((i + at) * hold, ring(fold(note, low), attack, partials, rng.uniform(.4, 1.1),
                                                 round(.2 * level * rng.uniform(.8, 1), 3), 20)))
    return place(events), ""


def phrases(title, layer):
    """[(index of the chord counted from the start, its notes)] for the turns where `layer` plays"""
    count = len(title["chords"])
    return [(turn * count + i, chord(title, degree)) for turn in joins(title, layer) for i, degree in enumerate(title["chords"])]


def melody(title, rng):
    """[(start, hz, seconds held, strength)]: two short tunes that return, each phrase landing on a chord note."""
    low, tonic = LOWEST[title["lead"]], fold(title["hz"], 55)
    scale = MODES[title["mode"]]
    # Five notes of the scale, without the two that clash most easily: nothing can sound wrong.
    skip = (3, 6) if scale[2] == 4 else (1, 5)
    ladder = sorted(fold(tonic * PURE[s], low) for i, s in enumerate(scale) if i not in skip)
    ladder += [2 * hz for hz in ladder[:3]]
    tunes, beat, notes = rng.sample(MOTIFS, 2), title["chord_seconds"] / 8, []
    for i, chord_notes in phrases(title, "lead"):
        phrase = i % 4
        if phrase == 3 or (phrase == 1 and title["hours"] >= 8 and i // 4 % 2):
            continue  # room to breathe, and more of it in music for sleeping
        home = [fold(hz, low) * octave for hz in chord_notes[:3] for octave in (1, 2)]
        home = [hz for hz in home if hz <= ladder[-1] * 1.02]
        spot = min(range(len(ladder)), key=lambda k: abs(ladder[k] - home[phrase * 2 % len(home)]))
        at = i * title["chord_seconds"] + beat * (1 + (phrase == 1))
        tune = tunes[(i // 4) % 2]
        for n, (step, beats) in enumerate(tune):
            spot = max(0, min(len(ladder) - 1, spot + (step if phrase != 2 else -step)))
            hz = ladder[spot]
            if n in (0, len(tune) - 1):
                hz = min(home, key=lambda h: abs(h - hz))
            notes.append((at + rng.uniform(0, .06), hz, beats * beat, round(rng.uniform(.75, 1), 2)))
            at += beats * beat
    return notes


def arpeggio(title, rng):
    """[(start, hz, seconds held, strength)]: the second instrument opening up each chord, rising and sinking in volume."""
    low, hold = LOWEST[title["counter"]], title["chord_seconds"]
    pattern, gap = rng.choice(PATTERNS), hold / 8 * (1 if title["hours"] >= 8 else rng.choice((.5, .75, 1)))
    notes = []
    for i, (root, third, fifth, colour) in phrases(title, "counter"):
        steps = sorted(fold(hz, low) for hz in (root, third, fifth, colour))
        for n in range(int(.85 * hold / gap)):
            if rng.random() < .14:
                continue  # a player leaves notes out
            swell = .45 + .4 * math.sin(math.pi * n * gap / (.85 * hold))
            notes.append((i * hold + .4 + n * gap + rng.uniform(0, .05), steps[pattern[n % len(pattern)]], gap,
                          round(swell * rng.uniform(.85, 1.1), 2)))
    return notes


def play(kind, notes, rng):
    """Notes for one instrument -> sources"""
    events = []
    for at, hz, held_for, level in notes:
        if kind in PLUCKS:
            attack, knock, partials = PLUCKS[kind]
            events.append((at, ring(hz, attack, partials, .15, round(.25 * level, 3), 9, knock, rng.uniform(-.35, .35))))
            continue
        attack, release, depth, breath, strengths = SINGERS[kind]
        long = round(held_for + release, 3)
        # Vibrato as a phase wobble that grows in after the note starts.
        wave = f"{depth * hz / 4.8:.4f}*min(1,t/1.5)*sin({TAU}*4.8*t)"
        sound = "+".join(f"{s}*sin({n}*({TAU}*{hz:.4f}*t+ld(0)))" for n, s in enumerate(strengths, 1))
        air = f"+{breath}*(random(1)-.5)" if breath else ""
        one = (f"st(0,{wave});{.2 * level:.3f}*pow(sin(PI/2*min(1,t/{attack})),2)*"
               f"pow(sin(PI/2*min(1,({long}-t)/{release})),2)*({sound}{air})")
        events.append((at, source(one, one, long)))
    return place(events)


def echo(title):
    """Two fading repeats in time with the music."""
    beat = title["chord_seconds"] * 125  # ms
    return f"aecho=.9:1:{.75 * beat:.0f}|{1.5 * beat:.0f}:.26|.13,"


def lead(title, seconds, rng):
    return play(title["lead"], melody(title, rng), rng), echo(title)


def counter(title, seconds, rng):
    return play(title["counter"], arpeggio(title, rng), rng), echo(title)


def drone(title, seconds, rng):
    """Four slow plucks (fifth, root, root, low root), each overtone blooming after the one below it."""
    root = fold(title["hz"], 110)
    gap, sides = 1.6, ([], [])
    cycle = 4 * gap
    for i, hz in enumerate((fold(root * 1.5, 82), root, root, root / 2)):
        for side, split in zip(sides, (-.1, .1)):
            blooms = "+".join(f"{n ** -.8:.3f}*(1-exp(-ld(0)*{3 / n:.3f}))*exp(-ld(0)/{4 / n ** .4:.3f})*sin({TAU}*{(hz + split) * n:.4f}*ld(0))"
                              for n in range(1, 9))
            side.append(f"st(0,mod(t-{i * gap:.2f}+{cycle},{cycle}));.1*min(1,ld(0)/.03)*min(1,({cycle}-ld(0))/1.2)*({blooms})")
    # A sum of "st();value" parts needs each wrapped in brackets.
    left, right = ("+".join(f"({part})" for part in side) for side in sides)
    return [f"{source(left, right, cycle)},aloop=-1:{round(cycle * 24000)},atrim=0:{seconds},volume='.35+.65*{gate(title, 'lead')}':eval=frame"], ""


def nature(title, seconds, rng):
    """Weather from filtered noise, different in each ear."""
    a, b = rng.uniform(0, 6), rng.uniform(0, 6)
    wave = f"pow(.5+.5*sin({TAU}*t/11.3+{a:.2f}),2)*(.7+.3*sin({TAU}*t/37+{b:.2f}))"
    gust = f"(.5+.3*sin({TAU}*t/17.3+{a:.2f})+.2*sin({TAU}*t/7.1+{b:.2f}))"
    ripple = f"(.8+.12*sin({TAU}*.63*t+{a:.2f})+.08*sin({TAU}*1.37*t+{b:.2f}))"
    layers = {"ocean": [("brown", "lowpass=f=700", f".25+.75*{wave}"), ("pink", "highpass=f=900,lowpass=f=4500", f".05+.4*{wave}*{wave}")],
              "rain": [("pink", "highpass=f=700,lowpass=f=6000", ".5"), ("brown", "lowpass=f=400", ".3")],
              "wind": [("pink", "highpass=f=150,lowpass=f=650", gust)],
              "stream": [("pink", "highpass=f=350,lowpass=f=2600", ripple)]}[title["nature"]]
    seed = title["number"] * 10
    return [f"anoisesrc=d={seconds}:c={colour}:r=24000:a=.5:s={seed + 2 * i},{tone}[l{i}];"
            f"anoisesrc=d={seconds}:c={colour}:r=24000:a=.5:s={seed + 2 * i + 1},{tone}[r{i}];"
            f"[l{i}][r{i}]join=inputs=2:channel_layout=stereo,aeval='({env})*val(ch)':c=same"
            for i, (colour, tone, env) in enumerate(layers)], ""


LAYERS = {"pad": pad, "voices": voices, "shimmer": shimmer, "bass": bass, "tone": tone, "bowls": bowls, "lead": lead, "counter": counter, "drone": drone, "nature": nature}


def ffmpeg_graph(graph, out, folder, *inputs):
    """Run a filter graph from a file, because these are too long for a command line."""
    script = folder / f"{out.stem}.txt"
    script.write_text(graph)
    files = [arg for path in inputs for arg in ("-i", str(path))]
    render.ffmpeg(*files, "-/filter_complex", str(script), "-map", "[out]", "-c:a", "pcm_f32le", str(out))


def measure(path):
    """(loudness in LUFS, highest peak in dB)"""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true:framelog=quiet",
                          "-f", "null", "-"], check=True, capture_output=True, text=True).stderr
    return float(log.rsplit("I:", 1)[1].split()[0]), float(log.rsplit("Peak:", 1)[1].split()[0])


def make_layer(title, name, seconds, folder):
    """One instrument or pad as its own file, and its loudness. Many notes are added up in batches."""
    parts, finish = LAYERS[name](title, seconds, random.Random(f"{title['number']}-{name}"))
    out, batches = folder / f"{name}.wav", []
    for i in range(0, len(parts), BATCH):
        # Silence from the very start comes first: without it FFmpeg drops the wait before the first note.
        batch = [f"anullsrc=r=24000:cl=stereo,atrim=0:{seconds}", *parts[i:i + BATCH]]
        batches.append(folder / f"{name}-{i}.wav")
        ffmpeg_graph(";\n".join(f"{part}[p{k}]" for k, part in enumerate(batch)) + ";\n" + "".join(f"[p{k}]" for k in range(len(batch))) +
                     f"amix=inputs={len(batch)}:normalize=0,atrim=0:{seconds}[out]", batches[-1], folder)
    ffmpeg_graph("".join(f"[{k}:a]" for k in range(len(batches))) + f"amix=inputs={len(batches)}:normalize=0,{finish}anull[out]",
                 out, folder, *batches)
    for batch in batches:
        batch.unlink()
    return out, measure(out)[0]


def mix(title, stems, folder):
    """Balance the layers by measured loudness, with one shared reverb. Done in small steps: FFmpeg 7 can crash or
    hang at the end of a graph that both reads files and generates sound, so no graph here does both."""
    space, bright = title["space"], title["brightness"]
    room, wet, out = (folder / f"{name}.wav" for name in ("room", "wet", "mix"))
    music = [name for name in stems if name != "nature"]

    def levels(names, send=False):
        """Each layer at its place in the mix, or at the level it sends to the reverb, as [m0] [m1] ..."""
        return [f"[{i}:a]aresample=48000,volume={-24 + MIX[n][0] - stems[n][1]:.2f}dB,volume={MIX[n][1] if send else 1}[m{i}]"
                for i, n in enumerate(names)]

    def total(labels):
        return "".join(f"[{label}]" for label in labels) + f"amix=inputs={len(labels)}:normalize=0"

    # The room: fading noise, different in each ear, with highs dying sooner than lows as in a real hall.
    graph = []
    for side, seed in (("l", 1), ("r", 2)):
        graph.append(f"anoisesrc=d={space}:c=white:r=48000:a=.5:s={title['number'] * 10 + seed},asplit[{side}lo][{side}hi];"
                     f"[{side}lo]highpass=f=160,lowpass=f=1400,aeval='val(0)*exp(-6.9*t/{space})'[{side}1];"
                     f"[{side}hi]highpass=f=1400,lowpass=f=5000,aeval='.6*val(0)*exp(-6.9*t/{.5 * space})'[{side}2];"
                     f"[{side}1][{side}2]amix=inputs=2:normalize=0,aeval='val(0)*min(1,t/.06)',aformat=channel_layouts=mono[{side}ir]")
    ffmpeg_graph(";\n".join([*graph, "[lir][rir]join=inputs=2:channel_layout=stereo[out]"]), room, folder)

    voices = [name for name in music if MIX[name][1]]
    labels = [f"m{i}" for i in range(len(voices))]
    ffmpeg_graph(";\n".join([*levels(voices, send=True), f"{total(labels)}[send]", f"[send][{len(voices)}:a]afir=irnorm=2[out]"]),
                 wet, folder, *(stems[name][0] for name in voices), room)

    names = music + [name for name in stems if name == "nature"]
    labels = [f"m{i}" for i in range(len(music))] + [f"{len(names)}:a"]
    graph = [*levels(names), f"{total(labels)},highpass=f=30,lowpass=f={1.6 * bright:.0f}:p=1,lowpass=f={2.6 * bright:.0f}[music]",
             f"{total(['music'] + [f'm{i}' for i in range(len(music), len(names))])}[out]"]
    ffmpeg_graph(";\n".join(graph), out, folder, *(stems[name][0] for name in names), wet)
    return out


def stem_of(title):
    return f"{title['hours']}hr-{title['hz']}hz-{title['title'].replace(' ', '_')}"


def catalogue():
    """{file name without extension: title}, so later steps can look up their song"""
    return {stem_of(t): t for t in json.loads(TITLES.read_text())} if TITLES.exists() else {}


def youtube_title(title):
    return f"{title['title']} · {title['hz']} Hz {title['style']} | {title['hours']} Hours"


def compose(title, dest):
    _, _, seconds = shape(title)
    # Beside the music, not in /tmp: that is often memory, and the layers take about 1 GB.
    folder = dest.parent / f".{dest.stem}.parts"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    try:
        names = [n for n in LAYERS if title.get(n) != "none"]
        with ThreadPoolExecutor(WORKERS) as pool:
            stems = dict(zip(names, pool.map(lambda n: make_layer(title, n, seconds, folder), names)))
        mixed = mix(title, stems, folder)
        gain = LOUDNESS - measure(mixed)[0]
        part = folder / "final.flac"
        render.ffmpeg("-i", str(mixed), "-t", str(seconds), "-af",
                      f"afade=t=in:d=4,afade=t=out:st={seconds - 4}:d=4,volume={gain:.2f}dB,alimiter=limit=0.75:attack=20:release=400:level=disabled",
                      "-sample_fmt", "s32", "-ar", "48000", "-metadata", f"title={title['title']}", str(part))
        part.replace(dest)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return dest


def find(titles, wanted):
    hits = [t for t in titles if str(t["number"]) == wanted] or [t for t in titles if wanted.lower() in t["title"].lower()]
    if len(hits) != 1:
        sys.exit(f"{wanted!r} matches {len(hits)} titles in {TITLES.name}: use its number")
    return hits[0]


SOUND = {"warm": "round, soft sine pad with a few gentle overtones", "glass": "clear pad built on odd overtones, like rubbed glass",
         "strings": "full bowed-string pad with ten overtones", "choir": "pad shaped with vowel resonances so it sings a soft 'ah'",
         "hollow": "woody pad with almost no even overtones, like a low clarinet",
         "himalayan": "soft-mallet metal bowls, three partials (1 : 2.76 : 5.2), each split in two for the slow wobble",
         "crystal": "nearly pure crystal bowls that swell in over half a second and ring for many seconds",
         "harp": "plucked harp, quick soft attack, 2-3 s ring", "piano": "felt piano, muted attack with a soft thump, 3 s ring",
         "guitar": "nylon-string guitar, finger-soft, 2 s ring", "handpan": "handpan, warm steel with octave and fifth overtones",
         "kalimba": "thumb piano with a tiny metallic tick", "celesta": "music-box celesta, light and high",
         "bell": "distant rounded bells, 4-5 s ring",
         "flute": "breathy bamboo flute, vibrato grows into each note", "cello": "low bowed cello, slow attack and gentle vibrato",
         "violin": "quiet high violin, very slow attack", "duduk": "woody duduk, warm reed with odd overtones",
         "tanpura": "four-pluck Indian drone (fifth, root, root, low root), overtones blooming one after another",
         "ocean": "waves every 11 s, deep wash plus a soft foam hiss", "rain": "steady soft rain with a low rumble under it",
         "wind": "low wind that rises and falls over 7 and 17 s", "stream": "small running stream with gentle ripples"}


def sheet(titles):
    """TITLE_SHEET.md: everything in titles.json, explained, with the exact pitches FFmpeg is given."""
    out = ["# Title sheet: 50 original ambient pieces", "",
           "Generated by `./compose.py --sheet` from `titles.json`. Edit `titles.json`, not this file.", "",
           "**How to use it**", "", "1. Compose: `./compose.py 7` writes the finished song to `music/` with the right name.",
           "2. Listen to it. If you want changes, edit its line in `titles.json`, delete the song and compose again.",
           "3. Make the picture or animation from the prompt and save it in `images/` under the same name.",
           "4. Run `./generate.py`: copyright test clip, full-length video, 4 Shorts and upload sheet.", "",
           "**What every piece shares:** all sound is made by FFmpeg from sine waves and filtered noise (no samples or recordings). "
           f"The key note is the title's frequency moved down by octaves, chords use pure ratios and loudness is {LOUDNESS:g} LUFS.", "",
           "**Where the title's frequency is heard:** a pure crystal bowl rings it exactly each time the chords come home, and "
           f"`render.py` adds a very quiet tone that rises and fades away every {render.TONE_SWELL:g} seconds. Nothing holds one note "
           "without a pause: chords swell and sink, and bass notes fade by themselves.", "",
           "**How a piece grows:** it opens with pads and bowls alone, then the lead, the second instrument and the second pad take "
           "turns joining and resting, and it closes the way it began so the loop is hard to notice.", "",
           "The frequency names come from sound-bath tradition. They are a theme, not a medical claim, so keep titles and descriptions to calm and rest.", "",
           "| # | Title | Hz | Hours | Mode | Pads | Lead | Second | Bowls | Nature |", "|---|---|---|---|---|---|---|---|---|---|"]
    out += [f"| {t['number']} | [{t['title']}](#{t['number']}-{t['title'].lower().replace(' ', '-')}) | {t['hz']} | {t['hours']} | {t['mode']} | {t['pad']}, {t['voices']} | "
            f"{t['lead']} | {t['counter']} | {t['bowls']} | {t['nature']} |" for t in titles]
    for t in titles:
        stem, (turn, turns, seconds), hooks = stem_of(t), shape(t), t["hooks"]
        out += ["", "---", "", f"## {t['number']}. {t['title']}", "", t["story"], "", f"**Best for:** {', '.join(t['best_for'])}", "",
                f"**YouTube title:** {youtube_title(t)}", "", "| Files | |", "|---|---|", f"| Compose | `./compose.py {t['number']}` |",
                f"| Song | `music/{stem}.flac` |", f"| Picture or animation | `images/{stem}.png` or `images/{stem}.mp4` |",
                f"| Video | `output/{stem}.mp4`, {t['hours']} hours |", "", "**Music recipe for FFmpeg**", "", "| Part | Setting |", "|---|---|",
                f"| Key and tuning | {t['mode']}, home note {fold(t['hz'], 55):.2f} Hz ({t['hz']} Hz lowered by octaves) |"]
        for degree in t["chords"]:
            out.append(f"| Chord on step {degree} | {', '.join(f'{hz:.2f}' for hz in spread(chord(t, degree)))} Hz, bass {fold(chord(t, degree)[0], 55):.2f} Hz |")
        out += [f"| Pace | {t['chord_seconds']} s per chord, each melting into the next over {.55 * t['chord_seconds']:.1f} s |",
                f"| Form | {turn} s per turn, {turns} turns = {seconds // 60} min {seconds % 60} s, then looped |",
                f"| Pad | {t['pad']}: {SOUND[t['pad']]} |",
                *(f"| {label} | {t[part]}: {SOUND[t[part]]}. Plays in turns {', '.join(str(i + 1) for i in joins(t, part))} of {turns} |"
                  for part, label in (("lead", "Lead"), ("counter", "Second instrument"), ("voices", "Second pad")))]
        out += [f"| {name.title()} | {t[name]}: {SOUND[t[name]]} |" for name in ("bowls", "drone", "nature") if t[name] != "none"]
        out += ["| Under and over | a bass note per chord that fades by itself, and a faint high shimmer |",
                f"| Brightness | highs roll off from {1.6 * t['brightness']:.0f} Hz |", f"| Room | reverb fades over {t['space']} s |",
                f"| The frequency itself | {t['hz']} Hz crystal bowl once per turn, plus a {t['hz']} Hz tone {render.TONE_BELOW:g} dB under the music that breathes every {render.TONE_SWELL:g} s |", "",
                "**Picture prompt**", "", f"> {t['image']}", "", "**Animation prompt** (start from the picture, 5 to 10 s)", "", f"> {t['animation']}", "",
                "**Shorts hooks**", "", f"- Breathe: {hooks['breathe']}", f"- Question: {' / '.join(hooks['question'])}",
                f"- Countdown: {hooks['countdown']}", f"- Unwind: {hooks['unwind'][0]} / {' '.join(hooks['unwind'][1])}"]
    return "\n".join(out) + "\n"


def main():
    titles = json.loads(TITLES.read_text())
    if not sys.argv[1:]:
        sys.exit(__doc__)
    if sys.argv[1:] == ["--sheet"]:
        SHEET.write_text(sheet(titles))
        print(SHEET)
        return
    for wanted in sys.argv[1:]:
        title = find(titles, wanted)
        stem = stem_of(title)
        dest = render.MUSIC / f"{stem}.flac"
        if dest.exists():
            print(f"DONE {dest.name}: already composed (delete it to make it again)")
        else:
            print(f"COMPOSE {title['number']}. {title['title']}", flush=True)
            ready.prepare()
            ready.wait_for_memory()
            compose(title, dest)
        print(f"  listen: {dest}\n  next:   save its picture or animation as images/{stem}.png (or .mp4), then ./generate.py")


if __name__ == "__main__":
    main()
