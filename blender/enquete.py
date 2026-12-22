"""Moteur « interrogatoire » : personnages originaux (aliments suspects) modélisés, animés et rendus d'après timeline.json.

    blender -b --factory-startup -P gpu_guard.py -P enquete.py -- --timeline t.json --out frames --set commissariat
Mêmes options que film.py. Rien n'est précalculé en images clés : chaque image pose les personnages (transformations et petits maillages numpy).
"""
import argparse, json, math, os, random, sys, time, wave
from pathlib import Path
import numpy as np
exec(compile((Path(__file__).resolve().parent / "design" / "kit.py").read_text(encoding="utf-8"), "kit.py", "exec"))
CLAY = False; HERE = Path(__file__).resolve().parent; ap = argparse.ArgumentParser()
ap.add_argument("--timeline", required=True); ap.add_argument("--out", required=True); ap.add_argument("--set", required=True); ap.add_argument("--only")
ap.add_argument("--samples", type=int, default=3); ap.add_argument("--percent", type=int, default=125); ap.add_argument("--save"); ap.add_argument("--live", action="store_true")
A = ap.parse_args(sys.argv[sys.argv.index("--") + 1:]); A.out = str(Path(A.out).resolve())
TL = json.loads(Path(A.timeline).read_text(encoding="utf-8")); FPS = TL["fps"]; N = TL["total_frames"]
log = lambda *a: print("[film]", *a, flush=True)

# ---------------------------------------------------------------- jeu : émotions, sons, gestes
E = lambda smile=.15, ba=0, bh=0, top=.72, bot=1., tilt=0, rest=0, grit=0, asym=0: np.array([smile, ba, bh, top, bot, tilt, rest, grit, asym], float)
EMO = dict(neutral=E(), happy=E(.95, -.05, .02, .85, .72, 0, .25), excited=E(1., -.05, .05, 1.0, .85, 0, .45), proud=E(.7, .10, .02, .52, .85, 0, 0, 0, .3), surprised=E(-.05, -.12, .075, 1.08, 1, 0, .55),
           scared=E(-.45, -.50, .05, 1.05, 1, 0, .42, 1), angry=E(-.65, .55, -.03, .62, .85, .22, .18, .6), sad=E(-.85, -.55, .01, .55, .95, -.20, .03), sly=E(.65, .32, 0, .46, .72, .12, .05, 0, .8), evil=E(.95, .55, .0, .55, .75, .22, .32, .8))
SON = dict(A=(0, 1.), B=(.26, 1.04), C=(.55, .98), D=(1., .95), E=(.68, .72), F=(.32, .52), G=(.16, .95), H=(.55, .92))        # ouverture, largeur
BY = dict(neutral=("give", "open", "rest"), happy=("open", "give", "up"), excited=("big", "open", "up"), proud=("chest", "hips", "give"), surprised=("fear", "open"), scared=("fear", "chest"),
          angry=("point", "fists", "down"), sad=("shrug", "rest"), sly=("up", "give", "rest"), evil=("up", "fists", "give"))


def geste(c, g, s, t):
    """(coude, poignet, direction des doigts, paume, forme de main) du bras s (-1 gauche, 1 droite), dans le repère du personnage."""
    b, z, T, m, d = c.bw, c.sz, c.table, c.mz, c.depth; one = s == c.hand
    R = c.repos(s)
    if g == "rest" or g in ("give", "point", "up", "wave", "down") and not one: return R
    return dict(
        hips=lambda: ((s * (b + .24), .0, z - .12), (s * (b + .03), -.14, z - .20), (-s, -.2, -.1), (0, .5, -1), "fist"),
        open=lambda: ((s * (b + .20), -.12, z - .20), (s * (b + .26), -.40, z - .02), (s * .45, -.35, 1), (0, -1, .35), "open"),
        give=lambda: ((s * (b + .16), -.18, z - .22), (s * (b + .10), -.52, z - .10), (s * .25, -1, .35), (0, .25, 1), "open"),
        point=lambda: ((s * (b + .16), -.20, z - .16), (s * (b * .75), -.58, z + .0), c.vise, (0, 0, -1), "point"),
        up=lambda: ((s * (b + .20), -.14, z - .18), (s * (b + .12), -.38, z + .10), (s * .08, -.05, 1), (0, -1, 0), "point"),
        wave=lambda: ((s * (b + .22), -.10, z - .1), (s * (b + .20), -.30, z + .18), (s * (.2 + .5 * math.sin(t * 11)), 0, 1), (0, -1, 0), "open"),
        down=lambda: ((s * (b + .18), -.20, z - .10), (s * (b + .02), -.62, T + .02), (s * .1, -1, 0), (0, 0, -1), "open"),
        think=lambda: ((s * (b + .10), -.22, z - .26), (s * b * .45, -d - .12, m - .22), (-s * .2, .1, 1), (0, 1, 0), "point") if one else R,
        fear=lambda: ((s * (b + .20), -.14, z - .16), (s * (b + .13), -.36, z + .12), (s * .15, .05, 1), (0, -1, 0), "open"),
        shrug=lambda: ((s * (b + .20), -.06, z - .22), (s * (b + .30), -.32, z - .08), (s, -.35, .25), (0, -.2, 1), "open"),
        fists=lambda: ((s * (b + .20), -.16, z - .20), (s * (b + .10), -.46, z + .02), (-s * .15, -.1, 1), (-s, .3, 0), "fist"),
        big=lambda: ((s * (b + .28), -.04, z + .0), (s * (b + .36), -.22, z + .26), (s * .5, 0, 1), (0, -1, 0), "open"),
        chest=lambda: ((s * (b + .16), -.20, z - .20), (s * b * .62, -d - .10, m - .24), (-s, -.05, .22), (0, 1, 0), "open") if one else R)[g]()


class Spring:
    def __init__(s, x, freq=3., damp=.7): s.x = np.array(x, float); s.v = s.x * 0; s.w = 2 * math.pi * freq; s.z = damp
    def step(s, tgt):
        for _ in range(4): s.v += (s.w ** 2 * (np.asarray(tgt) - s.x) - 2 * s.z * s.w * s.v) / FPS / 4; s.x = s.x + s.v / FPS / 4
        return s.x
    def set(s, x): s.x = np.array(x, float); s.v = s.x * 0


# ---------------------------------------------------------------- morceaux animables
def show(o, on):
    if o.hide_render == on: o.hide_render = o.hide_viewport = not on
def frozen(o):
    """fige les modificateurs : la géométrie n'est plus recalculée à chaque image"""
    bpy.context.view_layer.update(); me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get())); o.modifiers.clear(); o.data = me; return o
def dyn(name, nv, faces, m):
    o = mesh(name, [(0, 0, 0)] * nv, faces, m); o.data.polygons.foreach_set("use_smooth", [True] * len(faces)); return o
def setv(o, P): o.data.vertices.foreach_set("co", np.asarray(P, np.float32).ravel()); o.data.update()
def quads(nu, nv, base=0): n = nv + 1; return [(base + i * n + j, base + (i + 1) * n + j, base + (i + 1) * n + j + 1, base + i * n + j + 1) for i in range(nu) for j in range(nv)]
def ringfaces(n, k, cyc): return [(i * k + j, i * k + (j + 1) % k, (i + 1) % n * k + (j + 1) % k, (i + 1) % n * k + j) for i in range(n if cyc else n - 1) for j in range(k)]
def ring(P, r, k, cyc=False):
    P = np.asarray(P); T = (np.roll(P, -1, 0) - np.roll(P, 1, 0)) if cyc else np.gradient(P, axis=0); T /= np.linalg.norm(T, axis=1)[:, None] + 1e-9
    ref = np.array([.12, 1., .07]); X = np.cross(T, ref); X /= np.linalg.norm(X, axis=1)[:, None] + 1e-9; Y = np.cross(T, X); a = np.arange(k) * TAU / k; r = np.broadcast_to(np.asarray(r, float), len(P))[:, None, None]
    return (P[:, None] + r * (np.cos(a)[None, :, None] * X[:, None] + np.sin(a)[None, :, None] * Y[:, None])).reshape(-1, 3)


class Peau:
    """Profondeur de la face avant du corps, sur une grille : la bouche la suit quelle que soit sa forme."""
    def __init__(s, x0, x1, z0, z1, d=.0125):
        bpy.context.view_layer.update(); s.o = (x0, z0); s.d = d; nx, nz = int((x1 - x0) / d) + 1, int((z1 - z0) / d) + 1; G = np.full((nx, nz), np.nan)
        for i in range(nx):
            for j in range(nz):
                h = hit(x0 + i * d, z0 + j * d)
                if h: G[i, j] = h[0].y
        for j in range(nz):                                   # hors du corps : prolonge le bord
            c = G[:, j]; ok = np.flatnonzero(~np.isnan(c))
            if len(ok): G[:, j] = np.interp(np.arange(nx), ok, c[ok])
        rows = np.flatnonzero(~np.isnan(G[0])); s.G = np.stack([G[:, rows[np.abs(rows - j).argmin()]] for j in range(nz)], 1)
    def y(s, x, z):
        u = np.clip((np.asarray(x, float) - s.o[0]) / s.d, 0, s.G.shape[0] - 1.001); v = np.clip((np.asarray(z, float) - s.o[1]) / s.d, 0, s.G.shape[1] - 1.001); i, j = u.astype(int), v.astype(int); a, b = u - i, v - j; G = s.G
        return G[i, j] * (1 - a) * (1 - b) + G[i + 1, j] * a * (1 - b) + G[i, j + 1] * (1 - a) * b + G[i + 1, j + 1] * a * b


class Bouche:
    NU, NV, K = 40, 10, 10
    def __init__(s, peau, cx, cz, w, h, lip, teeth, th, rim, off):
        s.p, s.cx, s.cz, s.w, s.h, s.n, s.th, s.rim, s.off = peau, cx, cz, w, h, teeth, th, rim, off
        dark = M("gorge", "3A0A12", .6, 0, 0); ivory = M("dents", "FFF6E2", .22, .6, .2); pink = M("langue", "EE5A6B", .35, .4, .3); f = quads(s.NU, s.NV); nv = (s.NU + 1) * (s.NV + 1); tn = 9 * 6
        s.gorge = dyn("gorge", nv, f, dark); s.langue = dyn("langue", nv, f, pink); s.haut, s.bas = (dyn(n, tn * teeth, [q for k in range(teeth) for q in quads(8, 5, k * tn)], ivory) for n in ("dents_h", "dents_b"))
        s.levre = dyn("levre", 64 * s.K, ringfaces(64, s.K, True), lip)
    def pose(s, op, wide, smile, grit, asym):
        op = max(op, .035); w = s.w * wide; H = s.h * op; S = s.h * .42 * smile
        c = lambda u: S * (np.abs(u) ** 1.8 - .45) * (1 + asym * .7 * u) + asym * s.h * .10 * u
        up = lambda u: s.cz + c(u) + H * .36 * np.maximum(0, 1 - np.abs(u) ** 2.6) ** .6
        lo = lambda u: s.cz + c(u) - H * .64 * np.maximum(0, 1 - np.abs(u) ** 2.2) ** .55
        def sheet(U, Z, off): X = s.cx + w * U; return np.stack([X, s.p.y(X, Z) - off, Z], -1).reshape(-1, 3)
        u = np.linspace(-1, 1, s.NU + 1)[:, None]; t = np.linspace(0, 1, s.NV + 1)[None]; U = np.broadcast_to(u, (s.NU + 1, s.NV + 1)); setv(s.gorge, sheet(U, lo(u) + (up(u) - lo(u)) * t, s.off))
        lu = .05 + .60 * U; h = H * .46 * np.sqrt(np.maximum(0, 1 - ((lu - .05) / .60) ** 2)); setv(s.langue, sheet(lu, lo(lu) + np.minimum(h, up(lu) - lo(lu)) * t, s.off + .005 if op > .3 and grit < .5 else -.05))
        TU, tt = np.linspace(-1, 1, 9)[:, None], np.linspace(0, 1, 6)[None]
        for o, top in ((s.haut, True), (s.bas, False)):
            P = []
            for k in range(s.n):
                a, b = -.93 + 1.86 * k / s.n + .008, -.93 + 1.86 * (k + 1) / s.n - .008; uu = np.broadcast_to(a + (b - a) * (TU + 1) / 2, (9, 6)); r = np.maximum(0, 1 - np.abs(TU) ** 5) ** .4; room = up(uu[:, :1]) - lo(uu[:, :1])
                L = np.minimum(np.maximum(s.th, room * .54 * grit) * (.6 + .4 * r) * (1 - .2 * abs((a + b) / 2)), room * (1 if top else .98)) if top else np.maximum(0, room * .46 * grit * (.7 + .3 * r) - .002)
                P.append(sheet(uu, up(uu[:, :1]) - L * tt if top else lo(uu[:, :1]) + L * tt, s.off + (.009 if op > .07 else -.05)))
            setv(o, np.concatenate(P))
            show(o, op > .07 and (top or grit > .15) and not o.get("off"))
        v = np.concatenate([np.linspace(-1, 1, 33), np.linspace(1, -1, 33)[1:-1]]); Z = np.concatenate([up(v[:33]), lo(v[33:])]); X = s.cx + w * v; setv(s.levre, ring(np.stack([X, s.p.y(X, Z) - s.off * .7, Z], -1), s.rim, s.K, True))


class Oeil:
    def __init__(s, p, R, iris, lid, pupil=1.0, sy=.8):
        s.e = bpy.data.objects.new("oeil", None); sc.collection.objects.link(s.e); CUR.append(s.e); s.e.location = p; s.e.scale = (R, R * sy, R * 1.12); s.kids = []
        s.b = ball((0, 0, 0), 1, eyemat(iris, (0, 0), pupil), 64); bsdf(s.b.data.materials[0]).inputs["Emission Strength"].default_value = 0
        for l in list(bsdf(s.b.data.materials[0]).inputs["Emission Strength"].links): s.b.data.materials[0].node_tree.links.remove(l)
        s.r = ball((-.30, -.885, .40), .125, M("reflet", "FFFFFF", .3, 0, 0, emit=1.2), 20); s.r.scale = (.13, .05, .13); s.r.rotation_euler = (-.42, 0, -.33)
        s.l = []
        for up in (1, -1):
            bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=32, radius=1.05); bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, 0), plane_no=(0, 0, up), clear_inner=True)
            me = bpy.data.meshes.new("paupiere"); bm.to_mesh(me); o = add(bpy.data.objects.new("paupiere", me), lid); q = o.modifiers.new("s", "SOLIDIFY"); q.thickness = .09; q.offset = 1; frozen(o); s.l.append(o)
        for o in (s.b, s.r, *s.l): o.parent = s.e
    def pose(s, gx, gz, top, bot, tilt):
        s.b.rotation_euler = (-gz, 0, gx); s.l[0].rotation_euler = (-(-.50 + 1.85 * top), tilt, 0); s.l[1].rotation_euler = (min(1.45, 1.45 * bot), 0, 0)


HANDS = {}
class Perso:
    """Un aliment vivant. Les sous-classes modélisent le corps, puis `visage` et `membres` ajoutent ce qui bouge."""
    hand = 1; hs = 1.1; vise = (0, -1, 0); table = .45; ar = .034; haut = 1.; plonge = .30; dx = 0.
    def __init__(s, spec, mark):
        s.id = spec["id"]; s.mark = mark; s.rng = random.Random(s.id + TL["video_id"]); CUR.clear(); s.corps(); objs = list(CUR); CUR.clear()
        s.root = bpy.data.objects.new(s.id, None); sc.collection.objects.link(s.root); s.all = [o for o in objs]
        for o in objs:
            if o.parent is None: o.parent = s.root
        s.root.location = (100, 0, 0); bpy.context.view_layer.update()
        s.face = EMO["neutral"].copy(); s.sf = Spring(s.face, 4.5, .85); s.sg = Spring([0, 0], 7, .9); s.sb = Spring([0, 0, 0, 1], 2.6, .55); s.ss = {k: Spring(np.zeros(12), 3.1, .62) for k in (-1, 1)}; s.op = 0; s.wide = 1; s.ph = s.rng.random() * 6
        s.lines = [l for l in TL["lines"] if l["actor"] == s.id]; s.env = np.zeros(N + 60); s.gestes = []; s.blink = []; f = s.rng.randrange(20, 60)
        while f < N: s.blink.append(f); f += s.rng.randrange(int(1.5 * FPS), int(4 * FPS))
        for l in s.lines:
            with wave.open(str(HERE.parent / l["wav"])) as w: x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float) / 32768; h = w.getframerate() // FPS
            n = max(1, len(x) // h); e = np.sqrt(np.mean(x[:n * h].reshape(n, h) ** 2, 1)) if len(x) >= h else np.zeros(1); e = np.minimum(1, e / (np.percentile(e, 95) + 1e-6)); s.env[l["start_frame"]:l["start_frame"] + len(e)] = e[:max(0, len(s.env) - l["start_frame"])]
            pool = [l["gesture"]] if l.get("gesture") else []; seq = pool + [g for g in BY[l["emotion"]] if g not in pool]; t = l["start_frame"] - 4; i = 0
            while t < l["end_frame"] - 10: s.gestes.append((t, seq[i % len(seq)])); i += 1; t += int(s.rng.uniform(1.3, 2.0) * FPS)
            s.gestes.append((l["end_frame"] + int(.4 * FPS), "rest"))
        for q in TL["shots"]:
            e = (q.get("react") or {}).get(s.id)
            if e: s.gestes.append((q["start_frame"] + 2, BY[e][0]))
        s.gestes.sort(key=lambda g: g[0]); s.cues = [(l["start_frame"] + c["start"] * FPS, l["start_frame"] + c["end"] * FPS, c["value"]) for l in s.lines for c in l["mouth_cues"]]
    def visage(s, ze, dx, R, iris, lid, brow_z, brow_w, bm, mouth, pupil=1., push=.03, cx=lambda z: 0, br=.024, arch=.02):
        s.yeux = []; s.sourcils = []
        for k in (-1, 1):
            x = cx(ze) + k * dx; s.yeux.append(Oeil((x, float(s.peau.y(x, ze)) + push, ze), R, iris, lid, pupil))
            bx = cx(brow_z) + k * dx * 1.08; u = np.linspace(-1, 1, 15); X = bx + brow_w * u; Z = brow_z + arch * (1 - u * u); Y = s.peau.y(X, np.full(15, brow_z)) - .055; y0 = float(Y[7]); P = np.stack([X - bx, Y - y0, Z - brow_z], -1)
            o = dyn("sourcil", 15 * 12, ringfaces(15, 12, False), bm); setv(o, ring(P, br * (.4 + .6 * (1 - np.abs(u) ** 2.5)), 12)); o.location = (bx, y0, brow_z); s.sourcils.append((o, brow_z, k))
        s.bouche = Bouche(s.peau, *mouth); s.mz = mouth[1]; s.ze = ze
    def membres(s, col, glove, cuff, shoulder):
        s.sh = shoulder; m = M("membre", col); g = M("gant", glove, .5, .1); mc = M("poignet", cuff, .5, .1); s.bras = {}
        for k in (-1, 1):
            t = dyn("bras", 16 * 14, ringfaces(16, 14, False), m); H = {}
            for p in ("open", "point", "fist"):
                CUR_ = len(CUR); hand((0, 0, 0), (0, 0, 1), (0, -1, 0), p, g, mc, 1, 1); a, b = CUR[CUR_:]
                for o in (a, b): o.matrix_world = Matrix(); frozen(o)
                H[p] = (a, b)
            s.bras[k] = (t, H)
    def repos(s, k): return ((k * (s.bw + .18), -.18, s.table + .10), (k * (s.bw + .0), s.ty, s.table + .055), (-k * .3, -1, -.02), (0, 0, -1), "open")
    def at_table(s, z): s.table = (.705 - s.mark[2]) / s.sc
    def pose(s, f, shot, cut, talk):
        t = f / FPS; ln = talk if talk and talk["actor"] == s.id else None; e = s.env[f]
        em = next((l["emotion"] for l in reversed(s.lines) if l["start_frame"] - 3 <= f), s.lines[0]["emotion"] if s.lines and f < s.lines[0]["start_frame"] else "neutral")
        mine = [l for l in s.lines if shot["start_frame"] <= l["start_frame"] <= shot["end_frame"]]                # réplique de ce plan : l'émotion est là dès la première image et reste après
        near = next((l for l in mine if f <= l["end_frame"]), mine[-1] if mine else None); react = (shot.get("react") or {}).get(s.id) or (near["emotion"] if near else None); em = ln["emotion"] if ln else react or ("neutral" if s.lines and all(l["end_frame"] < f - 2 * FPS or l["start_frame"] > f for l in s.lines) else em)
        # regard : interlocuteur ou caméra
        who = (ln.get("look") if ln else talk["actor"] if talk else near.get("look") if near else None) or next((l["actor"] for l in reversed(TL["lines"]) if l["start_frame"] <= f and l["actor"] != s.id), "camera"); here = shot.get("present") or list(CAST)
        me = Vector(s.mark[:3]) + Vector((0, 0, s.ze * s.sc)); goal = VIEW[f - 1][0] if who == "camera" or who == s.id or who not in CAST else Vector(CAST[who].mark[:3]) + Vector((0, 0, CAST[who].ze * CAST[who].sc))
        d = Matrix.Rotation(-math.radians(s.mark[3]), 3, "Z") @ (goal - me); yaw = math.atan2(d.x, -d.y); pit = math.atan2(d.z, math.hypot(d.x, d.y)); far = who in CAST and who != s.id
        cam = Matrix.Rotation(-math.radians(s.mark[3]), 3, "Z") @ (VIEW[f - 1][0] - me); cy = math.atan2(cam.x, -cam.y); yaw = max(cy - .62, min(cy + .62, yaw))          # visage toujours lisible
        T = s.sb; hop = .10 if ln and 0 <= f - ln["start_frame"] < 4 and em in ("surprised", "scared", "angry", "excited") else 0
        tg = [yaw * .62 + .03 * math.sin(t * .9 + s.ph), -.10 * pit + .05 * (e if ln else 0) - (.05 if em in ("scared", "surprised") else -.05 if em == "angry" else 0), .035 * math.sin(t * 1.5 + s.ph) * (1.6 if ln else 1), 1 + .035 * e * bool(ln) + hop + .006 * math.sin(t * 2.3 + s.ph)]
        if cut: T.set(tg)
        y, nod, roll, sq = T.step(tg); s.root.location = (s.mark[0], s.mark[1], s.mark[2] - s.sortie(f, shot)); s.root.rotation_euler = (nod, roll, math.radians(s.mark[3]) + y); s.root.scale = (s.sc / math.sqrt(sq), s.sc / math.sqrt(sq), s.sc * sq)
        F = EMO[em].copy(); emph = ln and any(a <= f <= b for a, b in ln["_accents"])
        if emph: F[2] += .035; F[3] += .12
        if cut: s.sf.set(F)
        F = s.sf.step(F); g = [max(-.52, min(.52, (yaw - y) * 1.15)) + .05 * math.sin(t * 1.7 + s.ph) * (not ln), max(-.35, min(.35, pit * .9))]
        if em == "scared": g[0] += .05 * math.sin(t * 23)
        if cut: s.sg.set(g)
        g = s.sg.step(g); bl = next((f - b for b in s.blink if 0 <= f - b < 5), None); k = 1 if bl is None else (.45, .02, .0, .35, .8)[bl]
        for o, sgn in zip(s.yeux, (-1, 1)): o.pose(g[0], g[1], F[3] * k, F[4] if k > .3 else F[4] * .75, sgn * F[5])
        for o, z, sgn in s.sourcils: o.location.z = z + F[2] * s.haut + (.03 * F[8] if sgn > 0 else 0) - (.02 if k < .3 else 0); o.rotation_euler = (0, -math.atan(sgn * F[1]), 0)
        q = next((v for a, b, v in s.cues if a - .6 <= f < b - .6), "X") if ln or any(a - 1 <= f <= b for a, b, _ in s.cues) else "X"
        op, wide = (F[6], 1.0) if q == "X" or q not in SON else SON[q]; op = op * (.75 + .35 * e) if q != "X" and ln else op
        if q == "A": s.op = 0; s.wide = wide                                       # p, b, m : fermeture franche
        else: a = .72 if not cut else 1; s.op += (op - s.op) * a; s.wide += (wide - s.wide) * a
        s.bouche.pose(s.op, s.wide * (1 + .05 * max(0, F[0])), F[0] * (1 if q == "X" else .62), F[7] * (1 if q == "X" else .35), F[8])
        # bras
        G = [x for x in s.gestes if x[0] <= f]; G = G[-1][1] if G else "rest"; v = Matrix.Rotation(-y, 3, "Z") @ d; s.vise = tuple(v.normalized()) if v.length else (0, -1, 0)
        for k in (-1, 1):
            el, wr, fi, pa, form = geste(s, G, k, t); fi = Vector(fi).normalized(); pa = Vector(pa).normalized(); w = np.array([.012 * math.sin(t * 1.9 + s.ph + i) for i in range(3)]) * (G != "rest"); beat = np.array([0, -.02, .05]) * e * bool(ln) * (G not in ("rest", "down", "hips"))
            tgt = np.concatenate([np.array(el) + w, np.array(wr) + w + beat, fi, pa])
            if G not in ("hips",) and s.table: tgt[5] = max(tgt[5], s.table + (.055 if G in ("rest", "down") else .13))         # pas dans la table
            if cut: s.ss[k].set(tgt)
            X = s.ss[k].step(tgt); s.membre(k, X[:3], X[3:6], X[6:9], X[9:12], form)
    def membre(s, k, el, wr, fi, pa, form):
        t, H = s.bras[k]; S = np.array([k * s.sh[0], s.sh[1], s.sh[2]]); C = 2 * el - (S + wr) / 2; u = np.linspace(0, 1, 16)[:, None]; setv(t, ring((1 - u) ** 2 * S + 2 * u * (1 - u) * C + u * u * wr, s.ar, 14))
        z = Vector(fi).normalized(); pa = Vector(pa); y = pa - pa.dot(z) * z; y = -(y if y.length > .05 else z.orthogonal()).normalized(); x = y.cross(z); R = Matrix((x * k, y, z)).transposed().to_4x4(); Mx = Matrix.Translation(Vector(wr)) @ R @ Matrix.Scale(s.hs, 4)
        for p, (a, b) in H.items():
            for o in (a, b):
                show(o, p == form)
                if p == form: o.matrix_basis = Mx
    def sortie(s, f, shot): return 0
    def visible(s, on):
        for o in s.all:
            if o.type == "MESH": show(o, on)


class Fraise(Perso):
    sc = 1.0; haut = .45; hand = -1; bw = .37; sz = .70; depth = .42; ty = -.64; hs = 1.15; cu = 1.70
    def corps(s):
        L = .34; s.at_table(0); P = prop("fraise", 1.0, L + .05); ak = next(o for o in P if o.name.startswith("akenes")); carve(ak, lambda c: c.y < 0 and (abs(c.x) < .30 and .50 < c.z - L < .95 or abs(c.x) < .30 and .13 < c.z - L < .5))
        chair = next(o for o in P if o.data.materials[0].name.startswith("chair")); lisse(chair, lambda c: c.y < 0 and abs(c.x) < .30 and .14 < c.z - L < .56)
        s.peau = Peau(-.45, .45, L + .02, L + 1.0); red = M("peau", "E3202E", .3, .5); dk = M("levres", "A80F22", .3, .6); bm = M("sourcil", "5A0815", .5, .1)
        s.visage(L + .71, .135, .135, "58B947", red, L + .885, .095, bm, (0, L + .35, .215, .20, dk, 8, .045, .015, .012), push=.035, br=.028); s.membres("C21A2A", "FFFFFF", "FFD23F", (.35, -.03, L + .40))


class Banane(Perso):
    sc = 1.10; haut = .35; plonge = .14; dx = .085; bw = .23; sz = .74; depth = .22; ty = -.60; hand = -1; cu = 1.50; ar = .032; hs = 1.05
    def repos(s, k): return ((k * (s.bw + .24), .0, s.sz - .12), (k * (s.bw + .03), -.14, s.sz - .22), (-k, -.2, -.1), (0, .5, -1), "fist")
    def corps(s):
        s.at_table(0); L = .32; fl = M("chair_b", "FFF0BE", .42, .12, .3); pe = M("peau_b", "FFD02E", .36, .35); inn = M("dedans", "FFF3CF", .6, 0, .3); br = M("brun", "4A2B16", .5, .2); CX = lambda z: .10 * math.sin((z - L) * 1.7) - .02; c = lambda z: (CX(z), 0, z)
        n = 60; r = lambda t: .205 * (min(1, (1 - t) / .16) * (2 - min(1, (1 - t) / .16))) ** .5 if t < 1 else .004; k = [1 - (1 - i / n) ** 1.8 for i in range(n + 1)]; sweep([c(L + .12 + 1.20 * q) for q in k], [max(.004, r(q)) for q in k], fl, lambda a: 1 + .012 * math.cos(5 * a))
        q = lambda t: .235 * (1 - (1 - min(1, t / .35)) ** 2) ** .5; sweep([c(L - .06 + .66 * i / 30) for i in range(31)], [max(.01, q(i / 30)) for i in range(31)], pe, lambda a: 1 + .035 * math.cos(5 * a)); z0 = L + .55; c0 = V(c(z0))
        for j, ph in enumerate((-.62, -2.52, .62, 2.52)):
            v = []; nt, ns = 26, 14; ln = (.34, .40, .32, .36)[j]
            for i in range(nt + 1):
                t = i / nt; ro = .225 + ln * (1 - (1 - t) ** 1.7) * .75; z = z0 + .13 * math.sin(min(1, t * 1.55) * math.pi / 2) * (1 - t) - .42 * ln * t ** 2.2 * 1.9; hw = .80 * (1 - t ** 2.4) ** .7 * (1 - .35 * t)
                for m in range(ns + 1): u = -1 + 2 * m / ns; a = ph + u * hw * (.235 / ro) ** .55; b = .03 * (1 - u * u); v.append(c0 + V((math.cos(a) * (ro + b), math.sin(a) * (ro + b), z - z0)))
            o = mesh("pan", v, [(i * (ns + 1) + m, i * (ns + 1) + m + 1, (i + 1) * (ns + 1) + m + 1, (i + 1) * (ns + 1) + m) for i in range(nt) for m in range(ns)], pe); o.data.materials.append(inn); w = o.modifiers.new("s", "SOLIDIFY"); w.thickness = .022; w.offset = 0; w.material_offset = 1; w.material_offset_rim = 0; o.modifiers.new("ss", "SUBSURF").render_levels = 1; frozen(o)
        s.peau = Peau(-.28, .40, L + .60, L + 1.30); lip = M("levre_b", "D9A85A", .4, .2); s.visage(L + 1.02, .098, .105, "4A90E2", fl, L + 1.165, .085, br, (CX(L + .80), L + .795, .115, .125, lip, 5, .028, .011, .011), push=.02, cx=lambda z: CX(L + 1.02), br=.026, arch=.012)
        fe = M("feutre", "4A342A", .85, 0, 0); H = [(0, .30), (.10, .31), (.17, .27), (.20, .20), (.215, .05), (.22, .0), (.30, -.015), (.37, .0), (.39, .025)]
        for prof, m, th in ((H, fe, .018), ([(.222, .012), (.226, .015), (.222, .085), (.218, .085)], M("ruban", "D7263D", .6, .1), .008)): o = lathe(prof, m, (CX(L + 1.2), 0, 1.545), thick=th); o.rotation_euler = (-.10, .14, 0); mw = o.matrix_basis.copy(); frozen(o)
        s.membres("EDB92B", "FFFFFF", "2E6BE6", (.20, -.03, L + .36))


class Tomate(Perso):
    sc = .54; haut = .6; bw = .46; sz = .60; depth = .48; ty = -.4; hs = 1.25; cu = 1.02
    def repos(s, k): return ((k * (s.bw + .20), -.04, s.sz - .26), (k * (s.bw + .10), -.20, s.sz - .36), (k * .25, -.2, -1), (-k, 0, 0), "open")
    def corps(s):
        L = .26; s.table = 0; P = prop("tomate", 1.0, L + .04); s.peau = Peau(-.5, .5, L + .04, L + .85); red = M("peau_t", "E8361C", .25, .6); lip = M("levre_t", "A81E0C", .3, .6)
        s.visage(L + .50, .125, .135, "7A4A22", red, L + .70, .085, M("sourcil_t", "4A1006", .5, .1), (0, L + .25, .16, .19, lip, 6, .04, .016, .014), pupil=.8, br=.026, arch=.03); s.membres("C92C14", "FFFFFF", "57A639", (.44, 0, L + .28))
        ms = M("basket", "FFD23F", .35, .4); so = M("semelle", "FFFFFF", .5, .1); ml = M("jambe", "C92C14")
        for k in (-1, 1):
            tube([(k * .11, 0, L + .16), (k * .15, -.02, .22), (k * .16, .05, .14)], .042, ml); n = len(CUR); shoe((k * .16, 0, 0), k * .3, ms, so, 1.0)
            for o in CUR[n:]:
                if o.modifiers: frozen(o)
    def sortie(s, f, shot):
        n = f - FIRST.get(s.id, 1); return .75 * max(0, 1 - n / 7) ** 2 - .10 * math.sin(min(1, n / 12) * math.pi) if 0 <= n < 13 else 0            # surgit d'un bond


def lisse(o, test):
    """creux des grains estompés sous la bouche"""
    mw = o.matrix_world; g = o.vertex_groups.new(name="b"); g.add([v.index for v in o.data.vertices if test(mw @ v.co)], 1, "REPLACE"); m = o.modifiers.new("s", "SMOOTH"); m.vertex_group = "b"; m.iterations = 30; m.factor = .6; frozen(o)


KINDS = dict(suspecte_fraise=Fraise, inspecteur_banane=Banane, temoin_tomate=Tomate)


# ---------------------------------------------------------------- décor
def decor():
    global LAMPE
    wl = M("mur", "2F6B78", .8, 0, 0); box((0, 2.2, 2), (12, .1, 7), wl, 0); ln = M("ligne", "CFE4E2", .8, 0, 0)
    def text(t, p, size, m, rot=(math.pi / 2, 0, 0), font="Anton.ttf"):
        c = bpy.data.curves.new("txt", "FONT"); c.body = t; c.size = size; c.extrude = .002; c.align_x = "CENTER"; c.font = bpy.data.fonts.load(str(HERE.parent / "assets/fonts" / font), check_existing=True); o = add(bpy.data.objects.new("txt", c), m); o.location = p; o.rotation_euler = rot; return o
    for i in range(9):
        z = .55 + .3 * i; box((0, 2.14, z), (12, .01, .016), ln, 0)
        for x in (-2.6, -1.25, 1.25, 2.6): text(str(100 + 10 * i), (x, 2.13, z + .03), .13, ln)
    tb = M("table", "7A5138", .32, .5, 0); box((0, -.55, .66), (4.4, 1.35, .09), tb, .03); box((0, -1.05, .30), (4.2, .06, .66), M("table2", "5A3A28", .5, .2, 0), .01); pa = M("feuille_p", "F3E8CC", .8, 0, 0)
    box((.10, -.98, .708), (.60, .40, .004), M("dossier", "D9A75B", .7, 0, 0), 0, (0, 0, -.18)); box((.12, -.99, .713), (.52, .34, .003), pa, 0, (0, 0, -.10)); text("DOSSIER N° 200", (.12, -.94, .717), .062, M("encre", "2B1B14", .8, 0, 0), (0, 0, -.10), "SpecialElite.ttf"); text("MENTEUSE", (.14, -1.10, .718), .12, M("tampon", "D7263D", .8, 0, 0), (0, 0, .05))
    mug = M("tasse", "EFEAE0", .2, .8); lathe([(0, 0), (.08, 0), (.09, .02), (.09, .17), (.085, .18)], mug, (.98, -.62, .705), thick=.012); tube([(1.07, -.62, .85), (1.13, -.62, .82), (1.12, -.62, .76), (1.07, -.62, .74)], .012, mug); lathe([(0, .15), (.083, .15)], M("cafe", "24120A", .1, .8), (.98, -.62, .705))
    LAMPE = bpy.data.objects.new("lampe", None); sc.collection.objects.link(LAMPE); LAMPE.location = (-.05, -.12, 5.2); n = len(CUR)
    lathe([(.0, .42), (.05, .42), (.06, .34), (.12, .31), (.38, .06), (.41, 0)], M("abat", "1F7F69", .3, .6, 0), (0, 0, -2.86), thick=.018); tube([(0, 0, -2.46), (0, 0, 1)], .012, M("fil", "111111")); ball((0, 0, -2.80), .09, M("ampoule", "FFD79A", .4, 0, 0, emit=14))
    sp = light("SPOT", (0, 0, -2.74), (0, 0, -5), 300, .06, "FFD09A", 128)
    for o in [*CUR[n:], sp]: o.parent = LAMPE
    world("0F2430", .75)                              # pas de brume : elle ternit les couleurs et trame les ombres
    light("AREA", (2.3, 1.5, 2.2), (.3, .3, 1.1), 120, .8, "4FC3FF"); light("AREA", (-2.3, 1.5, 1.9), (-.2, .3, 1.0), 95, .8, "FF6A45"); s = light("SPOT", (3.4, -1.8, 3.4), (.2, 2.2, 1.5), 420, .01, "9FD6FF", 46)
    for i in range(12): b = box((2.55, -.95, 2.05 + .13 * i), (1.6, .02, .065), M("store", "111111", .8, 0, 0), 0, (.0, 0, math.radians(-48))); b.visible_camera = False
    global CLE; CLE = light("AREA", (0, -3, 2), (0, 0, 1), 100, 1.2, "FFE2C4"); CUR.clear()


def objets():
    """Pièces à conviction : posées sur la table avec un chevalet numéroté."""
    out = {}
    for i, k in enumerate(dict.fromkeys(p["id"] for s in TL["shots"] for p in s.get("props") or [])):
        spec = next(p["spec"] for s in TL["shots"] for p in s.get("props") or [] if p["id"] == k); CUR.clear()
        with bpy.data.libraries.load(str(HERE.parent / spec["file"])) as (a, b): b.collections = [spec["collection"]]
        col = b.collections[0]; sc.collection.children.link(col); bpy.context.view_layer.update(); obs = [o for o in col.all_objects if o.data]; P = [o.matrix_world @ V(c) for o in obs for c in o.bound_box]; lo = V([min(p[j] for p in P) for j in range(3)]); hi = V([max(p[j] for p in P) for j in range(3)]); g = .46 / max(hi - lo)
        e = bpy.data.objects.new("piece", None); sc.collection.objects.link(e); mid = V(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
        for o in obs: w = o.matrix_world.copy(); o.parent = e; o.matrix_parent_inverse = Matrix(); o.matrix_basis = Matrix.Scale(g, 4) @ Matrix.Translation(-mid) @ w
        full = bool(col.get("plein")); tag = []
        if not full:
            y = M("chevalet", "FFC928", .5, .1, 0); q = box((.36, -.12, .80), (.16, .012, .19), y, .004, (-.22, 0, -.15)); c = bpy.data.curves.new("n", "FONT"); c.body = str(i + 1); c.size = .16; c.extrude = .002; c.align_x = "CENTER"; c.align_y = "CENTER"; c.font = bpy.data.fonts.load(str(HERE.parent / "assets/fonts/Anton.ttf"), check_existing=True); z = add(bpy.data.objects.new("n", c), M("noir", "15100C", .7, 0, 0)); z.parent = q; z.location = (0, -.010, 0); z.rotation_euler = (math.pi / 2, 0, 0); tag = [q, z]
        out[k] = dict(e=e, obs=obs + tag, h=(hi - lo).z * g, full=full, turn=col.get("tourne", .5), cadre=col.get("cadre", 1.7))
    CUR.clear(); return out


# ---------------------------------------------------------------- caméra
LENS, SENS = 50., 36.
def cadre(shot):
    cam = shot["camera"]; cs = [CAST[x] for x in cam["target"]]; st = cam["shot_type"]; el = dict(eye=.05, low=-.13, high=.30)[cam["angle"]]; side = dict(left=-1, right=1).get(cam.get("side"), 0)
    if len(cs) == 1:
        c = cs[0]; el = min(el, c.plonge); z = (c.ze * .55 + c.mz * .45) * c.sc + c.mark[2]; V_ = c.cu * dict(extreme_closeup=.70, closeup=1., medium=1.45, two_shot=1.8, wide=2.4)[st]; at = Vector((c.mark[0] + c.dx, c.mark[1] - c.depth * c.sc * .25, z)); az = math.radians(side * 16 or (13 if c.mark[0] < 0 else -13) * (1 if shot["index"] % 2 else .45)); drop = .055
    else:
        xs = [(c.mark[0] - (c.bw + .16) * c.sc, c.mark[0] + (c.bw + .14) * c.sc) for c in cs]; a, b = min(x for x, _ in xs), max(x for _, x in xs); V_ = max(2.45 if len(cs) < 3 else 3.2, (b - a) * 16 / 9 * (1.04 if len(cs) > 2 else .95)); at = Vector(((a + b) / 2 - (.05 if len(cs) > 2 else 0), .15, 1.30)); az = math.radians(side * 12 or (5 if shot["index"] % 2 else -5)); drop = .05
    return at, V_, az, el, drop


def vue(shot, f):
    """(position, cible, hauteur cadrée) ; les plans d'insert prennent la main."""
    for p in shot.get("props") or []:
        if p["start_frame"] <= f <= p["end_frame"]:
            d = OBJ[p["id"]]; u = (f - p["start_frame"]) / max(1, p["end_frame"] - p["start_frame"]); V_ = (.46 * d["cadre"] if d["full"] else 1.10) * (1.05 - .14 * u); at = Vector((.06 if not d["full"] else 0, -.55, .705 + d["h"] * .5 - (0 if d["full"] else .06))); az = math.radians(-14 + 12 * u); el = 0 if d["full"] else .24; D = V_ * LENS / SENS
            return at + Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))) * D, at, V_, (p, u)
    at, V_, az, el, drop = shot["_c"]; n = max(1, shot["end_frame"] - shot["start_frame"]); u = min(1, max(0, (f - shot["start_frame"]) / n)); e = u * u * (3 - 2 * u); mv = shot["camera"]["move"]; one = len(shot["camera"]["target"]) == 1
    V_ = V_ * dict(push_in=1.06 - .16 * e, pull_out=.92 + .15 * e).get(mv, 1.01 - .03 * u); az += dict(orbit_left=-.20, orbit_right=.20).get(mv, 0) * (e - .5) * 2
    if one and shot["camera"]["shot_type"] != "extreme_closeup" and n > 3.2 * FPS and u > .52: V_ *= .88
    k = f - shot["start_frame"]; V_ *= 1 + .10 * math.exp(-k / 2.2); t = f / FPS; w = 5 if mv == "shake" else 1; j = V_ * (.012 if mv == "shake" else .0035)          # arrivée nerveuse sur chaque plan
    jit = Vector((math.sin(t * 1.3 * w) + .5 * math.sin(t * 2.9 * w), 0, math.sin(t * 1.7 * w + 1) + .4 * math.sin(t * 3.7 * w))) * j; tg = at - Vector((0, 0, drop * V_)); D = V_ * LENS / SENS; pan = dict(pan_left=-.14, pan_right=.14).get(mv, 0) * (e - .5) * V_
    p = tg + Vector((math.sin(az) * math.cos(el) * D + pan, -math.cos(az) * math.cos(el) * D, math.sin(el) * D)) + jit; p.z = max(p.z, .82); return p, tg + jit * .5 + Vector((pan, 0, 0)), V_, None


# ---------------------------------------------------------------- montage de la scène
t0 = time.time(); CAST = {}                                    # personnages d'abord : la mesure de leur peau ne doit rencontrer aucun décor
for m in TL["cast"]: CAST[m["id"]] = KINDS[m["character"]](m, next(s for s in TL["shots"] if s["set"] == A.set)["set_spec"]["marks"][m["mark"]])
decor(); OBJ = objets(); FIRST = {}
for s in TL["shots"]:
    s["_c"] = cadre(s)
    for k in s.get("present") or list(CAST): FIRST.setdefault(k, s["start_frame"] if s["start_frame"] > 1 else -99)
for l in TL["lines"]:                                              # mots appuyés : sourcils levés
    l["_accents"] = [(l["start_frame"] + w["start"] * FPS - 1, l["start_frame"] + w["end"] * FPS + 2) for w in l["words"] if any(x.strip(".,!?…").lower() in " ".join(l.get("emphasis") or []).lower() for x in [w["text"]] if len(x) > 2)]
SHOT = {f: s for s in TL["shots"] for f in range(s["start_frame"], s["end_frame"] + 1)}; TALK = {f: l for l in TL["lines"] for f in range(l["start_frame"], l["end_frame"] + 1)}
VIEW = [vue(SHOT[f], f) for f in range(1, N + 1)]; camera((0, -5, 1), (0, 0, 1), LENS, 2.8); CAM = sc.camera
sc.render.engine = "BLENDER_EEVEE"; sc.eevee.taa_render_samples = max(8, A.samples * 8); sc.eevee.use_raytracing = False; sc.eevee.use_shadows = True; sc.eevee.shadow_ray_count = 2; sc.render.resolution_x, sc.render.resolution_y = TL["resolution"]; sc.render.resolution_percentage = min(100, A.percent); sc.render.fps = FPS
sc.view_settings.view_transform = "Khronos PBR Neutral"; sc.view_settings.exposure = .25; sc.render.use_persistent_data = True; im = sc.render.image_settings; im.file_format = "JPEG"; im.quality = 95; Path(A.out).mkdir(parents=True, exist_ok=True); log(f"scène prête en {time.time() - t0:.0f} s : {', '.join(CAST)}")


def poser(f, cut):
    s = SHOT[f]; here = s.get("present") or list(CAST); p, t, V_, ins = VIEW[f - 1]
    for k, c in CAST.items():
        on = k in here and not ins
        if on != getattr(c, "on", None): c.visible(on); c.on = on
        if k in here:
            c.pose(f, s, cut, TALK.get(f))
            if ins: c.visible(False)
    for k, d in OBJ.items():
        on = bool(ins and ins[0]["id"] == k)
        for o in d["obs"]: show(o, on)
        if on: d["e"].location = (0, -.55, .708); d["e"].rotation_euler = (0, 0, d["turn"] * (ins[1] - .5))
    a = .030 * math.sin(f / FPS * 1.25); LAMPE.rotation_euler = (a * .5, a, 0); q = (t - p).to_track_quat("-Z", "Y"); CAM.location = p; CAM.rotation_euler = q.to_euler(); d = (t - p).length; CAM.data.dof.focus_distance = d; CAM.data.dof.aperture_fstop = 2.2 if V_ > 1.9 else 3.2 if not ins else 6
    k = V_ / 1.8; CLE.location = t + q @ Vector((-1.1 * k, .85 * k, 2.0 * k)); CLE.rotation_euler = (t - CLE.location).to_track_quat("-Z", "Y").to_euler(); CLE.data.energy = 62 * k * k; CLE.data.size = 1.1 * k


todo = [int(x) for x in A.only.split(",")] if A.only else [f for f in SHOT if SHOT[f]["set"] == A.set]
todo = sorted(f for f in todo if A.only or not (Path(A.out) / f"{f:05d}.jpg").exists()); done_ = -9


def images():
    """Les ressorts ont besoin des images précédentes : on rejoue le plan depuis son début avant de reprendre au milieu."""
    global done_
    t1 = time.time()
    for i, f in enumerate(todo):
        s = SHOT[f]["start_frame"]; a = done_ + 1 if s <= done_ < f else s
        for g in range(a, f + 1): poser(g, g == s)
        done_ = f; sc.frame_current = f; tmp = Path(A.out) / f"_{f:05d}.jpg"; sc.render.filepath = str(tmp); bpy.ops.render.render(write_still=True); tmp.replace(Path(A.out) / f"{f:05d}.jpg")
        if i in (2, 10) or i % 100 == 99: log(f"{i + 1}/{len(todo)} images, {(time.time() - t1) / (i + 1):.2f} s/image")
        yield i, f
    log(f"fini : {len(todo)} images en {time.time() - t1:.0f} s")


def show_live():
    """Fenêtre Blender : la vue 3D devient un visualiseur de la dernière image. Fermer la fenêtre interrompt (reprise possible)."""
    bpy.context.preferences.view.show_splash = False; it = images(); shown = {}
    def step():
        try:
            i, f = next(it); win = bpy.context.window_manager.windows[0]; path = str(Path(A.out) / f"{f:05d}.jpg")
            if "img" not in shown:
                area = max(win.screen.areas, key=lambda a: a.width * a.height); area.type = "IMAGE_EDITOR"; shown.update(img=bpy.data.images.load(path), area=area); area.spaces.active.image = shown["img"]
            shown["img"].filepath = path; shown["img"].reload(); area = shown["area"]
            if i < 3:
                with bpy.context.temp_override(window=win, area=area, region=next(r for r in area.regions if r.type == "WINDOW")): bpy.ops.image.view_all(fit_view=True)
            area.header_text_set(f"Image {f} - {i + 1} sur {len(todo)}"); area.tag_redraw(); return .02
        except StopIteration: code = 0
        except Exception:
            import traceback; traceback.print_exc(); code = 1
        sys.stdout.flush(); sys.stderr.flush(); os._exit(code)
    bpy.app.timers.register(step, first_interval=1.0)


if A.save: bpy.ops.wm.save_as_mainfile(filepath=str(Path(A.save).resolve()))
if A.live: show_live()
else:
    for _ in images(): pass
