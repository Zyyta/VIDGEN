"""Prépare A_PUBLIER/ : vidéo, miniature et textes à coller, pour chaque vidéo prête.

    uv run python tools/publier.py [--vers DOSSIER]

Textes, ordre et miniature viennent de scripts/<vidéo>.publication.yaml. `publier: false` retient une vidéo.
Rien n'est mis en ligne et rien n'est effacé.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import yaml

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from miniature import SUFFIXES, faire  # noqa: E402

LICENCE = "https://creativecommons.org/licenses/by/4.0/"
PAGE = "https://studio.blender.org/characters/{}/v1/"
# Pages ouvertes le 2026-12-22 : toutes affichent « License: CC-BY » et renvoient à la version 4.0
PAGES = {"Phil": "phil", "Rex": "rex", "Ellie": "ellie", "Sprite": "sprite", "Elder Sprite": "elder-sprite",
         "Snail": "forest-animals", "Butterfly": "forest-animals"}
REGLAGE = "cocher « contenu généré par l'IA » (voix de synthèse)."
REGLAGE_IA = "cocher « contenu généré par l'IA » (images, mouvements et voix de synthèse)."
YOUTUBE_TITRE_MAX = 100


def credits(texte: str) -> str:
    """Crédits du rendu, complétés par ce que demande CC BY 4.0 : page d'origine, lien de licence, mention des modifications."""
    lignes = [l.strip() for l in texte.splitlines() if l.strip()]
    out = []
    for l in lignes:
        page = next((PAGE.format(p) for nom, p in PAGES.items() if f"« {nom} »" in l), None)
        out.append(f"{l} {page}" if page and page not in l else l)
    if any("Blender Foundation" in l for l in lignes):
        if not any("modifié" in l for l in lignes):
            out.append("Personnages modifiés (poses, animation, éclairage).")
        if not any(LICENCE in l for l in lignes):
            out.append(f"Licence : {LICENCE}")
    return "\n".join(out)


def texte_tiktok(p: dict, cred: str) -> str:
    leg = (p.get("tiktok") or {}).get("legende") or f"{p['titre']}\n{p['description']}"
    src = f"SOURCES (à mettre en commentaire épinglé)\n{sources(p)}\n\n" if p.get("sources") else ""      # une fiction n'en a pas
    return f"LÉGENDE\n{leg}\n{tags(p)}\n\n{cred}\n\n{src}RÉGLAGE : {reglage(p)}\n"


def texte_youtube(p: dict, cred: str) -> str:
    y = p.get("youtube") or {}
    src, crd = ("Sources:", "Credits:") if p.get("langue") == "en" else ("Sources :", "Crédits :")          # `langue: en` dans la fiche
    return (f"TITRE\n{y.get('titre') or p['titre']}\n\nDESCRIPTION\n{y.get('description') or p['description']}\n\n"
            + (f"{src}\n{sources(p)}\n\n" if p.get("sources") else "") + f"{crd}\n{cred}\n\n{tags(p)}\n\nRÉGLAGE : {reglage(p)}\n")


def tags(p: dict) -> str: return " ".join(f"#{t.lstrip('#')}" for t in p.get("hashtags", []))
def reglage(p: dict) -> str: return REGLAGE_IA if p.get("style") == "ia" else REGLAGE
def sources(p: dict) -> str: return "\n".join(f"- {s}" for s in p.get("sources", []))


def defauts(p: dict) -> list[str]:
    e = [f"champ « {k} » absent" for k in ("ordre", "titre", "description", "sources") if not p.get(k) and not (k == "sources" and p.get("style") == "ia")]
    t = (p.get("youtube") or {}).get("titre") or p.get("titre") or ""
    return e + ([f"titre YouTube de {len(t)} caractères ({YOUTUBE_TITRE_MAX} au plus)"] if len(t) > YOUTUBE_TITRE_MAX else [])


def publier(racine: Path, vers: Path) -> tuple[list[str], list[str]]:
    """Renvoie (vidéos copiées, avertissements)."""
    faites, avis = [], []
    pubs = {f.name.removesuffix(".publication.yaml"): f for f in (racine / "scripts").glob("*.publication.yaml")}
    for mp4 in sorted((racine / "out").glob("*/final.mp4")):
        v = mp4.parent.name
        if v not in pubs and (mp4.parent / "credits.txt").exists() and "Blender Foundation" in (mp4.parent / "credits.txt").read_text(encoding="utf-8"):
            avis.append(f"{v} : vidéo terminée sans scripts/{v}.publication.yaml, ignorée")
    for mp4 in sorted((racine / "out").glob("*/final_ia.mp4")):
        if (v := mp4.parent.name) not in pubs:
            avis.append(f"{v} : version ia terminée sans scripts/{v}.publication.yaml, ignorée")
    lus = {v: yaml.safe_load(f.read_text(encoding="utf-8")) or {} for v, f in pubs.items()}
    for v, p in sorted(lus.items(), key=lambda x: (x[1].get("ordre") or 999, x[0])):
        base = f"{p.get('ordre')}_{v}"
        if p.get("publier") is not True:
            avis.append(f"{v} : retenue. {p.get('raison') or 'Pas de « publier: true ».'}")
            if (vers / f"{base}.mp4").exists():
                avis.append(f"{v} : une ancienne copie est encore dans {vers.name}/{base}.mp4, ne pas la publier")
            continue
        if pb := defauts(p):
            avis.append(f"{v} : ignorée, {', '.join(pb)}")
            continue
        o = racine / "out" / v
        suf = SUFFIXES.get(p.get("style"), "")       # `style: 2d` ou `ia` dans la fiche : publie cette version
        if manque := [n for n in (f"final{suf}.mp4", "credits.txt") if not (o / n).exists()]:
            avis.append(f"{v} : ignorée, il manque {', '.join(manque)}")
            continue
        vers.mkdir(parents=True, exist_ok=True)
        shutil.copy(o / f"final{suf}.mp4", vers / f"{base}.mp4")
        mini = vers / f"{base}_miniature.jpg"
        if not faire(o, {**p["miniature"], "style": p.get("style")} if p.get("miniature") else None, mini):
            if (o / f"miniature{suf}.jpg").exists():
                shutil.copy(o / f"miniature{suf}.jpg", mini)
                avis.append(f"{v} : miniature de la vidéo utilisée telle quelle (déjà composée par le ménage, ou image de la vidéo)")
            else:
                avis.append(f"{v} : aucune miniature")
        cred = credits((o / "credits.txt").read_text(encoding="utf-8"))
        (vers / f"{base}_tiktok.txt").write_text(texte_tiktok(p, cred), encoding="utf-8")
        (vers / f"{base}_youtube.txt").write_text(texte_youtube(p, cred), encoding="utf-8")
        if (vers / f"{base}_texte.txt").exists():
            avis.append(f"{v} : {base}_texte.txt est l'ancien texte (crédits incomplets), utiliser _tiktok.txt et _youtube.txt")
        faites.append(v)
    return faites, avis


def main() -> int:
    ap = argparse.ArgumentParser(description="Prépare les vidéos prêtes à publier")
    ap.add_argument("--vers", type=Path, default=R / "A_PUBLIER")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    faites, avis = publier(R, a.vers)
    print(f"{len(faites)} vidéo(s) prête(s) dans {a.vers} : {', '.join(faites) or 'aucune'}")
    for x in avis:
        print("  ⚠", x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
