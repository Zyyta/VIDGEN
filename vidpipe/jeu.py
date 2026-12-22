"""Jeu d'acteur du dessin animé 2D : timeline → une pose par personnage, toutes les 2 images (12 dessins par seconde).

Règles reprises de blender/enquete.py (émotions, bouches, ressorts, clignements), avec des poses plus franches.
Aucun dessin ici : une pose est un dictionnaire de nombres, lu par dessin.py. Tout est déterministe.
"""
from __future__ import annotations

import math
import random

import numpy as np

STEP = 2                           # images par dessin
#               sourire, sourcil (angle, hauteur), paupière haute et basse ouvertes, inclinaison, bouche au repos, dents serrées, travers
_E = lambda smile=.15, ba=0., bh=0., top=.72, bot=1., tilt=0., rest=0., grit=0., asym=0.: np.array([smile, ba, bh, top, bot, tilt, rest, grit, asym], float)
EMO = dict(neutral=_E(), happy=_E(.95, -.05, .02, .85, .62, 0, .25), excited=_E(1., -.05, .05, 1.0, .85, 0, .45), proud=_E(.7, .10, .02, .52, .85, 0, 0, 0, .4),
           surprised=_E(-.05, -.12, .075, 1.08, 1, 0, .55), scared=_E(-.45, -.55, .05, 1.05, 1, 0, .42, 1), angry=_E(-.65, .62, -.03, .62, .85, .22, .18, .6),
           sad=_E(-.85, -.60, .01, .55, .95, -.20, .0), sly=_E(.65, .32, 0, .50, .72, .12, .05, 0, .8), evil=_E(.95, .55, .0, .55, .75, .22, .32, .8))
SON = dict(A=(0, 1.), B=(.32, 1.02), C=(.66, .96), D=(1., .92), E=(.68, .70), F=(.34, .46), G=(.16, .92), H=(.55, .90))      # Rhubarb : ouverture, largeur
SUITE = dict(neutral=("give", "open", "rest"), happy=("open", "give", "up"), excited=("big", "open", "up"), proud=("chest", "up", "give"), surprised=("fear", "open"), scared=("fear", "chest"),
             angry=("point", "fists", "down"), sad=("rest", "shrug"), sly=("up", "give", "rest"), evil=("up", "fists", "give"))
LEAN = dict(angry=5., surprised=-5., scared=-5., proud=-3., sly=3., sad=2.)
# place dans le monde (image de référence 1080×1920) ; hw demi-largeur, by hauteur d'épaule, table bord de table, k taille des gestes
GEO = {"suspecte_fraise": dict(x=318, y=1030, hw=236, by=40, table=296, yeux=-62, menton=205, k=1., main=1, role="gauche"),
       "inspecteur_banane": dict(x=748, y=870, hw=205, by=290, table=456, yeux=-86, menton=345, k=1., main=-1, serre=-1, role="droite"),
       "temoin_tomate": dict(x=-60, y=1290, hw=118, by=10, table=None, yeux=-20, menton=78, k=.62, main=1, role="petit"),
       "cerveau": dict(x=318, y=1030, hw=246, by=60, table=296, yeux=-50, menton=190, k=1., main=1, role="gauche"),
       "telephone": dict(x=748, y=930, hw=205, by=110, table=396, yeux=-90, menton=190, k=1., main=-1, serre=-1, libre=True, role="droite"),
       "baillement": dict(x=748, y=960, hw=228, by=120, table=366, yeux=-140, menton=230, k=1., main=-1, serre=-1, libre=True, role="droite"),
       "chanson": dict(x=748, y=1060, hw=238, by=60, table=266, yeux=-44, menton=150, k=1., main=-1, serre=-1, libre=True, role="droite"),
       "muscle": dict(x=756, y=960, hw=240, by=80, table=366, yeux=-56, menton=200, k=1., main=-1, serre=-1, libre=True, role="droite"),
       "moustique": dict(x=748, y=940, hw=205, by=130, table=386, yeux=-82, menton=170, k=1., main=-1, serre=-1, libre=True, role="droite"),
       "honte": dict(x=748, y=930, hw=212, by=110, table=396, yeux=-70, menton=200, k=1., main=-1, serre=-1, libre=True, role="droite"),
       "reveil": dict(x=-60, y=1290, hw=118, by=10, table=None, yeux=-20, menton=78, k=.62, main=1, role="petit")}


class Ressort:
    def __init__(s, x, freq, damp): s.x = np.array(x, float); s.v = s.x * 0; s.w = 2 * math.pi * freq; s.z = damp
    def vers(s, but, dt):
        for _ in range(6): s.v = s.v + (s.w ** 2 * (np.asarray(but, float) - s.x) - 2 * s.z * s.w * s.v) * dt / 6; s.x = s.x + s.v * dt / 6
        return s.x
    def pose(s, x): s.x = np.array(x, float); s.v = s.x * 0


def geste(g: dict, nom: str, s: int, t: float, vise: tuple[float, float] | None):
    """(x, y, angle, forme) de la main du côté s (-1 gauche de l'image, 1 droite), dans le repère du personnage. Angle 0 : doigts vers le haut."""
    hw, by, k = g["hw"], g["by"], g["k"]; un = s == g["main"]
    repos = (s * (hw - 84 if g["table"] else hw + 36), g["table"] or 62, -s * 172, "table" if g["table"] else "fist")
    if nom in ("rest", "hips") or nom in ("give", "point", "up", "wave", "down", "think", "chest") and not un: return repos
    if nom == "point":
        if vise is None: return s * 60 * k, g["menton"] + 60 * k, 0, "viseur"
        a = math.degrees(math.atan2(vise[0] - s * (hw - 50 * k), -(vise[1] - by - 30 * k))); return s * (hw - 50 * k), by + 30 * k, a, "point"
    x, y, a, f = dict(open=(70, -10, 25, "open"), give=(56, 130, 62, "open"), up=(58, 10, 4, "point"), wave=(66, -40, 20 + 22 * math.sin(t * 11), "open"), fear=(34, 0, 6, "open"),
                      shrug=(74, 110, 68, "open"), fists=(36, 50, 0, "fist"), big=(76, -110, 30, "open"), down=(0, 0, 0, ""), think=(0, 0, 0, ""), chest=(0, 0, 0, ""))[nom]
    if nom == "down": return s * (hw - 40), (g["table"] or 62) - 6, -s * 176, "fist"
    if nom == "think": return s * 90 * k, g["menton"] + 70 * k, -s * 12, "fist"
    if nom == "chest": return s * 96 * k, g["menton"] + 62 * k, -s * 70, "open"
    if s == g.get("serre"): return s * min(hw + x * k, 172), by + y * k, s * a * .5, f          # côté voisin : ne pas couvrir son visage
    return s * (hw + x * k), by + y * k, s * a, f


def jouer(tl: dict) -> dict[str, dict[int, dict]]:
    """{personnage: {première image du dessin: pose}}"""
    fps = tl["fps"]; dt = STEP / fps; out = {}; cast = {c["id"]: c["character"] for c in tl["cast"]}
    monde = {i: np.array([GEO[k]["x"], GEO[k]["y"] + GEO[k]["yeux"]], float) for i, k in cast.items()}
    for cid, kind in cast.items():
        g = GEO[kind]; rnd = random.Random(cid + tl["video_id"]); ph = rnd.random() * 6; mine = [l for l in tl["lines"] if l["actor"] == cid]; poses = out[cid] = {}
        clin, f = set(), rnd.randrange(20, 50)
        while f < tl["total_frames"]: clin.add(f // STEP); f += rnd.randrange(int(1.6 * fps), int(4 * fps))
        plan = []
        for l in mine:
            suite = ([l["gesture"]] if l.get("gesture") else []); suite += [x for x in SUITE[l["emotion"]] if x not in suite]; f, i = l["start_frame"] - 3, 0
            while f < l["end_frame"] - 12: plan.append((f, suite[i % len(suite)])); i += 1; f += int(rnd.uniform(1.4, 2.0) * fps)
        visage, corps, oeil, traine, mains = Ressort(EMO["neutral"], 5.5, .8), Ressort([0, 1, 0], 3.2, .5), Ressort([0, 0], 7, .9), Ressort([0], 2.6, .35), {s: Ressort([0, 0, 0], 4.2, .62) for s in (-1, 1)}; op, wide, sortie = 0., 1., None
        for sh in tl["shots"]:
            here = sh.get("present") or list(cast); dans = [l for l in mine if sh["start_frame"] <= l["start_frame"] <= sh["end_frame"]]; debut = sh["start_frame"]
            if cid not in here: continue
            gs = {**g, "serre": None} if g.get("libre") and len(here) == 1 else g                 # seul à l'image : le bras peut s'écarter
            if sortie is None: sortie = debut
            for f in range(debut, sh["end_frame"] + 1, STEP):
                cut, t = f == debut, f / fps; ln = next((l for l in dans if l["start_frame"] - 1 <= f <= l["end_frame"]), None); near = next((l for l in dans if f <= l["end_frame"]), dans[-1] if dans else None)
                autre = next((l for l in tl["lines"] if l["start_frame"] <= f <= l["end_frame"] and l["actor"] != cid), None) or next((l for l in reversed(tl["lines"]) if l["start_frame"] <= f and l["actor"] != cid), None)
                em = near["emotion"] if near else (sh.get("react") or {}).get(cid) or "neutral"
                qui = near.get("look") if near else autre["actor"] if autre else None; qui = qui if qui in cast and qui != cid else None
                d = (monde[qui] - monde[cid]) if qui else np.zeros(2); sens = 0 if not qui else math.copysign(1, d[0])
                mots = [w for w in (ln or {}).get("words", []) if ln["start_frame"] + w["start"] * fps - 1 <= f <= ln["start_frame"] + w["end"] * fps + 1]
                accent = any(len(w["text"]) > 2 and w["text"].strip(" .,!?…:").lower() in " ".join(ln.get("emphasis") or []).lower() for w in mots)
                cue = [c["value"] for c in (ln or {}).get("mouth_cues", []) if ln["start_frame"] + c["start"] * fps <= f + STEP - .5 and ln["start_frame"] + c["end"] * fps > f - .5]
                q = "A" if "A" in cue and op > .12 else cue[-1] if cue else "X"
                F = EMO[em].copy(); F[2] += .04 * accent; F[3] += .10 * accent
                if cut: visage.pose(F)
                F = visage.vers(F, dt); but, w = SON.get(q, (F[6], 1.)) if q != "X" or not ln else (0., 1.)
                op = but if cut or q == "A" else op + (but - op) * .8; wide = w if cut else wide + (w - wide) * .8
                parle = bool(ln) and q != "X"; saut = ln and 0 <= f - ln["start_frame"] < 4 and em in ("surprised", "scared", "angry", "proud")
                c = [LEAN.get(em, 0) * (sens or 1) * (1 if em != "surprised" else -1) + 1.6 * math.sin(t * 1.4 + ph), 1 + .035 * op * parle + .09 * bool(saut) + .05 * accent + .008 * math.sin(t * 2.4 + ph), 8 * math.sin(t * .9 + ph)]
                if em == "scared": c[2] += 3 * (-1) ** (f // STEP)                                            # tremblement
                if cut: corps.pose(c)
                avant = corps.x[0]; c = corps.vers(c, dt); lag = traine.vers([(avant - c[0]) * 2.2 - (c[1] - 1) * 40], dt)
                regard = [.74 * sens, max(-.5, min(.5, d[1] / 420))] if qui else [0, .04]
                if not near and not cut and (f - debut) // 18 % 4 == 3: regard = [regard[0] * .5, .1]             # un coup d'oeil ailleurs
                if cut: oeil.pose(regard)
                r = oeil.vers(regard, dt); n = f // STEP; bl = 1. if n in clin else .55 if n - 1 in clin else 0.
                G = [x for x in plan if x[0] <= f and x[0] >= debut - 4]; G = G[-1][1] if G else "rest"
                if not dans and (sh.get("react") or {}).get(cid) in ("surprised", "scared") and len(here) > 1: G = "fear" if f - debut < 1.6 * fps else "rest"
                if dans and f > dans[-1]["end_frame"] + .5 * fps: G = "rest"
                cible = d + (0, 40) if qui else next((monde[o] - monde[cid] + (0, 40) for o in here if o != cid), None)
                M = {}
                for s, m in mains.items():
                    x, y, a, forme = geste(gs, G, s, t, cible if cible is None else tuple(cible)); b = [x, y - 16 * op * parle * (G not in ("rest", "down", "hips")), a]
                    if cut: m.pose(b)
                    p0 = m.x.copy(); X = m.vers(b, dt); M[s] = (float(X[0]), float(X[1]), float(X[2]), forme, float(p0[0] - X[0]), float(p0[1] - X[1]))
                k = f - sortie; surgit = 0. if k > 12 or g["role"] != "petit" or sortie == 1 else 330 * max(0, 1 - k / 6) ** 2 - 70 * math.sin(min(1, k / 12) * math.pi)
                poses[f] = dict(em=em, F=[float(v) for v in F], rot=float(c[0]), sq=float(c[1]), dx=float(c[2]), dy=float(surgit), lag=float(lag[0]), gx=float(r[0]), gy=float(r[1]), clin=bl, op=float(op), wide=float(wide), parle=bool(parle), mains=M, t=t)
    return out
