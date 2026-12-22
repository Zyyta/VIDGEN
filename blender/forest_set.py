"""Construit le décor de forêt (jour ou nuit) : sol en relief, troncs, plantes et rochers Poly Haven (CC0),
champignons, rayons de soleil ou filaments lumineux.

    blender -b --factory-startup -P blender/forest_set.py -- --mood day --still out.png [--save foret.blend]
"""
import argparse, math, random, sys
from pathlib import Path
import bmesh, bpy
from mathutils import Matrix, Vector, noise

ROOT = Path(__file__).resolve().parent.parent
NAT = ROOT / "assets" / "nature"
import runpy
runpy.run_path(str(ROOT / "blender" / "gpu_guard.py"))      # refuse tout rendu hors carte NVIDIA
ap = argparse.ArgumentParser()
ap.add_argument("--mood", choices=("day", "night", "fire", "dusk", "dawn"), default="day")
ap.add_argument("--still"); ap.add_argument("--save"); ap.add_argument("--percent", type=int, default=50)
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
GLOW = a.mood == "night"; FIRE = a.mood == "fire"; DUSK = a.mood == "dusk"; DAWN = a.mood == "dawn"; NIGHT = GLOW or FIRE
rng = random.Random(7)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def ground_z(x, y):
    flat = min(1.0, max(0.0, (math.hypot(x, y * 0.8) - 1.6) / 4.0))      # clairière plate pour les personnages
    return flat * (0.55 * noise.noise(Vector((x * .22, y * .22, 3))) + 0.10 * max(0, y - 2)) \
        + 0.025 * noise.noise(Vector((x * 1.7, y * 1.7, 0)))


def mat(name, base=(.5, .5, .5), rough=.7, emit=None, strength=0, sss=0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*base, 1); b.inputs["Roughness"].default_value = rough
    b.inputs["Subsurface Weight"].default_value = sss
    b.inputs["Subsurface Radius"].default_value = (.06, .03, .02)
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1); b.inputs["Emission Strength"].default_value = strength
    return m


def tex_mat(name, folder, scale, tint=(1, 1, 1), moss=False):
    m = mat(name); nt = m.node_tree; N = nt.nodes; L = nt.links; b = N["Principled BSDF"]
    uv = N.new("ShaderNodeTexCoord"); mp = N.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = scale
    L.new(uv.outputs["UV"], mp.inputs[0])
    def img(f, data):
        t = N.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(str(NAT / folder / f), check_existing=True)
        if data: t.image.colorspace_settings.name = "Non-Color"
        L.new(mp.outputs[0], t.inputs[0]); return t
    mul = N.new("ShaderNodeMix"); mul.data_type = "RGBA"; mul.blend_type = "MULTIPLY"; mul.inputs[0].default_value = 1
    L.new(img("Diffuse.jpg", False).outputs[0], mul.inputs[6]); mul.inputs[7].default_value = (*tint, 1)
    col = mul.outputs[2]
    if moss:                                       # mousse verte par plaques
        n = N.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = 2.2; n.inputs["Detail"].default_value = 12
        L.new(N.new("ShaderNodeNewGeometry").outputs["Position"], n.inputs["Vector"])
        r = N.new("ShaderNodeValToRGB"); r.color_ramp.elements[0].position = .46; r.color_ramp.elements[1].position = .78
        L.new(n.outputs[0], r.inputs[0])
        mx = N.new("ShaderNodeMix"); mx.data_type = "RGBA"; L.new(r.outputs[0], mx.inputs[0]); L.new(col, mx.inputs[6])
        t = N.new("ShaderNodeMix"); t.data_type = "RGBA"; t.blend_type = "MULTIPLY"; t.inputs[0].default_value = 1        # vert teinté par l'écorce, pas un aplat
        L.new(col, t.inputs[6]); t.inputs[7].default_value = (.75, 1.25, .28, 1); L.new(t.outputs[2], mx.inputs[7]); col = mx.outputs[2]
    L.new(col, b.inputs["Base Color"]); L.new(img("Rough.jpg", True).outputs[0], b.inputs["Roughness"])
    nm = N.new("ShaderNodeNormalMap"); nm.inputs["Strength"].default_value = 1.2
    L.new(img("nor_gl.jpg", True).outputs[0], nm.inputs["Color"]); L.new(nm.outputs[0], b.inputs["Normal"])
    return m


def mesh(name, bm, material):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.shade_smooth(); me.materials.append(material)
    o = bpy.data.objects.new(name, me); sc.collection.objects.link(o); return o


# --- sol
bm = bmesh.new(); uvl = bm.loops.layers.uv.new()
bmesh.ops.create_grid(bm, x_segments=200, y_segments=200, size=16)
for v in bm.verts:
    v.co.y += 7; v.co.z = ground_z(v.co.x, v.co.y)
for f in bm.faces:
    for l in f.loops: l[uvl].uv = (l.vert.co.x / 2.6, l.vert.co.y / 2.6)
mesh("sol", bm, tex_mat("sol", "forrest_ground_01", (1, 1, 1), (.70, .62, .46), moss=True))

# --- troncs (racines évasées, écorce photo, mousse)
bark = tex_mat("ecorce", "bark_brown_02", (2, 5, 1), (1, .85, .72), moss=True)


def trunk(x, y, r, h=11):
    bm = bmesh.new(); uvl = bm.loops.layers.uv.new(); n, rows = 40, 44; seed = rng.random() * 99; V = []
    lean = Vector((rng.uniform(-.06, .06), rng.uniform(-.05, .05)))
    for j in range(rows + 1):
        z = h * (j / rows) ** 1.7; row = []
        for i in range(n):
            t = 2 * math.pi * i / n; flare = math.exp(-z * 2.6 / (r * 3))
            rr = r * (1 - .035 * z) * (1 + flare * (.75 + .55 * math.sin(5 * t + seed)))
            rr *= 1 + .10 * noise.noise(Vector((math.cos(t) * 1.5 + seed, math.sin(t) * 1.5, z * .8)))
            row.append(bm.verts.new((x + lean.x * z + rr * math.cos(t), y + lean.y * z + rr * math.sin(t),
                                     ground_z(x, y) - .12 + z)))
        V.append(row)
    for j in range(rows):
        for i in range(n):
            f = bm.faces.new((V[j][i], V[j][(i + 1) % n], V[j + 1][(i + 1) % n], V[j + 1][i]))
            for l, (u, w) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                l[uvl].uv = (u / n, h * (w / rows) ** 1.7 / 11)
    mesh("tronc", bm, bark)


for x, y, r in ((-2.3, 3.2, .46), (2.7, 4.2, .55), (-4.6, 5.6, .5), (.5, 7.6, .48), (4.9, 7.2, .5), (-1.9, 9.6, .45),
                (2.2, 11.5, .5), (-5.6, 10.8, .55), (6.6, 12, .5), (-.4, 14, .5), (-3.6, 14.5, .5), (4.2, 15.6, .5)):
    trunk(x, y, r)


# --- modèles Poly Haven, instanciés (mémoire faible)
def load(name):
    old = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=str(NAT / name / f"{name}.gltf"))
    new = [o for o in bpy.data.objects if o not in old]; out = []
    for o in new:
        if o.type == "MESH":
            me = o.data; me.transform(Matrix.Translation(-Vector((o.matrix_world.translation.x, o.matrix_world.translation.y, 0)))
                                      @ o.matrix_world)
            out.append(me)
    for o in new: bpy.data.objects.remove(o)
    return out


def put(me, x, y, s, rot=None, sink=0.0):
    o = bpy.data.objects.new(me.name, me); sc.collection.objects.link(o)
    o.location = (x, y, ground_z(x, y) - sink); o.scale = (s * rng.uniform(.9, 1.1),) * 3
    o.rotation_euler = (rng.uniform(-.06, .06), rng.uniform(-.06, .06), rng.uniform(0, 6.28) if rot is None else rot)
    return o


def scatter(models, n, xr, yr, s, clear, sink=0.0):
    k = 0
    while k < n:
        x, y = rng.uniform(*xr), rng.uniform(*yr)
        if math.hypot(x, y * .9) < clear or (abs(x) < .9 and y < 0):
            k += .2; continue
        put(rng.choice(models), x, y, rng.uniform(*s), sink=sink); k += 1


fern = load("fern_02"); small = load("shrub_sorrel_01") + load("periwinkle_plant"); bush = load("shrub_02") + load("shrub_03")
scatter(fern, 90, (-7, 7), (1.3, 14), (1.0, 2.0), 1.9)
scatter(fern, 34, (-3.2, 3.2), (-.6, 3.4), (.8, 1.5), 1.45)
for fx, fy in ((-1.25, -1.9), (1.2, -2.1), (-1.5, -.9), (1.55, -.7)): put(rng.choice(fern), fx, fy, 1.1)
scatter(bush, 24, (-7, 7), (4, 15), (1.0, 1.8), 3.6)
scatter(small, 330, (-4.5, 4.5), (-1.8, 7), (.9, 1.9), 1.0)
scatter(load("rock_moss_set_01"), 16, (-5, 5), (1.2, 9), (.6, 1.3), 1.9, .05)
stump = load("tree_stump_01")[0]; put(stump, 1.65, 1.6, 1.1); put(stump, 0.0, -.62, .62, .4)
put(load("dead_tree_trunk")[0], -2.4, 1.9, 1.0, .5)

# --- champignons modélisés (pied + chapeau à lamelles)
cap = mat("chapeau", (.70, .16, .03), .28, sss=.25); stem = mat("pied", (.86, .74, .54), .6, sss=.3)
if GLOW:
    for m_, s_ in ((cap, .10), (stem, .45)):
        b = m_.node_tree.nodes["Principled BSDF"]
        b.inputs["Emission Color"].default_value = (.12, 1, .45, 1); b.inputs["Emission Strength"].default_value = s_


def lathe(name, prof, m_, seg=32):
    bm = bmesh.new(); rows = [[bm.verts.new((r * math.cos(6.2832 * i / seg), r * math.sin(6.2832 * i / seg), z))
                               for i in range(seg)] for r, z in prof]
    for p, q in zip(rows, rows[1:]):
        for i in range(seg): bm.faces.new((p[i], p[(i + 1) % seg], q[(i + 1) % seg], q[i]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5); bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = mesh(name, bm, m_); me = o.data; bpy.data.objects.remove(o); return me


caps = lathe("chapeau", [(.012, .15), (.05, .145), (.09, .135), (.10, .142), (.097, .158), (.08, .182), (.05, .200), (.02, .208), (0, .209)], cap)
stems = lathe("pied", [(.0, -.03), (.024, -.03), (.021, .03), (.015, .09), (.016, .155), (0, .156)], stem)


def mushroom(x, y, s):
    r, t = rng.uniform(0, 6.28), (rng.uniform(-.2, .2), rng.uniform(-.2, .2))
    for me in (stems, caps):
        o = bpy.data.objects.new(me.name, me); sc.collection.objects.link(o)
        o.location = (x, y, ground_z(x, y)); o.scale = (s,) * 3; o.rotation_euler = (*t, r)


for cx, cy, n in ((-.75, -.35, 6), (1.1, .5, 8), (-1.6, 1.3, 9), (1.9, 2.4, 10), (-1.75, 2.75, 9), (.4, 3.4, 7), (2.2, 3.5, 9)):
    for _ in range(n): mushroom(cx + rng.gauss(0, .16), cy + rng.gauss(0, .14), rng.uniform(.55, 1.5))

# --- nuit : filaments lumineux qui courent sur le sol jusqu'aux arbres
if GLOW:
    g = mat("filaments", (.1, .9, .4), .5, (.04, 1, .38), 3.2)
    cu = bpy.data.curves.new("filaments", "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = .0028; cu.materials.append(g)

    def vein(x, y, ang, n, w):
        pts = []
        for _ in range(n):
            pts.append((x, y, ground_z(x, y) + .012, w)); ang += rng.gauss(0, .33)
            x += .13 * math.cos(ang); y += .13 * math.sin(ang)
            if n > 8 and rng.random() < .16: vein(x, y, ang + rng.choice((-.8, .8)), n // 2, w * .65)
        sp = cu.splines.new("NURBS"); sp.points.add(len(pts) - 1); sp.use_endpoint_u = True; sp.order_u = 4
        for i, (p, (X, Y, Z, W)) in enumerate(zip(sp.points, pts)):
            p.co = (X, Y, Z, 1); p.radius = W * (1 - .8 * i / len(pts))      # s'affine vers la pointe
    for k in range(11): vein(rng.uniform(-.5, .5), rng.uniform(-.2, .9), 2 * math.pi * k / 16, 46, 1.5)
    sc.collection.objects.link(bpy.data.objects.new("filaments", cu))


# --- lumière, ciel, brume
def light(kind, name, loc, target, energy, color, **kw):
    d = bpy.data.lights.new(name, kind); d.energy = energy; d.color = color
    for k, v in kw.items(): setattr(d, k, v)
    o = bpy.data.objects.new(name, d); sc.collection.objects.link(o); o.location = loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


w = bpy.data.worlds.new("ciel"); sc.world = w; w.use_nodes = True; nt = w.node_tree
env = nt.nodes.new("ShaderNodeTexEnvironment"); env.image = bpy.data.images.load(str(NAT / "mossy_forest_2k.hdr"))
bgn = nt.nodes["Background"]; tint = nt.nodes.new("ShaderNodeMix"); tint.data_type = "RGBA"; tint.blend_type = "MULTIPLY"
tint.inputs[0].default_value = 1; nt.links.new(env.outputs[0], tint.inputs[6])
tint.inputs[7].default_value = (.10, .22, .55, 1) if NIGHT else (1, .55, .42, 1) if DUSK else (.62, .86, 1, 1) if DAWN else (.80, 1, .72, 1)
nt.links.new(tint.outputs[2], bgn.inputs[0]); bgn.inputs[1].default_value = .22 if NIGHT else .55
fog = mat("brume"); nt = fog.node_tree; nt.nodes.clear(); vs = nt.nodes.new("ShaderNodeVolumePrincipled")
vs.inputs["Density"].default_value = .024 if NIGHT else .007; vs.inputs["Anisotropy"].default_value = .55
vs.inputs["Color"].default_value = (.45, .65, 1, 1) if NIGHT else (1, .95, .8, 1)
nt.links.new(vs.outputs[0], nt.nodes.new("ShaderNodeOutputMaterial").inputs["Volume"])
bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1); fo = mesh("brume", bm, fog); fo.scale = (30, 26, 12); fo.location = (0, 9, 5)
if FIRE:
    fx, fy = 0.0, .93                                                 # feu derrière la souche, entre les personnages
    for k in range(6):
        bm = bmesh.new(); bmesh.ops.create_cone(bm, cap_ends=True, segments=14, radius1=.05, radius2=.035, depth=.55)
        lo = mesh("buche", bm, bark); an = k * 1.047; lo.location = (fx + .13 * math.cos(an), fy + .13 * math.sin(an), ground_z(fx, fy) + .13); lo.rotation_euler = (0, math.radians(-48), an)
    def flame_mat(name, low, high, power, alpha):
        """Flamme douce : dégradé du bas vers le haut, bords transparents, léger bruit."""
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; n = nt.nodes; n.clear(); L_ = nt.links.new
        out = n.new("ShaderNodeOutputMaterial"); mix = n.new("ShaderNodeMixShader"); em = n.new("ShaderNodeEmission"); tr = n.new("ShaderNodeBsdfTransparent")
        tc = n.new("ShaderNodeTexCoord"); sep = n.new("ShaderNodeSeparateXYZ"); ramp = n.new("ShaderNodeValToRGB"); lw = n.new("ShaderNodeLayerWeight"); inv = n.new("ShaderNodeMath"); pw = n.new("ShaderNodeMath"); mu = n.new("ShaderNodeMath"); top = n.new("ShaderNodeMapRange")
        ramp.color_ramp.elements[0].color = (*low, 1); ramp.color_ramp.elements[1].color = (*high, 1); ramp.color_ramp.elements[1].position = .85
        lw.inputs["Blend"].default_value = .5; inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1; pw.operation = "POWER"; pw.inputs[1].default_value = 1.5; mu.operation = "MULTIPLY"
        top.inputs["From Min"].default_value = .45; top.inputs["From Max"].default_value = 1; top.inputs["To Min"].default_value = alpha; top.inputs["To Max"].default_value = 0
        L_(tc.outputs["Generated"], sep.inputs[0]); L_(sep.outputs[2], ramp.inputs[0]); L_(ramp.outputs[0], em.inputs[0]); em.inputs[1].default_value = power
        L_(lw.outputs["Facing"], inv.inputs[1]); L_(inv.outputs[0], pw.inputs[0]); L_(pw.outputs[0], mu.inputs[0]); L_(sep.outputs[2], top.inputs["Value"]); L_(top.outputs[0], mu.inputs[1])
        L_(mu.outputs[0], mix.inputs[0]); L_(tr.outputs[0], mix.inputs[1]); L_(em.outputs[0], mix.inputs[2]); L_(mix.outputs[0], out.inputs[0]); m.surface_render_method = "BLENDED"; return m
    prof = [(.085 * math.sin(math.pi * (t / 24) ** .62) ** 1.0 * (1 - .25 * t / 24), .5 * t / 24) for t in range(25)]
    outer = flame_mat("flamme_ext", (1, .20, .005), (.85, .045, .0), 1.15, .8); inner = flame_mat("flamme_int", (1, .50, .04), (1, .22, .005), 1.9, .95)
    for k in range(11):
        core = k >= 7; lm = lathe("flamme", prof, inner if core else outer, 24); o = bpy.data.objects.new("flamme", lm); sc.collection.objects.link(o)
        for q in lm.polygons: q.use_smooth = True
        r_ = .05 if core else .12; an = k * 2.4; x0, y0 = fx + r_ * math.cos(an), fy + r_ * math.sin(an); o.location = (x0, y0, ground_z(fx, fy) + .06); s0 = rng.uniform(.5, .75) if core else rng.uniform(.75, 1.3)
        for f in range(1, 3000, 3):
            h_ = rng.uniform(.65, 1.25); o.scale = (s0 * (1.5 - .4 * h_), s0 * (1.5 - .4 * h_), s0 * h_); o.rotation_euler = (rng.uniform(-.16, .16), rng.uniform(-.16, .16), an); o.keyframe_insert("scale", frame=f); o.keyframe_insert("rotation_euler", frame=f)
        o.visible_shadow = False
    em_ = mat("braise", (.9, .12, .02), .8, (1, .16, .02), 5)
    for k in range(26):
        bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=1, radius=rng.uniform(.012, .03)); b_ = mesh("braise", bm, em_); an = rng.uniform(0, 6.28); r_ = rng.uniform(0, .2); b_.location = (fx + r_ * math.cos(an), fy + r_ * math.sin(an), ground_z(fx, fy) + .02)
    light("POINT", "feu", (fx, fy, .55), (0, 0, 0), 60, (1, .42, .10), shadow_soft_size=.25)
    L = bpy.data.lights["feu"]
    for f in range(1, 3000, 3): L.energy = rng.uniform(48, 74); L.keyframe_insert("energy", frame=f)
    light("SUN", "lune", (4, 9, 10), (0, 0, 0), .7, (.45, .62, 1), angle=.02)
    light("AREA", "face", (-2.2, -3.2, 2.6), (0, 0, .7), 160, (1, .76, .52), size=2)
elif DAWN:
    light("SUN", "soleil", (-7, 8, 4.6), (0, 0, 0), 9, (1, .82, .64), angle=.03)
    light("AREA", "face", (-2.4, -3.4, 2.8), (0, 0, .8), 165, (1, .95, .92), size=2.5)
elif DUSK:
    light("SUN", "soleil", (6.5, 9, 3.6), (0, 0, 0), 7.5, (1, .42, .16), angle=.02)
    light("AREA", "face", (-2.4, -3.4, 2.8), (0, 0, .8), 110, (1, .78, .66), size=2.5)
elif NIGHT:
    light("SUN", "lune", (4, 9, 10), (0, 0, 0), 1.1, (.45, .62, 1), angle=.02)
    light("AREA", "face", (-2.2, -3.2, 2.6), (0, 0, .7), 105, (.88, .88, 1), size=2)
    light("AREA", "lueur", (0, .3, .05), (0, .3, 3), 14, (.12, 1, .45), size=2.5)
else:
    light("SUN", "soleil", (4.5, 9, 9), (0, 0, 0), 9.0, (1, .78, .46), angle=.012)
    light("AREA", "face", (-2.4, -3.4, 2.8), (0, 0, .8), 130, (1, .93, .84), size=2.5)
    light("AREA", "contour", (2.6, 2.4, 2.6), (0, 0, .9), 90, (1, .82, .55), size=1.2)

cam = bpy.data.cameras.new("cam"); cam.lens = 42; cam.sensor_fit = "VERTICAL"; cam.sensor_height = 36
cam.dof.use_dof = True; cam.dof.focus_distance = 4.3; cam.dof.aperture_fstop = 1.6
co = bpy.data.objects.new("cam", cam); sc.collection.objects.link(co); sc.camera = co
co.location = (0, -4.4, 1.15); co.rotation_euler = (Vector((0, 2, .95)) - co.location).to_track_quat("-Z", "Y").to_euler()
sc.render.engine = "BLENDER_EEVEE"; sc.eevee.taa_render_samples = 48; sc.eevee.use_raytracing = True
sc.eevee.use_volumetric_shadows = True; sc.eevee.volumetric_tile_size = "4"; sc.eevee.volumetric_end = 30
sc.view_settings.view_transform = "AgX"; sc.view_settings.look = "AgX - High Contrast" if not NIGHT else "AgX - Punchy"
sc.view_settings.exposure = .25 if not NIGHT else .9
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1080, 1920, a.percent
if a.save: bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.save).resolve()), compress=True)
if a.still:
    import time; t = time.time(); sc.render.filepath = str(Path(a.still).resolve()); bpy.ops.render.render(write_still=True)
    print(f"[foret] {a.mood} rendu en {time.time() - t:.1f} s, {len(sc.objects)} objets")
