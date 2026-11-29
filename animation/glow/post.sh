#!/usr/bin/env bash
# Finishing: bloom + vignette + fades + end title, upscale to 1080p, mux audio.
# usage: post.sh frames_dir audio.wav out.mp4
set -euo pipefail
FR="$1"; WAV="$2"; OUT="$3"
FONT=/usr/share/fonts/opentype/inter/InterDisplay-SemiBold.otf
[ -f "$FONT" ] || FONT=$(fc-list : file | grep -i -m1 "Inter" | cut -d: -f1)
ffmpeg -y -framerate 24 -start_number 0 -i "$FR/f%04d.png" -i "$WAV" -filter_complex "
[0:v]scale=1920:1080:flags=lanczos,format=gbrp,split=2[base][b];
[b]curves=all='0/0 0.6/0 1/1',gblur=sigma=22,split=2[b1][b2];
[b2]gblur=sigma=60[b3];
[b1][b3]blend=all_mode=screen[bloom];
[base][bloom]blend=all_mode=screen:all_opacity=0.55,
vignette=angle=PI/5:mode=forward,
eq=saturation=1.08:contrast=1.03,
fade=t=in:st=0:d=1.2,
fade=t=out:st=56.6:d=1.6,
drawtext=fontfile=$FONT:text='glow':fontsize=150:fontcolor=0xffe7a0:x=(w-tw)/2:y=(h-th)/2-30:alpha='if(lt(t,57.4),0,if(lt(t,58.4),(t-57.4),1))',
drawtext=fontfile=$FONT:text='a short film':fontsize=38:fontcolor=0xcfd8f0:x=(w-tw)/2:y=(h/2)+90:alpha='if(lt(t,57.9),0,if(lt(t,58.8),(t-57.9)/0.9,1))',
format=yuv420p[v]" -map "[v]" -map 1:a -c:v libx264 -preset slow -crf 17 -tune animation -c:a aac -b:a 256k -shortest -movflags +faststart "$OUT"
