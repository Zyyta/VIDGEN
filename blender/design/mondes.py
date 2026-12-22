import sys; A=sys.argv[sys.argv.index("--")+1:]; W,OUT=A[0],A[1]; D="C:/Users/firas/Desktop/vid/blender/design/"
exec(open(D+"kit.py",encoding="utf-8").read()); CLAY=W=="B"; exec(open(D+"cast.py",encoding="utf-8").read()); random.seed(4); PCT=int(A[2]) if len(A)>2 else 100
up=(0,0,1); fw=(0,-1,0)
def tiles(c,j,s=.34):
    m=M("carreaux",c,.18,.6,0); N,L=m.node_tree.nodes,m.node_tree.links; t=N.new("ShaderNodeTexCoord"); mp=N.new("ShaderNodeMapping"); mp.inputs["Rotation"].default_value=(math.pi/2,0,0); b=N.new("ShaderNodeTexBrick"); b.offset=0; b.inputs["Scale"].default_value=1; b.inputs["Brick Width"].default_value=s; b.inputs["Row Height"].default_value=s; b.inputs["Mortar Size"].default_value=.010; b.inputs["Mortar Smooth"].default_value=.4
    b.inputs["Color1"].default_value=srgb(c); b.inputs["Color2"].default_value=srgb(c); b.inputs["Mortar"].default_value=srgb(j); L.new(t.outputs["Object"],mp.inputs[0]); L.new(mp.outputs[0],b.inputs[0]); L.new(b.outputs[0],bsdf(m).inputs["Base Color"]); u=N.new("ShaderNodeBump"); u.invert=True; u.inputs["Strength"].default_value=.6; u.inputs["Distance"].default_value=.012; L.new(b.outputs["Fac"],u.inputs["Height"]); L.new(u.outputs[0],bsdf(m).inputs["Normal"]); return m
if W=="A":
    fraise(dict(gaze=(.42,.10),lid=.60,ba=-.30,mouth="grin",sweat=True,arms=[([(-.36,0,.70),(-.54,-.16,.50),(-.27,-.44,.49)],(1,-.05,.22),(0,1,0),"open",-1),([(.36,0,.66),(.55,-.04,.52),(.33,-.30,.50)],(-1,-.2,.1),(0,.6,-1),"fist",1)])); F=done((-.06,-.35,0),.08,1.0)
    banane(dict(gaze=(-.45,-.12),lid=.62,tilt=-.25,ba=.42,mouth="talk",arms=[([(-.20,0,.62),(-.36,-.28,.56),(-.20,-.52,.80)],(-1,-.12,.05),(0,0,-1),"point",-1),([(.22,0,.60),(.46,.0,.50),(.27,-.12,.40)],(-1,-.2,-.1),(0,.5,-1),"fist",1)])); B=done((.66,.40,0),-.16,1.10)
    tomate(dict(gaze=(.35,-.02),arms=[([(-.44,0,.55),(-.62,-.08,.48),(-.40,-.44,.50)],(.55,.1,1),(.6,.6,0),"open",-1),([(.44,0,.55),(.62,-.08,.48),(.40,-.44,.50)],(-.55,.1,1),(-.6,.6,0),"open",1)])); T=done((-.80,.30,0),.32,.86)
    wall=box((0,2.3,2),(9,.1,6),tiles("19B5B0","0C8A88"),.0); top=box((0,.7,-.06),(9,3.4,.12),M("plan","FFE3A6",.28,.5,0),.05); box((0,-1.02,-.5),(9,.1,.8),M("meuble","FF7A59",.4,.3,0),.02)
    sh=M("etagere","FFFFFF",.4,.3,0); box((0,2.05,2.28),(9,.42,.07),sh,.02)
    jar=[(0,0),(.17,0),(.19,.03),(.19,.34),(.15,.40),(.13,.42)]; lid=[(0,.50),(.12,.50),(.15,.48),(.15,.42),(0,.42)]
    for x,c,s in ((-1.05,"FF5C7A",1.1),(-.60,"FFC928",.9),(-.18,"FFFFFF",1.15),(.98,"7C5CFF",1.05)): lathe(jar,M("bocal",c,.15,.8,.1),(x,2.0,2.32)).scale=(s,)*3; lathe(lid,M("bouchon","F4F4F4",.4,.2),(x,2.0,2.32)).scale=(s,)*3
    lathe([(.0,0),(.14,0),(.19,.24),(.21,.26)],M("pot","FF7A59",.4,.3),(.48,2.0,2.32),thick=.02); g=M("plante","2FA84F",.4,.3,.2)
    for i in range(16): a=i*2.4; ball((.48+.17*math.cos(a)*(i%3+1)/3,2.0+.12*math.sin(a),2.64+.035*(i%5)),(.11,.05,.10),g,20,(0,.6*math.cos(a),a))
    lathe([(.0,.62),(.05,.62),(.06,.52),(.12,.48),(.42,.10),(.46,0)],M("lampe","FFC928",.3,.6),(.10,.9,2.62),thick=.02); tube([(.10,.9,3.2),(.10,.9,5)],.012,M("fil","333333")); ball((.10,.9,2.70),.12,M("ampoule","FFF1C4",.4,0,0,emit=6))
    bd=box((-1.18,1.45,.62),(.62,.07,1.2),M("planche","D98E4A",.5,.15,0),.05,(-.13,0,.05)); lathe([(0,0),(.20,0),(.40,.20),(.44,.24)],M("saladier","FFFFFF",.2,.7),(1.22,1.25,0),thick=.025)
    for i in range(6): a=i*TAU/5; ball((1.22+(.2*math.cos(a) if i<5 else 0),1.25+(.2*math.sin(a) if i<5 else 0),.27+(.12 if i==5 else 0)),(.15,.12,.12),M("citron","C8E83A",.35,.4,.2),32,(0,.3,a))
    settle([F,B,T]); world("CFEFFF",.55); light("AREA",(-2.4,-3.2,3.6),(0,0,.8),205,2.2,"FFF3E0"); light("AREA",(2.8,-1.6,1.8),(0,0,.9),70,2.5,"BFD9FF"); light("AREA",(1.6,2.0,3.0),(0,.2,1),150,1.0,"FFE0B0"); light("AREA",(-1.8,1.8,2.4),(-.3,.2,.9),90,.8,"9FF5FF"); light("POINT",(.10,.9,2.45),(0,0,0),18,.15,"FFE3A0")
    camera((-.10,-5.9,1.15),(-.05,0,1.12),53,1.8,(-.1,-.6,1.0),.02); shoot(OUT,pct=PCT)
if W=="B":
    fraise(dict(gaze=(.42,.10),lid=.60,ba=-.30,mouth="grin",arms=[([(-.36,0,.70),(-.54,-.16,.50),(-.27,-.44,.49)],(1,-.05,.22),(0,1,0),"open",-1),([(.36,0,.66),(.55,-.04,.52),(.33,-.30,.50)],(-1,-.2,.1),(0,.6,-1),"fist",1)])); F=done((-.06,-.35,0),.08,1.0,.03)
    banane(dict(gaze=(-.45,-.12),lid=.62,tilt=-.25,ba=.42,mouth="talk",arms=[([(-.20,0,.62),(-.36,-.28,.56),(-.20,-.52,.80)],(-1,-.12,.05),(0,0,-1),"point",-1),([(.22,0,.60),(.46,.0,.50),(.27,-.12,.40)],(-1,-.2,-.1),(0,.5,-1),"fist",1)])); B=done((.66,.40,0),-.16,1.10)
    tomate(dict(gaze=(.35,-.02),arms=[([(-.44,0,.55),(-.62,-.08,.48),(-.40,-.44,.50)],(.55,.1,1),(.6,.6,0),"open",-1),([(.44,0,.55),(.62,-.08,.48),(.40,-.44,.50)],(-.55,.1,1),(-.6,.6,0),"open",1)])); T=done((-.80,.30,0),.32,.86)
    def paper(c,rough=.9):
        m=M("papier",c,rough,0,0,clay=False); N,L=m.node_tree.nodes,m.node_tree.links; n=N.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value=60; n.inputs["Detail"].default_value=6; L.new(N.new("ShaderNodeTexCoord").outputs["Object"],n.inputs["Vector"]); b=N.new("ShaderNodeBump"); b.inputs["Strength"].default_value=.35; b.inputs["Distance"].default_value=.01; L.new(n.outputs[0],b.inputs["Height"]); L.new(b.outputs[0],bsdf(m).inputs["Normal"]); return m
    def cut(pts,y,m,t=.035,rot=0,at=(0,0)):
        o=mesh("decoupe",[(x,0,z) for x,z in pts],[tuple(range(len(pts)))],m); o.data.polygons[0].use_smooth=False; o.location=(at[0],y,at[1]); o.rotation_euler=(0,rot,0); s=o.modifiers.new("s","SOLIDIFY"); s.thickness=t; return o
    def hill(y,h,a,w,p,c): cut([(-4,-.3)]+[(-4+8*i/80,h+a*math.sin(w*(-4+8*i/80)+p)+.03*math.sin(7*i/9)) for i in range(81)]+[(4,-.3)],y,paper(c))
    box((0,3.4,2),(9,.05,8),paper("F9D9A8"),0); hill(2.9,1.35,.30,1.1,.4,"F2A977"); hill(2.4,.95,.25,1.4,2.2,"E07B5F"); hill(1.95,.62,.16,1.9,.7,"4E9C8B"); hill(1.55,.32,.10,2.4,2.6,"2F7C73")
    circ=lambda r,n=48,k=0:[(r*(1+k*(i%2))*math.cos(TAU*i/n),r*(1+k*(i%2))*math.sin(TAU*i/n)) for i in range(n)]
    cut(circ(.40,36,.22),3.1,paper("FFC83D"),.03,0,(.72,2.62)); cut(circ(.33),3.0,paper("FFE07A"),.03,0,(.72,2.62))
    for x,z,s in ((-.72,2.72,1.0),(.15,3.05,.62),(1.35,2.05,.7)):
        cl=[(s*(.42*math.cos(TAU*i/72)*(1+.10*abs(math.sin(TAU*i/72*2.5)))),s*(.19*math.sin(TAU*i/72)*(1+.55*abs(math.sin(TAU*i/72*2.5))))) for i in range(72)]; cut(cl,2.35,paper("FFFFFF"),.04,0,(x,z)); tube([(x,2.36,z+.15*s),(x,2.36,5)],.006,paper("C9B79A"))
    gr=M("herbe","8CBF4F"); ground=lathe([(0,0),(1.5,0),(2.6,-.02),(6,-.05)],gr); random.seed(3)
    for i in range(34):
        x,y=random.uniform(-1.9,1.9),random.uniform(-1.3,1.4); h=random.uniform(.05,.12)
        if abs(x)<.75 and y>-.75: continue
        [tube([(x+d*.02,y,0),(x+d*.05,y,h)],[.018,.004],gr) for d in (-1,0,1)]
    for x,y,c in ((-.85,-.75,"FFFFFF"),(.80,-.72,"FF8FB1"),(1.02,-.25,"FFFFFF"),(-1.15,-.1,"FF8FB1")):
        tube([(x,y,0),(x+.01,y,.17)],.012,gr); [ball((x+.055*math.cos(a),y,.18+.055*math.sin(a)),(.036,.018,.036),M("petale",c),20) for a in [TAU*i/5 for i in range(5)]]; ball((x,y-.012,.18),.028,M("coeur","FFC83D"),20)
    settle([F,B,T]); world("FFE9CF",.6); light("AREA",(-2.6,-2.8,3.8),(0,0,.8),270,.9,"FFE8C8"); light("AREA",(2.6,-2.2,1.6),(0,0,.9),50,2.2,"C9DBFF"); light("AREA",(1.8,1.2,2.8),(0,.2,1),70,.8,"FFD9A8")
    camera((-.10,-5.9,1.15),(-.05,0,1.12),53,2.8,(-.1,-.6,1.0),.0); shoot(OUT,pct=PCT)
if W=="C":
    fraise(dict(gaze=(.38,.16),lid=.70,ba=-.42,mouth="cringe",sweat=True,arms=[([(-.38,0,.62),(-.56,-.16,.50),(-.40,-.66,.485)],(.35,-1,.0),(0,0,-1),"open",1),([(.38,0,.62),(.56,-.16,.50),(.36,-.66,.485)],(-.35,-1,.0),(0,0,-1),"open",-1)],legs=[])); F=done((-.24,.20,.30),.04,1.0)
    banane(dict(gaze=(-.55,-.22),lid=.40,tilt=-.3,ba=.5,mouth="smirk",arms=[([(-.20,0,.70),(-.40,-.22,.66),(-.50,-.48,.72)],(-.8,-.5,.25),(0,0,-1),"point",-1),([(.22,0,.62),(.48,.02,.60),(.30,-.16,.52)],(-1,-.2,-.1),(0,.5,-1),"fist",1)],legs=[]))
    fe=M("feutre","3A2A22",.85,0,.0); ch=[(0,.30),(.10,.31),(.17,.27),(.20,.20),(.215,.05),(.22,.0),(.30,-.015),(.37,.0),(.39,.025)]; h=lathe(ch,fe,(.07,.0,1.53),thick=.018); h.rotation_euler=(-.10,.16,0); r=lathe([(.222,.012),(.226,.015),(.222,.085),(.218,.085)],M("ruban","D7263D",.6,.1),(.07,0,1.53),thick=.008); r.rotation_euler=(-.10,.16,0); B=done((.60,.62,.20),-.22,1.10)
    wl=M("mur","2C5A66",.8,0,0); box((0,2.2,2),(9,.1,7),wl,0); ln=M("ligne","BFD8D6",.8,0,0)
    def text(s,p,size,m,rot=(math.pi/2,0,0),font=None):
        c=bpy.data.curves.new("txt","FONT"); c.body=s; c.size=size; c.extrude=.002; c.align_x="CENTER"
        if font: c.font=bpy.data.fonts.load(D+"polices/"+font)
        o=add(bpy.data.objects.new("txt",c),m); o.location=p; o.rotation_euler=rot; return o
    for i in range(9): z=.55+.3*i; box((0,2.14,z),(9,.01,.016),ln,0); text(str(100+10*i),(-1.05,2.13,z+.03),.13,ln,font="Anton.ttf"); text(str(100+10*i),(1.12,2.13,z+.03),.13,ln,font="Anton.ttf")
    tb=M("table","6B4630",.35,.5,0); box((0,-.55,.66),(4,1.35,.09),tb,.03)
    pa=M("papier","EFE3C6",.8,0,0); box((-.05,-.98,.708),(.74,.46,.004),M("dossier","D9A75B",.7,0,0),0,(0,0,-.18)); box((-.02,-.99,.713),(.64,.40,.003),pa,0,(0,0,-.10)); 
    text("DOSSIER N° 200",(-.02,-.93,.718),.078,M("encre","2B1B14",.8,0,0),(0,0,-.10),"SpecialElite.ttf"); text("MENTEUSE",(.0,-1.12,.719),.15,M("tampon","D7263D",.8,0,0),(0,0,.05),"Anton.ttf")
    lathe([(0,0),(.08,0),(.09,.02),(.09,.17),(.085,.18)],M("tasse","E9E4D8",.2,.8),(.72,-.80,.705),thick=.012); tube([(.81,-.80,.85),(.87,-.80,.82),(.86,-.80,.76),(.81,-.80,.74)],.012,M("anse","E9E4D8",.2,.8)); lathe([(0,.15),(.083,.15)],M("cafe","24120A",.1,.8),(.72,-.80,.705))
    lm=M("abat","1F6F5C",.3,.6,0); lathe([(.0,.42),(.05,.42),(.06,.34),(.12,.31),(.38,.06),(.41,0)],lm,(-.05,-.15,2.18),thick=.018); tube([(-.05,-.15,2.58),(-.05,-.15,6)],.012,M("fil","111111")); ball((-.05,-.15,2.24),.09,M("ampoule","FFD79A",.4,0,0,emit=22))
    settle([F,B]); w=world("0B1A24",.5); N,LK=w.node_tree.nodes,w.node_tree.links; v=N.new("ShaderNodeVolumePrincipled"); v.inputs["Density"].default_value=.045; v.inputs["Anisotropy"].default_value=.3; LK.new(v.outputs[0],N["World Output"].inputs["Volume"]); sc.eevee.volumetric_end=14; sc.eevee.volumetric_tile_size="4"
    light("SPOT",(-.05,-.15,2.30),(-.05,-.15,0),260,.06,"FFC67E",125); light("AREA",(-1.6,-3.2,2.0),(-.1,0,1.1),120,1.0,"FFD2A0"); light("AREA",(2.3,1.4,2.2),(.3,.3,1.1),130,.8,"4FC3FF"); light("AREA",(-2.2,1.5,1.8),(-.2,.3,1.0),90,.8,"FF5A3C")
    s=light("SPOT",(3.4,-1.8,3.4),(.2,2.2,1.5),420,.01,"9FD6FF",46)
    for i in range(12): b=box((2.55,-.95,2.05+.13*i),(1.6,.02,.065),M("store","111111",.8,0,0),0,(.0,0,math.radians(-48))); b.visible_camera=False
    camera((.05,-5.5,1.66),(.13,0,1.34),58,2.0,(-.2,-.3,1.0),.035); shoot(OUT,pct=PCT)
