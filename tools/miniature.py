"""Miniature : une image du rendu, sans sous-titre, et 3 ou 4 mots.

    uv run python tools/miniature.py escargot essai.jpg      # réglée par `miniature` dans scripts/escargot.publication.yaml
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml
from PIL import Image, ImageDraw, ImageFont

R = Path(__file__).resolve().parents[1]
FONT = R / "assets" / "fonts" / "Montserrat-Black.ttf"
W, H = 1080, 1920                  # vidéo verticale ; une vidéo carrée donne une miniature carrée
SUFFIXES = {"2d": "_2d", "ia": "_ia"}      # fin du nom des sorties (final_ia.mp4…) ; rien pour la 3D
LARGEUR = 940                      # largeur maximale du texte (px)
CENTRE_Y = .69                     # sous le visage, dans le carré central que montrent les grilles de profil
CENTRE_Y_CARRE = .80               # pas de grille à prévoir : le texte descend, le visage reste libre
JAUNE, BLANC, NOIR = "#FFD400", "#FFFFFF", "#000000"


def trouver_image(video: Path, reglage: dict) -> Path | None:
    """Image du plan demandé : d'abord le rendu complet, sinon l'image de contrôle la plus proche dans ce plan."""
    tl = video / "timeline.json"
    if not tl.exists():
        return None
    plan = next((s for s in json.loads(tl.read_text(encoding="utf-8"))["shots"] if s["id"] == reglage.get("plan")), None)
    if plan is None:
        return None
    a, b = plan["start_frame"], plan["end_frame"]
    vise = round(a + (b - a) * float(reglage.get("a", .55)))
    suf = SUFFIXES.get(reglage.get("style"), "")
    exacte = video / f"frames{suf}" / f"{vise:05d}.jpg"
    if exacte.exists():
        return exacte
    ici = [p for p in (video / f"controle{suf}").glob("[0-9]*.jpg") if a <= int(p.stem) <= b]
    return min(ici, key=lambda p: abs(int(p.stem) - vise)) if ici else None


def couper(texte: str) -> list[str]:
    """Une ou deux lignes, les plus égales possible."""
    m = texte.split()
    if len(m) < 3:
        return [texte]
    return min(([" ".join(m[:i]), " ".join(m[i:])] for i in range(1, len(m))), key=lambda l: max(map(len, l)))


def miniature(image: Path, texte: str, sortie: Path) -> None:
    im = Image.open(image).convert("RGB")
    carre = abs(im.width - im.height) <= .02 * im.width
    haut, centre = (W, CENTRE_Y_CARRE) if carre else (H, CENTRE_Y)
    k = max(W / im.width, haut / im.height)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - haut) // 2
    im = im.crop((x, y, x + W, y + haut))
    lignes = couper(texte)
    taille = 150 if carre else 190
    while taille > 60 and max(ImageFont.truetype(str(FONT), taille).getlength(l) for l in lignes) > LARGEUR:
        taille -= 4
    f, d, pas = ImageFont.truetype(str(FONT), taille), ImageDraw.Draw(im), taille * 1.08
    y0 = haut * centre - pas * (len(lignes) - 1) / 2
    for i, l in enumerate(lignes):
        d.text((W / 2, y0 + i * pas), l, font=f, anchor="mm", fill=JAUNE if i == len(lignes) - 1 else BLANC,
               stroke_width=max(8, taille // 12), stroke_fill=NOIR)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    im.save(sortie, quality=93)


def faire(video: Path, reglage: dict | None, sortie: Path) -> bool:
    """Vrai si la miniature a été composée ; faux s'il manque le réglage ou l'image."""
    if not reglage or not reglage.get("texte") or (im := trouver_image(video, reglage)) is None:
        return False
    miniature(im, reglage["texte"], sortie)
    return True


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    nom = sys.argv[1]
    pub = yaml.safe_load((R / "scripts" / f"{nom}.publication.yaml").read_text(encoding="utf-8"))
    if not faire(R / "out" / nom, pub.get("miniature"), Path(sys.argv[2])):
        sys.exit(f"{nom} : pas d'image pour le réglage {pub.get('miniature')}")
