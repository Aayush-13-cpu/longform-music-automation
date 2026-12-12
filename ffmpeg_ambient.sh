#!/bin/bash
# Ambient pads and singing bowls made only with FFmpeg, tuned to 528 Hz.
# Run: ./ffmpeg_ambient.sh [seconds] [name]   -> generated/<name>.wav
set -euo pipefail
cd "$(dirname "$0")"
SECONDS_LONG=${1:-120} OUT="generated/${2:-ffmpeg-bowls}.wav"
mkdir -p generated

# One soft chord, heard for a third of a 40 s cycle and melting into the next. $1 = its middle, rest = notes in Hz.
# Left and right are a fraction of a Hz apart, which gives a slow shimmer.
chord() {
  local env="pow(max(0,cos(PI*(mod(t-$1+20,40)-20)/26.6667)),2)" left=0 right=0 f; shift
  for f in "$@"; do
    left+="+sin(2*PI*($f-0.11)*t)+0.25*sin(4*PI*$f*t)"
    right+="+sin(2*PI*($f+0.13)*t)+0.25*sin(4*PI*($f+0.07)*t)"
  done
  echo "aevalsrc=exprs='0.05*$env*($left)|0.05*$env*($right)':s=48000:d=$SECONDS_LONG"
}
# A bowl at $1 Hz, rung softly every $2 s starting at $3 s. The second partial beats against the first.
bowl() {
  local u="mod(t-$3+$2,$2)"
  echo "aevalsrc=exprs='gte(t,$3)*0.10*(1-exp(-$u/0.3))*exp(-$u/4)*min(1,($2-$u)/2)*(sin(2*PI*$1*t)+0.6*sin(2*PI*($1+0.6)*t)+0.18*exp(-$u/2)*sin(2*PI*$1*2.71*t))':s=48000:d=$SECONDS_LONG,pan=stereo|c0=$4*c0|c1=$5*c0"
}

ffmpeg -hide_banner -loglevel error -y -filter_complex "
$(chord 0 66 132 198 264 330)[c1];
$(chord 13.3333 110 165 220 264 330)[c2];
$(chord 26.6667 88 132 176 264 352)[c3];
$(bowl 264 20 3 0.9 0.7)[b1];
$(bowl 528 40 13 0.45 0.6)[b2];
$(bowl 396 40 33 0.6 0.4)[b3];
[c1][c2][c3][b1][b2][b3]amix=inputs=6:normalize=0,lowpass=f=2500,asplit[dry][send];
anoisesrc=d=6:c=white:r=48000:s=1[n1];anoisesrc=d=6:c=white:r=48000:s=2[n2];
[n1][n2]join=inputs=2:channel_layout=stereo,highpass=f=180,lowpass=f=3000,
aeval='val(ch)*exp(-1.2*t)*min(1,t/0.1)':c=same[room];
[send][room]afir=irnorm=2[wet];
[dry][wet]amix=inputs=2:weights='0.65 0.35':normalize=0,
atrim=0:$SECONDS_LONG,afade=t=in:d=3,loudnorm=I=-18:TP=-2:LRA=7,aresample=48000[out]" \
  -map "[out]" -c:a pcm_s16le "$OUT"
echo "$OUT"
