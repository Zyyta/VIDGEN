"""Objets à montrer à l'écran (plans d'insert), modélisés ici de zéro : aucun droit tiers.

    tools/blender/blender.exe -b --factory-startup -P blender/make_props.py -- [banane fraise ...]
Un fichier par objet dans assets/props/, avec une collection « PROP » posée sur z = 0, face vers -Y.
Propriétés lues par film.py : cadre (hauteur d'image / taille de l'objet), tourne (amplitude en radians).
"""
import math, random, sys
from pathlib import Path
import bpy, numpy as np
from mathutils import Euler, Matrix, Vector

OUT = Path(__file__).resolve().parent.parent / "assets" / "props"; OUT.mkdir(parents=True, exist_ok=True)
TAU = 2 * math.pi


def srgb(h): return (*[((int(h[i:i + 2], 16) / 255 + .055) / 1.055) ** 2.4 if int(h[i:i + 2], 16) > 10 else int(h[i:i + 2], 16) / 255 / 12.92 for i in (0, 2, 4)], 1)


def mat(name, ramp, axis="V", noise=0.0, scale=6.0, rough=.35, sss=.15, coat=0.0, spots=None, bump=0.0, bscale=40.0):
    """Couleur = dégradé le long de l'UV (axis U ou V), bord cassé par un bruit ; spots=(couleur, seuil, échelle) pour les taches."""
    m = bpy.data.materials.new(name); m.use_nodes = True; N, L = m.node_tree.nodes, m.node_tree.links; b = next(n for n in N if n.type == "BSDF_PRINCIPLED")
    uv = N.new("ShaderNodeUVMap"); sp = N.new("ShaderNodeSeparateXYZ"); L.new(uv.outputs[0], sp.inputs[0]); src = sp.outputs[1 if axis == "V" else 0]
    co = N.new("ShaderNodeTexCoord").outputs["Object"]
    if noise:
        n = N.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = scale; n.inputs["Detail"].default_value = 4; L.new(co, n.inputs["Vector"])
        s = N.new("ShaderNodeMath"); s.operation = "SUBTRACT"; s.inputs[1].default_value = .5; L.new(n.outputs[0], s.inputs[0])
        k = N.new("ShaderNodeMath"); k.operation = "MULTIPLY_ADD"; k.inputs[1].default_value = noise; L.new(s.outputs[0], k.inputs[0]); L.new(src, k.inputs[2]); src = k.outputs[0]
    r = N.new("ShaderNodeValToRGB"); e = r.color_ramp.elements
    while len(e) < len(ramp): e.new(.5)
    for el, (p, c) in zip(e, ramp): el.position = p; el.color = srgb(c)
    L.new(src, r.inputs[0]); out = r.outputs[0]
    if spots:
        c, th, sc = spots; n = N.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = sc; n.inputs["Detail"].default_value = 3; L.new(co, n.inputs["Vector"])
        q = N.new("ShaderNodeValToRGB"); q.color_ramp.elements[0].position = th; q.color_ramp.elements[1].position = th + .05; L.new(n.outputs[0], q.inputs[0])
        x = N.new("ShaderNodeMix"); x.data_type = "RGBA"; L.new(q.outputs[0], x.inputs[0]); L.new(out, x.inputs[6]); x.inputs[7].default_value = srgb(c); out = x.outputs[2]
    L.new(out, b.inputs["Base Color"]); b.inputs["Roughness"].default_value = rough
    b.inputs["Subsurface Weight"].default_value = sss; b.inputs["Subsurface Radius"].default_value = (1, .35, .2); b.inputs["Subsurface Scale"].default_value = .012
    b.inputs["Coat Weight"].default_value = coat; b.inputs["Coat Roughness"].default_value = .12
    if bump:
        n = N.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = bscale; L.new(co, n.inputs["Vector"])
        u = N.new("ShaderNodeBump"); u.inputs["Strength"].default_value = bump; u.inputs["Distance"].default_value = .01; L.new(n.outputs[0], u.inputs["Height"]); L.new(u.outputs[0], b.inputs["Normal"])
    return m


def grid(name, P, UV, m, wrap=True):
    """Maillage lisse depuis un tableau (nv, nu, 3) ; wrap : referme le tour."""
    nv, nu = P.shape[:2]; F = []; T = []
    for j in range(nv - 1):
        for i in range(nu if wrap else nu - 1):
            k = (i + 1) % nu; F.append((j * nu + i, j * nu + k, (j + 1) * nu + k, (j + 1) * nu + i))
            u0, u1 = UV[j, i, 0], UV[j, i + 1 if wrap and i + 1 == nu else k, 0] if not wrap or k else 1.0
            T += [(u0, UV[j, i, 1]), (u1, UV[j, k, 1]), (u1, UV[j + 1, k, 1]), (u0, UV[j + 1, i, 1])]
    me = bpy.data.meshes.new(name); me.from_pydata(P.reshape(-1, 3).tolist(), [], F); lay = me.uv_layers.new(name="UVMap"); lay.data.foreach_set("uv", [x for t in T for x in t])
    me.materials.append(m); me.polygons.foreach_set("use_smooth", [True] * len(me.polygons)); me.update()
    o = bpy.data.objects.new(name, me); COL.objects.link(o); return o


def uvs(nv, nu): u, v = np.meshgrid(np.arange(nu) / nu, np.linspace(0, 1, nv)); return np.stack([u, v], 2)


def tube(name, pts, rad, m, nu=24):
    """Tube de section ronde le long de pts."""
    pts = np.array(pts, float); T = np.gradient(pts, axis=0); T /= np.linalg.norm(T, axis=1)[:, None]; ref = np.array([0, 1, 0.]) if abs(T[0] @ [0, 1, 0]) < .8 else np.array([1., 0, 0])
    A = np.cross(T, ref); A /= np.linalg.norm(A, axis=1)[:, None]; B = np.cross(T, A); th = np.arange(nu) / nu * TAU; r = np.array(rad)[:, None, None]
    return grid(name, pts[:, None] + r * (np.cos(th)[None, :, None] * A[:, None] + np.sin(th)[None, :, None] * B[:, None]), uvs(len(pts), nu), m)


def leaf(name, m, length, width, bend, wav=.0, nv=16, nu=9):
    """Feuille pointue le long de +X, qui se courbe vers le bas (bend) ; pli central."""
    v = np.linspace(0, 1, nv)[:, None]; u = np.linspace(-1, 1, nu)[None]; w = width * np.sin(np.pi * np.clip(v, 0, 1) ** .65) ** .9 + .002
    a = bend * v; x = length * np.sin(a) / bend if abs(bend) > 1e-3 else length * v; z = -length * (1 - np.cos(a)) / bend if abs(bend) > 1e-3 else 0 * v
    P = np.stack([x + 0 * u, w * u, z + 0 * u + np.abs(u) * w * .35 + wav * np.sin(v * 9) * u ** 2], 2); o = grid(name, P, np.stack([(u + 1) / 2 + 0 * v, v + 0 * u], 2), m, wrap=False)
    s = o.modifiers.new("ep", "SOLIDIFY"); s.thickness = .006; return o


def revolve(prof, nu, lobes=0, amp=0.0, twist=0.0):
    """prof : (nv, 2) rayon, hauteur."""
    th = np.arange(nu) / nu * TAU; r = prof[:, 0:1] * (1 + amp * np.cos(lobes * th[None] + twist)); return np.stack([r * np.cos(th), r * np.sin(th), np.repeat(prof[:, 1:2], nu, 1)], 2)


def smooth(points, n):
    """Courbe de Catmull-Rom passant par les points."""
    p = np.array(points, float); p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]]); out = []
    for t in np.linspace(0, len(p) - 3 - 1e-9, n):
        i = int(t); f = t - i; a, b, c, d = p[i:i + 4]; out.append(.5 * ((2 * b) + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (3 * b - a - 3 * c + d) * f ** 3))
    return np.array(out)


def join(objs, name):
    for o in objs:
        for md in list(o.modifiers):
            with bpy.context.temp_override(object=o, active_object=o): bpy.ops.object.modifier_apply(modifier=md.name)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]; bpy.ops.object.join(); objs[0].name = name; return objs[0]


GREEN = [(0, "3E7A1E"), (.6, "5E9E2C"), (1, "8DBF45")]


def banane():
    skin = mat("peau", [(0, "5A4A1C"), (.035, "8DA03A"), (.12, "D3BE22"), (.22, "FFC20A"), (.86, "FFBE08"), (.93, "C9A22A"), (.965, "3A2A16")], noise=.05, scale=5, rough=.38, sss=.22, coat=.15, spots=("8A5A1C", .70, 16))
    for k, (rz, tilt, s) in enumerate([(-.52, .10, .95), (-.02, 0, 1.0), (.50, .08, .93)]):
        t = np.linspace(0, 1, 90); a = -1.05 + 2.0 * t; R = .55; pts = np.stack([R * np.sin(a), 0 * t, R * (1 - np.cos(a))], 1)
        prof = smooth([(.030, 0), (.027, 0), (.034, 0), (.085, 0), (.112, 0), (.120, 0), (.119, 0), (.108, 0), (.075, 0), (.030, 0), (.022, 0)], 90)[:, 0]; prof[-1] = .002
        T = np.stack([np.cos(a), 0 * a, np.sin(a)], 1); A = np.stack([-np.sin(a), 0 * a, np.cos(a)], 1); B = np.array([0, 1, 0.]); nu = 60; th = np.arange(nu) / nu * TAU
        sec = 1 + .055 * np.cos(5 * th) + .012 * np.cos(10 * th); P = pts[:, None] + (prof[:, None] * sec[None])[:, :, None] * (np.cos(th)[None, :, None] * A[:, None] + np.sin(th)[None, :, None] * B)
        o = grid(f"banane{k}", P, uvs(90, nu), skin); piv = Vector(pts[0]); o.matrix_world = Matrix.Translation(piv) @ Euler((0, tilt, rz)).to_matrix().to_4x4() @ Matrix.Scale(s, 4) @ Matrix.Translation(-piv)
    stem = mat("tige", [(0, "4A3A18"), (.5, "7F8A2E"), (1, "8DA03A")], rough=.6, sss=.05); p0 = Vector((.55 * math.sin(-1.05), 0, .55 * (1 - math.cos(-1.05))))
    tube("tige", smooth([p0 + Vector((-.045, 0, .10)), p0 + Vector((-.025, 0, .05)), p0 + Vector((.01, 0, -.005)), p0 + Vector((.05, 0, -.035))], 16), smooth([(.036, 0), (.036, 0), (.050, 0), (.030, 0)], 16)[:, 0], stem)
    return dict(cadre=1.6, tourne=.40, pose=(.85, -.12, .12))


def berry(nv, nu, seeds, dip, size_r):
    prof = smooth([(.001, 0), (.10, .015), (.24, .13), (.345, .33), (.395, .56), (.375, .74), (.27, .86), (.12, .885), (.001, .86)], nv); P = revolve(prof, nu, 3, .018)
    rows = 13; S = []; cs = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(prof, axis=0), axis=1))]); cs /= cs[-1]
    for j in range(rows):
        v = .05 + .76 * (j + .3) / rows; i = min(nv - 2, int(np.searchsorted(cs, v))); n = max(4, int(round(prof[i, 0] * seeds)))
        for q in range(n): S.append((i, (q + .5 * (j % 2) + RNG.uniform(-.10, .10)) / n))
    N = np.cross(np.roll(P, -1, 1) - np.roll(P, 1, 1), np.gradient(P, axis=0)); N /= np.linalg.norm(N, axis=2)[..., None] + 1e-9; Q = P.copy(); pts = []
    for i, u in S:
        k = int(u * nu) % nu; c = P[i, k]; d2 = ((P - c) ** 2).sum(2); w = np.exp(-d2 / (2 * size_r ** 2)) - .28 * np.exp(-d2 / (2 * (2.1 * size_r) ** 2)); Q -= N * (dip * w)[..., None]
        up = P[min(nv - 1, i + 1), k] - P[i - 1, k]; pts.append((c - N[i, k] * dip * .45, N[i, k], up / np.linalg.norm(up)))
    return Q, pts


def achenes(pts, m, s):
    v = np.linspace(0, 1, 9); prof = np.stack([np.sin(np.pi * v) ** .8 * (1.1 - .55 * v) * .5, v - .5], 1); prof[[0, -1], 0] = .001; B = revolve(prof, 10); F = []
    for i, (c, n, up) in enumerate(pts):
        side = np.cross(up, n); M = np.stack([side * s * .62, n * s * .42, up * s], 0); F.append(grid(f"g{i}", B @ M + c, uvs(9, 10), m))
    return join(F, "akenes")


RED = [(0, "D90F16"), (.55, "E3141A"), (.80, "EC2A20"), (.93, "F58A5A"), (1, "F7D9A8")]
def fraise():
    skin = mat("chair", RED, noise=.06, rough=.24, sss=.25, coat=.5); Q, pts = berry(260, 420, 62, .016, .0135); grid("fraise", Q, uvs(260, 420), skin)
    achenes(pts, mat("akene", [(0, "E9B949"), (1, "F6DA7C")], rough=.4, sss=.1), .036); g = mat("feuille", GREEN, noise=.15, rough=.5, sss=.2)
    for i in range(11):
        o = leaf(f"f{i}", g, RNG.uniform(.27, .34), RNG.uniform(.050, .066), RNG.uniform(.9, 1.9), .008); o.location = (0, 0, .885 + .006 * (i % 2)); o.rotation_euler = (RNG.uniform(-.15, .15), RNG.uniform(-.42, -.10), i / 11 * TAU + RNG.uniform(-.1, .1))
    tube("tige", smooth([(0, 0, .87), (.01, 0, .98), (.05, 0, 1.08), (.12, 0, 1.15)], 18), smooth([(.030, 0), (.021, 0), (.019, 0), (.024, 0)], 18)[:, 0], g)
    return dict(cadre=1.75, tourne=.55, pose=(.10, -.10, 0))


def fraise_zoom():
    """Peau de fraise en très gros plan : une calotte plus large que l'image, avec les vrais fruits (les akènes) bien en relief."""
    n = 340; x, z = np.meshgrid(np.linspace(-1, 1, n), np.linspace(-1, 1, n)); y = .42 * (x ** 2 + z ** 2) ** 1.05; P = np.stack([x, y, z], 2)
    N = np.cross(np.gradient(P, axis=1), np.gradient(P, axis=0)); N /= np.linalg.norm(N, axis=2)[..., None]; Q = P.copy(); pts = []; st = .30; rnd = RNG
    for j in range(-4, 5):
        for i in range(-4, 5):
            cx, cz = (i + .5 * (j % 2)) * st + rnd.uniform(-.03, .03), j * st * .86 + rnd.uniform(-.03, .03)
            if abs(cx) > .97 or abs(cz) > .97: continue
            a, b = int((cz + 1) / 2 * (n - 1)), int((cx + 1) / 2 * (n - 1)); c = P[a, b]; d2 = ((P - c) ** 2).sum(2)
            Q -= N * (.085 * np.exp(-d2 / (2 * .058 ** 2)) - .022 * np.exp(-d2 / (2 * .13 ** 2)))[..., None]; up = P[min(n - 1, a + 1), b] - P[max(0, a - 1), b]; pts.append((c - N[a, b] * .050, N[a, b], up / np.linalg.norm(up)))
    skin = mat("chair", [(0, "D20D14"), (1, "E8201C")], noise=.4, scale=2, rough=.32, sss=.3, coat=.3, bump=.12, bscale=22); grid("peau", Q, np.stack([(x + 1) / 2, (z + 1) / 2], 2), skin, wrap=False)
    achenes(pts, mat("akene", [(0, "D99A32"), (.5, "F0C257"), (1, "F8E08E")], rough=.35, sss=.15, coat=.3), .165)
    hair = mat("style", [(0, "E8B04A"), (1, "B5651D")], rough=.5, sss=.1)                        # le petit fil de chaque akène
    H = [tube(f"s{i}", smooth([c + n_ * .02 + u * .07, c + n_ * .07 + u * .10, c + n_ * .11 + u * .16], 10), np.linspace(.0075, .002, 10), hair, 8) for i, (c, n_, u) in enumerate(pts)]; join(H, "styles")
    return dict(cadre=.62, tourne=.16, pose=(0, 0, 0), plein=1)


def tomate():
    nv, nu = 160, 260; prof = smooth([(.001, .035), (.10, .022), (.27, .03), (.43, .15), (.50, .36), (.46, .58), (.32, .72), (.16, .725), (.06, .67), (.001, .655)], nv); th = np.arange(nu) / nu * TAU; P = revolve(prof, nu)
    top = np.clip((prof[:, 1] - .30) / .4, 0, 1)[:, None]; k = 1 - .055 * top * np.abs(np.sin(2.5 * th + .4))[None] ** 6 - .02 * top * np.abs(np.sin(4 * th))[None] ** 8 + .015 * np.cos(2 * th)[None]; P[..., 0] *= k; P[..., 1] *= k
    grid("tomate", P, uvs(nv, nu), mat("peau", [(0, "D8170E"), (.7, "E32412"), (.9, "EE4A1C"), (1, "E98A3A")], noise=.12, scale=2.5, rough=.16, sss=.2, coat=.8)); g = mat("feuille", GREEN, noise=.2, rough=.55, sss=.15)
    for i in range(6):
        o = leaf(f"f{i}", g, RNG.uniform(.38, .47), .052, RNG.uniform(.7, 1.1), .014); o.location = (0, 0, .715); o.rotation_euler = (RNG.uniform(-.2, .2), RNG.uniform(-.55, -.38), i / 6 * TAU + RNG.uniform(-.15, .15))
    tube("tige", smooth([(0, 0, .66), (0, 0, .74), (.02, 0, .82), (.08, .01, .89)], 16), smooth([(.034, 0), (.024, 0), (.024, 0), (.034, 0)], 16)[:, 0], g)
    return dict(cadre=1.75, tourne=.5, pose=(.16, 0, 0))


def pasteque():
    nv, nu = 120, 220; v = np.linspace(0, 1, nv); prof = np.stack([.42 * np.sin(np.pi * v) ** .92 + .0005, .43 - .43 * np.cos(np.pi * v)], 1); P = revolve(prof, nu, 10, .008)
    m = bpy.data.materials.new("ecorce"); m.use_nodes = True; N, L = m.node_tree.nodes, m.node_tree.links; b = next(n for n in N if n.type == "BSDF_PRINCIPLED")       # rayures : onde le long du tour, bords déchiquetés
    uv = N.new("ShaderNodeUVMap"); sp = N.new("ShaderNodeSeparateXYZ"); L.new(uv.outputs[0], sp.inputs[0]); no = N.new("ShaderNodeTexNoise"); no.inputs["Scale"].default_value = 7; no.inputs["Detail"].default_value = 5; L.new(N.new("ShaderNodeTexCoord").outputs["Object"], no.inputs["Vector"])
    a = N.new("ShaderNodeMath"); a.operation = "MULTIPLY_ADD"; a.inputs[1].default_value = .055; L.new(no.outputs[0], a.inputs[0]); L.new(sp.outputs[0], a.inputs[2]); w = N.new("ShaderNodeMath"); w.operation = "MULTIPLY"; w.inputs[1].default_value = TAU * 10; L.new(a.outputs[0], w.inputs[0])
    s = N.new("ShaderNodeMath"); s.operation = "SINE"; L.new(w.outputs[0], s.inputs[0]); h = N.new("ShaderNodeMath"); h.operation = "MULTIPLY_ADD"; h.inputs[1].default_value = .5; h.inputs[2].default_value = .5; L.new(s.outputs[0], h.inputs[0])
    r = N.new("ShaderNodeValToRGB"); e = r.color_ramp.elements; e.new(.5); e.new(.62)
    for el, (p, c) in zip(e, [(0, "8FC24A"), (.42, "76AE3C"), (.60, "23602A"), (1, "143F1D")]): el.position = p; el.color = srgb(c)
    L.new(h.outputs[0], r.inputs[0]); L.new(r.outputs[0], b.inputs["Base Color"]); b.inputs["Roughness"].default_value = .28; b.inputs["Coat Weight"].default_value = .4
    o = grid("pasteque", P, uvs(nv, nu), m); o.matrix_world = Matrix.Translation((.10, .34, .42)) @ Euler((0, math.pi / 2 - .12, .25)).to_matrix().to_4x4() @ Matrix.Translation((0, 0, -.43))
    # tranche en demi-lune : deux faces (dégradé du centre à l'écorce) + écorce
    R, T = .46, .15; ri = np.linspace(0, 1, 40); an = np.linspace(math.pi, TAU, 90); flesh = mat("chair", [(0, "F0243A"), (.70, "F23A46"), (.82, "F77F78"), (.89, "F3EFC4"), (.945, "BFDC8A"), (.975, "2E6B2C"), (1, "1D4F22")], axis="V", noise=.03, scale=9, rough=.42, sss=.35, coat=.15, bump=.25, bscale=60)
    parts = []
    for sg in (-1, 1):
        rr, aa = np.meshgrid(ri, an, indexing="ij"); bev = np.clip((rr - .95) / .05, 0, 1) ** 2 * .35; P = np.stack([rr * R * np.cos(aa), sg * T / 2 * (1 - bev), rr * R * np.sin(aa)], 2); P = P if sg < 0 else P[:, ::-1]
        parts.append(grid(f"face{sg}", P, np.stack([aa * 0, rr], 2), flesh, wrap=False))
    th = np.linspace(-1, 1, 12); tt, aa = np.meshgrid(th, an, indexing="ij"); P = np.stack([(R + .012 * (1 - tt ** 2)) * np.cos(aa), tt * T / 2 * .65, (R + .012 * (1 - tt ** 2)) * np.sin(aa)], 2); parts.append(grid("croute", P, np.stack([aa * 0, 0 * aa + .995], 2), flesh, wrap=False))
    xx, yy = np.meshgrid(np.linspace(-R, R, 80), np.linspace(-T / 2, T / 2, 8), indexing="ij"); parts.append(grid("dessus", np.stack([xx, yy, 0 * xx], 2), np.stack([0 * xx, np.abs(xx) / R], 2), flesh, wrap=False))
    pep = mat("pepin", [(0, "1A0F0A"), (1, "2C1810")], rough=.2, sss=0, coat=.6); pts = []
    for sg in (-1, 1):
        for rad, n in ((.62, 9), (.40, 5)):
            for q in range(n): a_ = math.pi + (q + .5) / n * math.pi + RNG.uniform(-.05, .05); d = np.array([math.cos(a_), 0, math.sin(a_)]); pts.append((d * rad * R + np.array([0, sg * T / 2, 0]), np.array([0, sg, 0.]), d))
    parts.append(achenes(pts, pep, .052)); X = Matrix.Translation((-.16, -.32, .475)) @ Euler((-.16, .10, -.30)).to_matrix().to_4x4()
    for o in parts: o.matrix_world = X @ o.matrix_world
    return dict(cadre=1.7, tourne=.30, pose=(0, 0, 0))


ALL = dict(banane=banane, fraise=fraise, fraise_zoom=fraise_zoom, tomate=tomate, pasteque=pasteque)
for name in (sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []) or ALL:
    bpy.ops.wm.read_factory_settings(use_empty=True); RNG = random.Random(name); COL = bpy.data.collections.new("PROP"); bpy.context.scene.collection.children.link(COL)
    info = ALL[name](); bpy.context.view_layer.update(); root = bpy.data.objects.new("PROP_racine", None); COL.objects.link(root)
    M = Euler(info.pop("pose")).to_matrix().to_4x4()
    for o in list(COL.objects):
        if o is not root: o.matrix_world = M @ o.matrix_world
    bpy.context.view_layer.update(); B = np.array([o.matrix_world @ v.co for o in COL.objects if o.type == "MESH" for v in o.data.vertices]); lo, hi = B.min(0), B.max(0); T = Matrix.Translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]))
    for o in COL.objects:
        if o is not root: o.matrix_world = T @ o.matrix_world; o.parent = root
    for k, v in info.items(): COL[k] = v
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / f"{name}.blend"), compress=True); print("[props]", name, (hi - lo).round(2), sum(len(o.data.polygons) for o in COL.objects if o.type == "MESH"), "faces", flush=True)
