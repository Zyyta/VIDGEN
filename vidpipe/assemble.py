"""Encodage final : images PNG + mix.wav + sous-titres ASS → MP4 H.264/AAC.

ffmpeg est lancé avec ``cwd=video_dir`` : les chemins passés au filtre ``ass``
(``subs.ass`` et ``fontsdir``) sont RELATIFS et en ``/``, ce qui évite l'échappement
des « C: » et des antislashs Windows dans la syntaxe des filtres.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

_LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
SUBS_NAME = "subs.ass"
MIX_NAME = "mix.wav"
_FILTER_SPECIAL = set("\\':,;[]=")


def resolve(path: str | Path) -> Path:
    """Chemin relatif → relatif à la racine du projet (convention CONTRACTS.md)."""
    p = Path(path)
    return (p if p.is_absolute() else ROOT / p).resolve()


def relative_fontsdir(fonts_dir: Path, video_dir: Path) -> str | None:
    """``fonts_dir`` relatif à ``video_dir`` avec des ``/`` ; None si impossible
    (autre lecteur) ou si le chemin contient des caractères spéciaux pour les filtres."""
    try:
        rel = os.path.relpath(fonts_dir, video_dir).replace("\\", "/")
    except ValueError:
        return None
    if any(c in _FILTER_SPECIAL for c in rel):
        return None
    return rel


def scale_filter(timeline: dict) -> str:
    w, h = timeline["resolution"]
    return f"scale={w}:{h}:flags=lanczos"


def transition_filters(timeline: dict) -> list[str]:
    """Filtres vidéo des transitions, appliqués AVANT les sous-titres (qui restent nets).
    whip : flou horizontal de part et d'autre de la coupe (le balayage est fait par Blender) ;
    fade : fondu au noir puis ouverture, 0,2 s de chaque côté."""
    fps = float(timeline.get("fps", 30))
    out: list[str] = []
    for shot in (timeline.get("shots") or [])[1:]:
        t = (int(shot["start_frame"]) - 1) / fps      # instant exact de la coupe
        half = 0.5 / fps                              # évite les égalités de flottants
        if shot.get("transition") == "whip":
            a, b = t - 3 / fps - half, t + 4 / fps - half
            out.append(f"gblur=sigma=45:sigmaV=0.5:steps=2:enable='between(t,{a:.4f},{b:.4f})'")
        elif shot.get("transition") == "fade":
            d = 0.2
            out.append(f"fade=t=out:st={t - d:.4f}:d={d}:enable='between(t,{t - d - half:.4f},{t - half:.4f})'")
            out.append(f"fade=t=in:st={t:.4f}:d={d}:enable='between(t,{t - half:.4f},{t + d + half:.4f})'")
    return out


def make_thumbnail(video: Path, out_jpg: Path, at: float) -> None:
    """Miniature : image de la vidéo finale (accroche visible) à l'instant ``at``."""
    res = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", str(video),
                          "-frames:v", "1", "-q:v", "2", str(out_jpg)], capture_output=True, text=True)
    if res.returncode != 0 or not out_jpg.exists():
        raise RuntimeError(f"Miniature impossible : {res.stderr[-400:]}")


def build_ffmpeg_cmd(fps: int, frames_pattern: str, out_mp4: Path,
                     subs: str | None, fontsdir: str | None, audio: str | None,
                     extra_vf: list[str] | None = None, exact: bool = False) -> list[str]:
    """Ligne de commande ffmpeg (fonction pure, chemins déjà calculés).
    ``exact`` : le son est complété par du silence, sinon -shortest retire parfois la dernière image."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostats", "-y",
           "-framerate", str(fps), "-start_number", "1", "-i", frames_pattern]
    if audio:
        cmd += ["-i", audio]
    vf = list(extra_vf or [])
    if subs:
        vf.append(f"ass={subs}" + (f":fontsdir={fontsdir}" if fontsdir else ""))
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-c:v", "libx264", "-crf", "18", "-preset", "slow", "-pix_fmt", "yuv420p", "-r", str(fps)]
    if audio and exact:
        cmd += ["-af", "apad"]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-movflags", "+faststart", str(out_mp4)]
    return cmd


def probe(path: Path) -> dict:
    """Résolution et durée d'une vidéo (ffprobe)."""
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe a échoué sur {path} : {res.stderr[-600:]}")
    data = json.loads(res.stdout)
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if v is None:
        raise RuntimeError(f"Aucun flux vidéo dans {path}")
    return {
        "width": int(v["width"]),
        "height": int(v["height"]),
        "duration": float(data["format"].get("duration", 0.0)),
        "has_audio": a is not None,
    }


def assemble(video_dir: Path, fps: int, out_mp4: Path, frames_pattern: str = "frames/%04d.png",
             fonts_dir: Path = Path("assets/fonts"), exact: bool = False) -> None:
    """Encode ``video_dir/frames`` + ``mix.wav`` + ``subs.ass`` dans ``out_mp4``."""
    video_dir = resolve(video_dir)
    out_mp4 = resolve(out_mp4)            # hors du filtre : un chemin absolu ne pose pas problème
    fonts_dir = resolve(fonts_dir)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    first = video_dir / (frames_pattern % 1)
    if not first.exists():
        raise FileNotFoundError(f"Première image introuvable : {first}")
    n_frames = sum(1 for _ in first.parent.glob("*" + first.suffix))

    subs = SUBS_NAME if (video_dir / SUBS_NAME).exists() else None
    if subs is None:
        _LOG.warning("%s absent : vidéo sans sous-titres", video_dir / SUBS_NAME)
    audio = MIX_NAME if (video_dir / MIX_NAME).exists() else None
    if audio is None:
        _LOG.warning("%s absent : vidéo muette", video_dir / MIX_NAME)

    fontsdir = None
    if subs:
        if not fonts_dir.is_dir():
            _LOG.warning("Dossier de polices introuvable : %s (polices système)", fonts_dir)
        else:
            fontsdir = relative_fontsdir(fonts_dir, video_dir)
            if fontsdir is None:                 # autre lecteur : copie locale
                local = video_dir / "_fonts"
                shutil.copytree(fonts_dir, local, dirs_exist_ok=True)
                fontsdir = "_fonts"

    tl_path = video_dir / "timeline.json"
    tl = json.loads(tl_path.read_text(encoding="utf-8")) if tl_path.exists() else None
    extra = transition_filters(tl) if tl else []
    from PIL import Image
    with Image.open(first) as im:
        w, h = im.size
    if tl and w > tl["resolution"][0]:           # images calculées en plus grand : réduction = lissage
        extra.insert(0, scale_filter(tl))
        w, h = tl["resolution"]
    cmd = build_ffmpeg_cmd(fps, frames_pattern, out_mp4, subs, fontsdir, audio, extra, exact)
    _LOG.info("ffmpeg (cwd=%s) : %s", video_dir, " ".join(cmd))
    res = subprocess.run(cmd, cwd=video_dir, capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if res.returncode != 0 or not out_mp4.exists():
        tail = "\n".join(res.stderr.strip().splitlines()[-25:])
        raise RuntimeError(f"Échec de l'encodage ffmpeg (code {res.returncode}) :\n{tail}")

    # Vérification
    info = probe(out_mp4)
    if (info["width"], info["height"]) != (w, h):
        raise RuntimeError(f"Résolution inattendue {info['width']}×{info['height']} (attendu {w}×{h})")
    expected = n_frames / fps
    if info["duration"] <= 0 or info["duration"] > expected + 0.5:
        raise RuntimeError(f"Durée inattendue {info['duration']:.2f} s (≈ {expected:.2f} s attendues)")
    if audio and not info["has_audio"]:
        raise RuntimeError(f"Pas de flux audio dans {out_mp4}")
    _LOG.info("Vidéo OK : %s (%d×%d, %.2f s)", out_mp4, w, h, info["duration"])
