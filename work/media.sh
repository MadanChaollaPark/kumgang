#!/bin/bash
# download -> audio -> frames (every 3s) -> transcribe (sequential, nice, after garamjigi transcription finishes)
cd /workspace/kumgang/sources/videos
nice -n 10 /workspace/venv/bin/yt-dlp --js-runtimes node -f "bv*[height<=1080]+ba/b" --merge-output-format mp4 --write-info-json --write-auto-subs --write-subs --sub-langs "ko.*" -o "%(title).40s__%(id)s.%(ext)s" -a kumgang_ids.txt > ../../work/ytdlp.log 2>&1
cd /workspace/kumgang/work
for v in ../sources/videos/*.mp4; do id=$(basename "$v" .mp4); id=${id##*__}; n=$(basename "$v" | cut -c1-2)
  nice -n 10 ffmpeg -nostdin -y -loglevel error -i "$v" -ac 1 -ar 16000 audio/${n}_$id.wav
  mkdir -p frames/${n}_$id; nice -n 10 ffmpeg -nostdin -y -loglevel error -i "$v" -vf fps=1/3 -q:v 3 frames/${n}_$id/f_%05d.jpg
done
echo MEDIA_DONE
while pgrep -f "garamjigi.*transcribe|transcribe.py (large-v3|medium) audio/" >/dev/null; do sleep 30; done
nice -n 10 /workspace/venv/bin/python transcribe.py large-v3 $(ls audio/*.wav) 
echo TRANSCRIBE_DONE
