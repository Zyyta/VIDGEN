"""Test d'intégration manuel de la chaîne audio / sous-titres / assemblage.

    uv run python tests/integration_audio.py

Produit ``out/audio_test/`` : audio/, lipsync/, frames/ (fond uni), timeline.json,
subs.ass, mix.wav, final.mp4, check_*.png (images extraites) et affiche les mesures
(temps whisper par réplique, loudness intégrée de final.mp4).
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vidpipe import assemble as AS  # noqa: E402
from vidpipe import lipsync as L  # noqa: E402
from vidpipe import mix as M  # noqa: E402
from vidpipe import subs_ass as S  # noqa: E402
from vidpipe import tts as T  # noqa: E402
from vidpipe import words as W  # noqa: E402

OUT = ROOT / "out" / "audio_test"
FPS = 30
RES = (1080, 1920)

LINES = [
    {"actor": "bob", "text": "Sur Vénus, 1 jour dure 225 jours terrestres !",
     "say": "Sur Vénus, un jour dure deux cent vingt-cinq jours terrestres !",
     "emphasis": ["1 jour", "225"],
     "voice": {"engine": "piper", "model": "assets/voices/fr_FR-siwis-medium.onnx"}},
    {"actor": "rock", "text": "Attends, tu es vraiment sérieux avec cette histoire de planète ?",
     "say": "Attends, tu es vraiment sérieux avec cette histoire de planète ?",
     "emphasis": ["sérieux"],
     "voice": {"engine": "piper", "model": "assets/voices/fr_FR-upmc-medium.onnx", "speaker": 1,
               "length_scale": 0.9, "pitch_semitones": -3}},
]


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def t2f(t: float) -> int:
    return round(t * FPS) + 1


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    (OUT / "audio").mkdir(parents=True, exist_ok=True)
    (OUT / "lipsync").mkdir(exist_ok=True)

    # Ressources synthétiques (pas d'asset sous licence nécessaire) : « musique » et « whoosh »
    music = OUT / "music_test.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=f=220:d=4", "-f", "lavfi", "-i", "sine=f=277:d=4",
           "-f", "lavfi", "-i", "sine=f=330:d=4", "-filter_complex",
           "amix=inputs=3,volume=0.6,tremolo=f=2:d=0.5", str(music))
    whoosh = OUT / "whoosh_test.wav"
    ffmpeg("-f", "lavfi", "-i", "anoisesrc=d=0.5:c=pink:a=0.5", "-af",
           "afade=t=in:d=0.25,afade=t=out:st=0.25:d=0.25,highpass=f=300", str(whoosh))

    # 1) TTS + lip-sync + mots
    t = 0.4
    lines = []
    for i, spec in enumerate(LINES):
        wav = OUT / "audio" / f"line_{i:02d}.wav"
        t0 = time.perf_counter()
        dur = T.synthesize_line(spec["say"], spec["voice"], wav)
        t_tts = time.perf_counter() - t0
        cues = L.mouth_cues(wav, OUT / "lipsync" / f"line_{i:02d}.json", spec["say"])
        t0 = time.perf_counter()
        words = W.word_times(wav, spec["say"], spec["text"])
        t_w = time.perf_counter() - t0
        print(f"[ligne {i}] durée {dur:.2f} s | TTS {t_tts:.2f} s | whisper {t_w:.2f} s "
              f"(transcription {W.LAST_STATS.get('transcribe_s', 0):.2f} s, similarité "
              f"{W.LAST_STATS.get('match', 0):.2f}) | {len(cues)} cues")
        print("   ", " ".join(f"{w['text']}[{w['start']:.2f}-{w['end']:.2f}]" for w in words))
        lines.append({
            "index": i, "shot": "s1" if i == 0 else "s2", "actor": spec["actor"], "text": spec["text"],
            "say": spec["say"], "emotion": "neutral", "emphasis": spec["emphasis"], "wav": rel(wav),
            "start": round(t, 3), "end": round(t + dur, 3), "duration": round(dur, 3),
            "start_frame": t2f(t), "end_frame": t2f(t + dur), "mouth_cues": cues, "words": words,
        })
        t += dur + 0.35
    duration = round(t + 0.4, 3)
    total_frames = round(duration * FPS)
    cut = round(lines[1]["start"] - 0.15, 3)

    tl = {
        "video_id": "audio_test", "fps": FPS, "resolution": list(RES), "duration": duration,
        "total_frames": total_frames,
        "music": {"id": "test", "file": rel(music), "volume_db": -18, "duck": True},
        "captions": {"style": "tiktok_bold", "words_per_screen": 3},
        "shots": [
            {"id": "s1", "index": 0, "start": 0.0, "end": cut, "start_frame": 1, "end_frame": t2f(cut) - 1,
             "overlay": {"text": "1 JOUR > 1 AN ?!", "style": "hook"},
             "sfx": [{"id": "whoosh", "file": rel(whoosh), "time": 0.0},
                     {"id": "absent", "file": "assets/sfx/inexistant.wav", "time": 1.0}],
             "line_indices": [0]},
            {"id": "s2", "index": 1, "start": cut, "end": duration, "start_frame": t2f(cut),
             "end_frame": total_frames, "overlay": None,
             "sfx": [{"id": "whoosh", "file": rel(whoosh), "time": cut, "volume_db": -10}],
             "line_indices": [1]},
        ],
        "lines": lines,
    }
    (OUT / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")

    # 2) Images factices : deux fonds unis (un par plan)
    frames = OUT / "frames"
    frames.mkdir(exist_ok=True)
    for old in frames.glob("*.png"):
        old.unlink()
    n1 = t2f(cut) - 1
    ffmpeg("-f", "lavfi", "-i", f"color=c=0x3a7bd5:s={RES[0]}x{RES[1]}:r={FPS}", "-frames:v", str(n1),
           "-start_number", "1", str(frames / "%04d.png"))
    ffmpeg("-f", "lavfi", "-i", f"color=c=0xf5a65b:s={RES[0]}x{RES[1]}:r={FPS}",
           "-frames:v", str(total_frames - n1), "-start_number", str(n1 + 1), str(frames / "%04d.png"))

    # 3) Sous-titres, mix, assemblage
    S.write_ass(tl, OUT / "subs.ass")
    M.mix_audio(tl, OUT / "mix.wav")
    t0 = time.perf_counter()
    AS.assemble(OUT, FPS, OUT / "final.mp4")
    print(f"assemblage : {time.perf_counter() - t0:.1f} s, {AS.probe(OUT / 'final.mp4')}")

    # 4) Contrôles : 2 images pendant un mot actif, loudness
    w0 = lines[0]["words"][5]          # « 225 »
    w1 = lines[1]["words"][4]          # « sérieux »
    for name, line, w in (("check_1.png", lines[0], w0), ("check_2.png", lines[1], w1)):
        ts = line["start"] + (w["start"] + w["end"]) / 2
        ffmpeg("-ss", f"{ts:.3f}", "-i", str(OUT / "final.mp4"), "-frames:v", "1", str(OUT / name))
        print(f"{name} : t = {ts:.2f} s, mot actif « {w['text']} »")
    res = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(OUT / "final.mp4"),
                          "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    summary = res.stderr[res.stderr.rfind("Summary:"):]
    i_lufs = re.search(r"I:\s+(-?[\d.]+) LUFS", summary)
    peak = re.search(r"Peak:\s+(-?[\d.]+) dBFS", summary)
    print(f"Loudness intégrée : {i_lufs.group(1) if i_lufs else '?'} LUFS ; true peak : "
          f"{peak.group(1) if peak else '?'} dBTP")


if __name__ == "__main__":
    main()
