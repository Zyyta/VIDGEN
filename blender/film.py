"""Moteur « film » : anime les personnages Blender Studio dans un décor .blend d'après timeline.json, puis rend.

    blender -b --factory-startup --disable-autoexec DECOR.blend -P gpu_guard.py -P film.py -- --timeline t.json --out frames --set foret_jour
Ne rend que les plans tournés dans --set (un lancement par décor). Reprise : les images présentes sont sautées.
"""
import argparse, json, math, random, sys, time, wave
from pathlib import Path
import bpy, numpy as np
from bpy_extras import anim_utils
from mathutils import Euler, Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--timeline", required=True); ap.add_argument("--out", required=True); ap.add_argument("--set", required=True)
ap.add_argument("--only", help="images à rendre, ex. 10,50,90"); ap.add_argument("--samples", type=int, default=3)
ap.add_argument("--percent", type=int, default=125); ap.add_argument("--save")
A = ap.parse_args(sys.argv[sys.argv.index("--") + 1:]); A.out = str(Path(A.out).resolve())
TL = json.loads(Path(A.timeline).read_text(encoding="utf-8")); FPS = TL["fps"]; N = TL["total_frames"]; sc = bpy.context.scene
log = lambda *a: print("[film]", *a, flush=True)

# Poses du film, par personnage. « talk » : forme Rhubarb -> [(pose, poids)] ou ouverture de mâchoire synthétique.
F = lambda *p: list(p)
CH = {
 "rex": dict(file="rex/rex.blend", col="CH-rex", rig="RIG-rex", head=.46, eye=1.56, width=.80,
   base=F("fm_default", "mouth_default"),
   face=dict(neutral=F("fm_relaxed", "mouth_neutral"), happy=F("fm_content", "mouth_smile"), excited=F("fm_default", "mouth_smile2"), proud=F("fm_relaxed", "mouth_smile3"),
             surprised=F("fm_scared", "mouth_huh"), scared=F("fm_scared", "mouth_angry"), angry=F("fm_annoyed", "mouth_angry"), sad=F("fm_sad", "mouth_neutral"), sly=F("fm_suspicious", "mouth_smile")),
   talk=dict(A=[("phon_MM", 1)], B=[("phon_EE", .8)], C=[("phon_AA", .55), ("phon_EE", .35)], D=[("phon_AA", 1)], E=[("phon_OO", .9)], F=[("phon_UU", .9)], G=[("phon_FF", 1)], H=[("phon_LL", 1)]),
   closed="fm_closed_eyes"),
 "ellie": dict(file="ellie/ellie.blend", col="CH-ellie", rig="RIG-Ellie", head=.44, eye=1.16, width=.46,
   base=F("face_default"),
   face=dict(neutral=F("face_default"), happy=F("eyemask_content", "mouth_smileclosed"), excited=F("face_excited"), proud=F("eyemask_relaxed", "mouth_smileclosed2"), surprised=F("face_awe"),
             scared=F("face_scared"), angry=F("face_angry"), sad=F("eyemask_concerned"), sly=F("face_suspicious")),
   talk=dict(A=[("mouth_squeeze", .5)], B=[("mouth_Ee", .7)], C=[("mouth_Eh", 1)], D=[("Mouth_Aa", 1)], E=[("mouth_Oo", .9)], F=[("mouth_Uu", .9)], G=[("mouth_Ee", .35)], H=[("mouth_Eh", .7)]),
   closed="eyemask_closed"),
 "sprite": dict(file="sprite/sprite.blend", col="CH-sprite", rig="RIG-Sprite", head=.15, eye=.125, width=.16,
   base=F("Sprite_face_default", "Sprite_mouth_default"),
   face=dict(neutral=F("Sprite_mouth_content"), happy=F("Sprite_eyemask_happy", "Sprite_mouth_smile"), excited=F("Sprite_mouth_smile2"), proud=F("Sprite_mouth_smileclosed"), surprised=F("Sprite_eyemask_scared"),
             scared=F("Sprite_eyemask_scared", "Sprite_mouth_frownopen"), angry=F("Sprite_eyemask_angry", "Sprite_mouth_frownclosed"), sad=F("Sprite_mouth_frownclosed"), sly=F("Sprite_eyemask_evil", "Sprite_mouth_evilsmileclosed2"),
             evil=F("Sprite_eyemask_menacing", "Sprite_mouth_evilsmile")),
   talk=None, jaw=1.0, closed="Sprite_eyes_closed",
   pair={"": ("Sprite_mouth_default", "Sprite_mouth_smile2"), "happy": ("Sprite_mouth_smileclosed", "Sprite_mouth_smile"), "excited": ("Sprite_mouth_smileclosed", "Sprite_mouth_smile"), "proud": ("Sprite_mouth_smileclosed", "Sprite_mouth_smile2"),
         "evil": ("Sprite_mouth_evilclosed", "Sprite_mouth_evilsmile"), "sly": ("Sprite_mouth_evilclosed", "Sprite_mouth_evilsmile"), "angry": ("Sprite_mouth_frownclosed", "Sprite_mouth_frownopen"),
         "scared": ("Sprite_mouth_frownclosed", "Sprite_mouth_frownopen"), "sad": ("Sprite_mouth_frownclosed", "Sprite_mouth_frownopen")}),
 "elder": dict(file="elder-sprite/elder-sprite.blend", col="CH-elder_sprite", rig="RIG-elder_sprite", head=.20, eye=.185, width=.22,
   base=[], face=dict(angry=F("Elder_Sprite_Angry")), talk=None, jaw=1.0, closed=None),
 "phil": dict(file="phil/phil.blend", col="CH-phil", rig="RIG-Phil", head=.50, eye=1.40, width=.85,
   base=F("Phil_face_relaxed"),
   face=dict(happy=F("Phil_face_smile_closed"), excited=F("Phil_face_smile"), proud=F("Phil_face_yummy"), surprised=F("Phil_face_awe"), scared=F("Phil_face_awe"), sly=F("Phil_face_slurping")),
   talk=None, jaw=1.5, closed=None, pair={"happy": ("Phil_face_smile_closed", "Phil_face_smile"), "excited": ("Phil_face_smile_closed", "Phil_face_smile"), "proud": ("Phil_face_smile_closed", "Phil_face_smile")}),
 "snail": dict(file="forest-animals/forest_creatures/snail.blend", col="CH-snail", rig="RIG-snail", head=.19, eye=.15, width=.24, scale=2.3, hb="FK-Head1", lips=5.0,
   base=[], face={}, talk=None, jaw=1.0, closed=None),
}
OPEN = dict(A=0, B=.35, C=.6, D=1, E=.65, F=.3, G=.2, H=.5, X=0)              # part d'ouverture entre bouche fermée et ouverte
JAW = dict(A=0, B=.07, C=.15, D=.27, E=.17, F=.07, G=.04, H=.11)           # rotation de la mâchoire (rad)
MOUTHISH = ("lip", "mouth", "jaw", "teeth", "tongue", "gum", "cheek", "chin")
# Gestes : direction (dehors, devant, haut) du bras puis de l'avant-bras, main gauche / main droite (None = repos)
REST = ((.20, .02, -1), (.12, .30, -1))
G = dict(
  rest=(REST, REST), hips=(((.85, -.25, -.55), (-.42, .22, -.85)),) * 2, open=(((.38, .25, -.85), (.55, .75, .30)),) * 2,
  give=(REST, ((.35, .35, -.85), (.25, .95, .25))), point=(REST, ((.30, .75, -.45), (-.05, 1, -.02))), up=(REST, ((.40, .25, -.75), (.05, .25, 1))),
  think=(((.15, .35, -.9), (-.75, .65, .05)), ((.10, .50, -.8), (-.35, .35, 1))), fear=(((.15, .45, -.85), (-.25, .55, .9)),) * 2,
  shrug=(((.32, .05, -.95), (.75, .45, .35)),) * 2, fists=(((.45, .15, -.85), (.10, .85, .45)),) * 2, wave=(REST, ((.75, .05, .15), (.25, .1, 1))),
  down=(REST, ((.25, .55, -.75), (.05, .75, -.65))), big=(((.85, .15, .05), (.65, .2, .75)),) * 2, chest=(REST, ((.25, .25, -.95), (-.85, .55, .25))))
# Petits personnages : grosse tête posée sur les épaules -> les mains restent devant le torse ou sur les côtés, jamais sous le menton
G_TINY = {**G, "think": (((.25, .40, -.8), (-.55, .80, -.30)), ((.25, .45, -.8), (-.45, .85, -.22))), "up": (REST, ((.85, .25, -.10), (.60, .35, .75))),
          "fear": (((.80, .25, -.25), (.50, .45, .75)),) * 2, "wave": (REST, ((.95, .10, .05), (.55, .15, .9)))}
BY_EMOTION = dict(neutral=("give", "open", "down"), happy=("open", "give", "up"), excited=("big", "open", "up"), proud=("hips", "chest", "give"), surprised=("fear", "open"),
                  scared=("fear", "think"), angry=("fists", "point", "hips"), sad=("shrug", "down"), sly=("think", "up", "give"), evil=("up", "big", "think"))


def curves_of(action):
    for l in action.layers:
        for s in l.strips:
            for cb in s.channelbags: yield from cb.fcurves


def load_char(cid, kind):
    c = dict(CH[kind]); names = {x for p in [c["base"], *c["face"].values()] for x in p} | {x for v in (c["talk"] or {}).values() for x, _ in v} | ({c["closed"]} - {None}) | {x for v in c.get("pair", {}).values() for x in v}
    with bpy.data.libraries.load(str(ROOT / "assets/studio" / c["file"]), link=False) as (a, b):
        b.collections = [c["col"]]; b.actions = sorted(names & set(a.actions)); miss = names - set(a.actions)
    if miss: log(cid, "poses absentes", miss)
    col = bpy.data.collections[c["col"]]; sc.collection.children.link(col); rig = bpy.data.objects[c["rig"]]
    c.update(id=cid, rig=rig, col=col, rng=random.Random(cid + TL["video_id"]))
    c["pose"] = {n: {(k.data_path, k.array_index): k.evaluate(1) for k in curves_of(bpy.data.actions[n]) if not any(x in k.data_path for x in ("bbone", "parents_", "fk_hinge", "TGT-Eyes"))} for n in names if n in bpy.data.actions}
    bpy.context.view_layer.update(); c["geo"] = []
    for o in [x for x in col.all_objects if x]:
        if o.type not in ("MESH", "CURVE", "CURVES"): continue
        if o.name.startswith("WGT"): o.hide_render = True; continue
        hidden = o.hide_render
        if o.animation_data:
            for d in list(o.animation_data.drivers):
                if d.data_path in ("hide_render", "hide_viewport") or d.data_path.endswith(("render_levels", '"].levels')): o.animation_data.drivers.remove(d)
        o.hide_render = hidden
        fine = any(k in o.name for k in ("head", "body", "eye", "teeth", "cap", "hair.groom", "tongue"))
        for m in o.modifiers:
            if m.type == "SUBSURF": m.render_levels = min(m.render_levels, 1 if fine else 0); m.levels = m.render_levels
        if not hidden: c["geo"].append(o)
    for m in {m for o in c["geo"] for m in o.data.materials if m}:      # relief réel : 3 s par image pour un détail invisible
        if m.animation_data: [m.animation_data.drivers.remove(d) for d in list(m.animation_data.drivers) if "displacement" in d.data_path]
        if m.displacement_method == "BUMP" or not m.node_tree: continue
        m.displacement_method = "BUMP"
        for nd in m.node_tree.nodes:
            if nd.type == "OUTPUT_MATERIAL":
                for l in list(nd.inputs["Displacement"].links): m.node_tree.links.remove(l)
    c["hb"] = c.get("hb", "FK-Head"); c["arms"] = "FK-UpperArm.L" in rig.pose.bones; rig.scale = [c.get("scale", 1)] * 3
    for s in ("left", "right") if c["arms"] else ():
        rig.pose.bones["PRP-UpperArm." + s[0].upper()][f"ik_{s}_arm"] = 0.0
    if "PRP-Head" in rig.pose.bones: rig.pose.bones["PRP-Head"]["parents_MSTR-TGT-Eyes"] = 4      # cible du regard attachée à la tête
    hb, te = rig.pose.bones[c["hb"]], rig.pose.bones["MSTR-TGT-Eyes"]; old = hb.rotation_euler.copy(); p0 = te.matrix.translation.copy()
    hb.rotation_euler = (0, .6, 0); bpy.context.view_layer.update(); c["free_eyes"] = (te.matrix.translation - p0).length < .02 * abs(p0.y)
    hb.rotation_euler = old; bpy.context.view_layer.update(); log(cid, "cible du regard", "libre" if c["free_eyes"] else "liée à la tête")
    c["pivot"] = hb.bone.matrix_local.translation.copy(); c["tgt0"] = te.bone.matrix_local.translation.copy()
    c["rest"] = {b.name: b.bone.matrix_local.to_3x3() for b in rig.pose.bones if b.name.startswith(("FK-", "MSTR-"))}
    return c


def lookup(d, k): return d.get(k, 1.0 if k[0].endswith("scale") else 0.0)
def layer(c, names):
    out = {}
    for n in names: out.update(c["pose"].get(n, {}))
    return out


def write(rig, channels, interp="LINEAR"):
    """channels : {(chemin, indice): [(image, valeur)...]} -> courbes d'animation."""
    ad = rig.animation_data or rig.animation_data_create()
    if not ad.action:
        ad.action = bpy.data.actions.new("film_" + rig.name); ad.action_slot = ad.action.slots.new("OBJECT", rig.name)
    bag = anim_utils.action_ensure_channelbag_for_slot(ad.action, ad.action_slot)
    for (path, idx), keys in channels.items():
        ded = []
        for f, v in keys:                                      # supprime les clés redondantes
            if len(ded) > 1 and abs(ded[-1][1] - v) < 1e-6 and abs(ded[-2][1] - v) < 1e-6: ded[-1] = (f, v)
            else: ded.append((f, v))
        fc = bag.fcurves.find(path, index=idx) or bag.fcurves.new(path, index=idx)
        fc.keyframe_points.add(len(ded)); fc.keyframe_points.foreach_set("co", [x for k in ded for x in k])
        en = bpy.types.Keyframe.bl_rna.properties["interpolation"].enum_items[interp].value
        fc.keyframe_points.foreach_set("interpolation", [en] * len(ded)); fc.update()


def envelope(wav):
    with wave.open(str(ROOT / wav)) as w: x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float) / 32768; sr = w.getframerate()
    h = sr // FPS; n = max(1, len(x) // h); e = np.sqrt(np.mean(x[:n * h].reshape(n, h) ** 2, axis=1)) if len(x) >= h else np.zeros(1)
    return e / (np.percentile(e, 95) + 1e-6)


def face_tracks(c):
    """Visage : émotion par réplique (transition 4 images), bouche par son, clignements."""
    lines = [l for l in TL["lines"] if l["actor"] == c["id"]]; rng = c["rng"]; base = layer(c, c["base"])
    emo = [(1, "neutral")]
    for l in lines: emo.append((max(2, l["start_frame"] - 3), l["emotion"]))
    for s in TL["shots"]:                                       # réactions muettes imposées par le scénario
        for who, e in (s.get("react") or {}).items():
            if who == c["id"]: emo.append((s["start_frame"], e))
    emo.sort(key=lambda x: x[0]); full = lambda e: {**base, **layer(c, c["face"].get(e, []))}
    talks = {k: layer(c, [n for n, _ in v]) for k, v in (c["talk"] or {}).items()}
    J = {("pose.bones[\"Jaw\"].rotation_euler", 0): 1.0} if not c.get("lips") else {("pose.bones[\"MSTR-Lips\"].scale", 1): c["lips"], ("pose.bones[\"MSTR-Lips\"].scale", 2): c["lips"]}
    pairs = {e: [{k: v for k, v in c["pose"].get(n, {}).items() if any(m in k[0].lower() for m in MOUTHISH)} for n in p] for e, p in c.get("pair", {}).items()}
    def pair_of(e): return pairs.get(e) or pairs.get("")
    mouth = {k for P in pairs.values() for d in P for k in d} | {k for d in talks.values() for k in d} | set(J)
    keys = {k for _, e in emo for k in full(e)} | mouth; ch = {k: [] for k in keys}
    for i, (f, e) in enumerate(emo):
        P = full(e); prev = full(emo[i - 1][1]) if i else P; cut = any(s["start_frame"] == f for s in TL["shots"])
        for k in keys - mouth:
            if not cut: ch[k].append((f, lookup(prev, k)))
            ch[k].append((f if cut else f + 4, lookup(P, k)))
    at = lambda f: [e for g, e in emo if g <= max(1, f)][-1]
    mk = []                                                      # (image, valeurs de la bouche)
    def shape(v, e):
        P = full(e); closed = full("neutral")
        if pairs:
            cl, op = pair_of(e) or ({}, {}); w = OPEN[v]; out = {}
            for k in mouth: a = cl.get(k, lookup(P, k)); out[k] = a + (op.get(k, a) - a) * w
            for k, g in J.items(): out[k] = (out[k] + JAW.get(v, 0) * c["jaw"] * g * .75) if op else lookup(P, k) + JAW.get(v, 0) * c["jaw"] * g
            return out
        if v == "X": return {k: lookup(P, k) for k in mouth}
        if c["talk"]:
            out = {}
            for k in mouth:
                rest = lookup(base, k); w = sum(p for _, p in c["talk"][v]); val = rest + sum((lookup(c["pose"].get(n, {}), k) - rest) * p for n, p in c["talk"][v]) if w else rest
                out[k] = .82 * val + .18 * lookup(P, k)
            return out
        return {**{k: lookup(closed, k) for k in mouth}, **{k: (1 if c.get("lips") else 0) + JAW[v] * c["jaw"] * g for k, g in J.items()}}
    mk.append((1, shape("X", at(1))))
    for l in lines:
        mk.append((l["start_frame"] - 2, shape("X", at(l["start_frame"] - 2))))
        for q in l["mouth_cues"]:
            f0 = l["start_frame"] + round(q["start"] * FPS) - 1; mk.append((f0 + (1 if q["end"] - q["start"] > .07 else 0), shape(q["value"], l["emotion"])))
        mk.append((l["end_frame"] + 2, shape("X", l["emotion"])))
    last = -9
    for f, d in mk:
        f = max(f, last + 1, 1); last = f
        for k, v in d.items(): ch[k].append((f, v))
    if c["closed"]:                                              # clignements
        cl = c["pose"][c["closed"]]; lids = [k for k in cl if "Eyelid" in k[0] and k[0].startswith('pose.bones["ACT')]
        f = 20 + rng.randrange(30)
        while f < N - 6:
            for k in lids:
                v = lookup(full(at(f)), k); L = ch.setdefault(k, [(1, v)]); L[:] = [x for x in L if not f <= x[0] <= f + 5]
                L += [(f, v), (f + 2, lookup(cl, k)), (f + 3, lookup(cl, k)), (f + 5, lookup(full(at(f + 5)), k))]; L.sort()
            f += rng.randrange(int(1.6 * FPS), int(4.2 * FPS))
    write(c["rig"], {k: v for k, v in ch.items() if v})


class Spring:
    """Suit une cible avec inertie et léger dépassement : évite les mouvements de robot."""
    def __init__(s, x, freq=2.2, damp=.72): s.x = np.array(x, float); s.v = s.x * 0; s.w = 2 * math.pi * freq; s.z = damp
    def step(s, tgt):
        for _ in range(4): s.v += (s.w ** 2 * (np.array(tgt) - s.x) - 2 * s.z * s.w * s.v) / FPS / 4; s.x = s.x + s.v / FPS / 4
        return s.x


def place(shot, c):
    marks = shot["set_spec"]["marks"]; m = (shot.get("place") or {}).get(c["id"], c["mark"]); x, y, z, r = marks[m]
    if shot["camera"]["shot_type"] == "two_shot" and c["id"] not in (shot.get("place") or {}) and c["eye"] > .5: x *= .66; y += .22 if c["width"] > .6 else -.05
    if shot["camera"]["shot_type"] == "wide" and c["eye"] > .5: x *= .84
    return Vector((x, y, z)), math.radians(r)


def head_of(c, shot):
    p, _ = place(shot, c); return p + Vector((0, 0, c["eye"]))


def ground(x, y, z):
    ok, hit, *_ = sc.ray_cast(bpy.context.evaluated_depsgraph_get(), Vector((x, y, z + 1.2)), Vector((0, 0, -1))); return hit.z if ok else z


def present_of(shot, chars): return shot.get("present") or list(chars)


def body_tracks(c, chars):
    rig = c["rig"]; rng = c["rng"]; T = {}; env = np.zeros(N + 40); sp = [None] * (N + 2)
    lines = [l for l in TL["lines"] if l["actor"] == c["id"]]
    for l in TL["lines"]:
        for f in range(l["start_frame"], min(N, l["end_frame"]) + 1): sp[f] = l
    for l in lines:
        e = envelope(l["wav"]); env[l["start_frame"]:l["start_frame"] + len(e)] = e[:max(0, len(env) - l["start_frame"])]
    env = np.convolve(env, np.ones(3) / 3, "same"); ges = []
    for l in lines:                                             # un geste toutes les ~1,3 s de parole
        pool = [l["gesture"]] if l.get("gesture") else []; seq = pool + [g for g in BY_EMOTION[l["emotion"]] if g not in pool]; t = l["start_frame"] - 5; i = 0
        while t < l["end_frame"] - 8: ges.append((t, seq[i % len(seq)] if i < len(seq) else rng.choice(seq), bool(rng.random() < .5 and not pool))); i += 1; t += int(rng.uniform(1.1, 1.8) * FPS)
        ges.append((l["end_frame"] + int(.5 * FPS), "rest", False))
    for s in TL["shots"]:
        e = (s.get("react") or {}).get(c["id"])
        if e: ges.append((s["start_frame"] + 2, BY_EMOTION[e][0], False))
    ges.sort(key=lambda g: g[0]); GG = G if c["eye"] > .5 else G_TINY; flat = lambda g, m: [x for arm in (GG[g][::-1] if m else GG[g]) for v in arm for x in v]
    arms = Spring(flat("rest", 0), 2.0, .62); head = Spring([0, 0, 0], 2.4, .75); body = Spring([0, 0], 1.4, .8); eyes = Spring([0, 0], 7, 1)
    ph = rng.random() * 6; shot_i = -1; S = None
    def put(b, path, vals):
        for i, v in enumerate(vals): T.setdefault((f'pose.bones["{b}"].{path}', i), []).append((f, float(v)))
    for f in range(1, N + 1):
        while shot_i + 1 < len(TL["shots"]) and TL["shots"][shot_i + 1]["start_frame"] <= f: shot_i += 1
        new = S is not TL["shots"][shot_i]; S = TL["shots"][shot_i]; t = f / FPS
        if new: pos, rz = place(S, c); rot = Matrix.Rotation(rz, 3, "Z")
        g = [x for x in ges if x[0] <= f]; g = g[-1] if g else (0, "rest", False); tgt = np.array(flat(g[1], g[2])); on = sp[f] and sp[f]["actor"] == c["id"]
        tgt = tgt + np.array([.035 * math.sin(t * 1.9 + ph + i) for i in range(12)]) + (env[f] * .16 if on else 0) * np.array([0, 0, .5, 0, .3, 1] * 2)
        if S["camera"]["shot_type"] in ("two_shot", "wide"):                # le bras côté partenaire reste près du corps
            near = [chars[o] for o in present_of(S, chars) if o != c["id"] and chars[o]["eye"] > .5]
            if near and c["eye"] > .5:
                k0 = 0 if place(S, near[0])[0].x > pos.x else 6
                for k in (k0, k0 + 3): tgt[k] = min(tgt[k], .06)
        if g[1] == "wave": tgt[9] += .5 * math.sin(t * 11)
        L = sp[f]; look = None                                   # regard : l'interlocuteur, ou la caméra
        if L: look = (L.get("look") or (None if len(chars) > 1 else "camera")) if on else L["actor"]
        if look is None: look = next((l["actor"] for l in reversed(TL["lines"]) if l["start_frame"] <= f and l["actor"] != c["id"] and l["actor"] in chars), "camera")
        present = S.get("present") or list(chars)
        me = pos + Vector((0, 0, c["eye"])); goal = head_of(chars[look], S) if look in chars and look in present and look != c["id"] else cam_at(S, f)
        d = rot.inverted() @ (goal - me); yaw = math.atan2(d.x, -d.y); pitch = math.atan2(d.z, math.hypot(d.x, d.y))
        dc = rot.inverted() @ (cam_at(S, f) - me); cy = math.atan2(dc.x, -dc.y); tn = .72 if c["eye"] > .5 else .42; yaw = max(cy - tn, min(cy + tn, yaw))   # visage toujours lisible : trois quarts au plus
        yaw = max(-1.15, min(1.15, yaw)); pitch = max(-.75, min(.6, pitch)); hy, hp = yaw * .82, pitch * (.72 if c["eye"] > .5 else .42)
        if new: arms.x = np.array(tgt); arms.v *= 0; head.x = np.array([hp, hy, 0.]); head.v *= 0; eyes.x = np.array([yaw, pitch]); eyes.v *= 0
        a = arms.step(tgt); h = head.step([hp + (env[f] * .14 if on else .02 * math.sin(t * 1.1 + ph)), hy + .03 * math.sin(t * .8 + ph), (.06 * math.sin(t * 1.7 + ph) if on else .05 * math.sin(t * .6 + ph))])
        ey = eyes.step([yaw, pitch]); b = body.step([(.06 if on else .04) * math.sin(t * 1.15 + ph), env[f] * .07 if on else 0]); scale = c["eye"]
        for side, sgn, k in (("L", 1, 0), ("R", -1, 6)) if c["arms"] else ():
            qp = Quaternion()
            for bone, v in (("FK-UpperArm.", a[k:k + 3]), ("FK-Forearm.", a[k + 3:k + 6])):
                R0 = c["rest"][bone + side]; y0 = R0.col[1].normalized(); want = qp.inverted() @ Vector((sgn * v[0], -v[1], v[2])).normalized()
                q = y0.rotation_difference(want); put(bone + side, "rotation_euler", (R0.inverted() @ q.to_matrix() @ R0).to_euler("XYZ")); qp = qp @ q
        R0 = c["rest"][c["hb"]]; w = Euler((-h[0], h[2], h[1]), "YXZ").to_matrix(); put(c["hb"], "rotation_euler", (R0.inverted() @ w @ R0).to_euler("XYZ"))
        breathe = .006 * math.sin(t * 2.1 + ph)
        put("MSTR-Spine_Torso", "location", (b[0] * .35 * scale, 0, -abs(b[0]) * .05 * scale)) if "MSTR-Spine_Torso" in rig.pose.bones else None
        if "MSTR-Spine_Chest" in rig.pose.bones: put("MSTR-Spine_Chest", "rotation_euler", (b[1] + breathe * 3, h[1] * .18, b[0]))
        dist = c.setdefault("eyed", abs(c["tgt0"].y - (rig.pose.bones.get("DEF-Eye.L") or rig.pose.bones["ROOT-Eye.L"]).bone.matrix_local.translation.y)); R0 = c["rest"]["MSTR-TGT-Eyes"]
        lim = .20 if c["eye"] > .5 else .07; ex = max(-lim, min(lim, ey[0] - h[1])); ez = max(-.11, min(.11, ey[1] - h[0]))
        off = Vector((math.tan(ex) * dist, 0, math.tan(ez) * dist))
        if c["free_eyes"] and c["eye"] > .5: off = c["pivot"] + w @ (c["tgt0"] + off - c["pivot"]) - c["tgt0"]
        elif c["free_eyes"]: off = Vector((math.tan(max(-.25, min(.25, ey[0] * .62))) * dist, 0, math.tan(max(-.2, min(.2, ey[1] * .4))) * dist))   # iris piloté par la position de la cible
        put("MSTR-TGT-Eyes", "location", R0.inverted() @ off)
    write(rig, T)
    for s in TL["shots"]:
        p, r = place(s, c); rig.location = p; rig.rotation_euler = (0, 0, r); f = s["start_frame"]
        rig.keyframe_insert("location", frame=f); rig.keyframe_insert("rotation_euler", frame=f)
    for fc in curves_of(rig.animation_data.action):
        if fc.data_path in ("location", "rotation_euler"):
            for k in fc.keyframe_points: k.interpolation = "CONSTANT"


# --- caméra : cadrage calculé d'après la taille des têtes ; mouvement lent + léger flottement de caméra portée
LENS, SENS = 50.0, 36.0
def frame_of(shot):
    cam = shot["camera"]; cs = [CHARS[x] for x in cam["target"]]; st = cam["shot_type"]; H = [head_of(c, shot) for c in cs]
    if len(cs) == 1:
        c = cs[0]; V = c["head"] * dict(extreme_closeup=1.75, closeup=2.6, medium=4.2 if c["eye"] > .5 else 3.3, two_shot=5, wide=7)[st]; at = H[0].copy()
    else:
        xs = [(h.x - c["width"] * .62, h.x + c["width"] * .62) for h, c in zip(H, cs)]; W = max(b for _, b in xs) - min(a for a, _ in xs)
        top = max(h.z + c["head"] * .55 for h, c in zip(H, cs)); low = min(h.z - c["eye"] * (1 if st == "wide" else .35) for h, c in zip(H, cs))
        V = max(W * 1920 / 1080, (top - low) * (1.28 if st == "wide" else 1.1)); at = Vector(((max(b for _, b in xs) + min(a for a, _ in xs)) / 2, sum(h.y for h in H) / len(H), top - V * .20 if st != "wide" else top - V * .24))
        at.z = min(at.z, top)
    if st == "two_shot" and min(c["eye"] for c in cs) > .5: V = min(V, 2.3)          # coupé à la taille : visages lisibles
    tiny = [h for h, c in zip(H, cs) if c["eye"] < .5]
    if st == "wide" and tiny and len(cs) > 1:
        shot["lens"] = 25.0; t = tiny[0]; D = 1.32; return Vector((t.x * .6, t.y, t.z + .02)), D, math.radians(6 if shot["index"] % 2 else -6), .03, -.24, 1.0
    D = V * LENS / SENS; _, r = place(shot, cs[0]); az = r * .55 if len(cs) == 1 else 0
    az += math.radians(dict(left=-14, right=14).get(cam.get("side"), 0) or (9 if shot["index"] % 2 else -9) * (1 if len(cs) == 1 else .5))
    el = dict(eye=.02, low=-.16, high=.42)[cam["angle"]]
    off = dict(extreme_closeup=.07, closeup=.14, medium=.18).get(st, .12) if len(cs) == 1 else (.09 if st != "wide" else -.02)                      # yeux au tiers haut, sous-titres sur le buste
    return at, D, az, el, V * off, V


def cam_at(shot, f, aim=False):
    at, D, az, el, drop, V = shot.setdefault("_fr", frame_of(shot)); n = max(1, shot["end_frame"] - shot["start_frame"]); u = min(1, max(0, (f - shot["start_frame"]) / n)); mv = shot["camera"]["move"]
    e = u * u * (3 - 2 * u); D = D * dict(push_in=1.07 - .17 * e, pull_out=.92 + .16 * e).get(mv, 1.02 - .035 * u); az = az + dict(orbit_left=-.16, orbit_right=.16).get(mv, 0) * (e - .5) * 2
    if len(shot["camera"]["target"]) == 1 and n > 3.3 * FPS and u > .52:          # recadrage sec à mi-réplique : relance l'attention
        z = .78 if shot["camera"]["shot_type"] != "extreme_closeup" else .88; D *= z; drop *= z
    t = f / FPS; j = V * (.0045 if mv != "shake" else .014); w = 1 if mv != "shake" else 5
    jit = Vector((math.sin(t * 1.3 * w) + .5 * math.sin(t * 2.9 * w), 0, math.sin(t * 1.7 * w + 1) + .4 * math.sin(t * 3.7 * w))) * j
    tgt = at + Vector((0, 0, -drop)); pan = dict(pan_left=-.14, pan_right=.14).get(mv, 0) * (e - .5) * V
    p = tgt + Vector((math.sin(az) * math.cos(el) * D + pan, -math.cos(az) * math.cos(el) * D, math.sin(el) * D)) + jit
    p.z = max(p.z, .06 if V > .6 else tgt.z * .55 + .03); k = f - shot["start_frame"]
    if shot["transition"] == "whip" and k < 5: tgt = tgt + Vector((V * .9 * (1 - k / 5) ** 2, 0, 0))
    return (p, tgt + jit * .5 + Vector((pan, 0, 0)), V) if aim else p


def camera_track():
    cam = sc.camera; cam.rotation_mode = "QUATERNION"; cam.data.lens = LENS; cam.data.sensor_fit = "VERTICAL"; cam.data.sensor_height = SENS; loc = []; rot = []; foc = []; lens = []; last = None; si = -1
    for f in range(1, N + 1):
        while si + 1 < len(TL["shots"]) and TL["shots"][si + 1]["start_frame"] <= f: si += 1
        p, t, V = cam_at(TL["shots"][si], f, True); q = (t - p).to_track_quat("-Z", "Y")
        if last and q.dot(last) < 0: q.negate()
        last = q; loc.append(p); rot.append(q); foc.append(((t - p).length, V)); lens.append(TL["shots"][si].get("lens", LENS))
    ch = {("location", i): [(f + 1, p[i]) for f, p in enumerate(loc)] for i in range(3)} | {("rotation_quaternion", i): [(f + 1, q[i]) for f, q in enumerate(rot)] for i in range(4)}
    cam.animation_data_clear(); write(cam, ch, "CONSTANT"); cam.data.dof.use_dof = True
    sc["foc"] = 0
    def on(sc_, *_):                                            # mise au point et lumière de visage suivent le plan
        f = min(N, max(1, sc_.frame_current)) - 1; d, V = foc[f]; cam.data.lens = lens[f]; cam.data.dof.focus_distance = d; cam.data.dof.aperture_fstop = max(.9, min(4.5, 2.2 * .9 / max(V, .25))) if V > .6 else 5.6
        if lens[f] != LENS: cam.data.dof.aperture_fstop = 5.6; V = 3
        key = bpy.data.objects.get("face")
        if key:
            s = V / 1.6; tt = loc[f] + (rot[f] @ Vector((0, 0, -d))); r = rot[f]; key.location = tt + r @ Vector((-1.5 * s, 1.1 * s, 2.1 * s)); key.rotation_euler = (tt - key.location).to_track_quat("-Z", "Y").to_euler()
            key.data.energy = KEY * s * s; key.data.size = 1.6 * s
    bpy.app.handlers.frame_change_pre.append(on)


t0 = time.time(); CHARS = {}
for s in TL["shots"]:                                           # avant de charger les personnages ; pose les personnages sur le sol réel (souche, rocher…)
    for k, m in s["set_spec"]["marks"].items():
        if len(m) == 4 and m[2] == "sol": m[2] = round(ground(m[0], m[1], 0), 4)
for m in TL["cast"]: CHARS[m["id"]] = load_char(m["id"], m["character"]); CHARS[m["id"]]["mark"] = m["mark"]
KEY = bpy.data.objects["face"].data.energy if "face" in bpy.data.objects else 100
for c in CHARS.values(): face_tracks(c); body_tracks(c, CHARS)
camera_track(); log(f"scène prête en {time.time() - t0:.0f} s : {', '.join(CHARS)}")
for l in sc.objects:
    if l.type == "LIGHT": 
        l.data.use_shadow = l.data.type == "SUN" or l.name == "feu"         # l'ombre de la lumière d'appoint coûtait 25 % du temps
        l.data.shadow_maximum_resolution = .006
sc.eevee.taa_render_samples = A.samples; sc.eevee.use_raytracing = False; sc.eevee.volumetric_tile_size = "8"; sc.eevee.shadow_ray_count = 2
sc.render.resolution_percentage = A.percent; sc.render.fps = FPS; sc.render.use_persistent_data = True; sc.frame_start, sc.frame_end = 1, N
im = sc.render.image_settings; im.file_format = "JPEG"; im.quality = 95; Path(A.out).mkdir(parents=True, exist_ok=True)
if A.save: bpy.ops.wm.save_as_mainfile(filepath=str(Path(A.save).resolve()))
def stage(shot):
    """Visibilité et finesse par plan. Surtout pas d'images clés sur hide_render : Blender calculerait aussi les absents."""
    here = [c for c in CHARS.values() if c["id"] in (shot.get("present") or list(CHARS))]
    for c in CHARS.values():
        for o in c["geo"]: o.hide_render = o.hide_viewport = c not in here
    sc.render.use_simplify = True; sc.render.simplify_subdivision_render = 1 if len(here) == 1 and here[0]["eye"] < .5 else 0


todo = [int(x) for x in A.only.split(",")] if A.only else [f for s in TL["shots"] if s["set"] == A.set for f in range(s["start_frame"], s["end_frame"] + 1)]
todo = [f for f in todo if A.only or not (Path(A.out) / f"{f:05d}.jpg").exists()]; t0 = time.time()
cur = None
for i, f in enumerate(todo):
    sh = [s for s in TL["shots"] if s["start_frame"] <= f][-1]
    if sh is not cur: stage(sh); cur = sh
    sc.frame_set(f); tmp = Path(A.out) / f"_{f:05d}.jpg"; sc.render.filepath = str(tmp); bpy.ops.render.render(write_still=True); tmp.replace(Path(A.out) / f"{f:05d}.jpg")
    if i in (2, 10) or i % 100 == 99: log(f"{i + 1}/{len(todo)} images, {(time.time() - t0) / (i + 1):.2f} s/image")
log(f"fini : {len(todo)} images en {time.time() - t0:.0f} s")
