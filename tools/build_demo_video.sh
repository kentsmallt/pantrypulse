#!/usr/bin/env bash
# Builds media/demo-1080p.mp4 (60 s, 1920x1080 H.264 + AAC, ~-15 LUFS) from the captured screenshots.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
M="$ROOT/media"; W="$M/video"
FONT=$(fc-match -f '%{file}' 'DejaVu Sans:bold')
FONT_REG=$(fc-match -f '%{file}' 'DejaVu Sans')

# 60 s gentle original music bed (soft chord progression), mastered to about -15 LUFS.
ffmpeg -y -v error -f lavfi -i "aevalsrc=
0.10*sin(2*PI*196.00*t)*(0.6+0.4*sin(2*PI*0.20*t))+
0.08*sin(2*PI*246.94*t)*(0.6+0.4*sin(2*PI*0.17*t+1))+
0.08*sin(2*PI*293.66*t)*(0.6+0.4*sin(2*PI*0.13*t+2))+
0.05*sin(2*PI*392.00*t)*(0.5+0.5*sin(2*PI*0.25*t))+
0.03*sin(2*PI*587.33*t)*(0.5+0.5*sin(2*PI*0.5*t))
:s=48000:d=60" -af "lowpass=f=2200,aecho=0.8:0.6:60:0.25,afade=t=in:st=0:d=2,afade=t=out:st=57:d=3,loudnorm=I=-15:TP=-2.0:LRA=7" -ac 2 -c:a pcm_s16le "$W/bed.wav"

seg() {
  local img="$1" title="$2" sub="$3" out="$4"
  printf '%s' "$title" > "$W/t.txt"; printf '%s' "$sub" > "$W/s.txt"
  ffmpeg -y -v error -loop 1 -i "$img" -t 12 \
    -vf "scale=1920:1080,drawbox=x=0:y=948:w=1920:h=132:color=0x143d27@0.92:t=fill,drawbox=x=0:y=948:w=1920:h=3:color=0x86efac@0.95:t=fill,drawtext=fontfile=${FONT}:expansion=none:textfile=${W}/t.txt:fontcolor=white:fontsize=34:x=48:y=968,drawtext=fontfile=${FONT_REG}:expansion=none:textfile=${W}/s.txt:fontcolor=0xd1fae5:fontsize=23:x=48:y=1018,fade=t=in:st=0:d=0.5,fade=t=out:st=11.5:d=0.5" \
    -r 30 -c:v libx264 -pix_fmt yuv420p -preset medium -crf 19 "$out"
}

seg "$M/01-shift-board.png" "1/5  PantryPulse - daily surplus rescue board for food bank coordinators" "Urgent cold-chain pickups ranked first; plain-language action cards and volunteer driver SMS, no spreadsheets" "$W/seg1.mp4"
seg "$M/02-log-surplus-matched.png" "2/5  Log a grocery surplus call-in, get an instant pantry match" "160 kg chilled spinach: matched to Wanhua Community Kitchen 2.74 km away, 3 h cold-chain window" "$W/seg2.mp4"
seg "$M/03-dispatch-updated.png" "3/5  One-click dispatch and stockout radar" "Dispatch updates KPIs; radar flags pantries under 1.2 days of supply or with a 7-day demand surge" "$W/seg3.mp4"
seg "$M/04-rescue-map.png" "4/5  Taipei-area rescue map" "Donors, pantries colored by stockout risk, and open rescue routes with urgent cold-chain legs dashed" "$W/seg4.mp4"
seg "$M/05-quality-inspector.png" "5/5  ClickHouse + AWS + Langfuse quality inspector" "MergeTree SQL, Bedrock-ready copilot, Langfuse-style traces and 4 evaluators that catch hallucinations and unsafe drafts" "$W/seg5.mp4"

for i in 1 2 3 4 5; do echo "file '$W/seg$i.mp4'"; done > "$W/concat.txt"
ffmpeg -y -v error -f concat -safe 0 -i "$W/concat.txt" -i "$W/bed.wav" -c:v copy -c:a aac -b:a 192k -ar 48000 -movflags +faststart -shortest "$M/demo-1080p.mp4"
ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_name,width,height,r_frame_rate,sample_rate,channels -of default=noprint_wrappers=1 "$M/demo-1080p.mp4"
ffmpeg -hide_banner -nostats -i "$M/demo-1080p.mp4" -af ebur128=peak=true -f null - 2>&1 | rg -A 12 'Summary' | rg 'I:|Peak:'
