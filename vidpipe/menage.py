"""Ménage : une fois la vidéo finale vérifiée, supprime ce qui n'a servi qu'à la fabriquer.

    uv run python -m vidpipe.menage                       # simulation : montre ce qui partirait
    uv run python -m vidpipe.menage --supprimer           # supprime vraiment
    uv run python -m vidpipe.menage honte --supprimer     # une seule vidéo

`vidpipe.film` et `vidpipe.run` l'appellent à la fin d'un rendu complet (sauf avec --garder).
Gardé : final.mp4, miniature.jpg (et leurs versions _2d et _ia) et credits.txt, dont publier.py a besoin.
Style ia : ce module n'efface jamais rien de lui (ia/, choix.json, tout ce qui porte _ia). Dès qu'une version ia existe, les voix, le son et
la timeline restent aussi : ses prises en dépendent, et elles coûtent des heures de calcul. Les supprimer se fait à la main.
Supprimé : tout le reste du dossier (images, voix, son, sous-titres, timeline, contrôles, extraits) et les prises de voix de cette vidéo dans out/_voix.
Sans vidéo finale lisible, complète et plus récente que les images, rien n'est supprimé.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .catalog import ROOT

FINAUX = re.compile(r"(final(_2d|_ia)?\.mp4|miniature(_2d|_ia)?\.jpg|credits\.txt)")
IA = re.compile(r"ia|choix\.json|.*_ia(?![a-z0-9]).*", re.I)      # ia/, frames_ia, frames_ia_ancien_…, final_ia.mp4, controle_ia.jpg…
COMMUNS = {"audio", "lipsync", "timeline.json", "subs.ass", "mix.wav"}      # partagés par la 2D et la 3D
MARGE = 2                          # -shortest retire parfois la dernière image


def lire(mp4: Path) -> tuple[int, bool]:
    """(nombre d'images, présence du son) ; (0, False) si la vidéo est absente ou illisible."""
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,nb_read_packets", "-of", "json", str(mp4)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        return 0, False
    n = {s["codec_type"]: int(s.get("nb_read_packets") or 0) for s in json.loads(r.stdout).get("streams", [])}
    return n.get("video", 0), n.get("audio", 0) > 0


def images(dossier: Path) -> list[Path]:
    return [p for p in dossier.glob("[0-9]*.*") if p.suffix in (".jpg", ".png")] if dossier.is_dir() else []


def total_prevu(d: Path) -> int:
    try:
        return int(json.loads((d / "timeline.json").read_text(encoding="utf-8"))["total_frames"])
    except (OSError, ValueError, KeyError):
        return 0


def verifier(mp4: Path, im: list[Path], attendu: int) -> str | None:
    """None si la vidéo remplace bien ses images, sinon la raison de tout garder."""
    n, son = lire(mp4)
    if not n:
        return f"{mp4.name} absente ou illisible"
    if not son:
        return f"{mp4.name} n'a pas de son"
    if abs(n - attendu) > MARGE:
        return f"{mp4.name} a {n} images au lieu de {attendu}"
    if im and max(p.stat().st_mtime for p in im) > mp4.stat().st_mtime:
        return f"des images sont plus récentes que {mp4.name}"
    return None


def version_ia(d: Path) -> bool:
    """Vrai si ce dossier contient, même en partie, une version du moteur ia."""
    if any(IA.fullmatch(p.name) for p in d.iterdir()):
        return True
    try:
        return json.loads((d / "timeline.json").read_text(encoding="utf-8")).get("style") == "ia"
    except (OSError, ValueError, AttributeError):
        return False


def extrait(d: Path, style: str) -> list[Path]:
    """Images de l'extrait, si l'extrait monté est complet."""
    if style not in ("2d", "3d"):
        return []
    nom = "extrait_2d" if style == "2d" else "extrait"
    im = images(d / nom)
    return [d / nom] if im and verifier(d / f"{nom}.mp4", im, len(im)) is None else []


def a_supprimer(d: Path, style: str) -> tuple[list[Path], str | None]:
    """Tout sauf les résultats finaux, et la raison si la vidéo de ce style ne permet pas encore de supprimer."""
    if style not in ("2d", "3d"):              # ia, ou style inconnu : ne pas appliquer les règles de la 3D
        return [], None
    suf, autre = ("_2d", "") if style == "2d" else ("", "_2d")
    im, mp4 = images(d / f"frames{suf}"), d / f"final{suf}.mp4"
    if not im and not mp4.exists():
        return extrait(d, style), None
    jetables = [p for p in sorted(d.iterdir()) if not FINAUX.fullmatch(p.name) and not IA.fullmatch(p.name)]
    if version_ia(d):
        jetables = [p for p in jetables if p.name not in COMMUNS]
    if not jetables:
        return [], None
    if raison := verifier(mp4, im, len(im) or total_prevu(d)):
        return extrait(d, style), raison
    im2 = images(d / f"frames{autre}")
    if im2 and verifier(d / f"final{autre}.mp4", im2, len(im2)):        # l'autre style est en cours : ses images et les voix lui servent encore
        jetables = [p for p in jetables if ("_2d" in p.name) == bool(suf) and p.name not in COMMUNS]
    return jetables, None


def composer_miniature(d: Path) -> None:
    """Prépare la miniature de publication tant que l'image sans sous-titre existe : publier.py n'aura plus qu'à la copier."""
    import yaml
    fiche = ROOT / "scripts" / f"{d.name}.publication.yaml"
    reglage = (yaml.safe_load(fiche.read_text(encoding="utf-8")) or {}).get("miniature") if fiche.exists() else None
    if not reglage:
        return
    if str(ROOT / "tools") not in sys.path:
        sys.path.append(str(ROOT / "tools"))
    from miniature import faire
    for style, suf in (("3d", ""), ("2d", "_2d")):
        n = len(images(d / f"frames{suf}"))
        if (d / f"final{suf}.mp4").exists() and n in (0, total_prevu(d)):      # sinon la timeline a changé : l'image ne correspondrait plus
            faire(d, {**reglage, "style": style}, d / f"miniature{suf}.jpg")


def voix_en_cache(d: Path) -> list[Path]:
    """Prises de out/_voix utilisées par cette vidéo seulement : celles des autres vidéos restent."""
    from .catalog import load_catalog, voix_pour
    from .tts import _qwen_request
    cat, out = load_catalog(), []
    tl = json.loads((d / "timeline.json").read_text(encoding="utf-8"))
    for L in tl.get("lines", []):
        if cat["voices"].get(L.get("voice"), {}).get("engine") == "qwen":
            v = voix_pour(cat, L["voice"], tl.get("language", "fr"))          # en anglais, la prise vient de la voix jumelle « X_en »
            out += [Path(_qwen_request(L["say"], {**v, "emotion": L["emotion"]}, k)["out"]) for k in range(6)]
    return [p for p in dict.fromkeys(out) if p.exists()]


def taille(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size


def _effacer(p: Path) -> None:
    for essai in range(5):                 # Windows refuse tant qu'une fenêtre (--live) lit une image
        try:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
            return
        except PermissionError:
            if essai == 4:
                raise
            time.sleep(.3)


def nettoyer(d: Path, style: str) -> int:
    """Supprime l'inutile et renvoie les octets libérés. N'échoue jamais : la vidéo est déjà faite, un ménage raté ne doit pas relancer un rendu."""
    libere = 0
    try:
        chemins, raison = a_supprimer(d, style)
        if raison:
            print(f"[ménage] {d.name} : images gardées, {raison}", flush=True)
        fin = any(p.name == "timeline.json" for p in chemins)
        if fin or (version_ia(d) and any(p.name.startswith("frames") for p in chemins)):      # avec une version ia, la timeline ne part jamais
            composer_miniature(d)
        if fin:
            chemins = voix_en_cache(d) + sorted(chemins, key=lambda p: p.name == "timeline.json")      # timeline en dernier : elle permet de relancer un ménage interrompu
        for p in chemins:
            n = taille(p)
            _effacer(p)
            libere += n
    except Exception as e:  # noqa: BLE001
        print(f"[ménage] {d.name} : incomplet ({e}). Relancer : uv run python -m vidpipe.menage {d.name} --supprimer", flush=True)
    if libere:
        print(f"[ménage] {d.name} : {libere / 1e6:.0f} Mo libérés", flush=True)
    return libere


def effacer_extrait(d: Path, style: str) -> None:
    try:
        for p in extrait(d, style):
            _effacer(p)
    except OSError as e:
        print(f"[ménage] {d.name} : images de l'extrait gardées ({e})", flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Supprime les fichiers intermédiaires des vidéos terminées")
    ap.add_argument("videos", nargs="*", help="noms dans out/ (toutes par défaut)")
    ap.add_argument("--supprimer", action="store_true", help="supprime vraiment (sinon : simulation)")
    ap.add_argument("--out", type=Path, default=ROOT / "out")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    total = 0
    for d in sorted(p for p in a.out.iterdir() if (p / "timeline.json").exists() and (not a.videos or p.name in a.videos)):
        for style in ("3d", "2d"):
            if a.supprimer:
                total += nettoyer(d, style)
                continue
            chemins, raison = a_supprimer(d, style)
            if chemins:
                n = sum(map(taille, chemins))
                total += n
                print(f"{n / 1e6:7.0f} Mo  {d.name} ({style}) : {', '.join(p.name for p in chemins)}")
            if raison:
                print(f"   gardé    {d.name} ({style}) : {raison}")
    print(f"{total / 1e9:.2f} Go {'libérés' if a.supprimer else 'à libérer (simulation : ajouter --supprimer)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
