"""Construit la scène 3D cartoon à partir de timeline.json puis rend la séquence PNG.

Exécuté DANS Blender 5.2 LTS (Python embarqué : stdlib + bpy/bmesh/mathutils uniquement) :

    tools/blender/blender.exe -b --factory-startup --python-exit-code 1 -P blender/build_scene.py -- \
        --timeline <abs json> --out <abs frames dir> [--preview] [--frames START END] \
        [--save-blend <abs .blend>] [--no-render] [--root <racine projet>]

Conventions (voir CONTRACTS.md) :
  - images 1-based, t2f(t) = round(t * fps) + 1 ; mouth_cues relatifs au début de la réplique ;
  - repère : sol z=0, la caméra regarde vers +Y, les personnages regardent vers -Y ;
  - couleurs du timeline (set.background, spec.color) = valeurs d'affichage sRGB (0-1),
    converties en linéaire pour Blender (la vue "Standard" les restitue telles quelles).

Sorties : <out>/####.png (RGB), use_overwrite=False + use_placeholder=True (reprise possible :
supprimer le dossier pour forcer un nouveau rendu).
"""

import argparse
import json
import math
import os
import random
import sys
import time
import zlib

import bmesh
import bpy
from mathutils import Vector

try:  # la console Windows peut ne pas être en UTF-8 : jamais d'exception d'encodage sur print
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass


def log(msg):
    print("[build_scene] " + str(msg), flush=True)


# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

MARKS = {"left": (-0.9, 0.0), "center": (0.0, 0.0), "right": (0.9, 0.0), "front": (0.0, -0.8),
         "back": (0.0, 1.3)}
MOUTH_ORDER = "ABCDEFGHX"                      # ordre des cellules de l'atlas 3x3
# atlas 3x3 ; même ordre que EYES dans tools/make_face_atlas.py
EYE_CELLS = {"open": 0, "half": 1, "closed": 2, "surprised": 3, "happy": 4,
             "angry": 5, "sad": 6, "proud": 7, "excited": 8}
EYES_N = 3
LOOK_DEG = 28.0        # rotation du corps vers l'interlocuteur (look_at)
WHIP_FRAMES = 5        # durée du balayage de caméra d'une transition "whip"
FACE_Z = 0.64          # centre du visage (fraction de la hauteur) utilisé pour le cadrage
EYES_Z, MOUTH_Z = 0.72, 0.555
LENS_MM, SENSOR_MM = 50.0, 36.0               # focale ~50 mm, capteur 36 mm sur la verticale
FACE_TOP_FRAC = 0.36   # visage placé à 36 % depuis le haut (sous-titres vers 55-65 %)
KNOWN_ANIMS = {"drop", "surprised", "celebrate", "wave", "point", "idle", "talk", "jump", "nod"}


def t2f(t, fps):
    """Temps (s) -> image 1-based. Identique à vidpipe.timeline.t2f."""
    return int(round(t * fps)) + 1


def srgb_to_lin(c):
    c = max(0.0, min(1.0, float(c)))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_rgb(rgb, k=1.0):
    return tuple(srgb_to_lin(v) * k for v in rgb[:3])


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(prog="build_scene.py")
    ap.add_argument("--timeline", required=True, help="chemin absolu de timeline.json")
    ap.add_argument("--out", required=True, help="dossier absolu des images")
    ap.add_argument("--preview", action="store_true", help="Workbench 540x960")
    ap.add_argument("--frames", nargs=2, type=int, metavar=("START", "END"))
    ap.add_argument("--save-blend", default=None, help="sauvegarde la scène construite (.blend)")
    ap.add_argument("--no-render", action="store_true", help="construit sans rendre (débogage)")
    ap.add_argument("--live", action="store_true", help="rendu dans une fenêtre visible (lancer sans -b)")
    ap.add_argument("--root", default=None, help="racine du projet (défaut : parent de blender/)")
    args = ap.parse_args(argv)
    if args.root is None:
        here = globals().get("__file__")
        if here:
            args.root = os.path.dirname(os.path.dirname(os.path.abspath(here)))
        else:
            args.root = os.path.dirname(os.path.dirname(os.path.abspath(args.timeline)))
    return args


def project_path(root, rel):
    if rel is None:
        return None
    return rel if os.path.isabs(rel) else os.path.join(root, rel)


# ---------------------------------------------------------------------------
# Outils de nœuds / objets
# ---------------------------------------------------------------------------

def link(nt, a, b):
    nt.links.new(a, b)


def mix_node(nt, blend="MIX"):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = blend
    return n, n.inputs[0], n.inputs[6], n.inputs[7], n.outputs[2]   # fac, A, B, result


def new_empty(name, loc=(0, 0, 0), parent=None, size=0.2):
    o = bpy.data.objects.new(name, None)
    o.empty_display_size = size
    o.location = loc
    bpy.context.scene.collection.objects.link(o)
    if parent is not None:
        o.parent = parent
    return o


def new_mesh_object(name, bm, parent=None, smooth=True):
    me = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.shade_smooth()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    if parent is not None:
        o.parent = parent
    return o


def look_rotation(src, dst, prev=None):
    d = Vector(dst) - Vector(src)
    q = d.to_track_quat("-Z", "Y")
    return q.to_euler("XYZ", prev) if prev is not None else q.to_euler("XYZ")


def set_interp(kind):
    # Préférence d'interpolation des nouvelles clés. ATTENTION : vérifié en 5.2.5 (-b), elle
    # n'est PAS appliquée par keyframe_insert() depuis Python -> voir force_interpolation().
    bpy.context.preferences.edit.keyframe_new_interpolation_type = kind


def force_interpolation(idd, kind):
    """Impose l'interpolation de toutes les clés d'un ID animé (objet, node tree…).
    API 5.x : actions à slots -> channelbag (bpy_extras.anim_utils) ; repli sur action.fcurves."""
    ad = getattr(idd, "animation_data", None)
    if ad is None or ad.action is None:
        return 0
    try:
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
        fcurves = list(cb.fcurves) if cb is not None else []
    except Exception:
        fcurves = list(getattr(ad.action, "fcurves", []))
    n = 0
    for fc in fcurves:
        for k in fc.keyframe_points:
            k.interpolation = kind
            n += 1
        fc.update()
    return n


# ---------------------------------------------------------------------------
# Scène, rendu, monde
# ---------------------------------------------------------------------------

def reset_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for d in list(coll):
            if d.users == 0:
                coll.remove(d)


def setup_render(scene, tl, args):
    fps = int(tl.get("fps", 30))
    scene.render.fps = fps
    scene.render.fps_base = 1.0
    res = tl.get("resolution", [1080, 1920])
    if args.preview:
        scene.render.engine = "BLENDER_WORKBENCH"
        rx, ry = int(res[0]) // 2, int(res[1]) // 2
        sh = scene.display.shading
        sh.light = "STUDIO"
        sh.color_type = "TEXTURE"            # textures (atlas) + couleur matériau ailleurs
        sh.show_shadows = False           # les ombres Workbench (stencil) zèbrent les patchs du visage
        sh.shadow_intensity = 0.35
        sh.show_cavity = False
        sh.show_specular_highlight = False
        scene.display.light_direction = Vector((-0.45, -0.75, 0.6)).normalized()
        scene.display.render_aa = "8"
    else:
        engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
        eng = "BLENDER_EEVEE" if "BLENDER_EEVEE" in engines else (
            "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else engines[0])
        scene.render.engine = eng
        rx, ry = int(res[0]), int(res[1])
        ee = scene.eevee
        ee.taa_render_samples = 16
        ee.use_raytracing = False
        ee.use_shadows = True
        ee.use_fast_gi = False
    scene.render.resolution_x, scene.render.resolution_y = rx, ry
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    img = scene.render.image_settings
    img.file_format = "PNG"
    img.color_mode = "RGB"
    img.color_depth = "8"
    img.compression = 15
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    scene.render.filepath = out.replace("\\", "/") + "/####"
    scene.render.use_overwrite = False
    scene.render.use_placeholder = True
    scene.render.use_file_extension = True
    total = int(tl.get("total_frames") or t2f(float(tl.get("duration", 1.0)), fps) - 1)
    scene.frame_start, scene.frame_end = 1, max(1, total)
    if args.frames:
        scene.frame_start, scene.frame_end = int(args.frames[0]), int(args.frames[1])
    log(f"moteur={scene.render.engine} {rx}x{ry} fps={fps} images {scene.frame_start}-{scene.frame_end}")
    return fps, total


def setup_world(scene, bg_lin):
    w = bpy.data.worlds.new("World")
    scene.world = w
    w.color = bg_lin                       # utilisé par Workbench
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    lp = nt.nodes.new("ShaderNodeLightPath")
    cam_bg = nt.nodes.new("ShaderNodeBackground")
    cam_bg.inputs["Color"].default_value = (*bg_lin, 1)
    cam_bg.inputs["Strength"].default_value = 1.0
    amb = nt.nodes.new("ShaderNodeBackground")    # éclairage ambiant doux, même teinte
    amb.inputs["Color"].default_value = (*bg_lin, 1)
    amb.inputs["Strength"].default_value = 0.35
    mix = nt.nodes.new("ShaderNodeMixShader")
    link(nt, lp.outputs["Is Camera Ray"], mix.inputs[0])
    link(nt, amb.outputs[0], mix.inputs[1])
    link(nt, cam_bg.outputs[0], mix.inputs[2])
    link(nt, mix.outputs[0], out.inputs["Surface"])
    return cam_bg.inputs["Color"], amb.inputs["Color"]


# ---------------------------------------------------------------------------
# Matériaux
# ---------------------------------------------------------------------------

LUM_SCALE = 0.5   # l'éclairage (key 3.2 + ambiance) dépasse 1 : on ramène dans [0,1] pour la rampe


def lum_scaled(nt, s2r):
    """Luminance de Shader to RGB x LUM_SCALE (ColorRamp borne son entrée à [0,1]).
    Mesures (5.2, éclairage par défaut) : face éclairée ~1.5-1.75, terminateur ~0.6-0.9."""
    bw = nt.nodes.new("ShaderNodeRGBToBW")
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = LUM_SCALE
    link(nt, s2r.outputs["Color"], bw.inputs[0])
    link(nt, bw.outputs[0], mul.inputs[0])
    return mul.outputs[0]


def toon_material(name, color_lin, rim_color=(0.75, 0.9, 1.0), rim=0.35, steps=(0.62, 0.84, 1.0),
                  thresholds=(0.28, 0.55)):
    """Toon Eevee : Diffuse -> Shader to RGB -> ColorRamp constant (3 paliers) x couleur + liseré.
    diffuse_color sert à Workbench."""
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color_lin, 1.0)
    m.roughness = 1.0
    m.metallic = 0.0
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    dif = nt.nodes.new("ShaderNodeBsdfDiffuse")
    dif.inputs["Color"].default_value = (1, 1, 1, 1)
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "CONSTANT"
    cr.elements[0].position = 0.0
    cr.elements[0].color = (steps[0],) * 3 + (1,)
    cr.elements[1].position = thresholds[0]
    cr.elements[1].color = (steps[1],) * 3 + (1,)
    e = cr.elements.new(thresholds[1])
    e.color = (steps[2],) * 3 + (1,)
    _, fac, a, b, res = mix_node(nt, "MULTIPLY")
    fac.default_value = 1.0
    b.default_value = (*color_lin, 1)
    link(nt, dif.outputs[0], s2r.inputs[0])
    link(nt, lum_scaled(nt, s2r), ramp.inputs["Fac"])
    link(nt, ramp.outputs["Color"], a)
    # liseré (rim) cartoon : Layer Weight "Facing" seuillé
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.3
    rr = nt.nodes.new("ShaderNodeValToRGB")
    rr.color_ramp.interpolation = "CONSTANT"
    rr.color_ramp.elements[0].color = (0, 0, 0, 1)
    rr.color_ramp.elements[1].position = 0.80
    rr.color_ramp.elements[1].color = (rim, rim, rim, 1)
    link(nt, lw.outputs["Facing"], rr.inputs["Fac"])
    _, fac2, a2, b2, res2 = mix_node(nt, "MIX")
    link(nt, rr.outputs["Color"], fac2)
    link(nt, res, a2)
    rim_lin = tuple(min(1.0, 0.5 * c + 0.5 * rc) for c, rc in zip(color_lin, rim_color))
    b2.default_value = (*rim_lin, 1)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 1.0
    link(nt, res2, em.inputs["Color"])
    link(nt, em.outputs[0], out.inputs["Surface"])
    return m


def floor_material(name, color_lin, shadow=0.82, threshold=0.30):
    """Cyclorama : teinte unie, les ombres portées l'assombrissent (bord doux)."""
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color_lin, 1.0)
    m.roughness = 1.0
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    dif = nt.nodes.new("ShaderNodeBsdfDiffuse")
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "LINEAR"
    cr.elements[0].position = threshold - 0.04
    cr.elements[0].color = (shadow,) * 3 + (1,)
    cr.elements[1].position = threshold + 0.04
    cr.elements[1].color = (1, 1, 1, 1)
    _, fac, a, b, res = mix_node(nt, "MULTIPLY")
    fac.default_value = 1.0
    b.default_value = (*color_lin, 1)
    em = nt.nodes.new("ShaderNodeEmission")
    link(nt, dif.outputs[0], s2r.inputs[0])
    link(nt, lum_scaled(nt, s2r), ramp.inputs["Fac"])
    link(nt, ramp.outputs["Color"], a)
    link(nt, res, em.inputs["Color"])
    link(nt, em.outputs[0], out.inputs["Surface"])
    return m, b


def atlas_material(name, image, n, preview):
    """Matériau émissif à transparence alpha : UV -> Mapping (POINT, échelle 1/n) -> Image.
    En final, la cellule est choisie en animant Mapping.Location.
    En aperçu (Workbench ignore Mapping), Mapping reste neutre et les UV du maillage sont déjà
    réduits à une cellule, décalés par un modificateur UVWarp animé."""
    m = bpy.data.materials.new(name)
    m.diffuse_color = (1, 1, 1, 1)
    m.surface_render_method = "BLENDED"       # Eevee 5.x : transparence mélangée (pas de bruit)
    m.use_transparency_overlap = False
    m.use_backface_culling = True
    try:
        m.use_transparent_shadow = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.name = "Mapping"
    mp.vector_type = "POINT"
    s = 1.0 if preview else 1.0 / n
    mp.inputs["Scale"].default_value = (s, s, 1.0)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.interpolation = "Linear"            # plus net que Closest à cette échelle (≈1:1)
    tex.extension = "EXTEND"
    em = nt.nodes.new("ShaderNodeEmission")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    link(nt, tc.outputs["UV"], mp.inputs["Vector"])
    link(nt, mp.outputs["Vector"], tex.inputs["Vector"])
    link(nt, tex.outputs["Color"], em.inputs["Color"])
    link(nt, tex.outputs["Alpha"], mix.inputs["Fac"])
    link(nt, tr.outputs[0], mix.inputs[1])
    link(nt, em.outputs[0], mix.inputs[2])
    link(nt, mix.outputs[0], out.inputs["Surface"])
    nt.nodes.active = tex                    # Workbench affiche la texture active
    return m, mp.inputs["Location"]


def cell_offset(idx, n):
    col, row = idx % n, idx // n
    return (col / n, (n - 1 - row) / n)


# ---------------------------------------------------------------------------
# Décor
# ---------------------------------------------------------------------------

def animate_set(scene, tl, default_bg, world_socks, floor_mat, floor_sock):
    """Change la couleur du décor plan par plan (`shots[].set` différent du décor global)."""
    bgs = [(int(s["start_frame"]), (s.get("set_spec") or {}).get("background") or default_bg)
           for s in tl.get("shots", []) if s.get("start_frame")]
    if len({tuple(b) for _, b in bgs} | {tuple(default_bg)}) < 2:
        return
    for f, bg in bgs:
        wall, floor = (*lin_rgb(bg), 1.0), (*lin_rgb(bg, 0.93), 1.0)
        for sock in world_socks:
            sock.default_value = wall
            sock.keyframe_insert("default_value", frame=f)
        floor_sock.default_value = floor
        floor_sock.keyframe_insert("default_value", frame=f)
        scene.world.color = wall[:3]                  # Workbench
        scene.world.keyframe_insert("color", frame=f)
        floor_mat.diffuse_color = floor               # Workbench
        floor_mat.keyframe_insert("diffuse_color", frame=f)
    for idd in (world_socks[0].id_data, floor_sock.id_data, scene.world, floor_mat):
        force_interpolation(idd, "CONSTANT")
    log(f"decor : {len(bgs)} changements possibles sur {len(tl['shots'])} plans")


def build_set(scene, tl, root):
    st = tl.get("set") or {}
    bg = st.get("background") or [0.85, 0.9, 1.0]
    bg_lin = lin_rgb(bg)
    f = st.get("file")
    if f and str(f).lower().endswith(".blend"):
        # TODO : charger le décor .blend (bpy.data.libraries.load) et ses repères mark_*.
        log(f"set.file {f} ignore pour l'instant (decor procedural)")
    world_socks = setup_world(scene, bg_lin)

    # Cyclorama : sol + gorge arrondie + mur de fond (pas d'horizon visible)
    wall_y, rc, top, half_w, front_y = 7.0, 3.0, 16.0, 25.0, -20.0
    prof = [(front_y, 0.0), (wall_y - rc, 0.0)]
    for i in range(1, 16):
        a = (math.pi / 2) * i / 16
        prof.append((wall_y - rc + rc * math.sin(a), rc - rc * math.cos(a)))
    prof += [(wall_y, rc), (wall_y, top)]
    bm = bmesh.new()
    rows = []
    for x in (-half_w, half_w):
        rows.append([bm.verts.new((x, y, z)) for (y, z) in prof])
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    cyclo = new_mesh_object("cyclorama", bm)
    # normales vers la scène (haut pour le sol, -Y pour le mur)
    me = cyclo.data
    if me.polygons[0].normal.z < 0:
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
        me.shade_smooth()
    floor_mat, floor_sock = floor_material("cyclo", lin_rgb(bg, 0.93))
    me.materials.append(floor_mat)
    animate_set(scene, tl, bg, world_socks, floor_mat, floor_sock)

    marks = {}
    for name, (x, y) in MARKS.items():
        marks[name] = new_empty(f"mark_{name}", (x, y, 0.0), size=0.15)
    return bg_lin, marks


def _cloud(x, y, z, s, mat):
    out = []
    for dx, dz, r in ((-0.55, 0, 0.42), (0, 0.16, 0.60), (0.58, 0, 0.45), (0.1, -0.12, 0.5)):
        o = ellipsoid("cloud", (r * s * 1.2, r * s * 0.5, r * s * 0.8), None, loc=(x + dx * s, y, z + dz * s))
        o.data.materials.append(mat)
        o.visible_shadow = False
        out.append(o)
    return out


def _ground(name, color):
    """Sol coloré posé sur le cyclorama ; l'arrière est caché par les collines."""
    bm = bmesh.new()
    # le cyclorama remonte à partir de y = 4 (rayon 3) : le sol suit sa courbe, sinon un filet de ciel apparaît
    prof = [(-20.0, 0.004), (4.0, 0.004)]
    prof += [(4.0 + 2.98 * math.sin(t), 3.0 - 2.98 * math.cos(t)) for t in (0.08, 0.16, 0.24, 0.32, 0.40)]
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-25, 25)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    o = new_mesh_object(name, bm, smooth=False)
    if o.data.polygons[0].normal.z < 0:
        o.data.flip_normals()
    o.data.materials.append(floor_material(name, lin_rgb(color))[0])
    return [o]


def _hills(color, specs):
    mat = toon_material("hill", lin_rgb(color), rim=0.0, steps=(0.86, 0.94, 1.0))
    out = []
    for x, y, rx, rz in specs:
        o = ellipsoid("hill", (rx, 1.0, rz), None, loc=(x, y, 0.0))
        o.data.materials.append(mat)
        o.visible_shadow = False
        out.append(o)
    return out


def _sun(x, z, r, color):
    m = bpy.data.materials.new("sun")
    m.diffuse_color = (*lin_rgb(color), 1)
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*lin_rgb(color), 1)
    link(nt, em.outputs[0], nt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    o = ellipsoid("sun", (r, 0.05, r), None, loc=(x, 6.6, z))
    o.data.materials.append(m)
    o.visible_shadow = False
    return [o]


def props_farm():
    white = toon_material("cloud", (1, 1, 1), rim=0.0, steps=(0.90, 0.96, 1.0))
    wood = toon_material("wood", lin_rgb((0.93, 0.80, 0.62)), rim=0.0)
    objs = _ground("grass", (0.52, 0.80, 0.36)) + _sun(1.55, 5.3, 0.55, (1.0, 0.88, 0.35))
    objs += _hills((0.43, 0.72, 0.32), ((0.0, 5.4, 40.0, 0.5), (-2.6, 5.0, 3.6, 1.5), (3.0, 5.2, 3.4, 1.2), (0.4, 5.6, 3.0, 0.9)))
    objs += _cloud(-1.5, 6.0, 4.3, 0.9, white) + _cloud(1.9, 6.1, 3.5, 0.6, white) + _cloud(0.3, 6.2, 6.2, 0.7, white)
    for i in range(-9, 10):
        o = cone("post", 0.075, 0.06, 0.8, loc=(i * 0.62, 3.0, 0.4), seg=10)
        o.data.materials.append(wood)
        objs.append(o)
    for z in (0.32, 0.60):
        o = cone("rail", 0.04, 0.04, 12.0, loc=(0, 2.94, z), rot=(0, math.radians(90), 0), seg=10)
        o.data.materials.append(wood)
        objs.append(o)
    return objs


def props_prehistory():
    rock = toon_material("rock", lin_rgb((0.50, 0.30, 0.28)), rim=0.0)
    lava = toon_material("lava", lin_rgb((1.0, 0.42, 0.10)), rim=0.0, steps=(0.92, 0.96, 1.0))
    smoke = toon_material("smoke", lin_rgb((0.80, 0.62, 0.58)), rim=0.0, steps=(0.90, 0.96, 1.0))
    leaf = toon_material("leaf", lin_rgb((0.25, 0.58, 0.34)), rim=0.0)
    trunk = toon_material("trunk", lin_rgb((0.55, 0.36, 0.22)), rim=0.0)
    objs = _ground("sand", (0.83, 0.62, 0.40))
    objs += _hills((0.72, 0.46, 0.33), ((0.0, 5.4, 40.0, 0.5), (-3.2, 5.0, 3.2, 1.0), (3.0, 5.1, 3.6, 1.3), (0.2, 5.5, 3.0, 0.7)))
    v = cone("volcano", 2.0, 0.42, 3.3, loc=(-1.35, 5.9, 1.65), seg=40)
    v.data.materials.append(rock)
    v.visible_shadow = False
    top = ellipsoid("lava", (0.46, 0.46, 0.20), None, loc=(-1.35, 5.9, 3.30))
    top.data.materials.append(lava)
    objs += [v, top] + _cloud(-1.15, 6.1, 4.2, 0.6, smoke) + _cloud(-0.8, 6.3, 5.3, 0.85, smoke)
    for d, (dx, h) in enumerate(((-0.24, 0.95), (0.10, 1.25), (0.30, 0.75))):     # coulées de lave
        o = ellipsoid("lava_flow", (0.10, 0.08, h * 0.5), None,
                      loc=(-1.35 + dx * 1.6, 5.9 - 0.62 - 0.1 * d, 3.2 - h * 0.5))
        o.rotation_euler = (math.radians(-25), 0, 0)
        o.data.materials.append(lava)
        objs.append(o)
    for x, y, h in ((1.75, 3.6, 2.6), (-2.3, 3.3, 2.0)):                        # palmiers
        t = cone("trunk", 0.13, 0.08, h, loc=(x, y, h / 2), seg=12)
        t.data.materials.append(trunk)
        objs.append(t)
        for k in range(7):
            a = 2 * math.pi * k / 7
            o = ellipsoid("leaf", (0.62, 0.14, 0.05), None, loc=(x, y, h), origin_shift=(0.52, 0, 0))
            o.rotation_euler = (0, math.radians(24), a)
            o.data.materials.append(leaf)
            objs.append(o)
    return objs


PROPS = {"farm": props_farm, "prehistory": props_prehistory}


def build_props(tl):
    """Construit les éléments de chaque décor utilisé et ne les montre que dans ses plans."""
    shots = tl.get("shots", [])
    default = (tl.get("set") or {}).get("props")

    def of(s):
        return (s.get("set_spec") or {}).get("props", default)
    for name in sorted({p for p in map(of, shots) if p}):
        if name not in PROPS:
            log(f"decor : accessoires inconnus '{name}' ignores")
            continue
        objs = PROPS[name]()
        key_visibility(objs, shots, lambda s, n=name: of(s) == n)
        log(f"decor '{name}' : {len(objs)} objets")


def build_lights(scene):
    def add(name, kind, energy, loc, target, color=(1, 1, 1), **kw):
        ld = bpy.data.lights.new(name, kind)
        ld.energy = energy
        ld.color = color
        for k, v in kw.items():
            setattr(ld, k, v)
        o = bpy.data.objects.new(name, ld)
        scene.collection.objects.link(o)
        o.location = loc
        o.rotation_euler = look_rotation(loc, target)
        return o

    # key : soleil doux venant de l'avant-gauche, ombres douces
    add("key", "SUN", 3.2, (-4.0, -7.0, 7.0), (0, 0, 0), color=(1.0, 0.97, 0.92),
        angle=math.radians(10), use_shadow=True)
    # fill : grande surface côté droit, faible
    add("fill", "AREA", 80.0, (5.0, -5.0, 2.5), (0, 0, 1.0), color=(0.9, 0.95, 1.0),
        size=5.0, use_shadow=False)
    # rim : contre-jour coloré
    add("rim", "AREA", 250.0, (-2.0, 4.0, 4.0), (0, 0, 1.2), color=(0.55, 0.8, 1.0),
        size=3.0, use_shadow=False)


# ---------------------------------------------------------------------------
# Personnages
# ---------------------------------------------------------------------------

def body_radius(z, H, R):
    """Profil de goutte/capsule : bas plus plat (p=2.6), dôme en haut (p=2.0), max à 42 % de H."""
    zm = 0.42 * H
    if z <= zm:
        hz, p = zm, 2.6
    else:
        hz, p = H - zm, 2.0
    u = min(abs(z - zm) / hz, 1.0)
    return R * max(0.0, 1.0 - u ** p) ** (1.0 / p)


def blob_body_mesh(name, H, R, parent):
    bm = bmesh.new()
    nr, ns = 40, 64
    bottom = bm.verts.new((0, 0, 0))
    top = bm.verts.new((0, 0, H))
    rings = []
    for k in range(1, nr):
        z = H * (1 - math.cos(math.pi * k / nr)) / 2
        r = body_radius(z, H, R)
        rings.append([bm.verts.new((r * math.cos(2 * math.pi * j / ns),
                                    r * math.sin(2 * math.pi * j / ns), z)) for j in range(ns)])
    for j in range(ns):
        j2 = (j + 1) % ns
        bm.faces.new((bottom, rings[0][j2], rings[0][j]))
        bm.faces.new((top, rings[-1][j], rings[-1][j2]))
        for k in range(len(rings) - 1):
            bm.faces.new((rings[k][j], rings[k][j2], rings[k + 1][j2], rings[k + 1][j]))
    return new_mesh_object(name, bm, parent)


def ellipsoid(name, radii, parent, loc=(0, 0, 0), origin_shift=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=14, radius=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * radii[0] + origin_shift[0], v.co.y * radii[1] + origin_shift[1],
                       v.co.z * radii[2] + origin_shift[2]))
    o = new_mesh_object(name, bm, parent)
    o.location = loc
    return o


def face_patch(name, cz, size, H, R, n, preview, parent_head, head_z, eps, v0=0.0, v1=1.0):
    """Grille épousant la surface du corps (projection sur le profil de révolution), face à -Y.
    [v0, v1] : bande verticale de la cellule réellement couverte (évite que les patchs yeux et
    bouche se chevauchent : deux surfaces transparentes superposées se masquent dans Eevee)."""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("UVMap")
    g = 16
    verts = []
    for i in range(g + 1):
        row = []
        for j in range(g + 1):
            x = -size / 2 + size * j / g
            z = cz - size / 2 + size * (v0 + (v1 - v0) * i / g)
            r = body_radius(min(max(z, 0.0), H), H, R)
            y = -math.sqrt(max(r * r - x * x, 0.0)) - eps
            row.append(bm.verts.new((x, y, z - head_z)))
        verts.append(row)
    k = 1.0 / n if preview else 1.0
    for i in range(g):
        for j in range(g):
            f = bm.faces.new((verts[i][j], verts[i][j + 1], verts[i + 1][j + 1], verts[i + 1][j]))
            for loop in f.loops:
                # retrouve (i,j) de chaque sommet pour l'UV planaire
                co = loop.vert.co
                u = (co.x + size / 2) / size
                v = (co.z + head_z - (cz - size / 2)) / size
                loop[uvl].uv = (u * k, v * k)
    # normales vers -Y (vers la caméra) : on n'utilise pas recalc (surface ouverte)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if me.polygons[0].normal.y > 0:
        for p in me.polygons:
            p.flip()
    me.shade_smooth()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.parent = parent_head
    o.visible_shadow = False
    return o


class Character:
    pass


def cone(name, r1, r2, h, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), seg=24, smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r1, radius2=r2, depth=h)
    o = new_mesh_object(name, bm, parent, smooth=smooth)
    o.location, o.rotation_euler = loc, rot
    return o


def add_accessories(c, names, cid):
    """Détails qui identifient le personnage : comb (crête), beak (bec), spikes (piquants), tail (queue)."""
    H, R = c.H, c.R
    red = orange = None
    for nm in names:
        if nm == "comb":
            red = toon_material(f"comb_{cid}", lin_rgb((0.90, 0.16, 0.16)), rim=0.1)
            for dy, z, r in ((-0.10, 0.985, 0.060), (0.0, 1.015, 0.078), (0.10, 0.985, 0.060)):
                o = ellipsoid(f"comb_{cid}", (0.035 * H, r * H, r * 1.15 * H), c.body, loc=(0, dy * H, z * H))
                o.data.materials.append(red)
        elif nm == "beak":
            orange = toon_material(f"beak_{cid}", lin_rgb((1.0, 0.62, 0.12)), rim=0.1)
            z = 0.632 * H
            o = cone(f"beak_{cid}", 0.042 * H, 0.004 * H, 0.10 * H, c.body,
                     loc=(0, -body_radius(z, H, R) - 0.035 * H, z), rot=(math.radians(98), 0, 0))
            o.data.materials.append(orange)
        elif nm == "spikes":
            mat = toon_material(f"spikes_{cid}", lin_rgb((1.0, 0.72, 0.20)), rim=0.1)
            # éventail de piquants dans le plan du visage : lisible de face
            for k in range(7):
                a = math.radians(-66 + 22 * k)
                rz = 0.74 * H + 0.27 * H * math.cos(a)
                rx = (body_radius(min(rz, 0.97 * H), H, R) + 0.01 * H) * (1 if a > 0 else -1) if k != 3 else 0.0
                o = cone(f"spike_{cid}", 0.05 * H, 0.002 * H, 0.14 * H, c.body,
                         loc=(rx, 0.03 * H, rz), rot=(0, a, 0), seg=16)
                o.data.materials.append(mat)
        elif nm == "tail":
            mat = toon_material(f"tail_{cid}", tuple(v * 0.85 for v in lin_rgb(c.color)))
            o = cone(f"tail_{cid}", 0.13 * H, 0.01 * H, 0.60 * H, c.body,
                     loc=(0.30 * H, 0.22 * H, 0.13 * H), rot=(0, math.radians(78), math.radians(25)))
            o.data.materials.append(mat)
        else:
            log(f"{cid}: accessoire inconnu '{nm}' ignore")


def make_character(entry, marks, images, preview, root, multi):
    cid = entry["id"]
    spec = entry.get("spec") or {}
    mark = entry.get("mark") or "center"
    if mark not in MARKS:
        log(f"repere inconnu '{mark}' pour {cid} -> center")
        mark = "center"
    x, y = MARKS[mark]
    c = Character()
    c.id = cid
    c.x, c.y = x, y
    c.H = float(spec.get("height") or 1.6)
    c.R = 0.29 * c.H
    c.kind = "blob"
    # orientation : légèrement tourné vers le centre quand il y a plusieurs personnages
    c.base_rz = -math.copysign(math.radians(10), x) if (multi and abs(x) > 0.3) else 0.0
    # x du visage (le personnage est légèrement tourné) : utilisé pour cadrer un plan sur 1 cible
    c.fx = x + math.sin(c.base_rz) * 0.8 * c.R
    c.root = new_empty(f"char_{cid}", (x, y, 0.0), size=0.3)
    c.root.rotation_euler = (0, 0, c.base_rz)
    c.turn = new_empty(f"turn_{cid}", parent=c.root, size=0.25)        # rotation look_at
    c.squash = new_empty(f"squash_{cid}", parent=c.turn, size=0.25)
    c.body = c.head = c.mouth = c.eyes = c.arm_l = c.arm_r = None
    c.mouth_loc = c.eyes_loc = None
    c.mouth_uvw = c.eyes_uvw = None

    f = project_path(root, spec.get("file"))
    if f and f.lower().endswith((".glb", ".gltf")) and os.path.isfile(f):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=f)
        new = [o for o in bpy.data.objects if o not in before]
        zmax = 0.0
        for o in new:
            if o.parent is None:
                o.parent = c.squash
            if o.type == "MESH":
                for corner in o.bound_box:
                    zmax = max(zmax, (o.matrix_world @ Vector(corner)).z)
        if zmax > 0.05:
            c.H = zmax
        c.kind = "gltf"
        # TODO : visage atlas sur personnage glTF (os de tête), animations du fichier.
        log(f"{cid}: glTF importe ({len(new)} objets, hauteur {c.H:.2f} m)")
        return c
    if f and not os.path.isfile(f):
        log(f"{cid}: fichier {f} introuvable -> blob procedural")

    color = spec.get("color") or [0.3, 0.6, 1.0]
    col_lin = lin_rgb(color)
    c.color = color
    H, R = c.H, c.R
    c.body = blob_body_mesh(f"body_{cid}", H, R, c.squash)
    c.body.location.z = -0.015 * H                      # légèrement enfoncé : bien posé au sol
    c.body.data.materials.append(toon_material(f"toon_{cid}", col_lin))
    dark = toon_material(f"toon_{cid}_dark", tuple(v * 0.55 for v in col_lin), rim=0.15)
    # pieds
    for s in (-1, 1):
        ft = ellipsoid(f"foot_{cid}_{'l' if s < 0 else 'r'}", (0.075 * H, 0.10 * H, 0.04 * H),
                       c.squash, loc=(s * 0.11 * H, -0.09 * H, 0.025 * H))
        ft.data.materials.append(dark)
    # bras (pivot à l'épaule, le bras pend vers -Z)
    zs = 0.46 * H
    rs = body_radius(zs, H, R)
    arm_mat = toon_material(f"toon_{cid}_arm", tuple(v * 0.85 for v in col_lin))
    for s, nm in ((-1, "l"), (1, "r")):
        a = ellipsoid(f"arm_{cid}_{nm}", (0.045 * H, 0.045 * H, 0.14 * H), c.body,
                      loc=(s * (rs - 0.01 * H), 0.0, zs), origin_shift=(0, 0, -0.12 * H))
        a.data.materials.append(arm_mat)
        a.rotation_euler = (0, math.radians(-25 * s), 0)
        setattr(c, "arm_" + nm, a)
    # tête (Empty) et visage
    head_z = FACE_Z * H
    c.head = new_empty(f"head_{cid}", (0, 0, head_z), parent=c.body, size=0.2)
    eye_size, mouth_size = 1.18 * R, 0.86 * R
    c.eyes = face_patch(f"eyes_{cid}", EYES_Z * H, eye_size, H, R, EYES_N, preview, c.head, head_z, 0.010,
                        v0=0.20, v1=1.0)
    c.mouth = face_patch(f"mouth_{cid}", MOUTH_Z * H, mouth_size, H, R, 3, preview, c.head, head_z, 0.010,
                         v0=0.0, v1=0.70)
    m_mat, c.mouth_loc = atlas_material(f"mouth_{cid}", images["mouth"], 3, preview)
    e_mat, c.eyes_loc = atlas_material(f"eyes_{cid}", images["eyes"], EYES_N, preview)
    c.mouth.data.materials.append(m_mat)
    c.eyes.data.materials.append(e_mat)
    if preview:
        c.mouth_uvw = c.mouth.modifiers.new("cell", "UV_WARP")
        c.eyes_uvw = c.eyes.modifiers.new("cell", "UV_WARP")
    add_accessories(c, spec.get("accessories") or [], cid)
    log(f"{cid}: blob {mark} x={x:+.2f} H={H:.2f} couleur={color}")
    return c


# ---------------------------------------------------------------------------
# Animation : visage
# ---------------------------------------------------------------------------

def key_cells(c, states, n, which, preview):
    """states : liste (frame, index_cellule) triée ; ne garde que les changements."""
    set_interp("CONSTANT")
    last = None
    count = 0
    for f, idx in states:
        if idx == last:
            continue
        last = idx
        off = cell_offset(idx, n)
        if preview:
            mod = c.mouth_uvw if which == "mouth" else c.eyes_uvw
            mod.offset = off
            mod.keyframe_insert("offset", frame=f)
        else:
            sock = c.mouth_loc if which == "mouth" else c.eyes_loc
            sock.default_value = (off[0], off[1], 0.0)
            sock.keyframe_insert("default_value", frame=f)
        count += 1
    if preview:
        force_interpolation(c.mouth if which == "mouth" else c.eyes, "CONSTANT")
    else:
        force_interpolation((c.mouth_loc if which == "mouth" else c.eyes_loc).id_data, "CONSTANT")
    return count


def per_frame_to_states(arr, f0):
    states, last = [], None
    for i, v in enumerate(arr):
        if v != last:
            states.append((f0 + i, v))
            last = v
    return states


def animate_mouths(chars, tl, fps, total):
    X = MOUTH_ORDER.index("X")
    arrs = {cid: [X] * (total + 2) for cid in chars}     # index 0 = image 1
    for line in tl.get("lines", []):
        cid = line.get("actor")
        if cid not in arrs:
            log(f"replique {line.get('index')}: acteur inconnu {cid}")
            continue
        arr = arrs[cid]
        ls, le = float(line["start"]), float(line["end"])
        fe = min(t2f(le, fps) - 1, total + 1)            # fin de réplique (1 image d'avance)
        cues = line.get("mouth_cues") or []
        if not cues:
            # repli sans Rhubarb : battement simple de la bouche
            seq = "BCDCBEC"
            f = max(1, t2f(ls, fps) - 1)
            i = 0
            while f < fe:
                for k in range(f, min(f + 3, fe)):
                    arr[k - 1] = MOUTH_ORDER.index(seq[i % len(seq)])
                f += 3
                i += 1
            continue
        pts = []
        for cue in cues:
            v = cue.get("value", "X")
            if v not in MOUTH_ORDER:
                v = "X"
            f = max(1, t2f(ls + float(cue["start"]), fps) - 1)   # 1 image d'avance
            pts.append((f, MOUTH_ORDER.index(v)))
        pts.sort(key=lambda p: p[0])
        for (f, v), nxt in zip(pts, pts[1:] + [(fe, X)]):
            for k in range(f, min(max(nxt[0], f + 1), fe + 1)):
                if 1 <= k <= total + 1:
                    arr[k - 1] = v
        if 1 <= fe <= total + 1:
            arr[fe - 1] = X
    n = 0
    for cid, c in chars.items():
        if c.mouth is None:
            continue
        n += key_cells(c, per_frame_to_states(arrs[cid], 1), 3, "mouth", c.mouth_uvw is not None)
    log(f"bouches : {n} cles")


def animate_eyes(chars, tl, fps, total):
    O, HALF, CL, SU = (EYE_CELLS[k] for k in ("open", "half", "closed", "surprised"))
    n = 0
    for cid, c in chars.items():
        if c.eyes is None:
            continue
        arr = [O] * (total + 6)
        rng = random.Random(zlib.crc32(cid.encode("utf-8")))
        t = rng.uniform(0.6, 2.5)
        while True:
            f = t2f(t, fps)
            if f + 4 > total:
                break
            for k, v in ((0, HALF), (1, CL), (2, CL), (3, HALF)):
                arr[f + k - 1] = v
            t += rng.uniform(2.0, 5.0)
        # émotion pendant la réplique (les clignements restent visibles si les yeux sont ouverts)
        spans = []
        for line in tl.get("lines", []):
            cell = EYE_CELLS.get(str(line.get("emotion", "")).lower())
            if line.get("actor") != cid or cell is None:
                continue
            for k in range(t2f(float(line["start"]), fps), min(t2f(float(line["end"]), fps), total) + 1):
                if arr[k - 1] == O or cell == EYE_CELLS["happy"]:
                    arr[k - 1] = cell
        for shot in tl.get("shots", []):
            for a in shot.get("actions", []) or []:
                if a.get("actor") == cid and a.get("anim") == "surprised":
                    fa = int(a.get("frame") or t2f(float(a.get("time", 0)), fps))
                    spans.append((fa, fa + int(1.0 * fps)))
        for a, b in spans:
            for k in range(max(1, a), min(b, total + 1) + 1):
                arr[k - 1] = SU
        n += key_cells(c, per_frame_to_states(arr, 1), EYES_N, "eyes", c.eyes_uvw is not None)
    log(f"yeux : {n} cles")


# ---------------------------------------------------------------------------
# Animation : vie (respiration, balancement) et actions
# ---------------------------------------------------------------------------

def animate_life(chars, tl, fps, total):
    set_interp("BEZIER")
    period = 3.5
    for cid, c in chars.items():
        rng = random.Random(zlib.crc32(("life" + cid).encode("utf-8")))
        if c.body is not None:
            phase = rng.uniform(0, period)
            t, up = -phase, True
            while t <= total / fps + period:
                f = t2f(max(t, 0.0), fps) if t >= 0 else 1 + int(round(t * fps))
                a = 0.015 if up else -0.015
                c.body.scale = (1 - a * 0.5, 1 - a * 0.5, 1 + a)
                c.body.keyframe_insert("scale", frame=f)
                t += period / 2
                up = not up
        # balancement pendant la parole (rotation Z ±3°, petit hochement X)
        c.root.rotation_euler = (0, 0, c.base_rz)
        c.root.keyframe_insert("rotation_euler", frame=1)
        for line in tl.get("lines", []):
            if line.get("actor") != cid:
                continue
            fs, fe = t2f(float(line["start"]), fps), t2f(float(line["end"]), fps)
            c.root.rotation_euler = (0, 0, c.base_rz)
            c.root.keyframe_insert("rotation_euler", frame=max(1, fs - 4))
            f = fs + 6
            while f < fe - 6:
                c.root.rotation_euler = (math.radians(rng.uniform(-1.5, 1.5)), 0,
                                         c.base_rz + math.radians(rng.uniform(-3, 3)))
                c.root.keyframe_insert("rotation_euler", frame=f)
                f += int(rng.uniform(0.45, 0.8) * fps)
            c.root.rotation_euler = (0, 0, c.base_rz)
            c.root.keyframe_insert("rotation_euler", frame=fe + 4)


def anim_jump(c, f0, fps, h):
    sq = c.squash
    seq = [(0, 1.0, 1.0, 0.0), (3, 1.12, 0.84, 0.0), (6, 0.92, 1.12, 0.8 * h), (8, 1.0, 1.0, h),
           (10, 0.95, 1.06, 0.45 * h), (12, 1.1, 0.88, 0.0), (15, 1.0, 1.0, 0.0)]
    k = fps / 30.0
    for df, sxy, sz, z in seq:
        f = f0 + int(round(df * k))
        sq.scale = (sxy, sxy, sz)
        sq.location = (0, 0, z)
        sq.keyframe_insert("scale", frame=f)
        sq.keyframe_insert("location", frame=f)


def anim_arm(arm, f0, frames_angles):
    for df, ang in frames_angles:
        arm.rotation_euler = (0, math.radians(ang), 0)
        arm.keyframe_insert("rotation_euler", frame=f0 + df)


def descendants(o):
    for ch in o.children:
        yield ch
        yield from descendants(ch)


def key_visibility(objs, shots, visible):
    """Affiche ou masque des objets plan par plan (clés constantes)."""
    for o in objs:
        for s in shots:
            hidden = not visible(s)
            o.hide_render = o.hide_viewport = hidden
            o.keyframe_insert("hide_render", frame=int(s["start_frame"]))
            o.keyframe_insert("hide_viewport", frame=int(s["start_frame"]))


def animate_presence(chars, tl):
    """`shots[].present` : seuls ces personnages sont visibles dans le plan (absent = tous)."""
    shots = tl.get("shots", [])
    if not any(s.get("present") for s in shots):
        return
    for cid, c in chars.items():
        meshes = [o for o in descendants(c.root) if o.type == "MESH"]
        key_visibility(meshes, shots, lambda s, i=cid: not s.get("present") or i in s["present"])


def animate_look(chars, shot, action, fps):
    """look_at : le personnage se tourne vers un autre jusqu'à la fin du plan."""
    c, other = chars.get(action.get("actor")), chars.get(action.get("look_at"))
    if c is None or other is None or c is other or abs(other.x - c.x) < 0.05:
        return
    f0 = int(action.get("frame") or 1)
    fe = int(shot.get("end_frame") or f0 + fps)
    f1 = min(f0 + 8, fe)
    ang = math.radians(math.copysign(LOOK_DEG, other.x - c.x))
    # retour de face dès la première image du plan suivant : la coupe masque le saut
    for f, v in ((f0, 0.0), (f1, ang), (fe, ang), (fe + 1, 0.0)):
        c.turn.rotation_euler = (0, 0, v)
        c.turn.keyframe_insert("rotation_euler", frame=f)
    # « point » doit viser du bon côté
    action["_side"] = 1 if other.x > c.x else -1


def animate_actions(chars, tl, fps, total):
    set_interp("BEZIER")
    for c in chars.values():          # clés neutres de départ
        c.squash.keyframe_insert("scale", frame=1)
        c.squash.keyframe_insert("location", frame=1)
        c.squash.keyframe_insert("rotation_euler", frame=1)
        for arm in (c.arm_l, c.arm_r):
            if arm is not None:
                arm.keyframe_insert("rotation_euler", frame=1)
        c.turn.keyframe_insert("rotation_euler", frame=1)
    for shot in tl.get("shots", []):
        for a in shot.get("actions", []) or []:
            animate_look(chars, shot, a, fps)
            cid, anim = a.get("actor"), str(a.get("anim") or "")
            c = chars.get(cid)
            if c is None:
                log(f"action {anim}: acteur inconnu {cid}")
                continue
            f0 = int(a.get("frame") or t2f(float(a.get("time", 0.0)), fps))
            if c.kind != "blob":
                log(f"action {anim} sur {cid} (glTF) ignoree - TODO")
                continue
            sec = int(fps)
            if anim == "surprised":
                anim_jump(c, f0, fps, 0.12 * c.H)
            elif anim in ("celebrate", "jump"):
                anim_jump(c, f0, fps, 0.22 * c.H)
                if anim == "celebrate":
                    anim_jump(c, f0 + 16, fps, 0.15 * c.H)
                    anim_arm(c.arm_l, f0, [(0, 25), (5, 150), (int(1.2 * sec), 150), (int(1.2 * sec) + 6, 25)])
                    anim_arm(c.arm_r, f0, [(0, -25), (5, -150), (int(1.2 * sec), -150), (int(1.2 * sec) + 6, -25)])
            elif anim == "drop":                 # tombe du ciel puis s'écrase et rebondit
                sq, k = c.squash, fps / 30.0
                for df, sxy, sz, z in ((0, 0.9, 1.15, 4.5), (8, 0.85, 1.25, 0.0), (10, 1.28, 0.66, 0.0),
                                       (14, 0.94, 1.10, 0.10 * c.H), (18, 1.05, 0.94, 0.0), (22, 1, 1, 0)):
                    sq.scale, sq.location = (sxy, sxy, sz), (0, 0, z)
                    sq.keyframe_insert("scale", frame=f0 + int(df * k))
                    sq.keyframe_insert("location", frame=f0 + int(df * k))
            elif anim == "wave":
                arm = c.arm_r if c.x <= 0.3 else c.arm_l     # bras côté extérieur
                s = -1 if arm is c.arm_r else 1
                keys = [(0, 25 * s), (5, 140 * s)]
                f = 5
                for i in range(6):
                    f += 4
                    keys.append((f, (140 + (25 if i % 2 == 0 else -10)) * s))
                keys += [(f + 4, 140 * s), (f + 10, 25 * s)]
                anim_arm(arm, f0, keys)
            elif anim == "point":
                # vers le centre de la scène (ou vers la gauche si au centre)
                to_left = a["_side"] < 0 if "_side" in a else c.x >= 0
                arm = c.arm_l if to_left else c.arm_r
                s = 1 if to_left else -1
                anim_arm(arm, f0, [(0, 25 * s), (6, 88 * s), (sec, 88 * s), (sec + 8, 25 * s)])
                for df, ang in ((0, 0), (6, -8 * s), (sec, -8 * s), (sec + 8, 0)):
                    c.squash.rotation_euler = (0, math.radians(ang), 0)
                    c.squash.keyframe_insert("rotation_euler", frame=f0 + df)
            elif anim in ("nod",):
                for df, ang in ((0, 0), (4, 6), (8, -2), (12, 0)):
                    c.squash.rotation_euler = (math.radians(ang), 0, 0)
                    c.squash.keyframe_insert("rotation_euler", frame=f0 + df)
            elif anim in ("idle", "talk", ""):
                pass
            else:
                log(f"anim inconnue '{anim}' pour {cid} ignoree")


# ---------------------------------------------------------------------------
# Caméra
# ---------------------------------------------------------------------------

SHOT_WIDTH = {   # largeur de cadre (m) relative à la hauteur H du personnage, pour 1 cible
    "extreme_closeup": 0.58,
    "closeup": 0.78,
    "medium": 1.05,
}
ANGLE_ELEV = {"eye": 0.0, "low": -12.0, "high": 16.0}
# position verticale du visage (fraction depuis le haut) ; plan très serré : plus bas pour garder
# les yeux et sourcils dans le cadre (y compris pendant un saut "surprised")
FACE_TOP_BY_TYPE = {"extreme_closeup": 0.47, "closeup": 0.42}


def shot_framing(shot, chars, aspect):
    cam = shot.get("camera") or {}
    stype = cam.get("shot_type", "medium")
    ids = [t for t in (cam.get("target") or []) if t in chars] or list(chars)
    tg = [chars[i] for i in ids]
    H = max(c.H for c in tg)
    xs = [c.x for c in tg]
    cx = tg[0].fx if len(tg) == 1 else sum(xs) / len(xs)
    cy = sum(c.y for c in tg) / len(tg)
    face_z = max(FACE_Z * c.H for c in tg)
    if stype in SHOT_WIDTH and len(tg) == 1:
        W = SHOT_WIDTH[stype] * H
    else:
        span = (max(xs) - min(xs)) + 2 * max(c.R if c.kind == "blob" else 0.3 * c.H for c in tg)
        k = {"two_shot": 1.08, "wide": 1.5}.get(stype, 1.25)
        W = max(span * k, 0.9 * H if stype != "wide" else 1.4 * H)
        if stype in SHOT_WIDTH:          # plan serré sur plusieurs cibles : on cadre tout le monde
            W = max(W, SHOT_WIDTH[stype] * H)
    elev = math.radians(ANGLE_ELEV.get(cam.get("angle", "eye"), 0.0))
    ftop = FACE_TOP_BY_TYPE.get(stype, FACE_TOP_FRAC)
    return (cx, cy, face_z, ftop), W, elev, cam.get("move", "static")


def frame_target(focus, W, aspect):
    """Largeur de cadre W (m, au plan de la cible) -> centre visé P et distance D.
    Le visage est placé à FACE_TOP_FRAC depuis le haut du cadre (sous-titres plus bas)."""
    cx, cy, face_z, ftop = focus
    V = W * aspect
    vfov = 2 * math.atan(SENSOR_MM / 2 / LENS_MM)
    D = (V / 2) / math.tan(vfov / 2)
    P = Vector((cx, cy, face_z - (0.5 - ftop) * V))
    return P, D


def cam_pose(P, D, az, elev):
    off = Vector((math.sin(az) * math.cos(elev), -math.cos(az) * math.cos(elev), math.sin(elev)))
    loc = P + D * off
    if loc.z < 0.15:      # angle bas : la caméra ne passe pas sous le sol
        loc.z = 0.15
    return loc


def build_camera(scene, chars, tl, fps, total):
    cd = bpy.data.cameras.new("cam")
    cd.lens = LENS_MM
    cd.sensor_fit = "VERTICAL"
    cd.sensor_height = SENSOR_MM
    cd.clip_start, cd.clip_end = 0.05, 200.0
    cam = bpy.data.objects.new("camera", cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    aspect = scene.render.resolution_y / scene.render.resolution_x
    shots = tl.get("shots") or []
    if not shots:
        shots = [{"start_frame": 1, "end_frame": total, "camera": {"shot_type": "wide"}}]
    set_interp("LINEAR")
    prev_rot = None
    for shot in shots:
        fs = int(shot.get("start_frame") or t2f(float(shot.get("start", 0)), fps))
        fe = int(shot.get("end_frame") or (t2f(float(shot.get("end", 0)), fps) - 1))
        fe = max(fe, fs)
        focus, W, elev, move = shot_framing(shot, chars, aspect)
        az0 = az1 = 0.0
        W0 = W1 = W
        if move == "push_in":           # distance -15 % (le visage reste au même endroit du cadre)
            W1 = W * 0.85
        elif move == "pull_out":        # distance +15 %
            W1 = W * 1.15
        elif move == "orbit_left":
            az1 = math.radians(-12)
        elif move == "orbit_right":
            az1 = math.radians(12)
        elif move not in ("static", "shake", "pan_left", "pan_right", None):
            log(f"plan {shot.get('id')}: mouvement inconnu '{move}' -> static")
        P0, D0 = frame_target(focus, W0, aspect)
        P1, D1 = frame_target(focus, W1, aspect)
        P, D = P0, D0
        if move == "pan_left":
            P0.x += 0.07 * W
            P1.x -= 0.07 * W
        elif move == "pan_right":
            P0.x -= 0.07 * W
            P1.x += 0.07 * W
        poses = [(fs, P0, D0, az0), (fe, P1, D1, az1)]
        if move == "shake":
            rng = random.Random(zlib.crc32(str(shot.get("id", fs)).encode("utf-8")))
            amp = 0.012 * W
            poses = []
            for f in range(fs, fe + 1, 2):
                j = Vector((rng.uniform(-amp, amp), 0, rng.uniform(-amp, amp)))
                poses.append((f, P + j, D, 0.0))
            if poses[-1][0] != fe:
                poses.append((fe, P.copy(), D, 0.0))
        whip = shot.get("transition") == "whip" and fs > 1 and fe - fs > 2 * WHIP_FRAMES
        if whip:      # la caméra arrive de côté en décélérant (flou ajouté par assemble.py)
            f0, p0, d0, a0 = poses[0]
            f9, p9, d9, a9 = poses[-1]
            keep = [q for q in poses if q[0] > fs + WHIP_FRAMES]
            poses = []
            for k in range(WHIP_FRAMES + 1):
                u = k / max(1, fe - fs)
                base = p0.lerp(p9, u)
                base.x -= 1.1 * W * (1 - k / WHIP_FRAMES) ** 2
                poses.append((fs + k, base, d0 + (d9 - d0) * u, a0 + (a9 - a0) * u))
            poses += keep
        for f, p, d, az in poses:
            loc = cam_pose(p, d, az, elev)
            rot = look_rotation(loc, p, prev_rot)
            prev_rot = rot
            cam.location = loc
            cam.rotation_euler = rot
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_euler", frame=f)
        log(f"plan {shot.get('id')} {fs}-{fe} {shot.get('camera', {}).get('shot_type')} "
            f"move={move} D={D:.2f} m largeur={W:.2f} m")
    # linéaire dans un plan ; coupe nette car clés aux images adjacentes (fin / début de plan)
    force_interpolation(cam, "LINEAR")
    return cam


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def render_live(scene):
    """Rendu dans une vraie fenêtre Blender : chaque image s'affiche dès qu'elle est prête.
    Blender se ferme seul à la fin ; Échap ou fermer la fenêtre interrompt (reprise possible)."""
    prefs = bpy.context.preferences
    prefs.view.show_splash = False
    prefs.view.render_display_type = "WINDOW"
    total = scene.frame_end - scene.frame_start + 1

    def progress(sc, *_):
        log(f"image {sc.frame_current} affichee ({sc.frame_current - scene.frame_start + 1}/{total})")

    def quit_soon(*_):
        bpy.app.timers.register(lambda: bpy.ops.wm.quit_blender() and None, first_interval=1.5)

    bpy.app.handlers.render_write.append(progress)
    bpy.app.handlers.render_complete.append(quit_soon)
    bpy.app.handlers.render_cancel.append(quit_soon)

    def start():
        win = bpy.context.window_manager.windows[0]
        with bpy.context.temp_override(window=win):
            bpy.ops.render.render("INVOKE_DEFAULT", animation=True)
        return None
    bpy.app.timers.register(start, first_interval=1.0)


def main():
    t_start = time.time()
    args = parse_args()
    tl_path = os.path.abspath(args.timeline)
    with open(tl_path, encoding="utf-8") as fh:
        tl = json.load(fh)
    root = os.path.abspath(args.root)
    log(f"timeline {tl_path} (video_id={tl.get('video_id')}) racine={root}")

    scene = bpy.context.scene
    reset_scene()
    fps, total = setup_render(scene, tl, args)

    images = {}
    for key in ("mouth", "eyes"):
        p = os.path.join(root, "assets", "faces", f"{key}_atlas.png")
        if not os.path.isfile(p):
            raise FileNotFoundError(f"{p} manquant : lancer tools/make_face_atlas.py")
        img = bpy.data.images.load(p, check_existing=True)
        img.alpha_mode = "STRAIGHT"
        images[key] = img

    bg_lin, marks = build_set(scene, tl, root)
    build_lights(scene)
    cast = tl.get("cast") or []
    chars = {}
    for entry in cast:
        chars[entry["id"]] = make_character(entry, marks, images, args.preview, root, len(cast) > 1)
    if not chars:
        raise ValueError("timeline sans personnage (cast vide)")

    animate_mouths(chars, tl, fps, total)
    animate_eyes(chars, tl, fps, total)
    animate_life(chars, tl, fps, total)
    animate_actions(chars, tl, fps, total)
    animate_presence(chars, tl)
    build_props(tl)
    build_camera(scene, chars, tl, fps, total)
    set_interp("BEZIER")
    scene.frame_set(scene.frame_start)
    log(f"scene construite en {time.time() - t_start:.1f} s")

    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(args.save_blend), copy=True)
        log(f"scene sauvegardee : {args.save_blend}")
    if args.no_render:
        return
    if args.live:
        render_live(scene)
        return

    times = {}

    def on_pre(sc, *_):
        times["t"] = time.time()

    def on_post(sc, *_):
        log(f"image {sc.frame_current} rendue en {time.time() - times.get('t', time.time()):.2f} s")

    bpy.app.handlers.render_pre.append(on_pre)
    bpy.app.handlers.render_post.append(on_post)
    t0 = time.time()
    bpy.ops.render.render(animation=True)
    n = scene.frame_end - scene.frame_start + 1
    dt = time.time() - t0
    log(f"rendu termine : {n} images en {dt:.1f} s ({dt / max(n, 1):.2f} s/image) -> {args.out}")


if __name__ == "__main__":
    main()
