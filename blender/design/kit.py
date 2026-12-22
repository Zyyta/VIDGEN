import bpy, bmesh, math, random, sys
from mathutils import Vector, Matrix, Euler, Quaternion
ROOT="C:/Users/firas/Desktop/vid/"; TAU=2*math.pi; sc=bpy.context.scene; V=Vector; CLAY=False; CUR=[]
for o in list(bpy.data.objects): bpy.data.objects.remove(o)

def srgb(h): return (*[((c/255+.055)/1.055)**2.4 if c>10 else c/255/12.92 for c in (int(h[i:i+2],16) for i in (0,2,4))],1)
def bsdf(m): return next(n for n in m.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
def claybump(m,amt=1.0):
    N,L=m.node_tree.nodes,m.node_tree.links; co=N.new("ShaderNodeTexCoord").outputs["Object"]; last=None
    for sca,dist,st in ((3.5,.05,.5),(16,.012,.35)):
        n=N.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value=sca; n.inputs["Detail"].default_value=3; L.new(co,n.inputs["Vector"])
        b=N.new("ShaderNodeBump"); b.inputs["Strength"].default_value=st*amt; b.inputs["Distance"].default_value=dist; L.new(n.outputs[0],b.inputs["Height"])
        if last: L.new(last,b.inputs["Normal"])
        last=b.outputs[0]
    w=N.new("ShaderNodeTexWave"); w.wave_type="RINGS"; w.inputs["Scale"].default_value=14; w.inputs["Distortion"].default_value=5; w.inputs["Detail"].default_value=1; L.new(co,w.inputs["Vector"])   # empreintes de doigts
    k=N.new("ShaderNodeTexNoise"); k.inputs["Scale"].default_value=4; r=N.new("ShaderNodeValToRGB"); r.color_ramp.elements[0].position=.52; r.color_ramp.elements[1].position=.62; L.new(co,k.inputs["Vector"]); L.new(k.outputs[0],r.inputs[0])
    x=N.new("ShaderNodeMath"); x.operation="MULTIPLY"; L.new(w.outputs[0],x.inputs[0]); L.new(r.outputs[0],x.inputs[1])
    b=N.new("ShaderNodeBump"); b.inputs["Strength"].default_value=.35*amt; b.inputs["Distance"].default_value=.006; L.new(x.outputs[0],b.inputs["Height"]); L.new(last,b.inputs["Normal"]); L.new(b.outputs[0],bsdf(m).inputs["Normal"])
def M(name,c,rough=.38,coat=.25,sss=.12,metal=0,c2=None,emit=0,clay=None):
    m=bpy.data.materials.new(name); m.use_nodes=True; b=bsdf(m); b.inputs["Base Color"].default_value=srgb(c); b.inputs["Roughness"].default_value=rough; b.inputs["Coat Weight"].default_value=coat; b.inputs["Metallic"].default_value=metal
    b.inputs["Subsurface Weight"].default_value=sss; b.inputs["Subsurface Radius"].default_value=(1,.4,.25); b.inputs["Subsurface Scale"].default_value=.05
    if emit: b.inputs["Emission Color"].default_value=srgb(c); b.inputs["Emission Strength"].default_value=emit
    if c2:
        N,L=m.node_tree.nodes,m.node_tree.links; t=N.new("ShaderNodeTexCoord"); s=N.new("ShaderNodeSeparateXYZ"); L.new(t.outputs["Generated"],s.inputs[0]); r=N.new("ShaderNodeValToRGB"); r.color_ramp.elements[0].color=srgb(c2); r.color_ramp.elements[1].color=srgb(c); r.color_ramp.elements[1].position=.55; L.new(s.outputs[2],r.inputs[0]); L.new(r.outputs[0],b.inputs["Base Color"])
    if (CLAY if clay is None else clay): b.inputs["Roughness"].default_value=.62; b.inputs["Coat Weight"].default_value=.06; claybump(m)
    return m
def add(o,m=None):
    sc.collection.objects.link(o) if o.name not in sc.collection.objects else None
    if m: o.data.materials.append(m)
    if o.type=="MESH": o.data.polygons.foreach_set("use_smooth",[True]*len(o.data.polygons))
    CUR.append(o); return o
def mesh(name,v,f,m=None):
    me=bpy.data.meshes.new(name); me.from_pydata(v,[],f); me.update(); return add(bpy.data.objects.new(name,me),m)
def ball(p,s,m,seg=48,rot=None):
    bm=bmesh.new(); bmesh.ops.create_uvsphere(bm,u_segments=seg,v_segments=seg//2,radius=1); me=bpy.data.meshes.new("b"); bm.to_mesh(me); o=add(bpy.data.objects.new("b",me),m); o.location=p; o.scale=s if hasattr(s,"__len__") else (s,)*3
    if rot: o.rotation_euler=rot
    return o
def box(p,s,m,bev=.02,rot=None):
    bm=bmesh.new(); bmesh.ops.create_cube(bm,size=1); me=bpy.data.meshes.new("x"); bm.to_mesh(me); 
    for v in me.vertices: v.co=V((v.co.x*s[0],v.co.y*s[1],v.co.z*s[2]))
    o=add(bpy.data.objects.new("x",me),m); o.location=p; b=o.modifiers.new("b","BEVEL"); b.width=bev; b.segments=4
    if rot: o.rotation_euler=rot
    return o
def lathe(prof,m,p=(0,0,0),seg=64,thick=0,rot=None):
    n=len(prof); v=[(r*math.cos(TAU*i/seg),r*math.sin(TAU*i/seg),z) for r,z in prof for i in range(seg)]; f=[(j*seg+i,j*seg+(i+1)%seg,(j+1)*seg+(i+1)%seg,(j+1)*seg+i) for j in range(n-1) for i in range(seg)]
    o=mesh("l",v,f,m); o.location=p
    if thick: s=o.modifiers.new("s","SOLIDIFY"); s.thickness=thick
    s=o.modifiers.new("ss","SUBSURF"); s.levels=s.render_levels=1
    if rot: o.rotation_euler=rot
    return o
def tube(pts,rad,m,res=12):
    c=bpy.data.curves.new("t","CURVE"); c.dimensions="3D"; c.bevel_depth=1; c.bevel_resolution=8; c.use_fill_caps=True; s=c.splines.new("BEZIER"); s.bezier_points.add(len(pts)-1); s.resolution_u=res
    for i,(b,p) in enumerate(zip(s.bezier_points,pts)): b.co=p; b.handle_left_type=b.handle_right_type="AUTO"; b.radius=rad[i] if hasattr(rad,"__len__") else rad
    return add(bpy.data.objects.new("t",c),m)
def blobmesh(chains,m,vox=.008,smooth=5):
    """chaînes de sphères fondues en un seul maillage lisse (mains, chaussures)"""
    bm=bmesh.new()
    for pts in chains:
        for (p,r),(q,s) in zip(pts,pts[1:]) if len(pts)>1 else [(pts[0],pts[0])]:
            p,q=V(p),V(q); n=max(2,int((q-p).length/(min(r,s)*.3))+1)
            for i in range(n):
                t=i/(n-1); bmesh.ops.create_icosphere(bm,subdivisions=2,radius=r+(s-r)*t,matrix=Matrix.Translation(p.lerp(q,t)))
    me=bpy.data.meshes.new("h"); bm.to_mesh(me); o=add(bpy.data.objects.new("h",me),m); r=o.modifiers.new("r","REMESH"); r.mode="VOXEL"; r.voxel_size=vox; r.use_smooth_shade=True; s=o.modifiers.new("s","SMOOTH"); s.iterations=smooth; s.factor=.5; return o
def hand(at,zdir,palm,pose,m,cuff,size=1.0,side=1):
    """zdir : direction des doigts ; palm : vers où regarde la paume"""
    z=V(zdir).normalized(); y=-(V(palm)-V(palm).dot(z)*z).normalized(); x=y.cross(z); R=Matrix((x*side,y,z)).transposed().to_4x4(); C=[[((-.03,0,.05),.05),((-.035,0,.10),.045)],[((.03,0,.05),.05),((.035,0,.10),.045)]]
    up=dict(open=(1,1,1),point=(1,0,0),fist=(0,0,0),peace=(1,1,0)).get(pose,(1,1,1))
    for k,(fx,u) in enumerate(zip((.052,0,-.052),up)):
        C.append([((fx,0,.12),.029),((fx*1.45,-.008,.185),.028),((fx*1.7,-.02,.235),.026)] if u else [((fx,-.005,.13),.03),((fx,-.055,.14),.03),((fx,-.065,.085),.028)])
    C.append([((.06,-.005,.04),.032),((.115,-.015,.09),.029),((.13,-.02,.125),.026)] if pose!="fist" else [((.06,-.02,.05),.03),((.045,-.085,.09),.028),((.0,-.09,.10),.026)])
    o=blobmesh(C,m); t=lathe([(.036,-.012),(.05,-.012),(.056,.005),(.05,.024),(.036,.024)],cuff)
    for a in (o,t): a.matrix_world=Matrix.Translation(V(at))@R@Matrix.Scale(size,4)
def shoe(p,yaw,m,sole,size=1.0):
    up=blobmesh([[((0,-.13,.075),.068),((0,-.03,.085),.066),((0,.06,.09),.06)],[((0,.045,.10),.055),((0,.05,.16),.05)]],m,.009,6); so=blobmesh([[((0,-.14,0),.078),((0,0,0),.066),((0,.07,0),.07)]],sole,.009,4)
    lace=[tube([(-.045,y,z),(0,y-.006,z+.017),(.045,y,z)],.009,sole) for y,z in ((-.075,.142),(-.035,.15),(.0,.158))]
    toe=ball((0,-.165,.055),(.058,.045,.04),sole)
    T=Matrix.Translation(V(p))@Matrix.Rotation(yaw,4,"Z")@Matrix.Scale(size,4)
    for o in [up,*lace,toe]: o.matrix_world=T@o.matrix_basis
    so.matrix_world=T@Matrix.Translation((0,0,.026))@Matrix.Diagonal((1.0,1.02,.42,1))
def hit(x,z,y0=-2.0):
    dg=bpy.context.evaluated_depsgraph_get(); ok,p,n,*_=sc.ray_cast(dg,V((x,y0,z)),V((0,1,0)),distance=2.6); return (p,n) if ok else None
class Skin:
    """profondeur de la surface devant la caméra, mémorisée avant de poser le visage"""
    def __init__(s): bpy.context.view_layer.update(); s.last=0; s.mem={}
    def y(s,x,z):
        k=(round(x,3),round(z,3))
        if k not in s.mem:
            h=hit(x,z); s.mem[k]=h[0].y if h else None
        r=s.mem[k]
        if r is None: r=s.last+.0
        s.last=r; return r
def eyemat(iris,g,scale=1.0):
    m=bpy.data.materials.new("oeil"); m.use_nodes=True; N,L=m.node_tree.nodes,m.node_tree.links; b=bsdf(m); b.inputs["Roughness"].default_value=.12; b.inputs["Coat Weight"].default_value=1
    t=N.new("ShaderNodeTexCoord").outputs["Object"]; no=N.new("ShaderNodeVectorMath"); no.operation="NORMALIZE"; L.new(t,no.inputs[0])
    def dot(d):
        n=N.new("ShaderNodeVectorMath"); n.operation="DOT_PRODUCT"; n.inputs[1].default_value=V(d).normalized(); L.new(no.outputs[0],n.inputs[0]); return n.outputs["Value"]
    r=N.new("ShaderNodeValToRGB"); e=r.color_ramp.elements; c=lambda a: math.cos(a*scale)
    for p,col in ((c(.60),"FFFFFF"),(c(.585),"201410"),(c(.545),"201410"),(c(.52),iris),(c(.36),iris),(c(.345),"0A0808")):
        x=e.new(p); x.color=srgb(col)
    e.remove(e[0]); e.remove(e[-1]) if e[-1].position==1 else None
    L.new(dot((g[0],-1,g[1])),r.inputs[0]); L.new(r.outputs[0],b.inputs["Base Color"])
    q=N.new("ShaderNodeValToRGB"); q.color_ramp.elements[0].position=c(.17); q.color_ramp.elements[1].position=c(.155); L.new(dot((g[0]-.28,-1,g[1]+.30)),q.inputs[0]); b.inputs["Emission Color"].default_value=(1,1,1,1); L.new(q.outputs[0],b.inputs["Emission Strength"]); return m
def eye(p,R,iris,gaze,lidmat,top=.75,bot=.95,tilt=0,sy=.8,sz=1.12,pupil=1.0):
    ball(p,(R,R*sy,R*sz),eyemat(iris,gaze,pupil),64)
    for up,op in ((1,top),(-1,bot)):
        if op>=1: continue
        a=op*1.35; bm=bmesh.new(); bmesh.ops.create_uvsphere(bm,u_segments=64,v_segments=48,radius=1.05); n=V((-math.sin(tilt)*1.0,math.sin(a),math.cos(a)*up)).normalized() if up>0 else V((0,math.sin(a),-math.cos(a)))
        bmesh.ops.bisect_plane(bm,geom=bm.verts[:]+bm.edges[:]+bm.faces[:],plane_co=(0,0,0),plane_no=n,clear_inner=True); me=bpy.data.meshes.new("lid"); bm.to_mesh(me); o=add(bpy.data.objects.new("lid",me),lidmat); o.location=p; o.scale=(R,R*sy,R*sz); s=o.modifiers.new("s","SOLIDIFY"); s.thickness=.09; s.offset=1
def patch(S,cx,zf,off,m,nu=36,nv=10,u0=-1,u1=1,w=1):
    v=[]
    for i in range(nu+1):
        u=u0+(u1-u0)*i/nu; lo,hi=zf(u)
        for j in range(nv+1): x=cx+w*u; z=lo+(hi-lo)*j/nv; v.append((x,S.y(x,z)-off,z))
    n=nv+1; return mesh("p",v,[(i*n+j,(i+1)*n+j,(i+1)*n+j+1,i*n+j+1) for i in range(nu) for j in range(nv)],m)
def mouth(S,cx,cz,w,up,lo,lip,teeth=6,th=.05,low=0,tongue=.5,rim=.016,off=.012):
    Z=lambda f,u: cz+f(u); dark=M("gorge","3A0A12",.6,0,0,clay=False); ivory=M("dents","FFF8EA",.22,.6,.2,clay=False); pink=M("langue","EE5A6B",.35,.4,.3,clay=False)
    patch(S,cx,lambda u:(Z(lo,u),Z(up,u)),off,dark,w=w)
    if tongue:
        def tz(u): b=Z(lo,u); h=max(0,1-((u-.05)/.62)**2)**.5; return b,min(b+(Z(up,.0)-Z(lo,0))*tongue*h,Z(up,u))
        patch(S,cx,tz,off+.006,pink,u0=-.56,u1=.66,w=w)
    for k in range(teeth):
        a,b=-.93+1.86*k/teeth,-.93+1.86*(k+1)/teeth; g=.007; mid=(a+b)/2; hw=(b-a)/2-g
        def zt(u,mid=mid,hw=hw):
            t=Z(up,u); r=max(0,1-abs((u-mid)/hw)**5)**.4; return max(t-th*(.55+.45*r)*(1-.22*abs(mid)),Z(lo,u)),t
        patch(S,cx,zt,off+.010,ivory,8,6,a+g,b-g,w)
        if low:
            def zb(u): t=Z(lo,u); return t,min(t+low,Z(up,u)-.002)
            patch(S,cx,zb,off+.008,ivory,8,5,a+g,b-g,w)
    pts=[(u,up) for u in [-1+i/16 for i in range(33)]]+[(u,lo) for u in [1-i/16 for i in range(1,32)]]; P=[(cx+w*u,S.y(cx+w*u,Z(f,u))-off*.7,Z(f,u)) for u,f in pts]
    c=bpy.data.curves.new("levre","CURVE"); c.dimensions="3D"; c.bevel_depth=rim; c.bevel_resolution=6; s=c.splines.new("POLY"); s.points.add(len(P)-1); s.use_cyclic_u=True
    for q,p in zip(s.points,P): q.co=(*p,1)
    add(bpy.data.objects.new("levre",c),lip)
def brow(S,cx,cz,w,ang,arch,m,r=.022,off=.03):
    P=[]; 
    for i in range(7):
        u=-1+i/3; x=cx+w*u; z=cz+ang*w*u+arch*(1-u*u); P.append((x,S.y(x,z)-off,z))
    tube(P,[r*(.45+.55*(1-abs(-1+i/3)**2.5)) for i in range(7)],m)
def cheeks(S,pts,m,r=.06):
    for x,z in pts: ball((x,S.y(x,z)+.004,z),(r,.02,r*.7),m)
def sweep(pts,rad,m,sec=lambda a:1,seg=72,name="s"):
    v=[]; n=len(pts); pts=[V(p) for p in pts]
    for i,p in enumerate(pts):
        t=(pts[min(n-1,i+1)]-pts[max(0,i-1)]).normalized(); b=V((0,1,0)); x=b.cross(t).normalized()
        for k in range(seg): a=TAU*k/seg; v.append(p+(x*math.cos(a)+b*math.sin(a))*rad[i]*sec(a))
    f=[(j*seg+i,j*seg+(i+1)%seg,(j+1)*seg+(i+1)%seg,(j+1)*seg+i) for j in range(n-1) for i in range(seg)]; f+=[tuple(range(seg))[::-1],tuple((n-1)*seg+i for i in range(seg))]; return mesh(name,v,f,m)
def prop(n,scale,z,claymat=None):
    with bpy.data.libraries.load(ROOT+f"assets/props/{n}.blend") as (a,b): b.collections=["PROP"]
    out=[]
    sc.collection.children.link(b.collections[0]); bpy.context.view_layer.update(); src=[(o,o.matrix_world.copy()) for o in b.collections[0].all_objects if o.data]; sc.collection.children.unlink(b.collections[0])
    for o,w0 in src:
        o.data=o.data.copy(); mw=Matrix.Translation((0,0,z))@Matrix.Scale(scale,4)@w0; o.parent=None; add(o); o.matrix_world=mw; out.append(o)
        if claymat:
            k=o.data.materials[0].name.split(".")[0]
            if k in claymat: o.data.materials[0]=claymat[k]
    bpy.context.view_layer.update(); return out
def carve(o,test):
    """retire les grains sous le visage"""
    bm=bmesh.new(); bm.from_mesh(o.data); mw=o.matrix_world; seen=set(); kill=[]
    for v0 in bm.verts:
        if v0 in seen: continue
        isl=[v0]; seen.add(v0)
        for v in isl:
            for e in v.link_edges:
                w=e.other_vert(v)
                if w not in seen: seen.add(w); isl.append(w)
        c=sum((mw@v.co for v in isl),V())/len(isl)
        if test(c): kill+=isl
    bmesh.ops.delete(bm,geom=kill,context="VERTS"); bm.to_mesh(o.data); bm.free()
PARK=[0]
def done(loc=(0,0,0),yaw=0,scale=1,lean=0):
    """regroupe ce qui vient d'être modélisé ; renvoie de quoi le placer à la fin"""
    global CUR
    e=bpy.data.objects.new("perso",None); sc.collection.objects.link(e); bpy.context.view_layer.update()
    for o in CUR:
        if o.parent is None: w=o.matrix_world.copy(); o.parent=e; o.matrix_world=w
    CUR.clear(); PARK[0]+=1; e.location=(100*PARK[0],0,0); bpy.context.view_layer.update(); return e,(loc,yaw,scale,lean)
def settle(L):
    for e,(loc,yaw,s,lean) in L: e.location=loc; e.rotation_euler=(0,lean,yaw); e.scale=(s,)*3
def light(kind,p,at,power,size=1,col="FFFFFF",spot=60,shadow=True):
    d=bpy.data.lights.new("l",kind); d.energy=power; d.color=srgb(col)[:3]; d.use_shadow=shadow
    if kind=="AREA": d.size=size
    if kind=="SPOT": d.spot_size=math.radians(spot); d.spot_blend=.35; d.shadow_soft_size=size
    if kind=="POINT": d.shadow_soft_size=size
    o=bpy.data.objects.new("l",d); sc.collection.objects.link(o); o.location=p; o.rotation_euler=(V(at)-V(p)).to_track_quat("-Z","Y").to_euler(); return o
def camera(p,at,lens=50,f=2.8,focus=None,roll=0):
    d=bpy.data.cameras.new("c"); o=bpy.data.objects.new("c",d); sc.collection.objects.link(o); o.location=p; q=(V(at)-V(p)).to_track_quat("-Z","Y"); o.rotation_euler=(q@Quaternion((0,0,1),roll)).to_euler(); d.lens=lens; d.sensor_fit="VERTICAL"; d.sensor_height=36; d.dof.use_dof=True; d.dof.aperture_fstop=f; d.dof.focus_distance=(V(focus or at)-V(p)).length; sc.camera=o
def world(c,s=1):
    w=bpy.data.worlds.new("w"); sc.world=w; w.use_nodes=True; b=w.node_tree.nodes["Background"]; b.inputs[0].default_value=srgb(c); b.inputs[1].default_value=s; return w
def shoot(path,look="None",view="Khronos PBR Neutral",exp=0,pct=100):
    sc.render.engine="BLENDER_EEVEE"; sc.eevee.taa_render_samples=48; sc.eevee.use_raytracing=True; sc.eevee.use_shadows=True; sc.render.resolution_x,sc.render.resolution_y=1080,1920; sc.render.resolution_percentage=pct; sc.view_settings.view_transform=view; sc.view_settings.exposure=exp
    try: sc.view_settings.look=look
    except TypeError: pass
    sc.render.image_settings.file_format="PNG"; sc.render.filepath=path; bpy.ops.render.render(write_still=True); print("OK",path)
