"""Refait le son d'une vidéo terminée sans recalculer d'image : uv run python tools/remix.py foret escargot

Reconstruit mix.wav depuis out/<video>/timeline.json, puis remplace la piste audio de final.mp4 en recopiant
l'image telle quelle. L'ancienne vidéo reste dans final_avant_remix.mp4 (jamais écrasée). Tout est vérifié
sur un fichier provisoire : au moindre écart d'image ou de durée, final.mp4 n'est pas touché.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vidpipe.assemble import probe  # noqa: E402
from vidpipe.mix import mix_audio  # noqa: E402


def ff(*args: str) -> str:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(r.stderr[-600:])
    return r.stdout.strip()


def video_hash(mp4: Path) -> str:
    return ff("-i", str(mp4), "-map", "0:v:0", "-c", "copy", "-f", "md5", "-")


def remix(d: Path) -> None:
    tl = json.loads((d / "timeline.json").read_text(encoding="utf-8"))
    missing = [L["wav"] for L in tl["lines"] if not (ROOT / L["wav"]).exists()]
    if missing:
        raise RuntimeError(f"voix absentes : {missing}")
    final, wav, new, old = d / "final.mp4", d / "mix_remix.wav", d / "final_remix.tmp.mp4", d / "final_avant_remix.mp4"
    before = probe(final)
    if abs(before["duration"] - tl["duration"]) > 0.15:
        raise RuntimeError(f"timeline.json ({tl['duration']:.2f} s) ne correspond plus à final.mp4 ({before['duration']:.2f} s)")
    try:
        mix_audio(tl, wav)
        ff("-y", "-i", str(final), "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(new))
        after = probe(new)
        if video_hash(new) != video_hash(final) or abs(after["duration"] - before["duration"]) > 0.1 or not after["has_audio"]:
            raise RuntimeError("la vidéo remixée diffère de l'originale : final.mp4 conservé")
        if not old.exists():
            final.rename(old)
        new.replace(final)
        wav.replace(d / "mix.wav")
    finally:
        new.unlink(missing_ok=True)
        wav.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    bad = 0
    for name in sys.argv[1:]:
        try:
            remix(ROOT / "out" / name)
            print(f"[remix] {name} OK")
        except (RuntimeError, OSError, ValueError, KeyError) as e:
            bad += 1
            print(f"[remix] {name} ECHEC : {e}")
    sys.exit(bool(bad or not sys.argv[1:]))
