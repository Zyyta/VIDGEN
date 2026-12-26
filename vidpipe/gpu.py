"""Verrou de la carte graphique : un seul travail lourd à la fois (ComfyUI, voix Qwen, Blender).

    uv run python -m vidpipe.gpu                                   # qui utilise la carte ?
    uv run python -m vidpipe.gpu --nom voix -- commande arguments  # attend la carte, lance, puis la rend

Windows libère le verrou quand le programme qui le tient meurt : un plantage ne bloque donc rien.
Le verrou est réentrant pour les programmes lancés sous lui (variable VIDPIPE_GPU_TENU).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from .catalog import ROOT

VERROU = ROOT / "out" / "gpu.lock"
TENU = "VIDPIPE_GPU_TENU"


class CarteOccupee(RuntimeError):
    """La carte n'a pas été libérée dans le temps donné."""


def _verrouiller(fd: int) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt
            os.lseek(fd, 1000, os.SEEK_SET)            # octet hors du contenu : la note reste lisible
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _note(chemin: Path) -> str:
    try:
        d = json.loads(chemin.read_bytes()[:900].decode("utf-8", "replace").strip() or "{}")
        return f"{d['nom']} (PID {d['pid']}, depuis {d['heure']})"
    except (OSError, ValueError, KeyError):
        return "un autre programme"


@contextmanager
def carte(nom: str, attente: float = 0, chemin: Path | None = None, pause: float = 2.0):
    """Tient la carte le temps du bloc. ``attente`` : secondes à patienter si elle est prise."""
    if os.environ.get(TENU):
        yield
        return
    chemin = Path(chemin or VERROU)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(chemin, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
    try:
        fin, annonce = time.monotonic() + attente, False
        while not _verrouiller(fd):
            if time.monotonic() >= fin:
                raise CarteOccupee(f"carte graphique déjà prise par {_note(chemin)}")
            if not annonce:
                print(f"[gpu] {nom} attend : carte prise par {_note(chemin)}", flush=True)
                annonce = True
            time.sleep(pause)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, json.dumps({"nom": nom[:200], "pid": os.getpid(), "heure": time.strftime("%H:%M:%S")}).encode().ljust(900))
        os.environ[TENU] = nom
        try:
            yield
        finally:
            os.environ.pop(TENU, None)
    finally:
        os.close(fd)                                   # rend aussi le verrou


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Un seul travail à la fois sur la carte graphique")
    ap.add_argument("--nom", default="travail")
    ap.add_argument("--attente", type=float, default=3600, help="secondes d'attente si la carte est prise")
    ap.add_argument("commande", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd = a.commande[1:] if a.commande[:1] == ["--"] else a.commande
    try:
        if not cmd:
            with carte("contrôle"):
                print("carte libre (aucun travail vidpipe)")
            subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu", "--format=csv,noheader"])
            return 0
        with carte(a.nom, a.attente):
            return subprocess.run(cmd).returncode
    except CarteOccupee as e:
        print(f"[gpu] {e}", flush=True)
        return 75


if __name__ == "__main__":
    sys.exit(main())
