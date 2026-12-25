"""Moteur dessin animé 2D de l'univers « interrogatoire » (bande dessinée noire : traits de pinceau, aplats, trame de points).

    dessin.rendre(timeline, dossier, images)      # une image JPEG par numéro, sur plusieurs processus, sans carte graphique
Lit la même timeline.json que la 3D. Les poses viennent de jeu.py. Ajouter un personnage : une fonction dans PERSONNAGES et une ligne dans jeu.GEO ; un objet : OBJETS.
"""
from __future__ import annotations

import functools
import math
import os
import re
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import skia

from .catalog import ROOT
from .jeu import GEO, STEP, jouer

W, H = 1080, 1920
INK, PAPIER = "15101C", "FFF9EC"
TABLE, BORD = 1310, 1520           # arrière et avant du plateau
ease = lambda x: (lambda c: c * c * (3 - 2 * c))(min(1., max(0., x)))
_ET, _OU, _SANS = skia.PathOp.kIntersect_PathOp, skia.PathOp.kUnion_PathOp, skia.PathOp.kDifference_PathOp


# ---------------------------------------------------------------- pinceau
def col(h, a=1.): n = int(h, 16); return skia.Color(n >> 16, n >> 8 & 255, n & 255, int(255 * min(1, max(0, a))))
def fill(c, a=1.): return skia.Paint(Color=col(c, a), AntiAlias=True)
def melange(a, b, u): f = lambda h, i: int(h[i:i + 2], 16); return "".join(f"{round(f(a, i) + (f(b, i) - f(a, i)) * u):02X}" for i in (0, 2, 4))


def curve(P, closed=True):
    """Courbe lisse passant par les points. Un point (x, y, 1) est un angle vif."""
    n = len(P); Q = [np.array(p[:2], float) for p in P]; vif = [len(p) > 2 for p in P]; path = skia.Path(); path.moveTo(*map(float, Q[0]))
    at = lambda i: Q[i % n] if closed else Q[min(max(i, 0), n - 1)]
    for i in range(n if closed else n - 1):
        a, b, c, d = at(i - 1), at(i), at(i + 1), at(i + 2); p = b + (0 if vif[i] else (c - a) / 6); q = c - (0 if vif[(i + 1) % n] else (d - b) / 6); path.cubicTo(*map(float, (*p, *q, *c)))
    if closed: path.close()
    return path


def oval(x, y, rx, ry, rot=0):
    p = skia.Path(); p.addOval(skia.Rect.MakeLTRB(x - rx, y - ry, x + rx, y + ry))
    if rot: p.transform(skia.Matrix().setRotate(rot, x, y))
    return p
def poly(*P): p = skia.Path(); p.addPoly([skia.Point(float(x), float(y)) for x, y in P], True); return p
def move(p, dx, dy): q = skia.Path(p); q.offset(dx, dy); return q
def moins(a, b): return skia.Op(a, b, _SANS)
class dans:
    """with dans(c, forme): dessiner à l'intérieur"""
    def __init__(s, c, p): s.c, s.p = c, p
    def __enter__(s): s.c.save(); s.c.clipPath(s.p, skia.ClipOp.kIntersect, True)
    def __exit__(s, *_): s.c.restore()


def samples(path, step=6.):
    m = skia.PathMeasure(path, False, 1.); out = []
    while True:
        L = m.getLength()
        if L > 1:
            n = min(160, max(26, int(L / step))); S = [m.getPosTan(min(L * i / n, L - 1e-3)) for i in range(n + 1)]
            out.append((np.array([[p.fX, p.fY] for p, _ in S]), np.array([[t.fX, t.fY] for _, t in S]), m.isClosed()))
        if not m.nextContour(): return out


def ink(c, path, w=9., color=INK, taper=None, a=1.):
    """Trait de pinceau : lourd en bas à droite, fin vers la lumière ; les bouts d'un trait ouvert s'amincissent."""
    paint = fill(color, a)
    for P, T, closed in samples(path):
        N = np.stack([-T[:, 1], T[:, 0]], 1)
        if closed: aire = np.sum(P[:-1, 0] * P[1:, 1] - P[1:, 0] * P[:-1, 1]); k = .60 + .62 * np.clip((N * (-1 if aire > 0 else 1)) @ np.array([.5, .86]), 0, 1)
        else: k = .62 + .55 * np.abs(N @ np.array([.55, .83]))
        if (not closed) if taper is None else taper: s = np.linspace(0, 1, len(P)); k = k * np.clip(np.minimum(s, 1 - s) * 5, .12, 1) ** .7
        h = (w * k / 2)[:, None]; c.drawPath(poly(*(P + N * h), *(P - N * h)[::-1]), paint)
        if closed: c.drawCircle(float(P[0][0]), float(P[0][1]), float(h[0, 0]), paint)


def trame(c, clip, color, x0, y0, x1, y1, step=17, a=1., rmax=.62):
    """Points de plus en plus gros de (x0, y0) vers (x1, y1)."""
    b = clip.getBounds(); d = np.array([x1 - x0, y1 - y0], float); Y = np.arange(b.top() - step, b.bottom() + step, step * .5); X = np.arange(b.left() - step, b.right() + step, step)
    gx, gy = np.meshgrid(X, Y); gx = gx + (np.arange(len(Y)) % 2 * step * .5)[:, None]; k = np.clip(((gx - x0) * d[0] + (gy - y0) * d[1]) / (d @ d), 0, 1); r = step * rmax * k ** .6; ok = k > .04; p = skia.Path()
    for x, y, q in zip(gx[ok].tolist(), gy[ok].tolist(), r[ok].tolist()): p.addCircle(x, y, q)
    p.setFillType(skia.PathFillType.kWinding)
    with dans(c, clip): c.drawPath(p, fill(color, a))


def form(c, path, base, shade=None, dx=-26, dy=-20, w=10, light=None, tone=True):
    """Aplat, ombre franche (le contour décalé), bord de trame, reflet de contour, trait."""
    c.drawPath(path, fill(base))
    if shade:
        if tone: b = path.getBounds(); trame(c, moins(path, move(path, dx * 2.3, dy * 2.3)), shade, b.centerX() + dx * .2, b.centerY() + dy * .2, b.right() + dx * .3, b.bottom() + dy * .3, 15)
        with dans(c, path): c.drawPath(moins(path, move(path, dx, dy)), fill(shade))
    if light:
        with dans(c, path): c.drawPath(moins(path, move(path, 11, 9)), fill(light))
    ink(c, path, w)


def limb(c, P, r0, r1, base, shade, w=9):
    S, T, _ = samples(curve(P, False))[0]; N = np.stack([-T[:, 1], T[:, 0]], 1); r = np.linspace(r0, r1, len(S))[:, None]; A, B = S + N * r, S - N * r; b = poly(*A, *B[::-1]); c.drawPath(b, fill(base))
    with dans(c, b): c.drawPath(moins(b, move(b, -7, -8)), fill(shade))
    for q in (A, B):
        q = q[np.linalg.norm(q[:, None] - S[None], axis=2).min(1) > r[:, 0] * .96]                      # dans le pli du coude, le bord se recoupe : on l'ôte
        if len(q) > 3: ink(c, curve([tuple(v) for v in q[::max(1, len(q) // 9)]] + [tuple(q[-1])], False), w, taper=False)          # bouts ouverts : pas de trait à l'épaule
def cap(x0, y0, x1, y1, r): d = np.array([x1 - x0, y1 - y0], float); n = np.array([-d[1], d[0]]) / np.linalg.norm(d) * r; A, B = np.array([x0, y0]), np.array([x1, y1]); return skia.Op(skia.Op(poly(A + n, B + n, B - n, A - n), oval(x0, y0, r, r), _OU), oval(x1, y1, r, r), _OU)
LANGUE, SANS_TRADUCTION = ["fr"], set()          # langue du film en cours (un film par processus) ; textes dessinés sans équivalent anglais
ANGLAIS = {"DOSSIER N° 200": "CASE FILE 200", "DODO": "SLEEP", "23 H": "11 PM", "(PROMIS)": "(PROMISE)", "JACKPOT !": "JACKPOT!", "ENCORE ?": "AGAIN?", "BOF": "MEH", "BOF.": "MEH.", "HAHA": "HAHA",
           "ENCORE": "AGAIN", "DOPAMINE": "DOPAMINE", "ENNUYEUX": "BORING", "Z": "Z", "MES HONTES": "MY SHAME", "OUAAAH": "YAAAWN", "PATATE !": "POTATO!", "PATATE…": "POTATO…", "CHUT.": "SHHH.", "POP !": "POP!",
           "AAAAAH !": "AAAAAH!", "ON TOMBE ?!": "FALLING?!", "(AUCUNE IDÉE)": "(NO IDEA)", "MUSCLES": "MUSCLES", "COUPABLES": "SUSPECTS", "CAFÉ": "COFFEE", "STRESS": "STRESS", "SPORT TARD": "LATE GYM",
           "CO2": "CO2", "SLURP": "SLURP", "AU REVOIR !": "BYE BYE!", "MAMAN ?": "MOM?", "HA HA": "HA HA", "COUCOU LÉA !": "HI EMMA!", "EN VRAI": "IN REALITY", "IL IMAGINE": "IN HIS HEAD"}


def traduire(txt):
    """Texte dessiné dans l'image, dans la langue du film. Un oubli est noté : tests/test_anglais.py le refuse."""
    if LANGUE[0] == "fr" or not any(x.isalpha() for x in txt): return txt
    if m := re.fullmatch(r"(\d+) SUR (\d+)", txt): return f"{m[1]} OUT OF {m[2]}"
    if txt not in ANGLAIS: SANS_TRADUCTION.add(txt)
    return ANGLAIS.get(txt, txt)


@functools.lru_cache(None)
def police(nom, taille): return skia.Font(skia.Typeface.MakeFromFile(str(ROOT / "assets/fonts" / nom)), taille)


# ---------------------------------------------------------------- morceaux de personnage
@functools.lru_cache(None)
def _main(forme):
    F = dict(table=[(-34, -62, -46, -100, 17), (-8, -70, -10, -114, 18), (20, -64, 28, -104, 17), (38, -34, 72, -58, 16)], open=[(-36, -62, -62, -116, 17), (-10, -72, -16, -138, 18), (18, -68, 34, -128, 17), (38, -34, 82, -66, 16)],
             point=[(-20, -62, -24, -168, 18), (36, -40, 60, -84, 16)], fist=[(-28, -66, -28, -72, 20), (-4, -72, -4, -78, 20), (22, -66, 22, -72, 19)], viseur=[(40, -50, 62, -88, 16)])[forme]; h = oval(0, -44, 52, 47)
    for f in F: h = skia.Op(h, cap(*f), _OU)
    return h


def glove(c, x, y, rot, flip, forme, s=1.):
    """Gant blanc à quatre doigts, poignet en (0, 0), doigts vers le haut quand rot = 0."""
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(flip * s, s); form(c, _main(forme), PAPIER, "B9C4D6", -10, -8, 9, tone=False)
    plis = dict(point=[((2, -84), (12, -66), (6, -46)), ((22, -78), (32, -60), (26, -42))], fist=[((-16, -84), (-14, -62)), ((9, -84), (9, -62)), ((44, -58), (20, -44), (-8, -46))], viseur=[((-46, -50), (-30, -38)), ((-40, -24), (-22, -18))]).get(forme, [((-22, -72), (-20, -56)), ((8, -76), (8, -58))])
    for q in plis: ink(c, curve(q, False), 6)
    if forme == "viseur": form(c, oval(-4, -58, 34, 36), PAPIER, "B9C4D6", -9, -8, 11, tone=False); ink(c, curve([(-18, -48), (-4, -40), (12, -46)], False), 5)
    form(c, curve([(-40, -16), (0, -8), (40, -16), (42, 12), (0, 20), (-42, 12)]), PAPIER, "B9C4D6", -8, -6, 8, tone=False); c.restore()


def eye(c, x, y, rx, ry, p, cote, lid, lidsh, las=0., cils=0):
    """Oeil complet ; cote -1 à gauche, 1 à droite ; `las` alourdit la paupière."""
    F = p["F"]; top = min(1, max(0, .86 - .86 * F[3] + las)); bot = min(.5, max(0, (1 - F[4]) * .6)); tilt = -cote * F[5] * 60; pup = .52 if p["em"] not in ("scared", "surprised") else .36
    top, bot, tilt = top + (1.02 - bot - top) * p["clin"], bot, tilt * (1 - p["clin"]); e = oval(x, y, rx, ry); c.drawPath(e, fill("FFFDF4"))
    with dans(c, e):
        c.drawPath(moins(e, move(e, 0, ry * .2)), fill("C9D3E2")); px, py, r = x + p["gx"] * rx * .56, y + p["gy"] * ry * .56, rx * pup
        c.drawPath(oval(px, py, r, r * 1.16), fill(INK)); c.drawPath(oval(px - r * .34, py - r * .46, r * .32, r * .36), fill("FFFFFF")); c.drawPath(oval(px + r * .36, py + r * .5, r * .15, r * .16), fill("FFFFFF"))
        for haut, k, a in ((True, top, tilt), (False, bot, 0)):
            if k <= .01: continue
            yy = y - ry + 2 * ry * k if haut else y + ry - 2 * ry * k; s = math.tan(math.radians(a)) * rx * 1.3; loin = y - ry * 2 if haut else y + ry * 2; arc = ry * (.10 if k > .8 else -.16) if haut else -ry * .10
            L = [(x - rx * 1.3, yy - s), (x, yy + arc), (x + rx * 1.3, yy + s)]; aire = curve([*L[:1], L[1], *L[2:], (x + rx * 1.4, loin, 1), (x - rx * 1.4, loin, 1)]); aire = skia.Op(aire, poly(L[0], L[2], (x + rx * 1.4, loin), (x - rx * 1.4, loin)), _OU)
            c.drawPath(aire, fill(lidsh if haut else lid)); ink(c, curve(L, False), 13 if haut else 7, taper=False)
    ink(c, e, 9)
    yl = y - ry + 2 * ry * top * .8
    for i in range(cils):
        a = math.radians(-90 + cote * (38 + 17 * i)); q = np.array([x + rx * math.cos(a), max(yl, y + ry * math.sin(a))]); d = np.array([math.cos(a), math.sin(a)]); ink(c, curve([q, q + d * 22 + (0, 3), q + d * 40 + (0, -9)], False), 10)


def brow(c, x, y, l, p, cote, w=28):
    F = p["F"]; c.save(); c.translate(x, y - F[2] * 460 - (12 * F[8] if cote > 0 else 0) + 10 * p["clin"]); c.rotate(-cote * F[1] * 34); ink(c, curve([(-l, 7), (0, -9), (l, 7)], False), w); c.restore()


def mouth(c, x, y, w, h, p, fond="4A0A1C", dents=5):
    """Bouche calculée : ouverture, largeur, sourire, dents serrées, travers."""
    F = p["F"]; op, sm, tr = p["op"], F[0], F[8]; serre = 0 if p.get("parle") else F[7]; w = w * p["wide"] * (1 + .06 * max(0, sm)); x = x + tr * w * .16; ouvre = max(op, .30 * serre)
    cg, cd = y - sm * h * .26 + tr * 6, y - sm * h * .26 - tr * 16; m = y + sm * h * .20
    if ouvre < .07:
        ink(c, curve([(x - w, cg), (x - w * .4, m), (x + w * .4, m), (x + w, cd)], False), 13)
        for q, s in ((cg, -1), (cd, 1)): ink(c, curve([(x + s * w - 4, q - 10), (x + s * (w + 7), q), (x + s * w - 2, q + 10)], False), 7)
        return
    H_ = h * ouvre; hx, hd = m - H_ * .38, m + H_ * .62; b = curve([(x - w, cg, 1), (x - w * .5, (cg + hx * 3) / 4), (x, hx), (x + w * .5, (cd + hx * 3) / 4), (x + w, cd, 1), (x + w * .52, (cd + hd * 4) / 5), (x, hd), (x - w * .52, (cg + hd * 4) / 5)]); c.drawPath(b, fill(fond))
    with dans(c, b):
        if serre > .4: c.drawPath(b, fill("FFFDF4")); ink(c, curve([(x - w, (cg + m) / 2 + 3), (x, (hx + hd) / 2), (x + w, (cd + m) / 2 + 3)], False), 5, taper=False); bas = hd + 9
        else:
            bas = hx + min(26, H_ * .42); c.drawPath(curve([(x - w - 9, cg - 60, 1), (x + w + 9, cd - 60, 1), (x + w + 9, bas - 4), (x, bas), (x - w - 9, bas - 4)]), fill("FFFDF4"))
            if H_ > h * .42: c.drawPath(oval(x + 4, hd + 6, w * .52, H_ * .30), fill("FF6F7D"))
        for i in range(1, dents): q = x - w + 2 * w * i / dents; ink(c, curve([(q, hx - 14), (q + 2, bas)], False), 4, taper=False)
    ink(c, b, 10)


def goutte(c, x, y, s=1.):
    c.save(); c.translate(x, y); c.scale(s, s); form(c, curve([(0, -26, 1), (21, 14), (0, 34), (-21, 14)]), "8FE3FF", "3FA9DA", -7, -5, 7, tone=False); c.drawPath(oval(-8, 10, 5, 9), fill("FFFFFF")); c.restore()
def sueur(c, p, P, s=1.):
    if p["em"] == "scared":
        for i, (x, y) in enumerate(P): u = (p["t"] * .9 + i * .37) % 1; goutte(c, x, y + 95 * u * u, s * min(1, u * 5) * (.8 + .2 * i))


# ---------------------------------------------------------------- personnages : dessin(c, pose), origine au centre du corps
CORPS_FRAISE = [(0, -262), (118, -268), (212, -196), (236, -70), (196, 86), (108, 226), (6, 292), (-100, 226), (-194, 86), (-236, -70), (-212, -196), (-118, -268)]
GRAINS = ((-190, -96, 8), (-140, 100, 12), (-92, 186, 14), (-30, 238, 4), (36, 236, -4), (96, 184, -14), (146, 98, -12), (184, 14, -10), (204, -72, -8), (-150, -196, 6), (150, -198, -6), (-4, 206, 0), (-196, -146, 8), (198, -148, -8))


def grain(c, x, y, r, s=1., ombre="A30F2E"):
    c.save(); c.translate(x, y); c.rotate(r); c.scale(s, s); q = curve([(0, -15, 1), (9, 3), (0, 13), (-9, 3)]); c.drawPath(move(q, 3, 4), fill(ombre)); c.drawPath(q, fill("FFD23F")); ink(c, q, 4); c.restore()


def feuilles(c):
    g, gs = "4FB23A", "1F6B3A"; form(c, curve([(-12, -286), (-20, -350), (8, -404), (40, -396, 1), (24, -352), (26, -286)]), g, gs, -9, -4, 10, tone=False)
    form(c, curve([(-6, -330), (60, -318), (128, -330), (214, -292, 1), (150, -274), (176, -204, 1), (98, -238), (66, -178, 1), (22, -232), (-34, -170, 1), (-62, -236), (-150, -188, 1), (-134, -262), (-222, -270, 1), (-140, -314), (-70, -312)]), g, gs, -16, -14, 11, "8FDC5E")
    for q in ([(10, -300), (50, -262), (62, -212)], [(-8, -300), (-24, -254), (-32, -204)], [(40, -306), (110, -296), (166, -290)], [(-30, -302), (-100, -290), (-166, -274)]): ink(c, curve(q, False), 5)


def fraise_nue(c, base="EE2B3B", sh="A30F2E", grains=1., vif="FF7A6E"):
    form(c, curve(CORPS_FRAISE), base, sh, -44, -30, 13, vif)
    if grains > .05:
        for x, y, r in GRAINS: grain(c, x, y, r, grains, sh)
    c.drawPath(oval(-196, 20, 11, 40, -16), fill("FFFFFF", .92)); c.drawPath(oval(-178, 82, 7, 10), fill("FFFFFF", .92))


def fraise(c, p):
    fraise_nue(c); red, sh = "EE2B3B", "B81A38"
    eye(c, -76, -62, 70, 82, p, -1, red, sh, .06, 3); eye(c, 78, -62, 66, 80, p, 1, red, sh, .06, 3); mouth(c, 2, 104, 80, 112, p); ink(c, curve([(-20, 176), (4, 182), (30, 174)], False), 7)
    c.drawPath(oval(-118, 64, 7, 7), fill(INK))                                          # grain de beauté
    c.save(); c.rotate(p["lag"], 0, -280); feuilles(c); c.restore()
    brow(c, -88, -178, 56, p, -1, 25); brow(c, 92, -178, 54, p, 1, 25); sueur(c, p, [(196, -180), (-206, -120)])


_plie = lambda P: [(x + 44 * (1 - ((y + 40) / 300) ** 2) - 14, y) for x, y in P]
TETE = _plie([(-70, -300), (-10, -338), (66, -306), (104, -190), (118, -30), (112, 130), (84, 262), (36, 322), (-30, 316), (-84, 240), (-108, 100), (-106, -60), (-96, -200)])
_r = np.random.default_rng(7)
BARBE = [(2 + 84 * d * math.cos(a), 196 + 92 * d * math.sin(a)) for a, d in zip(_r.uniform(0, math.pi, 34), _r.uniform(.55, 1., 34))]
CHAPEAU = [(-112, -256), (-116, -392), (-78, -462), (-20, -440), (30, -470), (92, -446), (124, -372), (126, -256)]


def inspecteur(c, p):
    ye, sh, coat, cs = "FFC928", "C97A12", "C79A5E", "6E4630"
    form(c, curve([(-176, 330), (-60, 262), (90, 262), (206, 330), (250, 520), (262, 800, 1), (-232, 800, 1), (-214, 520)]), coat, cs, -46, -20, 13, "E9C78E"); form(c, poly((-58, 262), (74, 262), (22, 520)), PAPIER, "B9C4D6", -20, -6, 9, tone=False)
    form(c, poly((-12, 300), (24, 300), (34, 330), (44, 470), (18, 520), (-10, 470), (-22, 330)), "C2182F", "7A0F26", -12, -4, 8, tone=False)
    head = curve(TETE); form(c, head, ye, sh, -38, -14, 13, "FFE98A"); ink(c, curve(_plie([(76, -210), (92, -40), (84, 130), (50, 262)]), False), 6); ink(c, curve(_plie([(-88, -20), (-90, 80), (-70, 200)]), False), 5)
    for x, y, r in ((-66, 214, 0), (76, 176, 20)): c.drawPath(oval(x, y, 7, 14, r), fill("7A4216"))
    for x, y in BARBE: ink(c, curve([(x, y), (x + 3, y + 9)], False), 4, taper=False)
    with dans(c, head): c.drawPath(oval(-22, 330, 62, 40), fill("6B3A18"))
    ink(c, head, 13)
    form(c, poly((-66, 268), (-176, 322), (-196, 420), (-84, 470), (-14, 372)), coat, cs, -14, -12, 11); form(c, poly((82, 268), (196, 318), (222, 420), (108, 476), (36, 372)), coat, cs, -26, -12, 11)
    for x, y in ((-92, 440), (108, 446)): form(c, oval(x, y, 12, 12), "3A2418", w=5)
    c.save(); c.translate(24, 0); eye(c, -44, -86, 58, 60, p, -1, ye, "DE9A17", .14); eye(c, 66, -86, 52, 58, p, 1, ye, "DE9A17", .14)
    ink(c, curve([(-88, -14), (-46, 0), (-4, -14)], False), 7); ink(c, curve([(28, -14), (66, -2), (102, -18)], False), 7); mouth(c, 4, 98, 68, 92, p, "4A1410"); c.restore()
    with dans(c, head): c.drawPath(curve([(-130, -330), (150, -330), (150, -190), (20, -168), (-120, -186)]), fill(sh))
    hat, hs = "4A3B52", "241A30"; c.save(); c.rotate(p["lag"] * .7, 10, -250); c.translate(0, -abs(p["lag"]) * 1.5); calotte = curve(CHAPEAU); form(c, calotte, hat, hs, -40, -8, 13, "7A6788")
    with dans(c, calotte): c.drawPath(poly((-130, -330), (140, -330), (140, -262), (-130, -262)), fill("C2182F")); ink(c, curve([(-114, -326), (6, -312), (126, -326)], False), 8, taper=False)
    form(c, curve([(-226, -236), (-130, -286), (0, -270), (140, -288), (236, -262), (214, -216), (110, -206), (0, -196), (-120, -196), (-206, -206)]), hat, hs, -20, -22, 13, "7A6788"); c.restore()
    brow(c, -30, -160, 48, p, -1, 29); brow(c, 96, -160, 46, p, 1, 29); sueur(c, p, [(128, -120), (-88, -96), (140, 20)])


def tomate(c, p):
    red, sh = "FF6A2B", "B8331A"
    for s in (-1, 1): limb(c, [(s * 44, 70), (s * 50, 112), (s * 48, 138)], 10, 9, red, sh, 7); form(c, curve([(s * 48 - 24, 128), (s * 48 + 6, 120), (s * 48 + 30, 136), (s * 48 + 28, 152, 1), (s * 48 - 28, 152, 1)]), "F2A7C3", "B65A86", -6, -5, 7, tone=False)
    form(c, curve([(0, -92), (66, -98), (118, -48), (122, 16), (84, 78), (0, 96), (-84, 78), (-122, 16), (-118, -48), (-66, -98)]), red, sh, -24, -16, 9, "FFB37A")
    for i in range(-3, 4): form(c, oval(i * 21, 92 - i * i * 3.2, 11, 11), "FFFDF4", "C9D3E2", -3, -3, 5, tone=False)                      # collier de perles
    eye(c, -44, -22, 33, 36, p, -1, red, sh, .05); eye(c, 44, -22, 33, 36, p, 1, red, sh, .05)
    for s in (-1, 1): l = curve([(s * 7, -34), (s * 36, -64), (s * 104, -82, 1), (s * 88, -8), (s * 46, 22), (s * 10, 4)]); ink(c, l, 18); ink(c, l, 9, "8E44AD")          # lunettes papillon
    ink(c, curve([(-9, -30), (0, -36), (9, -30)], False), 13, taper=False); mouth(c, 0, 42, 38, 46, p, dents=4)
    c.save(); c.rotate(p["lag"], 0, -90)                                                 # feuilles et bigoudis
    form(c, curve([(-6, -100), (-10, -130), (8, -146), (18, -138, 1), (10, -100)]), "57A639", "1F6B3A", -5, -3, 7, tone=False)
    form(c, curve([(0, -114), (52, -122), (104, -98, 1), (62, -92), (58, -70, 1), (24, -92), (0, -72, 1), (-24, -92), (-58, -70, 1), (-62, -92), (-104, -98, 1), (-52, -122)]), "57A639", "1F6B3A", -8, -7, 8, "9BE06B", tone=False)
    for x, y, r in ((-62, -118, -20), (0, -134, 0), (62, -118, 20)):
        c.save(); c.translate(x, y); c.rotate(r); form(c, oval(0, 0, 27, 17), "F2A7C3", "B65A86", -6, -5, 7, tone=False)
        for q in (-10, 2, 13): ink(c, curve([(q, -14), (q + 3, 0), (q, 14)], False), 4)
        c.restore()
    c.restore(); brow(c, -46, -84, 26, p, -1, 13); brow(c, 46, -84, 26, p, 1, 13)


PERSONNAGES = {"suspecte_fraise": (fraise, dict(ep=(186, 60), r=(21, 19), col=("EE2B3B", "A30F2E"), gant=.92, base=280)),
               "inspecteur_banane": (inspecteur, dict(ep=(168, 390), r=(56, 40), col=("C79A5E", "6E4630"), gant=.94, base=440)),
               "temoin_tomate": (tomate, dict(ep=(108, 16), r=(10, 9), col=("FF6A2B", "B8331A"), gant=.55, base=150))}


def bras(c, kind, p, s, ou):
    """Dessine le bras s s'il appartient à la couche `ou` : derrière le corps, devant, ou la main posée sur la table."""
    _, k = PERSONNAGES[kind]; g = GEO[kind]; x, y, a, forme, vx, vy = p["mains"][s]; y += p["dy"]; pose = g["table"] and y > g["table"] - 40; croise = abs(x) < g["hw"] * .8 and not pose; couche = "devant" if croise or g["role"] == "droite" and not pose else "derriere"; coupe = croise and (g["role"] != "droite" or g.get("libre", False))
    if ou == couche or coupe and ou == "derriere":
        r = math.radians(p["rot"]); ex, ey = s * k["ep"][0], k["ep"][1] - k["base"]; ep = np.array([ex * math.cos(r) - ey * p["sq"] * math.sin(r) + p["dx"], ex * math.sin(r) + ey * p["sq"] * math.cos(r) + k["base"] + p["dy"]]); m = np.array([x, y]); mil = (ep + m) / 2; u = 1 if g["table"] else .4
        coude = mil + ((s * 78 if pose else s * 104 if coupe else s * 40) * u, (10 if pose else 62) * u); limb(c, [coude, m] if coupe and ou == "devant" else [ep, coude, m], *k["r"], *k["col"], 11 if k["r"][0] > 40 else 9)
    if ou == ("table" if pose else couche):
        v = math.hypot(vx, vy)
        if v > 46:                                                        # traits de vitesse
            for i in (-1, 0, 1): n = np.array([-vy, vx]) / v * i * 26; ink(c, curve([(x + vx * .4 + n[0], y + vy * .4 + n[1]), (x + vx * 1.5 + n[0], y + vy * 1.5 + n[1])], False), 11, PAPIER, a=.8)
        glove(c, x, y, a, s if forme == "table" else -s, forme, k["gant"])


# ---------------------------------------------------------------- décor
def rayons(c, x, y, a, b, n=18, rot=0., R=2600):
    c.drawRect(skia.Rect.MakeLTRB(x - R, y - R, x + R, y + R), fill(a))
    for i in range(n): u, v = rot + math.tau * i / n, rot + math.tau * (i + .5) / n; c.drawPath(poly((x, y), (x + R * math.cos(u), y + R * math.sin(u)), (x + R * math.cos(v), y + R * math.sin(v))), fill(b))


@functools.lru_cache(None)
def mur():
    rec = skia.PictureRecorder(); c = rec.beginRecording(skia.Rect.MakeLTRB(-700, -500, 1800, 2500)); wall = poly((-700, -500), (1800, -500), (1800, 1400), (-700, 1400)); c.drawPath(wall, fill("12495A"))
    cone, core = poly((400, 150), (680, 150), (1180, 1400), (-100, 1400)), poly((450, 150), (630, 150), (960, 1400), (120, 1400)); c.drawPath(cone, fill("2E8C93")); c.drawPath(core, fill("58B9AE")); trame(c, moins(cone, core), "58B9AE", 0, 1500, 0, 0, 20, .55)
    trame(c, poly((-700, -500), (400, -500), (400, 150), (-100, 1400), (-700, 1400)), "0B2A38", 540, 200, -100, 1300, 24); trame(c, poly((680, -500), (1800, -500), (1800, 1400), (1180, 1400), (680, 150)), "0B2A38", 540, 200, 1180, 1300, 24); f = police("Anton.ttf", 46)
    for i in range(12):
        y = 1290 - i * 128; ink(c, curve([(-700, y), (540, y), (1800, y)], False), 7 if i % 2 else 11, "E8F4DC", taper=False, a=.75)
        for x in (-460, 20, 980, 1460): c.drawString(str(100 + 10 * i), x, y - 12, f, fill("E8F4DC", .8))
    return rec.finishRecordingAsPicture()


def lampe(c, a):
    c.save(); c.translate(540, -420); c.rotate(a); c.translate(-540, 420); ink(c, curve([(540, -420), (540, 40)], False), 10, taper=False); c.drawPath(oval(540, 150, 62, 44), fill("FFF6C8")); ink(c, oval(540, 150, 62, 44), 9)
    form(c, curve([(500, 30, 1), (580, 30, 1), (610, 84), (720, 150, 1), (540, 166), (360, 150, 1), (470, 84)]), "1E7A5A", "0C3F38", -30, -8, 13, "5FC492"); c.restore()


@functools.lru_cache(None)
def table():
    rec = skia.PictureRecorder(); c = rec.beginRecording(skia.Rect.MakeLTRB(-700, 1200, 1800, 2600)); top, front = poly((-700, TABLE), (1800, TABLE), (1800, BORD), (-700, BORD)), poly((-700, BORD), (1800, BORD), (1800, 2600), (-700, 2600))
    c.drawPath(top, fill("B4603A")); trame(c, top, "E99A55", 540, 1560, 540, 1290, 22, .8); c.drawPath(oval(320, 1334, 250, 22), fill("6B2F2C")); c.drawPath(oval(760, 1334, 230, 20), fill("6B2F2C")); c.drawPath(front, fill("5A2C2A")); trame(c, front, "2A1420", 540, 1480, 540, 1900, 24)
    ink(c, curve([(-700, TABLE), (540, TABLE - 3), (1800, TABLE)], False), 11, taper=False); ink(c, curve([(-700, BORD), (540, BORD + 3), (1800, BORD)], False), 15, taper=False)
    c.save(); c.translate(640, 1440); c.rotate(-5); form(c, poly((-190, -58), (150, -58), (190, 58), (-230, 58)), "E8B25C", "A8682E", -10, -14, 9, tone=False); form(c, poly((-166, -46), (132, -46), (160, 42), (-196, 42)), "FFF3D2", w=6); c.drawString(traduire("DOSSIER N° 200"), -138, 8, police("SpecialElite.ttf", 34), fill(INK)); c.restore()
    return rec.finishRecordingAsPicture()


def commissariat(c, P, t):
    c.drawPicture(mur())
    with dans(c, poly((-700, -500), (1800, -500), (1800, TABLE), (-700, TABLE))):
        if "inspecteur_banane" in P: c.drawPath(move(curve([(640, 1500), (700, 900), (760, 640), (800, 470), (1010, 450), (1060, 640), (1120, 700), (1130, 1500)]), P["inspecteur_banane"]["dx"] * 2, 0), fill("0E3646", .9))
        if "suspecte_fraise" in P: c.drawPath(move(curve([(30, 1400), (-20, 980), (60, 760), (260, 700), (420, 800), (440, 1400)]), P["suspecte_fraise"]["dx"] * 2, 0), fill("0E3646", .75))
    lampe(c, 1.6 * math.sin(t * 1.25))


DECORS = {"commissariat": (commissariat, table)}            # fond(c, poses, t) et premier plan, une image enregistrée
RAYONS = {("suspecte_fraise", "angry"): ("F59A23", "FFC23C"), ("suspecte_fraise", "surprised"): ("F59A23", "FFC23C"), ("suspecte_fraise", "scared"): ("3B2A6B", "55409A"), ("inspecteur_banane", "angry"): ("8E1230", "C2182F"),
          ("inspecteur_banane", "scared"): ("3B2A6B", "55409A"), ("temoin_tomate", "angry"): ("1F7F7A", "3FB5A8"), ("temoin_tomate", "proud"): ("1F7F7A", "3FB5A8")}


def monde(c, film, sh, f):
    """Tout ce qui bouge sur un dessin (f = première image du dessin)."""
    role = lambda k: GEO[k]["role"]; here = sorted((k for i, k in film.cast.items() if i in (sh.get("present") or film.cast)), key=lambda k: ("droite", "gauche", "petit").index(role(k))); fond, avant = DECORS[sh["set"]]; P = {k: film.poses[i][f] for i, k in film.cast.items() if k in here}; t = f / film.fps; seul = here[0] if len(here) == 1 else None
    r = RAYONS.get((seul, P[seul]["em"])) if seul else None
    if r: g = GEO[seul]; rayons(c, g["x"], g["y"], *r, rot=t * .12); trame(c, poly((-700, 700), (1800, 700), (1800, 1400), (-700, 1400)), r[0], 0, 760, 0, 1500, 26, .8)
    else:
        fond(c, P, t)
        if seul and P[seul]["em"] == "sad": c.drawPath(poly((-700, -500), (1800, -500), (1800, TABLE), (-700, TABLE)), fill("0B1622", .55))
    def un(k):
        p = P[k]; dessin, q = PERSONNAGES[k]; g = GEO[k]; c.save(); c.translate(g["x"], g["y"])
        for s in (-1, 1): bras(c, k, p, s, "derriere")
        c.save(); c.translate(p["dx"], q["base"] + p["dy"]); c.rotate(p["rot"]); c.scale(1 / math.sqrt(p["sq"]), p["sq"]); c.translate(0, -q["base"]); dessin(c, p); c.restore()
        if role(k) != "droite": [bras(c, k, p, s, "devant") for s in (-1, 1)]
        c.restore()
    for k in here:
        if role(k) != "petit": un(k)
    for k in here:                                                        # les mains de droite passent devant le voisin
        if role(k) != "droite": continue
        c.save(); c.translate(GEO[k]["x"], GEO[k]["y"])
        for s in (-1, 1): bras(c, k, P[k], s, "devant")
        c.restore()
    c.drawPicture(avant())
    for k in here:
        if role(k) == "petit":
            c.drawPath(oval(-60, 1442, 110, 15), fill("6B2F2C"))
            with dans(c, poly((-700, -500), (1800, -500), (1800, 1462), (-700, 1462))): un(k)
        else:
            c.save(); c.translate(GEO[k]["x"], GEO[k]["y"])
            for s in (-1, 1): bras(c, k, P[k], s, "table")
            c.restore()


# ---------------------------------------------------------------- plans de coupe : dessin(c, u de 0 à 1, t)
def _cadre(c, x, y, s): c.translate(x, y); c.scale(s, s)


def obj_fraise(c, u, t): rayons(c, 540, 860, "1F7F7A", "2E9B93", rot=t * .1); _cadre(c, 540, 880, 1.35 + .12 * u); c.rotate(4 * math.sin(t * 2)); fraise_nue(c); feuilles(c)


def obj_fleur(c, u, t):
    """La fleur : son coeur gonfle, rougit, et devient la « chair » de la fraise."""
    g = ease((u - .22) / .60); rayons(c, 540, 700, "1F7F7A", "2E9B93", rot=t * .1); _cadre(c, 540, 860, 1.32 + .06 * u); chute = ease((u - .30) / .5)
    f = .55 + .45 * g; vert = lambda: (c.save(), c.translate(0, -262), c.scale(f, f), c.translate(0, 262), feuilles(c), c.restore())
    if g < .12: vert()
    for i in range(5):                                                    # cinq pétales en couronne, qui se détachent l'un après l'autre
        a = 36 + 72 * i; q = ease((u - .26 - .05 * (i * 2 % 5)) / .45); r = math.radians(a); c.save(); c.translate(math.sin(r) * 330 * q, -150 - math.cos(r) * 120 * q + 1150 * q * q); c.rotate(a + 200 * q * (1 if i % 2 else -1))
        form(c, curve([(0, 10), (96, -90), (112, -210), (44, -276), (0, -254, 1), (-44, -276), (-112, -210), (-96, -90)]), "FFFDF4", "C9D3E2", -18, -14, 11, tone=False)
        for w in (-26, 0, 26): ink(c, curve([(w * .5, -70), (w * 1.3, -170)], False), 5)
        c.restore()
    s = .40 + .60 * g + .05 * math.sin(g * math.pi * 3) * (1 - g); c.save(); c.translate(0, -262 + 42 * (1 - g)); c.scale(s, s * (.72 + .28 * g)); c.translate(0, 262); fraise_nue(c, melange("F2D84A", "EE2B3B", g), melange("B98A1E", "A30F2E", g), .5 + .5 * g, melange("FFF3A0", "FF7A6E", g)); c.restore()
    if g >= .12: vert()


def obj_grains(c, u, t):
    c.drawRect(skia.Rect.MakeWH(W, H), fill("EE2B3B")); trame(c, poly((0, 0), (W, 0), (W, H), (0, H)), "A30F2E", 200, 300, 1300, 2300, 30, .8); _cadre(c, 540, 860, 1 + .10 * u)
    for j in range(-4, 6):
        for i in range(-3, 4):
            x, y = i * 250 + (j % 2) * 125, j * 210
            if math.hypot(x, y) < 330: continue
            c.drawPath(oval(x + 6, y + 10, 62, 70), fill("A30F2E")); c.drawPath(oval(x, y, 56, 64), fill("C91D36")); grain(c, x, y, 6 * i, 2.9)
    k = min(1, u * 6); k = k * (1 + .25 * math.sin(k * math.pi)); c.scale(k, k); limb(c, [(200, 200), (330, 350), (430, 470)], 34, 40, "6B3A18", "3A1C10", 12); verre = oval(0, 0, 285, 285); c.drawPath(verre, fill("FF8A7C"))
    with dans(c, verre): c.drawPath(oval(20, 36, 170, 210), fill("EE2B3B")); grain(c, 0, 0, 5 * math.sin(t * 3), 11, "A30F2E"); c.drawPath(oval(-170, -120, 26, 86, 38), fill("FFFFFF", .8))
    ink(c, verre, 40); ink(c, verre, 20, "FFC928")


def obj_pasteque(c, u, t):
    rayons(c, 540, 900, "F59A23", "FFC23C", rot=t * .1); _cadre(c, 540, 800, 1.18 + .1 * u); c.rotate(-10 + 5 * math.sin(t * 2.4)); demi = lambda r: skia.Op(oval(0, 0, r, r), poly((-900, 0), (900, 0), (900, 900), (-900, 900)), _ET)
    form(c, demi(400), "2F8F3E", "155A2C", -20, -26, 14); c.drawPath(demi(352), fill("E9F7C8")); form(c, demi(322), "F23B4B", "B31633", -40, -30, 8, "FF7A6E")
    for a, r in ((20, 230), (45, 170), (45, 262), (70, 226), (90, 130), (92, 262), (112, 210), (135, 262), (138, 160), (160, 235)): c.save(); c.translate(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))); c.rotate(a - 90); q = curve([(0, -20, 1), (11, 4), (0, 17), (-11, 4)]); c.drawPath(q, fill(INK)); c.drawPath(oval(-3, 3, 3, 5), fill("FFFFFF")); c.restore()


def obj_avocat(c, u, t):
    """Le jeu de mots : un avocat en costume, mallette à la main."""
    rayons(c, 540, 860, "8E1230", "C2182F", rot=t * .1); k = min(1, u * 7); _cadre(c, 540, 1000 + 700 * (1 - ease(k)), 1.22); c.rotate(2.5 * math.sin(t * 3)); p = dict(em="proud", F=[.8, .1, .02, .55, .85, 0, 0, 0, .5], clin=1. if .55 < u < .62 else 0., gx=0, gy=.05, op=0, wide=1)
    peau = curve([(0, -400), (112, -350), (158, -200), (238, 20), (240, 200), (130, 330), (0, 356), (-130, 330), (-240, 200), (-238, 20), (-158, -200), (-112, -350)]); form(c, peau, "2F6B34", "153F22", -26, -20, 14, "6FB05A"); chair = curve([(0, -362), (88, -318), (128, -190), (200, 30), (200, 190), (108, 294), (0, 314), (-108, 294), (-200, 190), (-200, 30), (-128, -190), (-88, -318)]); form(c, chair, "E8EE8A", "B9C24A", -24, -18, 8, "FBFFC8")
    form(c, curve([(-206, 40, 1), (-70, -20, 1), (0, 140, 1), (70, -20, 1), (206, 40, 1), (222, 200), (120, 316), (0, 340), (-120, 316), (-222, 200)]), "2B3350", "141830", -24, -18, 12, "5A668F"); form(c, oval(0, 214, 74, 78), "8A4B22", "4E2510", -16, -14, 10, "C98148"); form(c, poly((-70, -20), (0, 34), (70, -20), (0, 140)), PAPIER, "B9C4D6", -8, -6, 8, tone=False); form(c, poly((-20, 26), (20, 26), (12, 52), (24, 116), (0, 140), (-24, 116), (-12, 52)), "C2182F", "7A0F26", -8, -4, 7, tone=False)
    for s in (-1, 1): eye(c, s * 46, -196, 38, 42, p, s, "E8EE8A", "C2CB55", .02); ink(c, oval(s * 46, -196, 50, 52), 9); brow(c, s * 48, -262, 34, p, s, 17)
    mouth(c, 0, -104, 48, 60, p); limb(c, [(222, 90), (300, 170), (280, 262)], 26, 24, "2B3350", "141830", 10); form(c, curve([(170, 330, 1), (390, 330, 1), (396, 480, 1), (164, 480, 1)]), "8A4B22", "4E2510", -14, -16, 11, "C98148"); ink(c, curve([(250, 330), (252, 298), (308, 298), (310, 330)], False), 14, taper=False); form(c, poly((266, 384), (294, 384), (294, 412), (266, 412)), "FFC928", w=6); glove(c, 280, 262, 176, 1, "fist", .72)


OBJETS = {"fraise": obj_fraise, "fraise_zoom": obj_grains, "pasteque": obj_pasteque, "fleur": obj_fleur, "avocat": obj_avocat}


# ---------------------------------------------------------------- caméra et film
VISAGE = {"suspecte_fraise": (320, 1040, 1.72, 2.35), "inspecteur_banane": (772, 830, 1.62, 2.55), "temoin_tomate": (-60, 1290, 2.55, 3.1)}      # centre du visage, zoom gros plan et très gros plan


class Film:
    def __init__(s, tl): LANGUE[0] = tl.get("language", "fr"); s.tl, s.fps, s.cast, s.poses = tl, tl["fps"], {c["id"]: c["character"] for c in tl["cast"]}, jouer(tl); s.plan = {f: sh for sh in tl["shots"] for f in range(sh["start_frame"], sh["end_frame"] + 1)}; s.memo = {}


def camera(film, sh, f):
    """(x, y visés, zoom, angle, secousse x, y)"""
    cam = sh["camera"]; T = cam["target"]; T = [T] if isinstance(T, str) else T; st = cam["shot_type"]; n = max(1, sh["end_frame"] - sh["start_frame"]); k = f - sh["start_frame"]; u = k / n; e = ease(u); mv = cam["move"]
    if len(T) == 1: x, y, gros, tres = VISAGE[film.cast[T[0]]]; z = dict(extreme_closeup=tres, closeup=gros, medium=gros * .78).get(st, gros * .62); y += ((960 - 800) - (190 if sh.get("overlay") else 0)) / z                 # sous le titre
    elif len(T) == 2: x, y, z = 530, 945 if sh.get("overlay") else 1035, .96
    else: x, y, z = 430, 1060, .85
    z *= dict(push_in=.97 + .11 * e, pull_out=1.08 - .11 * e).get(mv, 1 + .02 * u); rot = dict(low=-3.5, high=3.).get(cam["angle"], 0) if len(T) == 1 else 0
    if len(T) == 1 and st != "extreme_closeup" and n > 3.0 * film.fps and u > .5: z *= 1.14
    z *= 1 + .07 * math.exp(-k / 1.8); x += dict(orbit_left=-26, orbit_right=26, pan_left=-26, pan_right=26).get(mv, 0) * (e - .5) * 2; sx = sy = 0.
    choc = [f - round(q["time"] * film.fps) - 1 for q in sh.get("sfx") or [] if q["id"] in ("boum", "scratch", "buzzer")]; amp = max([20 * math.exp(-q / 3.) for q in choc if q >= 0], default=0) + (6 if mv == "shake" else 0)
    if amp > .4: i = f // STEP; sx, sy = amp * math.sin(i * 2.4 + 1), amp * math.cos(i * 3.7)
    return x, y, z, rot, sx, sy, min([q for q in choc if q >= 0], default=99)


def image(film, f):
    """Une image du film, déterministe."""
    sh = film.plan[f]; s = skia.Surface(W, H); c = s.getCanvas(); ins = next((p for p in sh.get("props") or [] if p["start_frame"] <= f <= p["end_frame"] and p.get("mode") != "float"), None); d = f - (f - sh["start_frame"]) % STEP
    if ins: n = max(1, ins["end_frame"] - ins["start_frame"]); q = f - (f - ins["start_frame"]) % STEP; OBJETS[ins["id"]](c, (q - ins["start_frame"]) / n, q / film.fps); return s.makeImageSnapshot()
    if film.memo.get("d") != d: rec = skia.PictureRecorder(); monde(rec.beginRecording(skia.Rect.MakeLTRB(-700, -500, 1800, 2600)), film, sh, d); film.memo = dict(d=d, pic=rec.finishRecordingAsPicture())
    x, y, z, rot, sx, sy, choc = camera(film, sh, f); c.clear(col("0B2A38")); c.save(); c.translate(W / 2 + sx, H / 2 + sy); c.rotate(rot); c.scale(z, z); c.translate(-x, -y); c.drawPicture(film.memo["pic"]); c.restore()
    if choc < 7:                                                          # traits d'impact, du bord vers le centre
        r = np.random.default_rng(f // STEP)
        for a in np.linspace(0, math.tau, 46, endpoint=False) + r.uniform(-.05, .05, 46): R0 = r.uniform(.60, .86) + .05 * choc; e = np.array([math.cos(a) * W * .80, math.sin(a) * H * .72]); n = np.array([-e[1], e[0]]) / np.linalg.norm(e) * r.uniform(6, 20); o = np.array([W / 2, H / 2]); c.drawPath(poly(o + e * R0, o + e * 1.3 + n, o + e * 1.3 - n), fill(PAPIER, .9))
    return s.makeImageSnapshot()


def manquants(tl: dict) -> list[str]:
    """Ce que le scénario demande et qui n'a pas de dessin."""
    m = {f"personnage {c['character']}" for c in tl["cast"] if c["character"] not in PERSONNAGES} | {f"décor {s['set']}" for s in tl["shots"] if s["set"] not in DECORS}
    return sorted(m | {f"objet {p['id']}" + (" (mode float)" if p.get("mode") == "float" else "") for s in tl["shots"] for p in s.get("props") or [] if p["id"] not in OBJETS or p.get("mode") == "float"})


def _debut(tl): global _FILM; _FILM = Film(tl)            # une seule fois par processus


def _lot(out, frames):
    film = _FILM; out = Path(out)
    for f in frames: tmp = out / f"_{f:05d}.jpg"; image(film, f).save(str(tmp), skia.kJPEG, 95); tmp.replace(out / f"{f:05d}.jpg")
    return len(frames)


def rendre(tl: dict, out: Path, frames, workers: int | None = None) -> None:
    frames = sorted(frames); out = Path(out); out.mkdir(parents=True, exist_ok=True); t0 = time.time(); n = workers or int(os.environ.get("VIDPIPE_2D_PROCESSUS", 0)) or min(8, max(1, (os.cpu_count() or 4) - 4)); paires = [frames[i:i + STEP] for i in range(0, len(frames), STEP)]; g = 6 * n; fait = 0
    lots = [sum(paires[i + j:i + g:n], []) for i in range(0, len(paires), g) for j in range(min(n, len(paires) - i))] if len(frames) > 60 else [[f] for f in frames]          # entrelacés : les images arrivent dans l'ordre du film (--live)
    if not frames: return
    with ProcessPoolExecutor(min(n, len(lots)), initializer=_debut, initargs=(tl,)) as ex:
        for i, k in enumerate(ex.map(_lot, [str(out)] * len(lots), lots)):
            fait += k
            if i % 10 == 9: print(f"    [2d] {fait}/{len(frames)} images, {time.time() - t0:.0f} s", flush=True)
    print(f"    [2d] fini : {len(frames)} images en {time.time() - t0:.0f} s sur {min(n, len(lots))} processus", flush=True)


from . import dessin_nuit, dessin_serie  # noqa: E402,F401 — ajoutent l'univers « chambre » et la série aux tables ci-dessus
