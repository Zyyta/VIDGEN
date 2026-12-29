"""Verrou de la carte graphique : un seul travail lourd à la fois (ComfyUI, voix Qwen, Blender).

    uv run python -m vidpipe.gpu                                   # qui utilise la carte ?
    uv run python -m vidpipe.gpu --nom voix -- commande arguments  # attend la carte, lance, puis la rend

Windows libère le verrou quand le programme qui le tient meurt : un plantage ne bloque donc rien.
ComfyUI, lui, survit au programme qui l'a lancé : qui prend la carte arrête d'abord celui qu'un film tué a laissé (voir arreter_orphelin).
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
COMFY = ROOT / "tools" / "comfy"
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


# --- ComfyUI lancé par le moteur ia : une marque à côté du verrou dit que c'est à nous de l'arrêter ---
def marque(verrou: Path | None = None) -> Path:
    return Path(verrou or VERROU).with_name("_ia_comfy.json")


def pid_comfy() -> str:
    """PID écrit par start.ps1, ou « » si aucun."""
    try:
        return (COMFY / "comfy.pid").read_text(encoding="utf-8-sig").strip()
    except OSError:
        return ""


def comfy_a_nous(verrou: Path | None = None) -> bool:
    """Vrai si le ComfyUI de comfy.pid porte notre marque. Celui d'un autre programme a un autre PID : il n'est jamais à nous."""
    try:
        m = json.loads(marque(verrou).read_text(encoding="utf-8"))
        ecrit = (COMFY / "comfy.pid").stat().st_mtime
    except (OSError, ValueError):
        return False
    if m.get("pid"):
        return m["pid"] == pid_comfy()
    return 0 <= ecrit - m.get("debut", 0) + 2 < 60           # tué pendant le démarrage : start.ps1 écrit le PID dans les premières secondes


def commande_script(script: str) -> list[str]:
    """Ligne de commande de start.ps1 ou stop.ps1 ; sous Linux (Kaggle), leur jumeau .sh, qui tient le même contrat."""
    if sys.platform != "win32":
        return ["bash", str(COMFY / script.replace(".ps1", ".sh"))]
    return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(COMFY / script)]


def script_comfy(script: str) -> tuple[int, str]:
    """Lance un script de tools/comfy. Sortie dans un fichier : ComfyUI hériterait d'un tuyau, et le lire bloquerait pour toujours."""
    journal = marque().with_name("_ia_comfy.log")
    journal.parent.mkdir(parents=True, exist_ok=True)
    with open(journal, "wb") as f:
        try:
            code = subprocess.run(commande_script(script), stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, timeout=300).returncode
        except subprocess.TimeoutExpired:
            code = 1
    return code, journal.read_text(encoding="utf-8", errors="replace").strip()


def arreter_orphelin(verrou: Path | None = None) -> None:
    """À appeler en tenant la carte : si un film tué a laissé son ComfyUI, l'arrêter (stop.ps1 revérifie que le PID est bien un ComfyUI)."""
    if comfy_a_nous(verrou):
        print("[gpu] un film interrompu a laissé son ComfyUI allumé : arrêt", flush=True)
        code, texte = script_comfy("stop.ps1")
        if code:
            raise CarteOccupee(f"un ancien ComfyUI occupe encore la carte et refuse de s'arrêter : {texte}")
    marque(verrou).unlink(missing_ok=True)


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
        arreter_orphelin(chemin)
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
