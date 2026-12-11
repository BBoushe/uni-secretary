#!/bin/bash
# cut.sh <in.mp4> <out.gif> <extra-filter or null> <start:end:speed>...: joins the segments, each sped up by its factor, into a GIF
in=$1; out=$2; extra=$3; shift 3
fc=""; labels=""; i=0
for seg in "$@"; do
  IFS=: read a b sp <<< "$seg"
  fc+="[0:v]trim=start=$a:end=$b,setpts=(PTS-STARTPTS)/$sp[s$i];"; labels+="[s$i]"; i=$((i+1))
done
fc+="${labels}concat=n=$i:v=1:a=0,$extra,fps=10,scale=1120:-1:flags=lanczos,split[x][y];[x]palettegen=max_colors=96:stats_mode=diff[p];[y][p]paletteuse=dither=none:diff_mode=rectangle"
ffmpeg -v error -y -i "$in" -filter_complex "$fc" -loop 0 "$out"
