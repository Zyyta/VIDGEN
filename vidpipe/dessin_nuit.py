"""Univers « chambre » du style 2D : le Cerveau, le Téléphone, le Réveil, la chambre la nuit et leurs objets. S'ajoute aux tables de dessin.py."""
from __future__ import annotations

import functools
import math

import numpy as np
import skia

from .dessin import (BORD, DECORS, H, INK, OBJETS, PAPIER, PERSONNAGES, RAYONS, TABLE, VISAGE, W, _ET, _OU, _cadre, brow, cap, curve, dans, ease, eye, fill, form, glove,
                     ink, limb, melange, mouth, move, oval, police, poly, rayons, sueur, traduire, trame)


def boite(x, y, w, h, r): p = skia.Path(); p.addRoundRect(skia.Rect.MakeLTRB(x - w, y - h, x + w, y + h), r, r); return p
def ecrit(c, txt, x, y, taille, color=INK, bord=0, nom="Anton.ttf"):
    """Texte centré en (x, y), avec un contour d'encre facultatif."""
    txt = traduire(txt); f = police(nom, taille); g = x - f.measureText(txt) / 2; base = y + taille * .36
    if bord: q = skia.Paint(Color=skia.ColorSetRGB(21, 16, 28), AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=bord, StrokeJoin=skia.Paint.kRound_Join); c.drawString(txt, g, base, f, q)
    c.drawString(txt, g, base, f, fill(color))
def coeur(x, y, s): p = curve([(0, 34, 1), (-40, -4), (-30, -34), (0, -18, 1), (30, -34), (40, -4)]); p.transform(skia.Matrix().setScale(s, s)); return move(p, x, y)
def etoile(x, y, r, n=5, k=.46, rot=-90): return poly(*[(x + (r if i % 2 == 0 else r * k) * math.cos(math.radians(rot + 180 * i / n)), y + (r if i % 2 == 0 else r * k) * math.sin(math.radians(rot + 180 * i / n))) for i in range(2 * n)])


# ---------------------------------------------------------------- personnages
@functools.lru_cache(None)
def _lobes():
    p = oval(0, -10, 205, 205)
    for x, y, rx, ry in ((-70, -186, 88, 74), (70, -186, 88, 74), (-166, -118, 84, 78), (166, -118, 84, 78), (-198, 0, 66, 84), (198, 0, 66, 84), (-172, 118, 80, 78), (172, 118, 80, 78), (-92, 196, 92, 74), (92, 196, 92, 74), (0, 214, 70, 74)): p = skia.Op(p, oval(x, y, rx, ry), _OU)
    return p


def cerveau(c, p):
    """Le cerveau de celui qui regarde : plis roses, cernes, bonnet de nuit rayé."""
    base, sh = "FF9FB2", "CF5F86"; corps = _lobes(); form(c, corps, base, sh, -42, -30, 13, "FFD9DF")
    with dans(c, corps):
        for q in ([(0, 176), (6, 214), (-4, 290)], [(-236, -40), (-198, -48), (-176, -20), (-190, 16)], [(236, -40), (198, -48), (182, -20), (192, 16)], [(-250, 84), (-206, 72), (-176, 96), (-184, 130), (-150, 150)], [(250, 84), (206, 72), (176, 96), (184, 130), (150, 150)],
                  [(-120, 286), (-112, 236), (-76, 218), (-50, 236)], [(120, 286), (112, 236), (76, 218), (50, 236)], [(-222, -150), (-180, -146), (-160, -118)], [(222, -150), (180, -146), (160, -118)]): ink(c, curve(q, False), 9, "8E2F5C")
    for s in (-1, 1): c.drawPath(oval(s * 142, 74, 34, 18), fill("FF6F8F", .55))
    for x, s in ((-76, -1), (78, 1)):                                    # cernes
        c.drawPath(oval(x, 22, 70, 34), fill("A24A86", .75)); ink(c, curve([(x - 52, 44), (x, 60), (x + 52, 44)], False), 7)
    eye(c, -76, -50, 68, 76, p, -1, base, "E07A9A", .10); eye(c, 78, -50, 64, 74, p, 1, base, "E07A9A", .10); mouth(c, 2, 118, 78, 104, p)
    c.save(); c.rotate(p["lag"] * .6, 0, -220); b, bs = "3F7DE0", "234A9C"                     # bonnet : la pointe retombe à gauche et traîne
    k = p["lag"] * 1.6; bout = np.array([-262 + k, -196 + abs(k) * .4]); bon = curve([(-156, -206), (-128, -306), (-40, -386), (-150, -372), (-232, -300), (bout[0] - 20, bout[1] - 6), (bout[0] + 26, bout[1] + 4), (-196, -262), (-150, -312), (-60, -330), (20, -402), (108, -340), (156, -206)])
    bon = curve([(-150, -206), (-150, -300), (-246, -236), (bout[0], bout[1]), (-270, -290), (-190, -388), (-40, -424), (90, -366), (152, -206)]); form(c, bon, b, bs, -24, -20, 12, "8FBBFF")
    with dans(c, bon):
        for q in ([(-120, -190), (-112, -300), (-60, -440)], [(-20, -190), (-4, -300), (20, -440)], [(80, -190), (92, -280), (120, -400)], [(-160, -300), (-216, -320), (-250, -400)]): ink(c, curve(q, False), 30, "F4F7FF", taper=False)
    ink(c, bon, 12); form(c, boite(0, -210, 172, 30, 30), PAPIER, "B9C4D6", -10, -12, 11, tone=False); form(c, oval(bout[0], bout[1] + 26, 36, 36), PAPIER, "B9C4D6", -9, -9, 10, tone=False); c.restore()
    brow(c, -84, -150, 54, p, -1, 25); brow(c, 88, -150, 52, p, 1, 25); sueur(c, p, [(206, -150), (-214, -84)])


def ecran(c, zone, gris=0.):
    a, b, d = (melange(x, y, gris) for x, y in (("FF4F8B", "A8A8A8"), ("7A2CF0", "4C4C4C"), ("FFB03A", "D8D8D8"))); r = zone.getBounds(); c.drawPath(zone, fill(a)); trame(c, zone, b, r.centerX(), r.top() + r.height() * .15, r.centerX(), r.bottom() + 40, 19, 1, .74); trame(c, zone, d, r.centerX(), r.top() + r.height() * .28, r.left(), r.top() - 60, 19)


def telephone(c, p):
    """Le téléphone : écran fuchsia, cils, bouche moqueuse, pastille « 99+ » et coeurs qui s'échappent."""
    t = p["t"]
    if p["em"] in ("sly", "proud", "happy"):
        for i in range(3): u = (t * .42 + i / 3) % 1; x = (-1) ** i * (196 + 26 * math.sin(u * 7 + i)); q = coeur(x, -60 - 380 * u, .85 * min(1, 5 * u) * (1.1 - .4 * u)); form(c, q, "FF3D6E", "A3123F", -7, -7, 8, "FF9DB5", tone=False)
    for y in (-150, -60): form(c, boite(172, y, 12, 34, 8), "3A3556", "15101C", w=7, tone=False)
    corps = boite(0, 40, 172, 400, 56); form(c, corps, "2D2947", "15121F", -16, -16, 14, "8A83B8"); v = boite(0, 40, 148, 374, 38); ecran(c, v); ink(c, v, 7)
    with dans(c, v): c.drawPath(poly((-150, 120), (-150, -60), (150, -400), (150, -250)), fill("FFFFFF", .13))
    c.drawPath(boite(0, -306, 46, 14, 14), fill(INK)); ecrit(c, "2:47", -96, -304, 32, "FFFFFF")
    form(c, boite(98, -304, 26, 12, 5), PAPIER, w=5, tone=False); c.drawPath(boite(82, -304, 6, 7, 2), fill("E8303F"))                # batterie presque vide
    lid, ls = "B23BE8", "7A1FB8"; eye(c, -66, -90, 60, 70, p, -1, lid, ls, .07, 3); eye(c, 66, -90, 58, 68, p, 1, lid, ls, .07, 3)
    mouth(c, 0, 66, 72, 100, p, "4A0A3C"); c.drawPath(oval(-94, 34, 6, 6), fill(INK))
    c.save(); c.translate(154, -346); c.rotate(p["lag"] * 1.4 + 8); k = 1 + .06 * math.sin(t * 6); c.scale(k, k); form(c, boite(0, 0, 60, 38, 38), "F0263C", "98102A", -9, -9, 10, "FF8A8A", tone=False); ecrit(c, "99+", 0, 0, 44, "FFFFFF"); c.restore()
    brow(c, -72, -190, 48, p, -1, 21); brow(c, 72, -190, 46, p, 1, 21); sueur(c, p, [(150, -190), (-150, -130)])


def reveil(c, p):
    """Le réveil à cloches : tremble quand il crie."""
    y_, s_ = "FFC928", "C97A12"; vib = 4 * (-1) ** int(p["t"] * 12) * (p["em"] == "angry") * (p["op"] > .1)
    for s in (-1, 1): limb(c, [(s * 44, 70), (s * 56, 112), (s * 58, 140)], 10, 9, y_, s_, 7); form(c, oval(s * 62, 142, 26, 13), y_, s_, -5, -4, 7, tone=False)
    c.save(); c.rotate(vib)
    ink(c, curve([(-30, -112), (0, -164), (30, -112)], False), 11, taper=False)
    for s in (-1, 1): c.save(); c.translate(s * 66, -104); c.rotate(s * 32 + p["lag"]); form(c, curve([(-50, 14, 1), (-44, -26), (0, -48), (44, -26), (50, 14, 1)]), "E8455A", "98203A", -10, -8, 9, "FF9AA5", tone=False); c.drawPath(oval(0, -52, 9, 9), fill(INK)); c.restore()
    m = 26 * math.sin(p["t"] * 60) if vib else 0; ink(c, curve([(0, -100), (m, -142)], False), 9, taper=False); c.drawPath(oval(m, -146, 13, 11), fill(INK))
    form(c, oval(0, 0, 122, 118), y_, s_, -20, -16, 11, "FFE98A"); form(c, oval(0, 0, 98, 95), PAPIER, "C9D3E2", -10, -9, 8, tone=False)
    for i in range(12): a = math.radians(30 * i); u = np.array([math.cos(a), math.sin(a)]); ink(c, curve([tuple(u * 88), tuple(u * (74 if i % 3 == 0 else 80))], False), 6, taper=False)
    eye(c, -36, -24, 30, 33, p, -1, "FFE0A0", "E9B45A", .05); eye(c, 36, -24, 30, 33, p, 1, "FFE0A0", "E9B45A", .05); mouth(c, 0, 40, 38, 48, p, dents=4)
    if vib:
        for s in (-1, 1):
            for i in (0, 1): ink(c, curve([(s * (128 + 24 * i), -150 + 8 * i), (s * (146 + 28 * i), -112), (s * (132 + 28 * i), -70)], False), 8, PAPIER)
    c.restore(); brow(c, -38, -72, 25, p, -1, 13); brow(c, 38, -72, 25, p, 1, 13)


PERSONNAGES.update({"cerveau": (cerveau, dict(ep=(204, 80), r=(21, 19), col=("FF9FB2", "CF5F86"), gant=.92, base=280)),
                    "telephone": (telephone, dict(ep=(164, 110), r=(18, 16), col=("6A62A0", "3A3556"), gant=.92, base=390)),
                    "reveil": (reveil, dict(ep=(112, 16), r=(10, 9), col=("FFC928", "C97A12"), gant=.55, base=150))})
VISAGE.update({"cerveau": (318, 1030, 1.62, 2.3), "telephone": (748, 885, 1.62, 2.45), "reveil": (-60, 1280, 2.45, 3.1)})
_V, _B, _O, _R = ("3B2A6B", "55409A"), ("1F5FA8", "3F86D6"), ("F59A23", "FFC23C"), ("8E1230", "C2182F")
RAYONS.update({("cerveau", "angry"): _R, ("cerveau", "scared"): _V, ("cerveau", "surprised"): _O, ("telephone", "scared"): _B, ("telephone", "angry"): _R, ("telephone", "proud"): ("5A1FA8", "7F3BD8"), ("reveil", "angry"): _R, ("reveil", "proud"): ("1F7F7A", "3FB5A8")})


# ---------------------------------------------------------------- décor : la chambre à 2 h 47
@functools.lru_cache(None)
def mur_nuit():
    rec = skia.PictureRecorder(); c = rec.beginRecording(skia.Rect.MakeLTRB(-700, -500, 1800, 2500)); mur = poly((-700, -500), (1800, -500), (1800, 1400), (-700, 1400)); c.drawPath(mur, fill("2A2766"))
    for x in range(-700, 1800, 150): c.drawPath(poly((x, -500), (x + 62, -500), (x + 62, 1400), (x, 1400)), fill("322F78"))
    trame(c, mur, "15133A", 420, 520, -500, -300, 26); trame(c, mur, "15133A", 420, 700, 1700, 100, 26)
    f = boite(330, 330, 250, 290, 18); form(c, boite(330, 330, 284, 324, 22), "7C5AC0", "3F2A78", -14, -14, 13, "B79BF0", tone=False); c.drawPath(f, fill("0F1C4D"))                     # fenêtre et lune
    with dans(c, f):
        c.drawPath(oval(250, 250, 170, 170), fill("1C3272")); lune = oval(250, 250, 104, 104); form(c, lune, "FFF3C4", "E3BE6A", -20, -16, 10, tone=False)
        for x, y, r in ((222, 222, 18), (284, 276, 26), (236, 304, 12)): c.drawPath(oval(x, y, r, r), fill("E3BE6A"))
        for x, y, r in ((440, 130, 16), (520, 250, 10), (400, 420, 12), (130, 420, 9), (500, 440, 15), (120, 110, 10)): c.drawPath(etoile(x, y, r, 4, .34), fill("FFF9DC"))
        for x in (90, 160, 470, 545): h = 90 + (x * 7) % 70; c.drawPath(poly((x - 50, 640), (x - 50, 620 - h), (x + 40, 620 - h), (x + 40, 640)), fill("0A1235")); c.drawPath(poly((x - 22, 650 - h), (x - 6, 650 - h), (x - 6, 670 - h), (x - 22, 670 - h)), fill("FFC928"))
    ink(c, f, 10); ink(c, curve([(330, 40), (330, 620)], False), 17, taper=False); ink(c, curve([(80, 330), (580, 330)], False), 17, taper=False)
    c.drawPath(poly((90, 660), (570, 660), (980, 1400), (120, 1400)), fill("5B66C8", .30))
    c.save(); c.translate(830, 300); c.rotate(4); form(c, poly((-128, -160), (128, -160), (128, 160), (-128, 160)), "F4E7C6", "C9A86A", -12, -12, 11, tone=False); ecrit(c, "DODO", 0, -70, 92, "C2182F"); ecrit(c, "23 H", 0, 34, 96); ecrit(c, "(PROMIS)", 0, 112, 40); c.restore()
    tete = curve([(-120, 1400, 1), (-120, 960), (-20, 860), (200, 830), (540, 800), (880, 830), (1100, 860), (1200, 960), (1200, 1400, 1)]); form(c, tete, "9A5B3C", "5A2C2A", -30, -30, 14, "D08A5C"); ink(c, curve([(-60, 1400), (-56, 990), (40, 920), (540, 868), (1040, 920), (1136, 990), (1140, 1400)], False), 8, taper=False)
    for x in (230, 850): form(c, curve([(x - 250, 1330), (x - 262, 1130), (x - 180, 1060), (x, 1074), (x + 180, 1060), (x + 262, 1130), (x + 250, 1330)]), "E8ECFF", "9AA6DC", -24, -20, 12)
    return rec.finishRecordingAsPicture()


@functools.lru_cache(None)
def couette():
    rec = skia.PictureRecorder(); c = rec.beginRecording(skia.Rect.MakeLTRB(-700, 1200, 1800, 2600)); haut = poly((-700, TABLE), (1800, TABLE), (1800, BORD), (-700, BORD)); bas = poly((-700, BORD), (1800, BORD), (1800, 2600), (-700, 2600)); c.drawPath(haut, fill("F4F1FF")); trame(c, haut, "B7B4E6", 540, 1330, 540, 1560, 20, .9)
    for x in (320, 750): c.drawPath(oval(x, 1334, 240, 20), fill("8784C4"))
    c.drawPath(bas, fill("2F9C95")); D = ("FFC928", "FF6F7D", "F4F1FF")
    for j in range(5):                                                    # édredon : losanges et étoiles
        for i in range(-3, 7):
            x, y = i * 260 + (j % 2) * 130, BORD + 130 + j * 170; q = etoile(x, y, 46, 5) if (i + j) % 2 else oval(x, y, 30, 30); c.drawPath(move(q, 6, 7), fill("17605F")); c.drawPath(q, fill(D[(i + 2 * j) % 3])); ink(c, q, 7)
    for x in range(-640, 1800, 260): c.drawPath(poly((x, BORD), (x + 46, BORD), (x + 26, 2000), (x + 60, 2600), (x - 20, 2600), (x, 2000)), fill("1F7774", .65))
    trame(c, bas, "0F3D48", 540, 1600, 540, 2100, 24, .8); ink(c, curve([(-700, TABLE), (-200, TABLE - 8), (200, TABLE + 3), (540, TABLE - 5), (900, TABLE + 3), (1800, TABLE)], False), 11, taper=False); ink(c, curve([(-700, BORD), (540, BORD + 5), (1800, BORD)], False), 15, taper=False)
    return rec.finishRecordingAsPicture()


def chambre(c, P, t):
    c.drawPicture(mur_nuit())
    if "telephone" in P:                                                  # l'écran éclaire la pièce
        k = 1 + .02 * math.sin(t * 5)
        with dans(c, poly((-700, -500), (1800, -500), (1800, TABLE), (-700, TABLE))):
            for r in (300, 390, 490, 600, 720): c.drawPath(oval(748, 940, r * k, r * 1.15 * k), fill("FF4F8B", .075))


DECORS["chambre"] = (chambre, couette)


# ---------------------------------------------------------------- plans de coupe : dessin(c, u de 0 à 1, t)
def _pose(em, op=0., clin=0., gx=0., gy=.05, **F): d = dict(sm=.15, ba=0., bh=0., top=.72, bot=1., tilt=0., rest=0., grit=0., asym=0.); d.update(F); return dict(em=em, F=list(d.values()), clin=clin, gx=gx, gy=gy, op=op, wide=1., t=0.)


def _symbole(c, nom, x, y, s):
    c.save(); c.translate(x, y); c.scale(s, s)
    if nom == "bof":
        form(c, oval(0, 0, 66, 66), "B9C4D6", "7C89A6", -12, -10, 9, tone=False)
        for q in (-24, 24): c.drawPath(oval(q, -14, 8, 11), fill(INK))
        ink(c, curve([(-28, 28), (0, 24), (28, 28)], False), 9, taper=False)
    elif nom == "coeur": form(c, coeur(0, 0, 1.75), "FF3D6E", "A3123F", -10, -10, 9, "FF9DB5", tone=False)
    else: form(c, etoile(0, 4, 76, 5, .5), "FFC928", "C97A12", -10, -10, 9, "FFE98A", tone=False)
    c.restore()


def obj_machine(c, u, t):
    """Trois rouleaux : presque toujours « bof », et parfois le gros lot."""
    gagne = u > .74; rayons(c, 540, 820, *(("F59A23", "FFC23C") if gagne else ("5A1FA8", "6F2FC4")), rot=t * (.5 if gagne else .1)); _cadre(c, 540, 830, 1.12 + .06 * u + .05 * gagne * math.sin(t * 22)); tire = math.sin(min(1, max(0, (u % .37) / .12)) * math.pi)
    limb(c, [(330, 120), (420, 90), (420 + 20 * tire, -170 + 330 * tire)], 16, 13, "B9C4D6", "7C89A6", 9); form(c, oval(420 + 20 * tire, -190 + 340 * tire, 48, 48), "F0263C", "98102A", -12, -12, 11, "FF8A8A", tone=False)
    form(c, boite(0, 40, 350, 420, 60), "E8303F", "98102A", -28, -26, 15, "FF8A8A"); form(c, boite(0, -290, 270, 66, 40), "FFC928", "C97A12", -12, -12, 11, tone=False); ecrit(c, "JACKPOT !" if gagne else "ENCORE ?", 0, -290, 96)
    v = boite(0, 0, 300, 140, 26); c.drawPath(v, fill(PAPIER)); S = ("bof", "coeur", "bof", "etoile", "bof")
    with dans(c, v):
        for i in range(3):
            x = -200 + 200 * i; fin = .56 + .09 * i
            if u >= fin: _symbole(c, "coeur", x, 0, 1.)
            else:
                d = t * 9 + i * 1.7
                for j in range(-1, 2): _symbole(c, S[(int(d) - j) % 5], x, (d % 1 + j) * 190 - 60, 1.)
        for x in (-100, 100): ink(c, curve([(x, -150), (x, 150)], False), 10, taper=False)
        c.drawPath(poly((-300, -140), (300, -140), (300, -104), (-300, -104)), fill(INK, .22))
    ink(c, v, 13); form(c, boite(0, 330, 220, 62, 24), "5A0E22", "2A0612", w=11, tone=False)
    for i in range(7): c.drawPath(oval(-270 + 90 * i, 200, 17, 17), fill("FFF3C4" if (i + int(t * 8)) % 2 else "C97A12")); ink(c, oval(-270 + 90 * i, 200, 17, 17), 6)
    if gagne:
        for i in range(14): q = (u - .74) / .26; a = -math.pi * (i + .5) / 14; r = 200 + 620 * q; form(c, oval(math.cos(a) * r, 360 + math.sin(a) * r * .35 + 900 * q * q, 34, 34), "FFC928", "C97A12", -8, -8, 8, "FFE98A", tone=False)


def obj_pouce(c, u, t):
    """Le pouce fait défiler : bof, bof, haha, bof…"""
    rayons(c, 540, 900, "8E1230", "C2182F", rot=t * .12); _cadre(c, 540, 850, 1.16); form(c, boite(0, 0, 290, 560, 70), "2D2947", "15121F", -22, -20, 16, "8A83B8"); v = boite(0, 0, 256, 524, 50); c.drawPath(v, fill("15101C"))
    n = u * 5; i0 = int(n); k = ease((n - i0) / .55); T = (("BOF", "7C89A6"), ("BOF", "6A7A9A"), ("HAHA", "FFC928"), ("BOF", "7C89A6"), ("BOF", "6A7A9A"), ("ENCORE", "FF4F8B"))
    with dans(c, v):
        for j in (0, 1, 2):
            txt, co = T[(i0 + j) % 6]; y = (j - k) * 1060; z = poly((-260, y - 524), (260, y - 524), (260, y + 524), (-260, y + 524)); c.drawPath(z, fill(co)); trame(c, z, INK, 0, y - 100, 0, y + 900, 22, .6); ecrit(c, txt, 0, y - 150, 190 if len(txt) < 5 else 150, "FFFFFF", 26); ink(c, z, 12, taper=False)
    ink(c, v, 11); px, py = 210 - 30 * k, 330 - 420 * math.sin(k * math.pi / 2) * (1 - ease((n - i0 - .55) / .45)); c.save(); c.translate(px, py); c.rotate(-24)
    limb(c, [(40, 620), (30, 300), (0, 60)], 96, 74, "FF9FB2", "CF5F86", 14); form(c, skia.Op(oval(0, 10, 76, 92), oval(4, 70, 76, 70), _OU), "FF9FB2", "CF5F86", -14, -10, 13, "FFD9DF", tone=False); c.drawPath(boite(8, 100, 66, 46, 10), fill("FF9FB2")); form(c, oval(-6, -20, 44, 50), "FFE6EA", "E9A9B9", -8, -8, 9, tone=False); c.restore()


def obj_surprise(c, u, t):
    """La jauge grimpe tant que la boîte est fermée ; ouverte, elle retombe."""
    ouvert = ease((u - .74) / .07); m = .16 + .80 * ease(u / .70) if u < .74 else .96 - .74 * ease((u - .76) / .14); rayons(c, 440, 1000, "5A1FA8", "7F3BD8", rot=t * .15); c.save(); c.translate(400, 1010); s = 1.05 + .10 * m; c.rotate((7 * m * math.sin(t * 34)) * (1 - ouvert)); c.scale(s, s)
    if ouvert > .02: c.save(); c.translate(0, -160 - 170 * ouvert); _symbole(c, "bof", 0, 0, 1.9 * ouvert); c.restore(); ecrit(c, "BOF.", 40, -540, 150 * ouvert + 1, "FFFFFF", 24)
    form(c, boite(0, 90, 230, 190, 14), "FF4F8B", "A3123F", -26, -24, 14, "FFB0C8"); form(c, poly((-44, -100), (44, -100), (44, 280), (-44, 280)), "FFC928", "C97A12", -10, -4, 9, tone=False)
    if ouvert < .3: ecrit(c, "?", -138, 96, 200, "FFFFFF", 24); ecrit(c, "?", 138, 96, 200, "FFFFFF", 24)
    c.save(); c.translate(-130 * ouvert, -120); c.rotate(-62 * ouvert, -250, 40); form(c, boite(0, 0, 262, 50, 14), "FF6F9F", "A3123F", -12, -14, 13, "FFB0C8", tone=False); form(c, poly((-44, -50), (44, -50), (44, 50), (-44, 50)), "FFC928", "C97A12", -10, -4, 9, tone=False)
    for q in (-1, 1): form(c, curve([(0, -50, 1), (q * 60, -140), (q * 140, -130), (q * 120, -62)]), "FFC928", "C97A12", -8, -8, 11, "FFE98A", tone=False)
    c.restore(); c.restore()
    X, Y0, Y1 = 880, 1290, 560; tube = boite(X, (Y0 + Y1) / 2, 56, (Y0 - Y1) / 2, 56); c.drawPath(move(tube, 10, 12), fill(INK, .5)); c.drawPath(tube, fill(PAPIER)); y = Y0 - (Y0 - Y1) * m                      # jauge
    with dans(c, tube): z = poly((X - 60, y + 6 * math.sin(t * 9)), (X + 60, y - 6 * math.sin(t * 9)), (X + 60, Y0), (X - 60, Y0)); c.drawPath(z, fill("FF6A2B" if m > .7 else "FFC928")); trame(c, z, "E8303F", X, Y0, X, Y1, 17)
    ink(c, tube, 15); k = 1 + .10 * m * math.sin(t * 20) * (u < .74); c.save(); c.translate(X - 60, Y1 - 90); c.scale(k, k); ecrit(c, "DOPAMINE", 0, 0, 92, "FFC928", 22); c.restore()


def obj_gris(c, u, t):
    g = ease((u - .30) / .25); m = lambda x: melange(x, "%02X%02X%02X" % ((round(sum(int(x[i:i + 2], 16) * k for i, k in ((0, .3), (2, .59), (4, .11)))),) * 3), g); rayons(c, 540, 860, m("1F5FA8"), m("3F86D6"), rot=t * .12 * (1 - g)); _cadre(c, 540, 860, 1.5); c.rotate(3 * math.sin(t * 20) * (1 - g) - 5 * g)
    form(c, boite(0, 0, 200, 400, 56), m("2D2947"), "15121F", -18, -16, 14, m("8A83B8")); v = boite(0, 0, 174, 374, 40); ecran(c, v, g); ink(c, v, 8); p = _pose("sad" if g > .5 else "scared", .0 if g > .5 else .5, sm=.1 - 1.0 * g, ba=-.6, top=1.05 - .55 * g, tilt=-.2 * g); l, ls = m("B23BE8"), m("7A1FB8")
    eye(c, -70, -110, 60, 70, p, -1, l, ls, .05, 3); eye(c, 70, -110, 58, 68, p, 1, l, ls, .05, 3); brow(c, -74, -210, 46, p, -1, 21); brow(c, 74, -210, 46, p, 1, 21); mouth(c, 0, 50, 70, 100, p, "4A0A3C" if g < .5 else "303030")
    if g > .6: ecrit(c, "ENNUYEUX", 0, 230, 78, "FFFFFF", 18)


def obj_cuisine(c, u, t):
    """Le grille-pain n'aime pas les nouveaux."""
    c.drawRect(skia.Rect.MakeWH(W, H), fill("12495A")); f = poly((0, 0), (W, 0), (W, 1240), (0, 1240))
    for y in range(80, 1240, 145): ink(c, curve([(0, y), (W, y)], False), 8, "0B2A38", taper=False)
    for i, y in enumerate(range(80, 1240, 145)):
        for x in range(-60 + 70 * (i % 2), W, 145): ink(c, curve([(x, y), (x, y + 145)], False), 8, "0B2A38", taper=False)
    c.drawPath(poly((620, 0), (1080, 0), (1080, 1240), (330, 1240)), fill("7FD0C8", .20)); trame(c, f, "071C28", 700, 500, -200, 1300, 26); c.drawPath(poly((0, 1240), (W, 1240), (W, H), (0, H)), fill("C98148")); trame(c, poly((0, 1240), (W, 1240), (W, H), (0, H)), "5A2C2A", 540, 1240, 540, 1900, 24); ink(c, curve([(0, 1240), (W, 1240)], False), 15, taper=False)
    z = 1 + .06 * u; c.translate(540, 1000); c.scale(z, z); c.translate(-540, -1000); saut = math.sin(min(1, max(0, (u - .30) / .28)) * math.pi)
    c.save(); c.translate(690, 1040 - 14 * saut); c.scale(1.12, 1.12)                                          # grille-pain
    for s in (-1, 1): form(c, curve([(s * 88 - 66, 0 - 190 * saut), (s * 88 - 74, -230 - 190 * saut), (s * 88, -262 - 190 * saut), (s * 88 + 74, -230 - 190 * saut), (s * 88 + 66, 0 - 190 * saut)]), "E9B45A", "9A5B2A", -14, -12, 12, "FFE0A0")
    form(c, curve([(-250, 210, 1), (-262, -40), (-200, -132), (200, -132), (262, -40), (250, 210, 1)]), "D7DEEA", "7C89A6", -34, -26, 15, "FFFFFF"); form(c, boite(0, -128, 190, 16, 14), "15101C", w=7, tone=False)
    p = _pose("angry", .30 + .3 * abs(math.sin(t * 14)), gx=-.7, gy=.25, sm=-.65, ba=.75, top=.66, bot=.85, tilt=.24, grit=.9)
    for s in (-1, 1): eye(c, s * 78, -16, 58, 58, p, s, "AEB9CC", "8794B0", .05); brow(c, s * 82, -84, 58, p, s, 28)
    mouth(c, 0, 110, 92, 92, p, "4A0A1C"); c.restore()
    tr = 5 * (-1) ** int(t * 12); c.save(); c.translate(230 + tr, 1100); c.rotate(-7); c.scale(.62, .62); form(c, boite(0, 0, 172, 330, 52), "2D2947", "15121F", -16, -16, 16, "8A83B8"); v = boite(0, 0, 148, 304, 36); ecran(c, v); ink(c, v, 9); p = _pose("scared", .45, gx=.75, sm=-.45, ba=-.6, bh=.05, top=1.05, grit=1.)
    for s in (-1, 1): eye(c, s * 66, -90, 60, 70, p, s, "B23BE8", "7A1FB8", .05, 3); brow(c, s * 70, -200, 46, p, s, 24)
    mouth(c, 0, 60, 76, 90, p, "4A0A3C"); sueur(c, {**p, "t": t}, [(160, -170), (-160, -110)], 1.3); c.restore()


OBJETS.update({"machine": obj_machine, "pouce": obj_pouce, "surprise": obj_surprise, "gris": obj_gris, "cuisine": obj_cuisine})
