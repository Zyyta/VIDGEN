"""Essai de style 2D : le premier plan de l'affaire de la fraise, dessiné en vecteurs.

    uv run python tools/essai_2d.py net|encre sortie.png
"""
import math
import sys
from pathlib import Path

import numpy as np
import skia

R = Path(__file__).resolve().parents[1]
W, H = 1080, 1920
ROUGH = len(sys.argv) > 1 and sys.argv[1] == "encre"
rng = np.random.default_rng(7)
INK = "15101C"


def col(h, a=1.):
    n = int(h, 16)
    return skia.Color(n >> 16, n >> 8 & 255, n & 255, int(255 * a))


def fill(c, a=1., **k): return skia.Paint(Color=col(c, a), AntiAlias=True, **k)


def curve(P, closed=True, t=.5):
    """Courbe lisse passant par les points (Catmull-Rom). Un point (x, y, 1) est un angle vif."""
    n = len(P); Q = [np.array(p[:2], float) for p in P]; sharp = [len(p) > 2 for p in P]; path = skia.Path(); path.moveTo(*Q[0])
    at = lambda i: Q[i % n] if closed else Q[min(max(i, 0), n - 1)]
    for i in range(n if closed else n - 1):
        a, b, c, d = at(i - 1), at(i), at(i + 1), at(i + 2); j = (i + 1) % n
        p = b + (0 if sharp[i] else (c - a) * t / 3 * 1.0); q = c - (0 if sharp[j] else (d - b) * t / 3 * 1.0)
        path.cubicTo(*p, *q, *c)
    if closed: path.close()
    return path


def oval(x, y, rx, ry, rot=0):
    p = skia.Path(); p.addOval(skia.Rect.MakeLTRB(x - rx, y - ry, x + rx, y + ry)); return turn(p, rot, x, y)
def turn(p, deg, x, y):
    if deg: p.transform(skia.Matrix().setRotate(deg, x, y))
    return p
def move(p, dx, dy): q = skia.Path(p); q.offset(dx, dy); return q
def poly(*P): return curve([(*p, 1) for p in P])


def samples(path, step=5.):
    m = skia.PathMeasure(path, False, 1.); out = []
    while True:
        L = m.getLength()
        if L > 1:
            n = max(6, int(L / step)); S = [m.getPosTan(min(L * i / n, L - 1e-3)) for i in range(n + 1)]
            out.append((np.array([[p.fX, p.fY] for p, _ in S]), np.array([[t.fX, t.fY] for _, t in S]), m.isClosed(), L))
        if not m.nextContour(): return out


def ink(c, path, w=9., color=INK, taper=None, a=1.):
    """Trait de pinceau : épais en bas à droite, fin vers la lumière ; `taper` amincit les bouts d'un trait ouvert."""
    for P, T, closed, L in samples(path):
        n = len(P); N = np.stack([-T[:, 1], T[:, 0]], 1); s = np.arange(n) / (n - 1)
        side = np.abs(N @ np.array([.55, .83])); k = .62 + .55 * side
        if closed:                                                    # sens du contour : l'extérieur en bas à droite est plus lourd
            area = np.sum(P[:-1, 0] * P[1:, 1] - P[1:, 0] * P[:-1, 1]); out = N * (-1 if area > 0 else 1); k = .60 + .62 * np.clip(out @ np.array([.5, .86]), 0, 1)
        if taper if taper is not None else not closed: k = k * np.clip(np.minimum(s, 1 - s) * 5, .12, 1) ** .7
        h = w * k / 2
        if ROUGH:
            z = lambda q: np.interp(np.arange(n), np.linspace(0, n - 1, max(3, int(L / q))), rng.normal(0, 1, max(3, int(L / q))))
            h = h * np.clip(1.18 + .38 * z(90) + .10 * z(24), .3, 2.1); P = P + N * (z(110) * 2.2)[:, None]
            if closed: e = np.clip(np.minimum(s, 1 - s) * 12, 0, 1); P = P * e[:, None] + (P[0] * (1 - e)[:, None]); 
        A, B = P + N * h[:, None], P - N * h[:, None]
        q = skia.Path(); q.addPoly([skia.Point(*map(float, p)) for p in np.concatenate([A, B[::-1]])], True); c.drawPath(q, fill(color, a))
        if closed: c.drawCircle(float(P[0][0]), float(P[0][1]), float(h[0]), fill(color, a))


def dots(c, clip, color, x0, y0, x1, y1, step=17, a=1., rmax=.62):
    """Trame : points de plus en plus gros de (x0, y0) vers (x1, y1). Version encre : hachures."""
    c.save(); c.clipPath(clip, skia.ClipOp.kIntersect, True); b = clip.getBounds(); d = np.array([x1 - x0, y1 - y0], float); d2 = d @ d; p = fill(color, a)
    if ROUGH:
        g = step * 1.15; u = np.array([.82, -.57]); v = np.array([.57, .82]); ctr = np.array([b.centerX(), b.centerY()]); r = math.hypot(b.width(), b.height()) / 2
        for i in range(int(-r / g), int(r / g) + 1):
            S = [ctr + v * (i * g) + u * s for s in np.linspace(-r, r, 40)]; k = [min(1, max(0, ((q - (x0, y0)) @ d) / d2)) for q in S]
            for j in range(39):
                w = g * .62 * k[j] * (1 + rng.normal(0, .12))
                if w > 1.2: c.drawLine(*map(float, S[j]), *map(float, S[j + 1]), skia.Paint(Color=col(color, a), AntiAlias=True, StrokeWidth=float(w), StrokeCap=skia.Paint.kRound_Cap))
    else:
        for i, y in enumerate(np.arange(b.top() - step, b.bottom() + step, step * .5)):
            for x in np.arange(b.left() - step + (i % 2) * step * .5, b.right() + step, step):
                k = min(1, max(0, ((x - x0) * d[0] + (y - y0) * d[1]) / d2))
                if k > .04: c.drawCircle(float(x), float(y), float(step * rmax * k ** .6), p)
    c.restore()


def form(c, path, base, shade=None, dx=-26, dy=-20, w=10, light=None, tone=True):
    """Aplat + une ombre franche (le contour décalé) + un bord de trame + le trait."""
    f = move(path, rng.normal(0, 3), rng.normal(0, 3)) if ROUGH else path
    c.drawPath(f, fill(base))
    if shade:
        sh = skia.Op(path, move(path, dx, dy), skia.PathOp.kDifference_PathOp); c.save(); c.clipPath(path, skia.ClipOp.kIntersect, True)
        if tone:
            b = path.getBounds(); m = skia.Op(path, move(path, dx * 2.3, dy * 2.3), skia.PathOp.kDifference_PathOp)
            dots(c, m, shade, b.centerX() + dx * .2, b.centerY() + dy * .2, b.right() + dx * .3, b.bottom() + dy * .3, 15)
        c.drawPath(sh, fill(shade)); c.restore()
    if light:
        c.save(); c.clipPath(path, skia.ClipOp.kIntersect, True); c.drawPath(skia.Op(path, move(path, 11, 9), skia.PathOp.kDifference_PathOp), fill(light)); c.restore()
    ink(c, path, w)


def limb(c, P, r0, r1, base, shade, w=9):
    path = curve(P, False); S, T, _, _ = samples(path)[0]; N = np.stack([-T[:, 1], T[:, 0]], 1); r = np.linspace(r0, r1, len(S))[:, None]
    q = skia.Path(); q.addPoly([skia.Point(*map(float, p)) for p in np.concatenate([S + N * r, (S - N * r)[::-1]])], True); form(c, q, base, shade, -7, -8, w, tone=False)


def cap(x0, y0, x1, y1, r):
    p = skia.Path(); p.moveTo(x0, y0); p.lineTo(x1, y1); q = skia.Path(); skia.Paint(Style=skia.Paint.kStroke_Style, StrokeWidth=2 * r, StrokeCap=skia.Paint.kRound_Cap).getFillPath(p, q); return q
def union(*P):
    u = P[0]
    for p in P[1:]: u = skia.Op(u, p, skia.PathOp.kUnion_PathOp)
    return u


def glove(c, x, y, rot, flip=1, pose="table", s=1.):
    """Gant blanc à quatre doigts, poignet en (0, 0), doigts vers -y."""
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(flip * s, s)
    if pose == "table": F = [(-34, -62, -46, -106, 17), (-8, -70, -10, -124, 18), (20, -64, 28, -112, 17), (38, -34, 72, -58, 16)]
    elif pose == "point": F = [(-20, -62, -26, -168, 18), (36, -40, 60, -84, 16)]
    else: F = []
    h = union(oval(0, -44, 50, 46), *(cap(*f) for f in F)); form(c, h, "FFF9EC", "B9C4D6", -10, -8, 9, tone=False)
    if pose == "point":
        for q in ([(2, -84), (12, -66), (6, -46)], [(22, -78), (32, -60), (26, -42)]): ink(c, curve(q, False), 7)
    else:
        for q in ([(-22, -72), (-20, -56)], [(8, -76), (8, -58)]): ink(c, curve(q, False), 6)
    form(c, curve([(-40, -16), (0, -8), (40, -16), (42, 12), (0, 20), (-42, 12)]), "FFF9EC", "B9C4D6", -8, -6, 8, tone=False); c.restore()


def eye(c, x, y, rx, ry, gx, gy, top, tilt, lid, lidsh, bot=0, pupil=.52, lash=0):
    e = oval(x, y, rx, ry); c.drawPath(e, fill("FFFDF4")); c.save(); c.clipPath(e, skia.ClipOp.kIntersect, True)
    c.drawPath(skia.Op(e, move(e, 0, ry * .22), skia.PathOp.kDifference_PathOp), fill("C9D3E2"))
    px, py, r = x + gx * rx * .5, y + gy * ry * .5, rx * pupil; c.drawPath(oval(px, py, r, r * 1.16), fill(INK)); c.drawPath(oval(px - r * .34, py - r * .46, r * .30, r * .34), fill("FFFFFF")); c.drawPath(oval(px + r * .36, py + r * .5, r * .14, r * .15), fill("FFFFFF"))
    def lidpath(up, k, a):
        yy = y - ry + 2 * ry * k if up else y + ry - 2 * ry * k; s = math.tan(math.radians(a)) * rx * 1.3; far = y - ry * 2 if up else y + ry * 2; bow = -ry * .16 if up else ry * .10
        return curve([(x - rx * 1.3, yy - s), (x, yy + bow), (x + rx * 1.3, yy + s)], False), poly((x - rx * 1.3, yy - s), (x - rx * .6, yy - s * .5 + bow * .8), (x, yy + bow), (x + rx * .6, yy + s * .5 + bow * .8), (x + rx * 1.3, yy + s), (x + rx * 1.4, far), (x - rx * 1.4, far))
    for up, k, a in ((True, top, tilt), (False, bot, 0)):
        if k > 0: l, area = lidpath(up, k, a); c.drawPath(area, fill(lidsh if up else lid)); ink(c, l, 13 if up else 7, taper=False)
    c.restore(); ink(c, e, 9)
    for i in range(lash):
        s = 1 if lash > 0 else -1; a = math.radians(-150 + 16 * i) if gx >= 0 else math.radians(-30 - 16 * i); p = (x + rx * math.cos(a), y + ry * math.sin(a)); ink(c, curve([p, (p[0] + 20 * math.cos(a) - 3, p[1] + 26 * math.sin(a) + 2), (p[0] + 34 * math.cos(a), p[1] + 34 * math.sin(a) - 6)], False), 9)


# ---------------------------------------------------------------- personnages
def fraise(c, x, y):
    c.save(); c.translate(x, y); red, sh = "EE2B3B", "A30F2E"
    limb(c, [(-190, 60), (-262, 170), (-236, 262), (-168, 300)], 21, 19, red, sh); limb(c, [(186, 60), (250, 160), (226, 250), (150, 296)], 21, 19, red, sh)
    body = curve([(0, -262), (118, -268), (212, -196), (236, -70), (196, 86), (108, 226), (6, 292), (-100, 226), (-194, 86), (-236, -70), (-212, -196), (-118, -268)]); form(c, body, red, sh, -44, -30, 13, "FF7A6E")
    for sx, sy, r in ((-190, -96, 8), (-140, 100, 12), (-92, 186, 14), (-30, 238, 4), (36, 236, -4), (96, 184, -14), (146, 98, -12), (184, 14, -10), (204, -72, -8), (-150, -196, 6), (150, -198, -6), (-4, 196, 0), (-196, -146, 8), (198, -148, -8)):
        s = turn(curve([(sx, sy - 15, 1), (sx + 9, sy + 3), (sx, sy + 13), (sx - 9, sy + 3)]), r, sx, sy); c.drawPath(move(s, 3, 4), fill(sh)); c.drawPath(s, fill("FFD23F")); ink(c, s, 4)
    c.drawPath(turn(oval(-196, 20, 11, 40), -16, -196, 20), fill("FFFFFF", .92)); c.drawPath(oval(-178, 82, 7, 10), fill("FFFFFF", .92))
    g, gs = "4FB23A", "1F6B3A"                                          # couronne en mèches, comme une coiffure défaite
    form(c, curve([(-12, -286), (-20, -350), (8, -404), (40, -396, 1), (24, -352), (26, -286)]), g, gs, -9, -4, 10, tone=False)
    crown = curve([(-6, -330), (60, -318), (128, -330), (214, -292, 1), (150, -274), (176, -204, 1), (98, -238), (66, -168, 1), (22, -232), (-34, -160, 1), (-62, -236), (-150, -188, 1), (-134, -262), (-222, -270, 1), (-140, -314), (-70, -312)]); form(c, crown, g, gs, -16, -14, 11, "8FDC5E")
    for q in ([(10, -300), (50, -262), (62, -212)], [(-8, -300), (-24, -254), (-32, -204)], [(40, -306), (110, -296), (166, -290)], [(-30, -302), (-100, -290), (-166, -274)]): ink(c, curve(q, False), 5)
    eye(c, -76, -62, 70, 82, .75, -.1, .16, -9, red, "C91D36", .0, .46, 3); eye(c, 78, -62, 66, 80, .75, -.1, .16, 9, red, "C91D36", .0, .46)
    ink(c, curve([(-150, -166), (-100, -196), (-34, -186)], False), 26); ink(c, curve([(40, -190), (100, -200), (148, -158)], False), 26)
    m = curve([(-78, 92, 1), (-30, 60), (40, 62), (84, 100, 1), (52, 134), (0, 140), (-50, 130)]); c.drawPath(m, fill("4A0A1C")); c.save(); c.clipPath(m, skia.ClipOp.kIntersect, True)
    c.drawPath(curve([(-90, 40), (90, 40), (90, 88), (0, 84), (-90, 90)]), fill("FFFDF4")); c.drawPath(oval(6, 150, 48, 28), fill("FF6F7D"))
    for t in (-40, -12, 16, 44): ink(c, curve([(t, 50), (t + 2, 90)], False), 4, taper=False)
    c.restore(); ink(c, m, 10); ink(c, curve([(-20, 164), (4, 170), (30, 162)], False), 7)
    d = curve([(172, -238, 1), (194, -196), (172, -176), (150, -196)]); form(c, d, "8FE3FF", "3FA9DA", -7, -5, 7, tone=False); c.drawPath(oval(164, -200, 5, 9), fill("FFFFFF"))
    c.restore()


def inspecteur(c, x, y):
    c.save(); c.translate(x, y); ye, sh = "FFC928", "C97A12"; coat, cs = "C79A5E", "6E4630"
    limb(c, [(150, 330), (244, 470), (210, 620)], 62, 50, coat, cs, 11)
    form(c, curve([(-176, 330), (-60, 262), (90, 262), (206, 330), (250, 520), (262, 800, 1), (-232, 800, 1), (-214, 520)]), coat, cs, -46, -20, 13, "E9C78E")
    form(c, poly((-58, 262), (74, 262), (22, 520)), "FFF9EC", "B9C4D6", -20, -6, 9, tone=False)
    form(c, poly((-12, 300), (24, 300), (34, 330), (44, 470), (18, 520), (-10, 470), (-22, 330)), "C2182F", "7A0F26", -12, -4, 8, tone=False)
    B = lambda P: [(x + 44 * (1 - ((y + 40) / 300) ** 2) - 14, y) for x, y in P]; head = curve(B([(-70, -300), (-10, -338), (66, -306), (104, -190), (118, -30), (112, 130), (84, 262), (36, 322), (-30, 316), (-84, 240), (-108, 100), (-106, -60), (-96, -200)])); form(c, head, ye, sh, -38, -14, 13, "FFE98A")
    ink(c, curve(B([(76, -210), (92, -40), (84, 130), (50, 262)]), False), 6); ink(c, curve(B([(-88, -20), (-90, 80), (-70, 200)]), False), 5)
    for q, r in (((-66, 214), 0), ((70, 176), 20), ((86, -106), 60)): c.drawPath(turn(oval(*q, 7, 14), r, *q), fill("7A4216"))
    for i in range(34):                                                 # barbe de trois jours
        a = rng.uniform(0, math.pi); d = rng.uniform(.55, 1.); px, py = 2 + 84 * d * math.cos(a), 196 + 92 * d * math.sin(a); ink(c, curve([(px, py), (px + 3, py + 9)], False), 4, taper=False)
    form(c, poly((-66, 268), (-176, 322), (-196, 420), (-84, 470), (-14, 372)), coat, cs, -14, -12, 11); form(c, poly((82, 268), (196, 318), (222, 420), (108, 476), (36, 372)), coat, cs, -26, -12, 11)
    for q in ((-92, 440), (108, 446)): form(c, oval(*q, 12, 12), "3A2418", None, w=5)
    c.save(); c.clipPath(head, skia.ClipOp.kIntersect, True); c.drawPath(oval(-22, 330, 62, 40), fill("6B3A18")); c.restore(); ink(c, head, 13)
    c.save(); c.translate(24, 0); eye(c, -44, -86, 58, 60, -.72, .30, .47, 12, ye, "DE9A17", .10, .44); eye(c, 66, -86, 52, 58, -.72, .30, .47, -12, ye, "DE9A17", .10, .44)
    ink(c, curve([(-88, -14), (-46, 0), (-4, -14)], False), 7); ink(c, curve([(28, -14), (66, -2), (102, -18)], False), 7)
    ink(c, curve([(-112, -178), (-62, -166), (-4, -124)], False), 30); ink(c, curve([(28, -124), (74, -164), (122, -180)], False), 30)
    m = curve([(-60, 96, 1), (-14, 76), (54, 84), (88, 56, 1), (74, 112), (20, 130), (-34, 122)]); c.drawPath(m, fill("4A1410")); c.save(); c.clipPath(m, skia.ClipOp.kIntersect, True); c.drawPath(curve([(-70, 50), (100, 40), (96, 92), (20, 104), (-70, 104)]), fill("FFFDF4"))
    for t in (-26, 2, 30, 58): ink(c, curve([(t, 60), (t + 1, 110)], False), 4, taper=False)
    c.restore(); ink(c, m, 9)
    c.restore(); hat, hs = "4A3B52", "241A30"
    c.save(); c.clipPath(head, skia.ClipOp.kIntersect, True); c.drawPath(curve([(-130, -330), (150, -330), (140, -196), (10, -170), (-130, -190)]), fill(sh)); c.restore()
    form(c, curve([(-112, -256), (-116, -392), (-78, -462), (-20, -440), (30, -470), (92, -446), (124, -372), (126, -256)]), hat, hs, -40, -8, 13, "7A6788")
    c.save(); c.clipPath(curve([(-112, -256), (-116, -392), (-78, -462), (-20, -440), (30, -470), (92, -446), (124, -372), (126, -256)]), skia.ClipOp.kIntersect, True); band = poly((-130, -330), (140, -330), (140, -262), (-130, -262)); c.drawPath(band, fill("C2182F")); c.restore(); ink(c, curve([(-114, -326), (6, -312), (126, -326)], False), 8, taper=False)
    form(c, curve([(-226, -236), (-130, -286), (0, -270), (140, -288), (236, -262), (214, -216), (110, -206), (0, -196), (-120, -196), (-206, -206)]), hat, hs, -20, -22, 13, "7A6788")
    c.restore()


def scene(c):
    c.clear(col("0B2A38")); wall = poly((0, 0), (W, 0), (W, 1400), (0, 1400)); c.drawPath(wall, fill("12495A"))
    cone = poly((400, 150), (680, 150), (1180, 1400), (-100, 1400)); c.drawPath(cone, fill("2E8C93")); core = poly((450, 150), (630, 150), (960, 1400), (120, 1400)); c.drawPath(core, fill("58B9AE"))
    dots(c, skia.Op(cone, core, skia.PathOp.kDifference_PathOp), "58B9AE", 0, 1500, 0, 0, 20, .55); dots(c, skia.Op(wall, cone, skia.PathOp.kDifference_PathOp), "0B2A38", 540, 200, -100, 1300, 24); dots(c, skia.Op(wall, cone, skia.PathOp.kDifference_PathOp), "0B2A38", 540, 200, 1180, 1300, 24)
    f = skia.Font(skia.Typeface.MakeFromFile(str(R / "assets/fonts/Anton.ttf")), 46)
    for i in range(9):
        y = 1290 - i * 128; ink(c, curve([(-10, y), (540, y + (3 if ROUGH else 0)), (1090, y)], False), 7 if i % 2 else 11, "E8F4DC", taper=False, a=.75)
        c.drawString(str(100 + 10 * i), 20, y - 12, f, fill("E8F4DC", .8)); c.drawString(str(100 + 10 * i), 980, y - 12, f, fill("E8F4DC", .8))
    c.save(); c.clipPath(wall, skia.ClipOp.kIntersect, True)            # ombres portées, énormes et franches
    c.drawPath(curve([(640, 1500), (700, 900), (760, 640), (800, 470), (1010, 450), (1060, 640), (1120, 700), (1130, 1500)]), fill("0E3646", .9)); c.drawPath(curve([(30, 1400), (-20, 980), (60, 760), (260, 700), (420, 800), (440, 1400)]), fill("0E3646", .75)); c.restore()
    ink(c, curve([(540, -20), (540, 40)], False), 10, taper=False); c.drawPath(oval(540, 150, 62, 44), fill("FFF6C8")); ink(c, oval(540, 150, 62, 44), 9); form(c, curve([(500, 30, 1), (580, 30, 1), (610, 84), (720, 150, 1), (540, 166), (360, 150, 1), (470, 84)]), "1E7A5A", "0C3F38", -30, -8, 13, "5FC492")
    inspecteur(c, 748, 870); fraise(c, 318, 1030)
    c.drawPath(poly((0, 1310), (W, 1310), (W, H), (0, H)), fill("5A2C2A")); top = poly((0, 1310), (W, 1310), (W, 1520), (0, 1520)); c.drawPath(top, fill("B4603A")); dots(c, top, "E99A55", 540, 1560, 540, 1290, 22, .8)
    c.drawPath(oval(320, 1334, 260, 24), fill("6B2F2C")); front = poly((0, 1520), (W, 1520), (W, H), (0, H)); dots(c, front, "2A1420", 540, 1480, 540, 1900, 24); ink(c, curve([(-10, 1310), (540, 1306), (1090, 1310)], False), 11, taper=False); ink(c, curve([(-10, 1520), (540, 1524), (1090, 1520)], False), 15, taper=False)
    c.save(); c.translate(640, 1432); c.rotate(-5); form(c, poly((-190, -62), (150, -62), (190, 62), (-230, 62)), "E8B25C", "A8682E", -10, -14, 9, tone=False); form(c, poly((-166, -48), (132, -48), (160, 44), (-196, 44)), "FFF3D2", None, w=6); f = skia.Font(skia.Typeface.MakeFromFile(str(R / 'assets/fonts/SpecialElite.ttf')), 34); c.drawString('DOSSIER N° 200', -138, 8, f, fill(INK)); c.restore()
    glove(c, 150, 1326, 172, 1, s=.92); glove(c, 470, 1326, -172, -1, s=.92)
    limb(c, [(700, 1250), (668, 1296), (636, 1262)], 44, 36, "C79A5E", "6E4630", 11); glove(c, 632, 1246, -40, 1, "point", .92)


if __name__ == "__main__":
    s = skia.Surface(W, H)
    with s as c: scene(c)
    im = s.makeImageSnapshot()
    if ROUGH:                                                           # papier : grain léger multiplié
        g = np.clip(rng.normal(247, 7, (H // 2, W // 2)), 0, 255).astype(np.uint8); t = skia.Image.fromarray(np.dstack([g, g, g, np.full_like(g, 255)]).copy(), skia.kRGBA_8888_ColorType)
        with s as c: c.drawImageRect(t, skia.Rect.MakeWH(W, H), skia.SamplingOptions(skia.FilterMode.kLinear), skia.Paint(BlendMode=skia.BlendMode.kMultiply))
        im = s.makeImageSnapshot()
    im.save(sys.argv[2], skia.kPNG)
