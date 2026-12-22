"""Génère les atlas de visage cartoon (bouche 3×3, yeux 2×2) en dessin procédural.

Usage (depuis la racine du projet) :
    uv run python tools/make_face_atlas.py [--out assets/faces]

Sorties (RGBA, fond transparent, cellules 512×512) :
    assets/faces/mouth_atlas.png  1536×1536, cellules A B C D E F G H X (lignes depuis le haut-gauche)
    assets/faces/eyes_atlas.png   1024×1024, cellules [ouvert, mi-clos] / [fermé, surpris]

Sémantique des bouches (Rhubarb / Preston Blair) :
    A fermée (M, B, P) · B légèrement ouverte dents serrées (K, S, T, EE) · C ouverte (EH, AE)
    D grande ouverte (AA) · E arrondie (AO, ER) · F lèvres en avant (UW, OO, W)
    G dents du haut sur la lèvre inférieure (F, V) · H langue levée (L) · X repos

Le dessin se fait en sur-échantillonnage (×SS) puis est réduit (LANCZOS) pour un
anticrénelage propre. Toutes les coordonnées ci-dessous sont exprimées dans une
cellule de 512 px ; une marge transparente de ~40 px est conservée sur les bords.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

CELL = 512
SS = 4  # facteur de sur-échantillonnage
MARGIN = 40

# Palette cartoon
OUTLINE = (20, 14, 18, 255)
MOUTH_IN = (110, 18, 32, 255)   # intérieur de bouche rouge foncé
TEETH = (250, 248, 240, 255)
TONGUE = (232, 96, 112, 255)
TONGUE_DARK = (196, 64, 84, 255)
EYE_WHITE = (255, 255, 255, 255)
IRIS = (70, 46, 34, 255)
PUPIL = (12, 10, 12, 255)
HILITE = (255, 255, 255, 255)

STROKE = 13  # épaisseur du contour (px dans la cellule 512)


# ---------------------------------------------------------------------------
# Outils de dessin
# ---------------------------------------------------------------------------

def S(v: float) -> int:
    """Coordonnée cellule (512) → coordonnée sur-échantillonnée."""
    return int(round(v * SS))


def new_layer(mode: str = "RGBA"):
    size = CELL * SS
    if mode == "L":
        return Image.new("L", (size, size), 0)
    return Image.new("RGBA", (size, size), (0, 0, 0, 0))


def dilate(mask: Image.Image, radius: float) -> Image.Image:
    """Dilatation approximativement circulaire : flou gaussien puis seuil."""
    r = radius * SS
    blurred = mask.filter(ImageFilter.GaussianBlur(r / 2.0))
    return blurred.point(lambda v: 255 if v > 6 else 0)


def paste_color(dst: Image.Image, color, mask: Image.Image) -> None:
    solid = Image.new("RGBA", dst.size, color)
    dst.paste(solid, (0, 0), mask)


def poly_mask(points) -> Image.Image:
    m = new_layer("L")
    ImageDraw.Draw(m).polygon([(S(x), S(y)) for x, y in points], fill=255)
    return m


def ellipse_mask(cx, cy, rx, ry) -> Image.Image:
    m = new_layer("L")
    ImageDraw.Draw(m).ellipse([S(cx - rx), S(cy - ry), S(cx + rx), S(cy + ry)], fill=255)
    return m


def stroke_mask(points, width: float) -> Image.Image:
    """Trait épais à bouts ronds le long d'une polyligne (densifiée)."""
    m = new_layer("L")
    d = ImageDraw.Draw(m)
    r = width / 2.0
    dense = []
    for (x0, y0), (x1, y1) in zip(points[:-1], points[1:]):
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 1.5))
        for i in range(n):
            t = i / n
            dense.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    dense.append(points[-1])
    for x, y in dense:
        d.ellipse([S(x - r), S(y - r), S(x + r), S(y + r)], fill=255)
    return m


def bezier(p0, p1, p2, n: int = 60):
    """Courbe de Bézier quadratique échantillonnée."""
    pts = []
    for i in range(n + 1):
        t = i / n
        a = (1 - t) ** 2
        b = 2 * (1 - t) * t
        c = t * t
        pts.append((a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]))
    return pts


def mouth_shape(cx, cy, w, h_top, h_bot, smile=0.0, p_top=2.4, p_bot=2.0, n=160):
    """Contour de bouche : demi-superellipses haute/basse ; `smile` remonte les coins."""
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        c, s = math.cos(a), math.sin(a)
        if s <= 0:  # moitié haute (y vers le haut = y plus petit)
            x = cx + (w / 2) * math.copysign(abs(c) ** (2 / p_top), c)
            y = cy - h_top * abs(s) ** (2 / p_top)
        else:
            x = cx + (w / 2) * math.copysign(abs(c) ** (2 / p_bot), c)
            y = cy + h_bot * abs(s) ** (2 / p_bot)
        u = (x - cx) / (w / 2)
        y -= smile * u * u
        pts.append((x, y))
    return pts


def finish(layer: Image.Image) -> Image.Image:
    """Réduction de la couche sur-échantillonnée vers 512×512."""
    return layer.resize((CELL, CELL), Image.LANCZOS)


# ---------------------------------------------------------------------------
# Bouches
# ---------------------------------------------------------------------------

def open_mouth(shape_pts, *, upper_teeth=0.0, lower_teeth=0.0, tongue=None,
               teeth_split=False, extra=None) -> Image.Image:
    """Bouche ouverte : contour noir, intérieur rouge foncé, dents/langue découpées.

    upper_teeth / lower_teeth : hauteur (px) des bandes de dents depuis le haut / le bas
    tongue : (cx, cy, rx, ry) ellipse de langue, découpée par la forme
    """
    layer = new_layer()
    inner = poly_mask(shape_pts)
    outer = dilate(inner, STROKE)
    paste_color(layer, OUTLINE, outer)
    paste_color(layer, MOUTH_IN, inner)

    ys = [p[1] for p in shape_pts]
    top, bot = min(ys), max(ys)
    if tongue is not None:
        tcx, tcy, trx, try_ = tongue
        tm = ImageChops.multiply(ellipse_mask(tcx, tcy, trx, try_), inner)
        paste_color(layer, TONGUE, tm)
        # sillon central de la langue
        groove = stroke_mask([(tcx, tcy - try_ * 0.55), (tcx, tcy - try_ * 0.05)], 5)
        paste_color(layer, TONGUE_DARK, ImageChops.multiply(groove, tm))
    if upper_teeth > 0:
        band = poly_mask([(0, 0), (CELL, 0), (CELL, top + upper_teeth), (0, top + upper_teeth)])
        paste_color(layer, TEETH, ImageChops.multiply(band, inner))
    if lower_teeth > 0:
        band = poly_mask([(0, bot - lower_teeth), (CELL, bot - lower_teeth), (CELL, CELL), (0, CELL)])
        paste_color(layer, TEETH, ImageChops.multiply(band, inner))
    if teeth_split:
        xs = [p[0] for p in shape_pts]
        mid = (top + bot) / 2
        line = stroke_mask([(min(xs), mid), (max(xs), mid)], 5)
        paste_color(layer, (150, 140, 140, 255), ImageChops.multiply(line, inner))
    if extra is not None:
        extra(layer, inner)
    # le contour repasse par-dessus le bord pour un trait net
    ring = ImageChops.subtract(outer, inner)
    paste_color(layer, OUTLINE, ring)
    return finish(layer)


def closed_mouth(points, width, ticks=None) -> Image.Image:
    layer = new_layer()
    paste_color(layer, OUTLINE, stroke_mask(points, width))
    for tk in ticks or []:
        paste_color(layer, OUTLINE, stroke_mask(tk, width * 0.75))
    return finish(layer)


def mouth_A():
    # Fermée, lèvres pincées (M/B/P) : trait presque droit + petites commissures
    pts = bezier((150, 258), (256, 268), (362, 258))
    ticks = [[(150, 258), (140, 246)], [(362, 258), (372, 246)]]
    # lèvre inférieure légèrement suggérée
    lip = bezier((215, 290), (256, 298), (297, 290))
    layer = new_layer()
    paste_color(layer, OUTLINE, stroke_mask(pts, 16))
    for tk in ticks:
        paste_color(layer, OUTLINE, stroke_mask(tk, 12))
    paste_color(layer, OUTLINE, stroke_mask(lip, 8))
    return finish(layer)


def mouth_X():
    # Repos : sourire détendu, plus fin et plus courbe que A, sans lèvre
    pts = bezier((165, 242), (256, 300), (347, 242))
    return closed_mouth(pts, 13)


def mouth_B():
    # Légèrement ouverte, dents serrées (K, S, T, EE)
    shape = mouth_shape(256, 262, 280, 34, 44, smile=22, p_top=3.0, p_bot=2.4)
    return open_mouth(shape, upper_teeth=200, teeth_split=True)


def mouth_C():
    # Ouverte (EH, AE)
    shape = mouth_shape(256, 250, 260, 50, 90, smile=26, p_top=2.8, p_bot=2.2)
    return open_mouth(shape, upper_teeth=26, tongue=(256, 345, 100, 60))


def mouth_D():
    # Grande ouverte (AA)
    shape = mouth_shape(256, 230, 280, 62, 160, smile=30, p_top=2.6, p_bot=2.1)
    return open_mouth(shape, upper_teeth=30, lower_teeth=16, tongue=(256, 400, 110, 70))


def mouth_E():
    # Arrondie légèrement (AO, ER)
    shape = mouth_shape(256, 245, 180, 60, 100, smile=6, p_top=2.1, p_bot=2.0)
    return open_mouth(shape, upper_teeth=20, tongue=(256, 352, 70, 50))


def mouth_F():
    # Lèvres en avant, petite bouche ronde (UW, OO, W)
    layer = new_layer()
    lips_out = ellipse_mask(256, 262, 72, 66)
    hole = ellipse_mask(256, 264, 34, 36)
    paste_color(layer, OUTLINE, dilate(lips_out, STROKE))
    paste_color(layer, (222, 92, 104, 255), lips_out)       # lèvres rosées en avant
    paste_color(layer, OUTLINE, dilate(hole, 8))
    paste_color(layer, MOUTH_IN, hole)
    # plis de la moue
    for a in (-60, -20, 20, 60, 160, 200):
        r0, r1 = 46, 60
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        paste_color(layer, (170, 56, 72, 255),
                    stroke_mask([(256 + r0 * ca, 263 + r0 * sa), (256 + r1 * ca, 263 + r1 * sa)], 5))
    return finish(layer)


def mouth_G():
    # F/V : dents du haut posées sur la lèvre inférieure
    shape = mouth_shape(256, 255, 250, 44, 54, smile=24, p_top=2.8, p_bot=2.4)

    def lower_lip(layer, inner):
        # lèvre inférieure remontée sous les dents (trait noir courbe + rose sous le trait)
        lip_pts = bezier((160, 268), (256, 238), (352, 268))
        lip_fill = poly_mask(lip_pts + [(352, 340), (160, 340)])
        paste_color(layer, (222, 92, 104, 255), ImageChops.multiply(lip_fill, inner))
        paste_color(layer, OUTLINE, ImageChops.multiply(stroke_mask(lip_pts, 10), dilate(inner, 2)))

    return open_mouth(shape, upper_teeth=62, extra=lower_lip)


def mouth_H():
    # L : bouche ouverte, langue levée derrière les dents du haut
    shape = mouth_shape(256, 245, 250, 52, 100, smile=24, p_top=2.8, p_bot=2.2)

    def raised_tongue(layer, inner):
        tm = ImageChops.multiply(ellipse_mask(256, 268, 62, 62), inner)
        paste_color(layer, TONGUE, tm)
        groove = stroke_mask([(256, 245), (256, 300)], 5)
        paste_color(layer, TONGUE_DARK, ImageChops.multiply(groove, tm))
        base = ImageChops.multiply(ellipse_mask(256, 360, 104, 44), inner)
        paste_color(layer, TONGUE_DARK, base)

    return open_mouth(shape, upper_teeth=24, extra=raised_tongue)


MOUTHS = {"A": mouth_A, "B": mouth_B, "C": mouth_C, "D": mouth_D, "E": mouth_E,
          "F": mouth_F, "G": mouth_G, "H": mouth_H, "X": mouth_X}
MOUTH_ORDER = "ABCDEFGHX"


# ---------------------------------------------------------------------------
# Yeux
# ---------------------------------------------------------------------------

EYE_DX = 106  # demi-écart entre les deux yeux
EYE_CY = 262


def draw_eye(layer, cx, cy, rx, ry, iris_r, pupil_r, lid=0.0, look=(0, 6)):
    """Un œil : contour, blanc, iris, pupille, reflets. `lid` ∈ [0,1] = part couverte par la paupière.

    La zone de paupière est laissée TRANSPARENTE : la couleur du corps apparaît derrière.
    """
    white = ellipse_mask(cx, cy, rx, ry)
    visible = white
    lid_y = cy - ry + 2 * ry * lid
    if lid > 0:
        below = poly_mask([(0, lid_y), (CELL, lid_y), (CELL, CELL), (0, CELL)])
        visible = ImageChops.multiply(white, below)
    paste_color(layer, OUTLINE, dilate(visible, STROKE))
    paste_color(layer, EYE_WHITE, visible)
    ix, iy = cx + look[0], cy + look[1]
    paste_color(layer, IRIS, ImageChops.multiply(ellipse_mask(ix, iy, iris_r, iris_r * 1.08), visible))
    paste_color(layer, PUPIL, ImageChops.multiply(ellipse_mask(ix, iy, pupil_r, pupil_r * 1.08), visible))
    paste_color(layer, HILITE, ImageChops.multiply(
        ellipse_mask(ix + iris_r * 0.38, iy - iris_r * 0.42, iris_r * 0.30, iris_r * 0.30), visible))
    paste_color(layer, HILITE, ImageChops.multiply(
        ellipse_mask(ix - iris_r * 0.35, iy + iris_r * 0.40, iris_r * 0.13, iris_r * 0.13), visible))
    if lid > 0:
        # bord de paupière épais
        paste_color(layer, OUTLINE, ImageChops.multiply(
            stroke_mask([(cx - rx - 8, lid_y), (cx + rx + 8, lid_y)], STROKE + 3), dilate(white, STROKE)))


def eyes_open():
    layer = new_layer()
    for s in (-1, 1):
        draw_eye(layer, 256 + s * EYE_DX, EYE_CY, 84, 108, 52, 28)
    return finish(layer)


def eyes_half():
    layer = new_layer()
    for s in (-1, 1):
        draw_eye(layer, 256 + s * EYE_DX, EYE_CY, 84, 108, 52, 28, lid=0.5, look=(0, 22))
    return finish(layer)


def eyes_closed():
    layer = new_layer()
    for s in (-1, 1):
        cx = 256 + s * EYE_DX
        arc = bezier((cx - 80, EYE_CY + 10), (cx, EYE_CY + 62), (cx + 80, EYE_CY + 10))
        paste_color(layer, OUTLINE, stroke_mask(arc, STROKE + 3))
        # petits cils au coin extérieur
        ox = cx + s * 80
        paste_color(layer, OUTLINE, stroke_mask([(ox, EYE_CY + 10), (ox + s * 14, EYE_CY - 6)], 10))
    return finish(layer)


def eyes_surprised():
    layer = new_layer()
    for s in (-1, 1):
        cx = 256 + s * EYE_DX
        draw_eye(layer, cx, EYE_CY + 12, 90, 118, 36, 20, look=(0, 0))
        # sourcils haussés
        brow = bezier((cx - 70, 92), (cx, 52), (cx + 70, 92))
        paste_color(layer, OUTLINE, stroke_mask(brow, 16))
    return finish(layer)


def _brow(layer, p0, p1, p2, width=17):
    paste_color(layer, OUTLINE, stroke_mask(bezier(p0, p1, p2), width))


def eyes_happy():
    """Yeux rieurs : arcs vers le haut."""
    layer = new_layer()
    for s in (-1, 1):
        cx = 256 + s * EYE_DX
        _brow(layer, (cx - 78, EYE_CY + 45), (cx, EYE_CY - 85), (cx + 78, EYE_CY + 45), 24)
    return finish(layer)


def eyes_angry():
    """Sourcils froncés, inclinés vers le centre."""
    layer = new_layer()
    for s in (-1, 1):
        cx = 256 + s * EYE_DX
        draw_eye(layer, cx, EYE_CY + 20, 82, 92, 44, 24, lid=0.22, look=(-s * 8, 8))
        _brow(layer, (cx - s * 72, 190), (cx, 160), (cx + s * 80, 112), 26)
    return finish(layer)


def eyes_sad():
    """Sourcils relevés au centre, regard vers le bas."""
    layer = new_layer()
    for s in (-1, 1):
        cx = 256 + s * EYE_DX
        draw_eye(layer, cx, EYE_CY + 20, 80, 98, 52, 28, lid=0.18, look=(0, 26))
        _brow(layer, (cx - s * 66, 96), (cx, 112), (cx + s * 78, 160), 18)
    return finish(layer)


def eyes_proud():
    """Paupières mi-baissées et sourcils hauts."""
    layer = new_layer()
    for s in (-1, 1):
        cx = 256 + s * EYE_DX
        draw_eye(layer, cx, EYE_CY + 10, 84, 104, 50, 27, lid=0.36, look=(0, 14))
        _brow(layer, (cx - 70, 118), (cx, 78), (cx + 70, 118))
    return finish(layer)


def eyes_excited():
    """Grandes pupilles brillantes et sourcils hauts."""
    layer = new_layer()
    for s in (-1, 1):
        cx = 256 + s * EYE_DX
        draw_eye(layer, cx, EYE_CY + 12, 88, 114, 66, 46, look=(0, 2))
        _brow(layer, (cx - 68, 92), (cx, 54), (cx + 68, 92))
    return finish(layer)


# Ordre à garder identique à EYE_CELLS dans blender/build_scene.py
EYES = [eyes_open, eyes_half, eyes_closed, eyes_surprised, eyes_happy,
        eyes_angry, eyes_sad, eyes_proud, eyes_excited]


# ---------------------------------------------------------------------------

def build_atlas(cells, n: int) -> Image.Image:
    atlas = Image.new("RGBA", (CELL * n, CELL * n), (0, 0, 0, 0))
    for i, img in enumerate(cells):
        col, row = i % n, i // n
        atlas.paste(img, (col * CELL, row * CELL))
    return atlas


def check_margin(img: Image.Image, name: str) -> None:
    bbox = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if bbox is None:
        raise RuntimeError(f"cellule {name} vide")
    l, t, r, b = bbox
    m = min(l, t, CELL - r, CELL - b)
    if m < MARGIN - 4:
        print(f"[make_face_atlas] attention : marge de {m}px seulement, cellule {name}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    root = Path(__file__).resolve().parent.parent
    ap.add_argument("--out", type=Path, default=root / "assets" / "faces")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    mouth_cells = []
    for k in MOUTH_ORDER:
        img = MOUTHS[k]()
        check_margin(img, f"bouche {k}")
        mouth_cells.append(img)
    mouth = build_atlas(mouth_cells, 3)
    mouth.save(args.out / "mouth_atlas.png")

    eye_cells = []
    for f in EYES:
        img = f()
        check_margin(img, f.__name__)
        eye_cells.append(img)
    eyes = build_atlas(eye_cells, 3)
    eyes.save(args.out / "eyes_atlas.png")
    print(f"[make_face_atlas] ecrit {args.out / 'mouth_atlas.png'} {mouth.size}")
    print(f"[make_face_atlas] ecrit {args.out / 'eyes_atlas.png'} {eyes.size}")


if __name__ == "__main__":
    main()
