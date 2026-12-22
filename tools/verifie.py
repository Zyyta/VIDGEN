"""Contrôle d'une vidéo finie : durée, image, volume, silences, planche-contact (une image par seconde)."""
import json, re, subprocess, sys
from pathlib import Path
from PIL import Image
d = Path("out") / sys.argv[1]; mp4 = d / "final.mp4"; run = lambda c: subprocess.run(c, capture_output=True, text=True, encoding="utf-8", errors="replace")
i = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4)]).stdout); v = next(s for s in i["streams"] if s["codec_type"] == "video")
e = run(["ffmpeg", "-hide_banner", "-i", str(mp4), "-af", "ebur128=peak=true,silencedetect=n=-45dB:d=1", "-vf", "blackdetect=d=0.2", "-f", "null", "-"]).stderr
print(sys.argv[1], v["width"], v["height"], v["r_frame_rate"], v["nb_frames"], "images", i["format"]["duration"], "s", round(int(i["format"]["size"]) / 1e6, 1), "Mo", re.findall(r"I:\s+(-[\d.]+)", e)[-1], "LUFS", "crête", re.findall(r"Peak:\s+(-?[\d.]+)", e)[-1], "silences", len(re.findall("silence_start", e)), "noirs", re.findall(r"black_start:\S+", e))
run(["ffmpeg", "-y", "-i", str(mp4), "-vf", "fps=1,scale=216:-1,tile=12x7", "-frames:v", "1", "-q:v", "3", str(d / "planche.jpg")])
