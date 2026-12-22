"""Lancement de Blender en sous-processus (mode -b) pour construire la scène et rendre les images."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from .catalog import ROOT

BLENDER = ROOT / "tools" / "blender" / "blender.exe"
BUILD_SCRIPT = ROOT / "blender" / "build_scene.py"
GPU_GUARD = ROOT / "blender" / "gpu_guard.py"   # refuse tout rendu hors carte NVIDIA


LOCK = ROOT / "out" / "blender.lock"


def _is_blender(pid: int) -> bool:
    """Vrai si ``pid`` est un Blender encore vivant (un numéro peut être réattribué à un autre programme)."""
    if sys.platform != "win32":
        return Path(f"/proc/{pid}/comm").exists() and "blender" in Path(f"/proc/{pid}/comm").read_text()
    res = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace")
    return "blender" in res.stdout.lower()


@contextmanager
def blender_lock(path: Path | None = None):
    """Un seul Blender à la fois (6 Go de VRAM). Donne une fonction à appeler avec le PID du Blender lancé.

    Windows libère le verrou quand le processus qui le tient meurt : un plantage ne bloque donc rien. Un Blender
    orphelin (console fermée pendant un rendu) reste repéré grâce à son PID, noté dans le fichier."""
    path = Path(path or LOCK)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
    try:
        try:
            if sys.platform == "win32":
                import msvcrt
                os.lseek(fd, 1000, os.SEEK_SET)            # octet hors du contenu : le PID reste lisible
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("un autre rendu est déjà en cours : attendre qu'il finisse (un seul Blender à la fois)") from None

        def note(pid: int | str) -> None:
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, f"{pid:<20}".encode())
        os.lseek(fd, 0, os.SEEK_SET)
        old = os.read(fd, 20).decode(errors="replace").strip()
        if old.isdigit() and _is_blender(int(old)):
            raise RuntimeError(f"un Blender d'un rendu interrompu tourne encore (PID {old}) : le fermer dans le Gestionnaire des tâches, puis relancer")
        yield note
        note("")
    finally:
        os.close(fd)                                       # libère aussi le verrou


def _prepare_frames_dir(timeline_json: Path, frames_dir: Path, preview: bool) -> None:
    """Le rendu ne réécrit pas les images existantes (reprise après plantage). Si la timeline
    a changé, on vide donc le dossier pour ne pas mélanger d'anciennes images."""
    digest = hashlib.sha1(timeline_json.read_bytes() + BUILD_SCRIPT.read_bytes()
                          + b"".join(p.read_bytes() for p in sorted((ROOT / "assets" / "faces").glob("*.png")))
                          + (b"preview" if preview else b"final")).hexdigest()
    marker = frames_dir / ".timeline_hash"
    if frames_dir.exists() and next(frames_dir.glob("*.jpg"), None):
        raise RuntimeError(f"{frames_dir} contient des images du moteur film : rien n'a été effacé. Utiliser vidpipe.film.")
    if frames_dir.exists() and (not marker.exists() or marker.read_text() != digest):
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    marker.write_text(digest)


def is_complete_png(path: Path) -> bool:
    """Vrai si le PNG est entier (se termine par le bloc IEND)."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        if f.tell() < 100:
            return False
        f.seek(-12, 2)
        return f.read()[4:8] == b"IEND"


def purge_broken_frames(frames_dir: Path) -> int:
    """Supprime les images vides ou tronquées d'un rendu interrompu. Blender crée un fichier vide
    (placeholder) avant chaque image et saute les fichiers existants : sans ce nettoyage, l'image
    interrompue ne serait jamais refaite."""
    bad = [p for p in frames_dir.glob("*.png") if not is_complete_png(p)]
    for p in bad:
        p.unlink()
    return len(bad)


def watch(timeline_json: Path, mix_wav: Path, blend: Path, capture: Path | None = None) -> subprocess.Popen:
    """Construit la scène, puis l'ouvre dans l'interface de Blender et la joue avec le son.
    Ne bloque pas : la fenêtre reste ouverte jusqu'à ce que l'utilisateur la ferme."""
    blend = Path(blend).resolve()
    tmp = blend.parent / "frames_watch"
    subprocess.run([str(BLENDER), "-b", "--factory-startup", "--python-exit-code", "1", "-P", str(BUILD_SCRIPT), "--",
                    "--timeline", str(Path(timeline_json).resolve()), "--out", str(tmp),
                    "--no-render", "--save-blend", str(blend)], check=True, capture_output=True)
    shutil.rmtree(tmp, ignore_errors=True)
    cmd = [str(BLENDER), "--factory-startup", str(blend), "-P", str(ROOT / "blender" / "watch.py"), "--",
           str(Path(mix_wav).resolve())] + ([str(Path(capture).resolve())] if capture else [])
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def render(timeline_json: Path, frames_dir: Path, preview: bool = False,
           frames: tuple[int, int] | None = None, save_blend: Path | None = None, live: bool = False) -> None:
    if not BLENDER.exists():
        raise FileNotFoundError(f"Blender introuvable : {BLENDER}")
    timeline_json = Path(timeline_json).resolve()
    frames_dir = Path(frames_dir).resolve()
    _prepare_frames_dir(timeline_json, frames_dir, preview)
    if n_bad := purge_broken_frames(frames_dir):
        print(f"[render] reprise : {n_bad} image(s) incomplète(s) supprimée(s)")
    # live : vraie fenêtre Blender (pas de -b), les images s'affichent au fur et à mesure
    mode = ["--window-geometry", "80", "60", "1100", "900"] if live else ["-b"]
    cmd = [str(BLENDER), *mode, "--factory-startup", "--python-exit-code", "1",
           "-P", str(GPU_GUARD), "-P", str(BUILD_SCRIPT), "--",
           "--timeline", str(timeline_json), "--out", str(frames_dir)]
    if preview:
        cmd.append("--preview")
    if live:
        cmd.append("--live")
    if frames:
        cmd += ["--frames", str(frames[0]), str(frames[1])]
    if save_blend:
        cmd += ["--save-blend", str(Path(save_blend).resolve())]
    t0 = time.time()
    tail: list[str] = []
    with blender_lock() as note:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace")
        note(proc.pid)
        assert proc.stdout
        for line in proc.stdout:
            line = line.rstrip()
            tail = (tail + [line])[-40:]
            # n'affiche que nos messages et la progression du rendu
            if line.startswith("[build_scene] image ") and int(line.split()[2]) % 60:
                continue                      # une ligne de progression toutes les 60 images
            if line.startswith("[build_scene]") or "Error" in line or "Traceback" in line:
                print("   ", line, flush=True)
        proc.wait()
    if proc.returncode != 0:
        print("\n".join(tail), file=sys.stderr)
        raise RuntimeError(f"Blender a échoué (code {proc.returncode})")
    n = len(list(frames_dir.glob("*.png")))
    if not frames:
        total = json.loads(timeline_json.read_text(encoding="utf-8"))["total_frames"]
        missing = [i for i in range(1, total + 1) if not (frames_dir / f"{i:04d}.png").exists()]
        if missing or purge_broken_frames(frames_dir):
            raise RuntimeError(f"rendu incomplet ({len(missing)} images manquantes) : relancer la commande")
    print(f"[render] {n} images en {time.time() - t0:.0f} s → {frames_dir}")
