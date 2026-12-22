"""Série « Ton cerveau la nuit » (2D) : les adversaires du Cerveau (Bâillement, Chanson, Muscle, Moustique, Honte) et leurs plans de coupe. S'ajoute aux tables de dessin.py."""
from __future__ import annotations

import math

import numpy as np
import skia

from .dessin import (H, INK, OBJETS, PAPIER, PERSONNAGES, RAYONS, VISAGE, W, _ET, _cadre, brow, curve, dans, ease, eye, fill, form, glove, ink, limb, melange, mouth, oval, poly, rayons,
                     sueur, trame)
from .dessin_nuit import _pose, boite, cerveau, coeur, ecrit, etoile

PLEIN = poly((0, 0), (W, 0), (W, H), (0, H))
def pose(em="neutral", op=0., clin=0., t=0., gx=0., gy=.05, lag=0., wide=1., **F): return {**_pose(em, op, clin, gx, gy, **F), "t": t, "lag": lag, "wide": wide}
def note(c, x, y, s, r=0, col="FFC928"):
    c.save(); c.translate(x, y); c.rotate(r); c.scale(s, s)
    for w, k in ((26, INK), (10, col)): ink(c, curve([(18, 20), (18, -70)], False), w, k, taper=False); ink(c, curve([(18, -70), (56, -50), (50, -20)], False), w, k, taper=False)
    form(c, oval(0, 22, 24, 18, -20), col, "C97A12", -6, -6, 7, tone=False); c.restore()


# ---------------------------------------------------------------- adversaires
def baillement(c, p):
    """Oreiller mauve : petits yeux lourds, bouche immense, des Z qui s'envolent."""
    b, s, t = "BFA4F5", "7350C4", p["t"]
    for i in range(3): u = (t * .35 + i / 3) % 1; c.save(); c.translate(178 + 60 * math.sin(u * 5 + i), -240 - 260 * u); c.rotate(14 * math.sin(u * 6)); ecrit(c, "Z", 0, 0, 60 + 60 * u, "FFF9EC", 16); c.restore()
    corps = curve([(-262, -330, 1), (-130, -272), (0, -262), (130, -272), (262, -330, 1), (232, -160), (226, 40), (238, 260), (270, 420, 1), (0, 392), (-270, 420, 1), (-238, 260), (-226, 40), (-232, -160)])
    for x, y, a in ((-262, -330, -45), (262, -330, 45)):                                                # glands aux coins
        c.save(); c.translate(x, y); c.rotate(a + p["lag"] * 2)
        for k in (-14, 0, 14): ink(c, curve([(0, 0), (k, -34), (k * 1.8, -66)], False), 15, taper=False); ink(c, curve([(0, 0), (k, -34), (k * 1.8, -62)], False), 6, "FFC928", taper=False)
        c.restore(); form(c, oval(x, y, 20, 20), "FFC928", "C97A12", -5, -5, 8, tone=False)
    form(c, corps, b, s, -46, -30, 14, "E6DAFF")
    with dans(c, corps):
        for x in (-196, 196): ink(c, curve([(x * 1.08, -340), (x, -160), (x * .98, 60), (x * 1.1, 420)], False), 9, "9B7BE6", taper=False)
        for q in ([(-230, -290), (-170, -240), (-130, -180)], [(230, -290), (170, -240), (130, -180)], [(-60, -262), (-50, -230), (-60, -206)]): ink(c, curve(q, False), 7, "7350C4")
    ink(c, corps, 13)
    for q in (-1, 1): c.drawPath(oval(q * 150, 0, 36, 20), fill("FF8FB8", .6)); c.drawPath(oval(q * 74, -92, 52, 22), fill("7350C4", .55))
    eye(c, -74, -140, 52, 54, p, -1, b, "9B7BE6", .16); eye(c, 74, -140, 50, 52, p, 1, b, "9B7BE6", .16); mouth(c, 0, 80, 104, 230, p, "3A0F4A", 6); brow(c, -80, -222, 46, p, -1, 20); brow(c, 80, -222, 46, p, 1, 20); sueur(c, p, [(180, -180), (-180, -130)])


def disque(c, t, r=236):
    form(c, oval(0, 0, r, r), "2B2540", "120E1E", -26, -24, 15, "6F6597")
    for k in (.93, .85, .77): ink(c, oval(0, 0, r * k, r * k), 4, "6F6597", a=.8)
    with dans(c, oval(0, 0, r, r)):
        for a in (0, 180): q = math.radians(a + t * 70); c.drawPath(poly((0, 0), (400 * math.cos(q), 400 * math.sin(q)), (400 * math.cos(q + .34), 400 * math.sin(q + .34))), fill("FFFFFF", .16))


def chanson(c, p):
    """Vinyle : le disque tourne, le visage est sur l'étiquette."""
    t = p["t"]; joie = p["em"] in ("happy", "proud", "sly")
    if joie:
        for i in range(3): u = (t * .5 + i / 3) % 1; note(c, (-1) ** i * (228 + 20 * math.sin(u * 8)), -90 - 330 * u, .75 * min(1, 5 * u), 14 * math.sin(u * 9), ("FFC928", "FF6F9F", "6FD6FF")[i])
    disque(c, t * (1.6 if joie else .3)); e = oval(0, 0, 168, 168); form(c, e, "FF8A3D", "C44A1E", -26, -20, 11, "FFC08A")
    for s in (-1, 1): c.drawPath(oval(s * 112, 42, 26, 15), fill("FF4F5E", .6))
    c.save(); c.rotate(p["lag"] * 1.2, 0, -226)                                                        # noeud papillon sur la tête
    for s in (-1, 1): form(c, curve([(0, -240, 1), (s * 84, -292), (s * 96, -232), (s * 80, -196)]), "FF4F8B", "A3123F", -9, -9, 11, "FFB0C8", tone=False)
    form(c, oval(0, -240, 24, 24), "FFC928", "C97A12", -6, -6, 9, tone=False); c.restore()
    eye(c, -60, -44, 52, 60, p, -1, "FF8A3D", "D9602A", .02, 2); eye(c, 60, -44, 50, 58, p, 1, "FF8A3D", "D9602A", .02, 2); mouth(c, 0, 76, 72, 104, p, "5A0E1C"); brow(c, -64, -126, 42, p, -1, 20); brow(c, 64, -126, 42, p, 1, 20); sueur(c, p, [(170, -130), (-176, -90)])


def muscle(c, p):
    """Muscle : carrure de culturiste, fibres, bandeau éponge."""
    r, s = "E8455A", "98203A"
    corps = curve([(0, -262), (96, -286), (190, -262), (262, -170), (274, -40), (228, 80), (168, 180), (140, 300), (150, 460), (-150, 460), (-140, 300), (-168, 180), (-228, 80), (-274, -40), (-262, -170), (-190, -262), (-96, -286)]); form(c, corps, r, s, -44, -28, 14, "FF9AA5")
    with dans(c, corps):
        for x in (-150, -84, 84, 150): ink(c, curve([(x * .7, -300), (x * 1.5, -160), (x * 1.56, 20), (x * .95, 190), (x * .7, 460)], False), 8, "B52C46")
        ink(c, curve([(0, 190), (4, 300), (0, 440)], False), 8, "B52C46")
        bandeau = curve([(-260, -236), (0, -206), (260, -236), (260, -168), (0, -138), (-260, -168)]); form(c, bandeau, "3FB5E8", "1F6FA8", -6, -16, 12, "A8E4FF", tone=False)
        for k in (-150, -90, 90, 150): ink(c, curve([(k, -222 + abs(k) * -.04), (k + 5, -160)], False), 5, "1F6FA8")
    ink(c, corps, 14); c.save(); c.rotate(p["lag"] * 1.5, 250, -200); c.translate(62, 0)
    for a in (-16, 26): form(c, curve([(182, -210), (260, -224 + a), (292, -190 + a * 2, 1), (196, -176)]), "3FB5E8", "1F6FA8", -6, -6, 9, tone=False)
    c.restore(); eye(c, -70, -56, 58, 64, p, -1, r, "C5324A", .0); eye(c, 70, -56, 56, 62, p, 1, r, "C5324A", .0); mouth(c, 0, 92, 88, 120, p); brow(c, -76, -128, 52, p, -1, 30); brow(c, 76, -128, 52, p, 1, 30); sueur(c, p, [(170, -110), (-176, -60)])


def moustique(c, p, male=False):
    """Moustique : ailes qui battent, trompe, collerette de vampire (ou noeud papillon pour le mari)."""
    b, s, t = ("8E9BC4", "56628F", p["t"]) if male else ("7F78B8", "463F7A", p["t"]); n = int(round(t * 12)) % 2
    for q in (-1, 1):
        for a, l in ((-30, 330), (6, 270)): c.save(); c.translate(q * 60, 60); c.rotate(q * (a + (16 if n else -10)) * 1.); z = curve([(0, 0, 1), (q * l * .45, -86), (q * l, -56), (q * l * .92, 30), (q * l * .4, 34)]); c.drawPath(z, fill("DDF3FF", .78)); ink(c, z, 9); ink(c, curve([(q * 20, -6), (q * l * .8, -20)], False), 5, "7C89A6"); c.restore()
    corps = curve([(-62, 90), (62, 90), (86, 230), (54, 400), (0, 500), (-54, 400), (-86, 230)]); form(c, corps, b, s, -22, -10, 12, "C5C0EC")
    with dans(c, corps):
        for y in (190, 270, 350, 430): ink(c, curve([(-100, y), (0, y + 20), (100, y)], False), 24, "2B2540", taper=False)
    ink(c, corps, 12)
    if not male:
        for q in (-1, 1): form(c, curve([(q * 6, 140, 1), (q * 60, 178), (q * 196, 150, 1), (q * 226, -40, 1), (q * 130, 40)]), "C2182F", "7A0F26", -14, -12, 12, "FF6F7D", tone=False)
        form(c, oval(0, 146, 24, 28), "FFC928", "C97A12", -6, -6, 8, tone=False)
    for q in (-1, 1): c.save(); c.rotate(p["lag"] + q * 4 * math.sin(t * 5), q * 50, -210); ink(c, curve([(q * 46, -200), (q * 84, -300), (q * 150, -340), (q * 178, -300), (q * 150, -282)], False), 12); c.restore()
    form(c, curve([(0, -236), (112, -216), (172, -110), (150, 30), (72, 112), (0, 126), (-72, 112), (-150, 30), (-172, -110), (-112, -216)]), b, s, -36, -26, 13, "C5C0EC")
    eye(c, -76, -82, 72, 80, p, -1, "B0305A" if not male else b, "7F1E45" if not male else "6F7BA6", .06, 0 if male else 3); eye(c, 76, -82, 70, 78, p, 1, "B0305A" if not male else b, "7F1E45" if not male else "6F7BA6", .06, 0 if male else 3)
    mouth(c, 0, 66, 54, 72, p, "4A0A1C", 4); tr = curve([(-20, -36), (20, -36), (14, 10), (-30, 96), (-96, 176, 1), (-46, 80), (-16, 10)]) if not male else curve([(-20, -36), (20, -36), (14, 10), (-6, 44, 1), (-16, 10)]); form(c, tr, "56628F" if male else "5B5296", "2B2540", -6, -4, 9, tone=False)
    if male:
        for q in (-1, 1): form(c, curve([(0, 28, 1), (q * 40, 14), (q * 104, 40), (q * 124, 8, 1), (q * 96, 62), (q * 40, 54)]), "3A2418", w=7, tone=False); form(c, curve([(0, 140, 1), (q * 70, 100), (q * 76, 186)]), "C2182F", "7A0F26", -7, -7, 9, tone=False)
    brow(c, -82, -190, 50, p, -1, 20); brow(c, 82, -190, 50, p, 1, 20); sueur(c, p, [(150, -160), (-154, -120)])


def honte(c, p):
    """Album photo : cuir bordeaux, photos qui dépassent, lunettes dorées au bout du nez."""
    r, s = "A8324E", "5E1630"
    for x, y, a, k in ((-96, -330, -12, "6FD6FF"), (30, -352, 5, "FFC928"), (120, -322, 16, "9BE06B")):
        c.save(); c.translate(x, y + 5 * math.sin(p["t"] * 3 + x)); c.rotate(a + p["lag"]); form(c, poly((-58, -66), (58, -66), (58, 90), (-58, 90)), PAPIER, "C9D3E2", -8, -8, 9, tone=False); c.drawPath(poly((-42, -50), (42, -50), (42, 40), (-42, 40)), fill(k)); c.drawPath(oval(0, -14, 20, 22), fill(INK)); c.drawPath(oval(0, 34, 34, 22), fill(INK)); c.restore()
    form(c, boite(14, 60, 196, 372, 16), "F4E7C6", "C9A86A", -14, -10, 11, tone=False); corps = boite(0, 60, 192, 380, 26); form(c, corps, r, s, -36, -30, 15, "E06A84")
    with dans(c, corps): c.drawPath(poly((-192, -330), (-146, -330), (-146, 450), (-192, 450)), fill(s)); ink(c, curve([(-146, -330), (-146, 450)], False), 9, taper=False)
    for x, y in ((166, -294), (166, 414)): c.drawPath(oval(x, y, 11, 11), fill("FFC928")); ink(c, oval(x, y, 11, 11), 5)
    form(c, boite(22, -246, 120, 38, 8), PAPIER, "C9D3E2", -6, -6, 8, tone=False); ecrit(c, "MES HONTES", 22, -246, 34, INK, 0, "SpecialElite.ttf")
    eye(c, -50, -70, 52, 58, p, -1, r, "7F2240", .06, 1); eye(c, 88, -70, 50, 56, p, 1, r, "7F2240", .06, 1)
    for x in (-50, 88): l = oval(x, -58, 68, 70); ink(c, l, 20); ink(c, l, 10, "FFC928")
    ink(c, curve([(14, -66), (20, -74), (26, -66)], False), 14, taper=False); mouth(c, 20, 84, 78, 104, p); brow(c, -56, -164, 48, p, -1, 22); brow(c, 94, -164, 48, p, 1, 22); sueur(c, p, [(166, -150), (-150, -110)])


PERSONNAGES.update({"baillement": (baillement, dict(ep=(206, 120), r=(24, 21), col=("BFA4F5", "7350C4"), gant=.92, base=360)), "chanson": (chanson, dict(ep=(214, 60), r=(17, 15), col=("4A4168", "120E1E"), gant=.92, base=230)),
                    "muscle": (muscle, dict(ep=(204, 60), r=(34, 24), col=("E8455A", "98203A"), gant=.98, base=370)), "moustique": (moustique, dict(ep=(66, 150), r=(11, 10), col=("5B5296", "2B2540"), gant=.8, base=380)),
                    "honte": (honte, dict(ep=(186, 110), r=(18, 16), col=("A8324E", "5E1630"), gant=.92, base=390))})
VISAGE.update({"baillement": (748, 915, 1.6, 2.2), "chanson": (748, 1035, 1.62, 2.4), "muscle": (748, 930, 1.6, 2.3), "moustique": (748, 880, 1.6, 2.35), "honte": (762, 900, 1.6, 2.35)})
_V, _R, _T, _O = ("5A1FA8", "7F3BD8"), ("8E1230", "C2182F"), ("1F7F7A", "3FB5A8"), ("F59A23", "FFC23C")
RAYONS.update({("baillement", "scared"): ("1F5FA8", "3F86D6"), ("baillement", "surprised"): _T, ("chanson", "happy"): _T, ("chanson", "surprised"): _T, ("chanson", "scared"): _V, ("muscle", "happy"): ("1F5FA8", "3F86D6"), ("muscle", "surprised"): _T, ("muscle", "scared"): _T, ("muscle", "angry"): _O,
               ("moustique", "proud"): _R, ("moustique", "scared"): _T, ("honte", "proud"): _O, ("honte", "angry"): _O})


# ---------------------------------------------------------------- plans de coupe
def bonhomme(c, x, y, s, p, peau="F2B48C", cheveux="4A2A1A", habit="3F86D6", ombre=None, logo=None, coupe=0):
    """Un passant en buste ; origine au centre du visage."""
    sh = ombre or melange(peau, "5A1F3A", .35); c.save(); c.translate(x, y); c.scale(s, s)
    form(c, curve([(-60, 150), (60, 150), (190, 210), (230, 460, 1), (-230, 460, 1), (-190, 210)]), habit, melange(habit, INK, .45), -24, -16, 13); form(c, poly((-42, 110), (42, 110), (42, 180), (-42, 180)), peau, sh, -10, -4, 9, tone=False)
    if logo: logo(c)
    if coupe == 1:                                                        # deux couettes
        for q in (-1, 1): form(c, oval(q * 150, -136, 62, 66), cheveux, melange(cheveux, INK, .5), -12, -12, 12, tone=False); form(c, oval(q * 112, -112, 18, 24), "FFC928", w=7, tone=False)
    form(c, curve([(0, -160), (112, -120), (136, 0), (104, 110), (0, 158), (-104, 110), (-136, 0), (-112, -120)]), peau, sh, -26, -18, 12, tone=False)
    form(c, curve([(-146, -20, 1), (-140, -140), (-50, -200), (60, -196), (142, -136), (146, -20, 1), (104, -86), (20, -104), (-70, -92)]), cheveux, melange(cheveux, INK, .5), -12, -12, 12, tone=False)
    for q in (-1, 1): eye(c, q * 50, -14, 36, 42, p, q, peau, sh, .0); brow(c, q * 54, -72, 32, p, q, 16)
    mouth(c, 0, 78, 52, 84, p, dents=4); c.restore()
GENS = (("F2B48C", "4A2A1A", "3F86D6", 0), ("8A5A3C", "1E1410", "FFC928", 1), ("FFD9B8", "E08A2B", "4FB23A", 1), ("C98A5E", "15101C", "E8455A", 0), ("6B3F2A", "15101C", "7F3BD8", 0), ("F2B48C", "B9C4D6", "FF6F9F", 1))
def gens(c, i, x, y, s, p, **k): a = GENS[i % 6]; bonhomme(c, x, y, s, p, a[0], a[1], a[2], coupe=a[3], **k)
def bulle(c, txt, x, y, w, h, taille, pointe): form(c, skia.Op(oval(x, y, w, h), poly((x - 40, y), (x + 40, y), pointe), skia.PathOp.kUnion_PathOp), PAPIER, "C9D3E2", -10, -10, 13, tone=False); ecrit(c, txt, x, y, taille)
def bail(q, t=0.): return pose("neutral", op=max(0., q), clin=1. if q > .3 else 0., t=t, wide=.82, sm=0., bh=.05 * q)
arche = lambda u, a, d: math.sin(math.pi * min(1, max(0, (u - a) / d)))
def tete_cerveau(c, x, y, s, p, r=0.): c.save(); c.translate(x, y); c.rotate(r); c.scale(s, s); cerveau(c, p); c.restore()


def obj_domino(c, u, t):
    rayons(c, 540, 900, *_V, rot=t * .1)
    for i in range(6): q = arche(u, .04 + .12 * i, .42); gens(c, i, 290 + 500 * (i % 2), 330 + 500 * (i // 2), .98 + .05 * q, bail(q, t))


def obj_chien(c, u, t):
    rayons(c, 540, 860, *_O, rot=t * .1); q = arche(u, .12, .8); _cadre(c, 540, 860, 1.42 + .08 * q); c.rotate(-7 * q); b, s = "D9944F", "8A4F22"
    form(c, curve([(-150, 200), (150, 200), (260, 520, 1), (-260, 520, 1)]), b, s, -24, -14, 14); form(c, curve([(-150, 268), (0, 300), (150, 268), (156, 312), (0, 346), (-156, 312)]), "E8303F", "98102A", -8, -8, 10, tone=False); form(c, oval(0, 358, 32, 32), "FFC928", "C97A12", -8, -8, 9, tone=False)
    form(c, curve([(0, -230), (140, -200), (206, -70), (180, 90), (90, 190), (0, 206), (-90, 190), (-180, 90), (-206, -70), (-140, -200)]), b, s, -36, -26, 14, "F5C68A"); form(c, curve([(20, -226), (120, -196), (170, -80), (120, 0), (36, -40)]), "FFF3E0", w=1, tone=False)
    for k in (-1, 1): c.save(); c.rotate(-k * 14 * q, k * 150, -170); form(c, curve([(k * 120, -200), (k * 220, -190), (k * 286, -40), (k * 250, 90), (k * 190, 40), (k * 176, -80)]), "8A4F22", "4E2510", -14, -14, 13, tone=False); c.restore()
    p = pose(clin=min(1., q * 1.8), t=t, sm=.2)
    for k in (-1, 1): eye(c, k * 80, -70, 50, 56, p, k, b, s, 0.)
    if q > .05: g = curve([(-104, 70), (0, 50), (104, 70), (90, 90 + 190 * q), (0, 110 + 220 * q), (-90, 90 + 190 * q)]); form(c, g, "5A0E1C", w=13, tone=False)
    if q > .05:
        with dans(c, g): form(c, oval(0, 110 + 200 * q, 62, 96 * q), "FF6F7D", "C5324A", -8, -8, 7, tone=False)
        for k in (-1, 1): form(c, poly((k * 70 - 16, 70), (k * 70 + 16, 70), (k * 70, 112)), PAPIER, w=7, tone=False)
    form(c, curve([(0, 6), (90, 14), (128, 66), (80, 112), (0, 84), (-80, 112), (-128, 66), (-90, 14)]), "FFF3E0", "D9B48A", -12, -12, 12, tone=False); form(c, curve([(-48, -10), (0, -26), (48, -10), (28, 34), (0, 48), (-28, 34)]), INK, w=6, tone=False); c.drawPath(oval(-16, -6, 11, 7), fill("FFFFFF", .8))
    if q > .4: ecrit(c, "OUAAAH", 0, -330, 130 * q + 20, "FFFFFF", 24)


def flocon(c, x, y, r, a=0):
    for i in range(3): q = math.radians(a + 60 * i); v = np.array([math.cos(q), math.sin(q)]) * r; ink(c, curve([tuple(np.array([x, y]) - v), tuple(np.array([x, y]) + v)], False), 9, "FFFFFF", taper=False)


def obj_glace(c, u, t):
    g = ease((u - .25) / .3); rayons(c, 540, 860, melange("E8602A", "1F5FA8", g), melange("F59A23", "3F86D6", g), rot=t * .1)
    for i in range(9): flocon(c, 90 + (i * 397) % 900, ((i * 311) % 1700 + 260 * t) % 1900, 34 * g, 40 * t + 20 * i) if g > .1 else None
    p = pose("happy" if g > .5 else "scared", op=.5 * g, clin=1. if g > .6 else 0., t=t, sm=-.4 + 1.3 * g, top=1.); _cadre(c, 540, 960, 1.55); c.rotate(3 * math.sin(t * 24) * (1 - g)); cerveau(c, p); y = -900 + 640 * ease(u / .25)
    form(c, curve([(-120, y - 40), (-60, y - 120), (0, y - 150), (60, y - 120), (120, y - 40), (150, y + 50), (0, y + 96), (-150, y + 50)]), "9BDCF7", "4F9CCB", -20, -18, 13, "E6F8FF"); form(c, boite(0, y - 152, 50, 24, 10), "E8303F", "98102A", -6, -6, 10, tone=False)
    for x, d in ((-60, 0), (10, -40), (64, 10)): form(c, boite(x, y + d, 28, 26, 7), "E6F8FF", "9BC8E6", -6, -6, 6, tone=False)


def obj_bouche(c, u, t):
    """Le bâillement en personne, plein écran."""
    q = ease(u / .45) * (1 - ease((u - .80) / .2)); c.drawRect(skia.Rect.MakeWH(W, H), fill("BFA4F5")); trame(c, PLEIN, "7350C4", 400, 700, 1100, 2100, 28, .9); p = pose(clin=min(1., 1.6 * q), t=t); _cadre(c, 540, 800, 1 + .05 * q)
    for k in (-1, 1): eye(c, k * 210, -440, 130, 130, p, k, "BFA4F5", "9B7BE6", .1); c.save(); c.translate(0, -40 * q); brow(c, k * 220, -620, 120, p, k, 40); c.restore()
    if q > .4:
        for k in (-1, 1): c.save(); c.translate(k * 330, -330); c.scale(2.2 * q, 2.2 * q); form(c, curve([(0, -26, 1), (21, 14), (0, 34), (-21, 14)]), "8FE3FF", "3FA9DA", -7, -5, 6, tone=False); c.restore()
    w, h = 190 + 170 * q, 40 + 470 * q; g = curve([(0, 130 - h * .62), (w * .8, 130 - h * .42), (w, 180), (w * .72, 200 + h * .8), (0, 220 + h), (-w * .72, 200 + h * .8), (-w, 180), (-w * .8, 130 - h * .42)]); c.drawPath(g, fill("5A0E2E"))
    with dans(c, g):
        for i, k in enumerate(("48092A", "360522", "22031A")): z = .78 - .2 * i; c.drawPath(oval(0, 190 + h * .1, w * z, h * z * .85), fill(k))
        form(c, oval(0, 260 + h * .95, w * .72, h * .55), "FF6F7D", "C5324A", -16, -20, 10); form(c, curve([(-26, 130 - h * .62), (26, 130 - h * .62), (34, 110 - h * .2), (0, 150 - h * .1), (-34, 110 - h * .2)]), "FF6F7D", "C5324A", -8, -4, 9, tone=False); form(c, curve([(-w, 90 - h * .8, 1), (w, 90 - h * .8, 1), (w * .8, 176 - h * .42), (0, 176 - h * .62), (-w * .8, 176 - h * .42)]), "FFFDF4", w=8, tone=False)
    ink(c, g, 26)


def obj_douche(c, u, t):
    c.drawRect(skia.Rect.MakeWH(W, H), fill("8FDDE0"))
    for i in range(0, 9): ink(c, curve([(i * 135, 0), (i * 135, H)], False), 7, "4FA9B5", taper=False)
    for j in range(0, 15): ink(c, curve([(0, j * 135), (W, j * 135)], False), 7, "4FA9B5", taper=False)
    trame(c, PLEIN, "1F7F8E", 540, 900, 540, 2300, 28, .8); ink(c, curve([(820, -20), (820, 190), (760, 250), (640, 260)], False), 40, taper=False); ink(c, curve([(820, -20), (820, 190), (760, 250), (640, 260)], False), 20, "D7DEEA", taper=False); form(c, curve([(380, 330, 1), (420, 268), (560, 230), (700, 268), (740, 330, 1)]), "D7DEEA", "7C89A6", -14, -14, 13, tone=False)
    for i in range(22): x = 390 + (i * 83) % 340; y = ((i * 211) % 700 + t * 1500) % 760; ink(c, curve([(x + (x - 560) * y / 900, 340 + y), (x + (x - 560) * (y + 80) / 900, 420 + y)], False), 12, "FFFFFF", a=.85)
    p = pose("happy", op=.45 + .5 * abs(math.sin(t * 9)), clin=1., t=t, sm=.9, lag=4 * math.sin(t * 7)); tete_cerveau(c, 540, 1090, 1.3, p, 6 * math.sin(t * 6))
    for x, y, r in ((300, 1420, 90), (420, 1470, 110), (560, 1450, 100), (700, 1480, 110), (810, 1410, 86), (200, 1480, 70), (900, 1500, 70)): form(c, oval(x, y + 6 * math.sin(t * 5 + x), r, r * .86), "FFFFFF", "B7D9F0", -14, -14, 10, tone=False)
    ecrit(c, "PATATE !", 540, 160 + 10 * math.sin(t * 12), 170, "FFC928", 30); note(c, 190, 700 + 24 * math.sin(t * 6), 1.7, -12); note(c, 900, 620 - 24 * math.sin(t * 6), 1.9, 12, "FF6F9F")


def _patate(c, p, r=0.):
    form(c, curve([(-20, -270), (110, -250), (186, -130), (200, 40), (150, 200), (20, 264), (-120, 230), (-196, 90), (-190, -90), (-130, -220)]), "D9A25A", "8A5A2B", -40, -28, 14, "F5D09A")
    for x, y in ((-120, -160), (120, -170), (150, 60), (-140, 120), (40, 220), (-40, -220)): c.drawPath(oval(x, y, 13, 8, 20), fill("8A5A2B"))
    for k in (-1, 1): eye(c, k * 66, -60, 56, 62, p, k, "D9A25A", "B07A3A", 0.); brow(c, k * 70, -146, 44, p, k, 22)
    mouth(c, 0, 80, 80, 120, p)


def obj_patate(c, u, t):
    c.drawRect(skia.Rect.MakeWH(W, H), fill("2A1448")); c.drawPath(poly((400, -20), (680, -20), (1040, 1480), (40, 1480)), fill("FFC23C", .55)); trame(c, PLEIN, "15082A", 540, 900, 1300, 100, 30); c.drawPath(oval(540, 1470, 500, 90), fill("FFC23C")); ink(c, oval(540, 1470, 500, 90), 9); k = min(1, u * 6); k *= 1 + .2 * math.sin(k * math.pi); s = abs(math.sin(t * 8))
    c.save(); c.translate(540, 1420); c.scale(1.5 * k, 1.5 * k); c.save(); c.translate(0, -330 - 26 * s); c.rotate(7 * math.sin(t * 8)); p = pose("happy", op=.3 + .6 * abs(math.sin(t * 10)), t=t, sm=.95, top=.95)
    for q in (-1, 1): limb(c, [(q * 180, 0), (q * 270, -60), (q * 262, -160 - 20 * s)], 15, 13, "D9A25A", "8A5A2B", 9); glove(c, q * 262, -170 - 20 * s, q * 14, -q, "open", .8)
    _patate(c, p); c.restore()
    form(c, curve([(-210, -110), (-60, -150), (60, -90), (210, -100), (290, -40), (280, 40, 1), (-220, 40, 1)]), "3F86D6", "1F4F9C", -20, -18, 14, "A8D4FF"); form(c, curve([(-226, -130), (-60, -172), (70, -112), (60, -76), (-70, -120), (-220, -84)]), PAPIER, "C9D3E2", -8, -8, 11, tone=False); form(c, oval(190, -96, 34, 34), "FF6F9F", "A3123F", -8, -8, 9, tone=False); c.restore()
    note(c, 150, 520 + 26 * s, 2., -14); note(c, 930, 460 - 26 * s, 2.2, 12, "6FD6FF")


def obj_gomme(c, u, t):
    rayons(c, 540, 900, "1F7F7A", "3FB5A8", rot=t * .1); pop = u > .86; g = ease((u - .22) / .6); p = pose("happy", op=0. if u > .2 else .4 * abs(math.sin(t * 9)), t=t, sm=.3, wide=.5 if u > .2 else 1. + .2 * math.sin(t * 9), top=.8, gy=.5 * g); k = 1 - g
    if k > .04: c.save(); c.translate(540, 160); c.scale(k * .6 + .4, k * .6 + .4); c.rotate(5 * math.sin(t * 9)); ecrit(c, "PATATE…", 0, 0, 210, melange("7C89A6", "FFC928", k), 30); c.restore()
    if u > .82: ecrit(c, "CHUT.", 540, 150, 200, "FFFFFF", 30)
    tete_cerveau(c, 540, 930, 1.5, p); r = 30 + 250 * g
    if u > .2 and not pop: form(c, oval(543, 1107 + r * .62, r, r * .97), "FF8FC0", "D94F8E", -r * .16, -r * .13, 13, "FFD0E4"); c.drawPath(oval(543 - r * .42, 1107 + r * .3, r * .15, r * .24, 30), fill("FFFFFF", .85))
    if pop:
        z = (u - .86) / .14
        for i in range(11): a = math.tau * i / 11; form(c, oval(543 + math.cos(a) * (180 + 330 * z), 1250 + math.sin(a) * (180 + 330 * z), 36 * (1 - .5 * z), 26), "FF8FC0", "D94F8E", -6, -6, 8, tone=False)
        ecrit(c, "POP !", 540, 1330, 190, "FFFFFF", 30)


def obj_chute(c, u, t):
    c.drawRect(skia.Rect.MakeWH(W, H), fill("1E1B5A")); r = np.random.default_rng(3)
    for i in range(26): x, y, l = r.uniform(0, W), r.uniform(0, 2300), r.uniform(120, 380); y = (y - t * 2600) % 2300 - 300; ink(c, curve([(x, y), (x, y + l)], False), 13, "8FBBFF" if i % 2 else "FFFFFF", a=.6)
    trame(c, PLEIN, "0B0A2E", 540, 1000, 540, -100, 30); z = 1.5 - .75 * ease(u); p = pose("scared", op=.9, t=t, sm=-.5, ba=-.6, bh=.05, top=1.08, lag=-14)
    c.save(); c.translate(540 + 70 * math.sin(t * 5), 860 + 160 * u); c.rotate(-22 + 80 * u); c.scale(z, z)
    for q in (-1, 1): m = (q * 340, -230 + 50 * math.sin(t * 22 + q)); limb(c, [(q * 190, 60), (q * 300, -40), m], 22, 19, "FF9FB2", "CF5F86", 11); glove(c, *m, q * 24, -q, "open", 1.1)
    cerveau(c, p); c.restore(); ecrit(c, "AAAAAH !", 540, 230 + 14 * math.sin(t * 30), 220, "FFFFFF", 34)


def obj_alarme(c, u, t):
    """Tableau de bord du cerveau : la tension musculaire tombe, il croit à une chute."""
    al = u > .52; cl = al and int(t * 8) % 2; c.drawRect(skia.Rect.MakeWH(W, H), fill("8E1230" if cl else "1C2A5A")); trame(c, PLEIN, INK, 540, 700, 540, 2000, 28, .8); form(c, boite(540, 620, 440, 380, 40), "56628F", "2B3350", -20, -20, 16, "9BA8D6"); v = boite(540, 620, 392, 332, 24); c.drawPath(v, fill("4A0A1C" if al else "0F2E3A")); ink(c, v, 12)
    if al: ecrit(c, "ON TOMBE ?!", 540, 520, 150, "FFC928", 22); ecrit(c, "(AUCUNE IDÉE)", 540, 680, 76, "FFFFFF")
    else:
        q = 1 - ease(u / .44); ecrit(c, "MUSCLES", 540, 390, 120, "FFFFFF")
        for i in range(8): z = boite(260 + 80 * i, 610, 30, 90, 8); c.drawPath(z, fill(("E8303F", "FF6A2B", "FFC928", "FFC928", "9BE06B", "9BE06B", "57C47A", "57C47A")[i] if q * 8 > i else "1C4A58")); ink(c, z, 6)
        ecrit(c, f"{round(100 * q)} %", 540, 820, 150, "FFC928")
    f = ease((u - .56) / .1); form(c, curve([(120, 1200, 1), (960, 1200, 1), (1080, 1920, 1), (0, 1920, 1)]), "7C89A6", "3A4668", -20, -26, 15, "D7DEEA"); form(c, oval(540, 1420, 260, 100), "2B3350", w=12, tone=False); y = 1370 + 40 * (f > .9); form(c, oval(540, y + 34, 200, 80), "98102A", w=12, tone=False); form(c, oval(540, y, 200, 80), "F0263C", "98102A", -14, -14, 13, "FF8A8A")
    if u > .44: c.save(); c.translate(560, 1000 + 330 * f); limb(c, [(640, -330), (260, -250), (0, -110)], 44, 38, "FF9FB2", "CF5F86", 13); c.scale(2.3, 2.3); glove(c, 0, -50, 180, 1, "fist", 1.); c.restore()


def obj_dix(c, u, t):
    c.drawRect(skia.Rect.MakeWH(W, H), fill("2A2766")); trame(c, PLEIN, "15133A", 540, 1100, 540, -200, 30); ORDRE = (0, 3, 4, 7, 9, 2, 6); n = 0
    for i in range(10):
        x, y = 285 + 510 * (i % 2), 480 + 255 * (i // 2); k = ORDRE.index(i) if i in ORDRE else None; d = .14 + .085 * (k or 0); v = k is not None and u > d; n += v; saut = arche(u, d, .12) if v else 0; c.save(); c.translate(x, y); c.scale(.86, .86)
        form(c, boite(-196, -24, 26, 104, 14), "9A5B3C", "5A2C2A", -8, -8, 10, tone=False); form(c, boite(20, 44, 220, 40, 20), "F4F1FF", "B7B4E6", -8, -12, 10, tone=False); p = pose("scared" if v else "neutral", op=.8 if v else 0., clin=0. if v else 1., t=0, sm=-.3 if v else .3, top=1.05)
        a = GENS[i % 6]; c.save(); c.translate(-100, -34 - 96 * saut); form(c, oval(0, 0, 62, 60), a[0], melange(a[0], "5A1F3A", .35), -10, -8, 10, tone=False); form(c, curve([(-66, -8, 1), (-50, -62), (10, -76), (60, -44), (66, -4, 1), (10, -34)]), a[1], w=8, tone=False)
        for q in (-1, 1): eye(c, q * 23, 2, 17, 19, p, q, a[0], a[0], 0.)
        mouth(c, 0, 34, 20, 30, p, dents=2); c.restore(); form(c, curve([(-70, 60, 1), (-60, 0 - 50 * saut), (60, -34 - 70 * saut), (200, 0 - 40 * saut), (244, 60, 1)]), "FF6F7D" if v else "3F86D6", "98203A" if v else "1F4F9C", -12, -12, 11, tone=False); c.restore()
    ecrit(c, f"{n} SUR 10", 540, 210, 220, "FFC928", 32)


def obj_liste(c, u, t):
    rayons(c, 540, 900, *_O, rot=t * .1); _cadre(c, 540, 840, 1.08); c.rotate(-3); form(c, boite(0, 0, 420, 600, 20), PAPIER, "C9D3E2", -22, -20, 15, tone=False)
    for x in range(-340, 341, 85): form(c, boite(x, -600, 12, 40, 12), "7C89A6", "3A4668", w=7, tone=False)
    ecrit(c, "COUPABLES", 0, -450, 150, "C2182F")
    for i, txt in enumerate(("CAFÉ", "STRESS", "SPORT TARD")):
        y = -210 + 270 * i; ecrit(c, txt, 70, y, 128); k = boite(-320, y, 56, 56, 12); ink(c, k, 13); z = ease((u - .10 - .22 * i) / .1)
        if z > .05: c.save(); c.translate(-320, y); c.scale(2 - z, 2 - z); ink(c, curve([(-44, -4), (-10, 40, 1), (62, -70)], False), 34, "E8303F", taper=False); c.restore()


def obj_souffle(c, u, t):
    c.drawRect(skia.Rect.MakeWH(W, H), fill("2A2766")); trame(c, PLEIN, "15133A", 300, 1300, 1200, 0, 30); P0, P1, P2 = np.array([420., 1270.]), np.array([980., 1040.]), np.array([640., 420.]); at = lambda q: (1 - q) ** 2 * P0 + 2 * q * (1 - q) * P1 + q * q * P2
    for i in range(9): q = (i / 9 + t * .22) % 1; x, y = at(q); r = 44 + 60 * q; form(c, oval(x, y, r, r * .8), "BFE6F5", "7FB4D6", -10, -10, 8, tone=False); ecrit(c, "CO2", x, y, r * .72, "1F4F9C")
    p = pose("neutral", op=.35 + .2 * math.sin(t * 6), clin=1., t=t, wide=.55, sm=0.); tete_cerveau(c, 330, 1300, 1.12, p, -8); x, y = at(1.02 - .62 * ease(u)); c.save(); c.translate(x + 60, y - 60 + 16 * math.sin(t * 9)); c.scale(.82, .82); c.rotate(8); moustique(c, pose("sly", op=.3, t=t, gx=-.6, gy=.6, sm=.9, top=.6, ba=.3, asym=.6)); c.restore()


def obj_mari(c, u, t):
    rayons(c, 540, 860, "57A639", "7CC65A", rot=t * .1); ink(c, curve([(300, 1950), (330, 1500), (290, 1240)], False), 46, taper=False); ink(c, curve([(300, 1950), (330, 1500), (290, 1240)], False), 24, "2F8F3E", taper=False)
    for i in range(8): c.save(); c.translate(290, 1200); c.rotate(45 * i + 4 * math.sin(t * 2)); form(c, curve([(0, 0), (70, -110), (0, -216), (-70, -110)]), "FF8FC0", "D94F8E", -12, -12, 11, "FFD0E4", tone=False); c.restore()
    form(c, oval(290, 1200, 76, 72), "FFC928", "C97A12", -14, -14, 12); c.save(); c.translate(680, 760 + 14 * math.sin(t * 8)); c.scale(1.2, 1.2); c.rotate(-6); moustique(c, pose("happy", op=.0, clin=1. if .4 < u < .5 else 0., t=t, gx=-.6, gy=.5, sm=.9, top=.85), male=True); c.restore()
    P = curve([(660, 780), (560, 900), (420, 1000), (320, 1170)], False); ink(c, P, 34, taper=False); ink(c, P, 18, "56628F", taper=False); ecrit(c, "SLURP", 540, 250, 200, "FFFFFF", 32)


def obj_ventilateur(c, u, t):
    c.drawRect(skia.Rect.MakeWH(W, H), fill("BFE6F5")); trame(c, PLEIN, "5FA9D6", 700, 900, -200, 2100, 30, .8); r = np.random.default_rng(5)
    for i in range(18): y, l, v = r.uniform(250, 1500), r.uniform(160, 420), r.uniform(1600, 2600); x = 380 + (r.uniform(0, 1000) + t * v) % 1000; ink(c, curve([(x, y), (x + l * .5, y - 16), (x + l, y)], False), 13, "FFFFFF")
    form(c, curve([(170, 1240), (290, 1240), (300, 1520), (430, 1600, 1), (40, 1600, 1), (160, 1520)]), "3F86D6", "1F4F9C", -16, -16, 14, "A8D4FF"); c.save(); c.translate(230, 980); form(c, oval(0, 0, 300, 330), "E6F8FF", "9BC8E6", -20, -20, 18, tone=False)
    for i in range(3): c.save(); c.rotate(120 * i + t * 1130); form(c, curve([(0, 0), (90, -90), (70, -250), (-50, -240), (-40, -90)]), "3FB5A8", "1F7F7A", -10, -10, 10, tone=False); c.restore()
    for k in (.35, .7): ink(c, oval(0, 0, 300 * k, 330 * k), 7, "56628F")
    for i in range(6): a = math.pi * i / 6; ink(c, curve([(-300 * math.cos(a), -330 * math.sin(a)), (300 * math.cos(a), 330 * math.sin(a))], False), 7, "56628F", taper=False)
    form(c, oval(0, 0, 60, 60), "FFC928", "C97A12", -10, -10, 12, tone=False); c.restore()
    e = ease((u - .30) / .62); c.save(); c.translate(690 + 760 * e + 14 * math.sin(t * 40), 820 - 420 * e); c.rotate(22 + 420 * e); c.scale(1.12 - .5 * e, 1.12 - .5 * e); moustique(c, pose("scared", op=.85, t=t, gx=-.5, sm=-.5, ba=-.6, bh=.05, top=1.08, lag=26)); c.restore()
    if u > .5: ecrit(c, "AU REVOIR !", 540, 1720, 190, "FFC928", 30)


def obj_maman(c, u, t):
    c.drawRect(skia.Rect.MakeWH(W, H), fill("F4E7C6")); form(c, boite(540, 520, 480, 380, 14), "1F6B4A", "0C3F38", -20, -20, 24, tone=False); trame(c, boite(540, 520, 450, 350, 6), "0C3F38", 300, 200, 1100, 1000, 26, .8); rire = ease((u - .46) / .08)
    gens(c, 5, 790, 560, .95, pose("surprised", op=.12, t=t, gx=-.7, gy=.4, top=1.08, bh=.06)); c.drawRect(skia.Rect.MakeLTRB(0, 1000, W, H), fill("C98148")); trame(c, poly((0, 1000), (W, 1000), (W, H), (0, H)), "8A4B22", 540, 1000, 540, 2000, 28, .8); ink(c, curve([(0, 1000), (W, 1000)], False), 14, taper=False)
    rouge = melange("F2B48C", "F0364A", rire); bonhomme(c, 330, 1120, 1.3, pose("scared" if rire > .5 else "happy", op=.55 if u < .4 else .2, t=t, gx=.5 * (1 - rire), gy=-.3 * (1 - rire), sm=.6 - 1.2 * rire, top=1., bh=.05 * rire), rouge, "4A2A1A", "3F86D6")
    k = min(1, u * 9); c.save(); c.translate(330, 640); c.scale(k, k); bulle(c, "MAMAN ?", 0, 0, 270, 130, 130, (30, 230)); c.restore()
    if rire > .02:
        for i, (g, x) in enumerate(((1, 170), (3, 540), (2, 910))): q = abs(math.sin(t * 13 + i)); gens(c, g, x, 1920 - 330 * rire - 26 * q, .95, pose("happy", op=.55 + .4 * q, clin=1., t=t, sm=1.))
        for i, (x, y, r) in enumerate(((180, 170, -12), (540, 90, 3), (900, 170, 12))): c.save(); c.translate(x, y); c.rotate(r + 5 * math.sin(t * 16 + i)); ecrit(c, "HA HA", 0, 0, 120 * rire + 1, "FFC928", 26); c.restore()


def obj_coucou(c, u, t):
    """Il répond à un salut… qui ne lui était pas destiné."""
    c.drawRect(skia.Rect.MakeWH(W, H), fill("8FD3F0")); vu = ease((u - .50) / .06)
    for x, h, k in ((0, 760, "F5B56B"), (260, 900, "E8849A"), (560, 700, "9BA8E6"), (820, 860, "F5D06B")):
        z = poly((x, 1240), (x, 1240 - h), (x + 280, 1240 - h), (x + 280, 1240)); form(c, z, k, melange(k, INK, .3), -18, -14, 11)
        for j in range(3):
            for i in range(2): form(c, boite(x + 85 + 110 * i, 1330 - h + 170 * j, 30, 44, 4), "FFF3C4", w=7, tone=False)
    c.drawRect(skia.Rect.MakeLTRB(0, 1240, W, H), fill("B9C4D6")); trame(c, poly((0, 1240), (W, 1240), (W, H), (0, H)), "7C89A6", 540, 1240, 540, 2000, 28, .8); ink(c, curve([(0, 1240), (W, 1240)], False), 12, taper=False); w = 26 * math.sin(t * 14)
    p = pose("happy", op=.5, t=t, sm=1., gx=-.2 - .5 * vu, gy=.2); gens(c, 3, 800, 830, .92, p); limb(c, [(960, 1060), (1010, 900), (990, 780)], 28, 24, "E8455A", "98203A", 11); glove(c, 990, 780, w, 1, "open", 1.15)
    if vu > .01: x = -260 + 420 * vu; gens(c, 1, x, 800, .82, pose("happy", op=.5, t=t, sm=1., gx=.7)); limb(c, [(x - 110, 1000), (x - 150, 860), (x - 130, 720)], 26, 22, "FFC928", "C97A12", 11); glove(c, x - 130, 720, -w, -1, "open", 1.05); c.save(); c.translate(350, 240); c.scale(vu, vu); ecrit(c, "COUCOU LÉA !", 190, 0, 160, "FFFFFF", 28); c.restore()
    rouge = melange("F2B48C", "F0364A", vu); bonhomme(c, 470, 1330, 1.42, pose("scared" if vu > .5 else "happy", op=.5 * (1 - vu), t=t, gx=.4 - 1.1 * vu, gy=-.4, sm=1. - 1.5 * vu, top=1. + .06 * vu, bh=.05 * vu), rouge, "4A2A1A", "3F86D6"); m = np.array([200., 1080.]) if vu < .5 else np.array([150., 1250.]); limb(c, [(250, 1640), (130, 1440), tuple(m)], 40, 34, "3F86D6", "1F4F9C", 13); glove(c, *m, (w if vu < .5 else 42), -1, "open", 1.6)


def _tache(c): form(c, oval(0, 326, 104, 104), "FFF9EC", w=9, tone=False); c.save(); c.translate(0, 326); c.scale(.34, .34); _patate(c, pose("happy", op=.7, sm=1., top=1.)); c.restore()


def obj_tshirt(c, u, t):
    """Effet projecteur : cinq spectateurs sur dix dans sa tête, deux dans la réalité."""
    vrai = u > .52; rayons(c, 540, 700, *(_T if vrai else _R), rot=t * .1); q = arche(u, .50, .06); ecrit(c, "EN VRAI" if vrai else "IL IMAGINE", 540, 190, 190, "FFFFFF", 30); c.drawPath(poly((430, 260), (650, 260), (930, 1130), (150, 1130)), fill("FFF3C4", .22 if vrai else .5))
    p = pose("surprised" if vrai else "scared", op=.12 if vrai else .3, t=t, sm=.2 if vrai else -.5, ba=0 if vrai else -.5, top=1.05, bh=.04); c.save(); c.translate(3 * math.sin(t * 40) * (not vrai), 0); bonhomme(c, 540, 560, 1.3, p, "F2B48C" if vrai else "F26A5E", "4A2A1A", "FF6F9F", logo=_tache); c.restore()
    c.drawRect(skia.Rect.MakeLTRB(0, 1130, W, H), fill("2B2540")); ink(c, curve([(0, 1130), (W, 1130)], False), 14, taper=False); voit = {2, 6} if vrai else {0, 2, 4, 6, 8}; n = 0
    for i in range(10):
        x, y = 124 + 208 * (i % 5), 1272 + 290 * (i // 5); v = i in voit and (u - (.55 if vrai else .06)) * 24 > sorted(voit).index(i); n += v; a = GENS[(i * 5 + 1) % 6]; c.save(); c.translate(x, y); form(c, curve([(-40, 70), (40, 70), (92, 110), (98, 170, 1), (-98, 170, 1), (-92, 110)]), a[2] if v else "56628F", INK, -8, -8, 9, tone=False)
        if v: c.drawPath(oval(0, 0, 100, 100), fill("FFC928"))
        k = a[0] if v else "7C89A6"; form(c, oval(0, 0, 74, 76), k, melange(k, INK, .35), -12, -10, 10, tone=False); form(c, curve([(-78, -6, 1), (-60, -76), (0, -96), (60, -76), (78, -6, 1), (10, -42)]), a[1] if v else "3A4668", w=8, tone=False); e = pose("surprised", clin=0. if v else 1., gy=-.6, top=1.05)
        for s in (-1, 1): eye(c, s * 28, 4, 21, 25, e, s, k, k, 0.)
        mouth(c, 0, 44, 22, 30, pose(op=.5 if v else 0.), dents=2); c.restore()
    ecrit(c, f"{n} SUR 10", 540, 1790, 170, "FFC928", 30)


OBJETS.update({k[4:]: v for k, v in list(globals().items()) if k.startswith("obj_")})
