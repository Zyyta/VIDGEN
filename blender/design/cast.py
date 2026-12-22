# Les trois vedettes. Corps, visage, membres ; style = réglages d'univers
def limbs(col,glove,sho,sole,arms,legs,cuff=None,hs=1.0,ar=.034,lr=.042,ss=1.0):
    ml=M("membre",col); mg=M("gant",glove,.5,.1); ms=M("basket",sho,.35,.4); mo=M("semelle",sole,.5,.1); mc=M("poignet",cuff or glove,.5,.1)
    for pts,z,pal,pose,side in arms: tube(pts,ar,ml); hand(pts[-1],z,pal,pose,mg,mc,hs,side)
    for a,b,yaw in legs:
        tube([a,((a[0]+b[0])/2+(.02 if b[0]>0 else -.02),(a[1]+b[1])/2-.02,(a[2]+b[2])/2),(b[0],b[1]+.05*ss,b[2]+.14*ss)],lr,ml); shoe(b,yaw,ms,mo,ss)
def fraise(st):
    L=.34; cm=None
    if CLAY: cm=dict(chair=M("fr","E23B3B"),akene=M("ak","F6D36B"),feuille=M("fe","5FA845"))
    P=prop("fraise",1.0,L+.05,cm); S0=None
    ak=next(o for o in P if o.name.startswith("akenes")); carve(ak,lambda c: c.y<0 and ((abs(c.x)<.30 and .52<c.z-L<.92) or (abs(c.x-.0)<.29 and .17<c.z-L<.5)))
    S=Skin(); red=M("peau","E3202E" if not CLAY else "E23B3B",.3,.5); dk=M("levres","A80F22",.3,.6); bm=M("sourcil","6B0A18",.5,.1); ze=L+.71
    for s in (-1,1):
        x=s*.135; S.y(x,ze); eye((x,S.y(x,ze)+.035,ze),.135,"58B947",st.get("gaze",(.0,.0)),red,st.get("lid",.62),st.get("lidb",.9),s*st.get("tilt",0))
        brow(S,s*.15,L+.905,.095,s*st.get("ba",.25),.02,bm,.026,.045)
    m=st.get("mouth","grin"); cz=L+.35
    if m=="grin": mouth(S,0,cz,.235,lambda u:.045+.055*u*u*u*u+.03*u*u-.0*u,lambda u:-.085*(1-u*u)**.6+.075*u*u+.045*u*u*u*u-.0,dk,8,.085,.06,0)
    if m=="laugh": mouth(S,0,cz,.23,lambda u:.075+.05*u*u,lambda u:-.15*(1-u*u)**.5+.125*u*u,dk,7,.055,0,.55)
    if m=="cringe": mouth(S,0,cz,.21,lambda u:.05-.03*u*u+.012*math.sin(9*u),lambda u:-.05*(1-u**4)+.02*u**4+.012*math.sin(9*u),dk,8,.052,.05,0)
    if st.get("sweat"):
        for x,z,r in ((-.335,L+.80,.026),(.35,L+.66,.02)): ball((x,S.y(x*.93,z)-.02,z),(r,r*.8,r*1.5),M("goutte","BFE9FF",.05,1,0,clay=False))
    limbs("C21A2A" if not CLAY else "C93030","FFFFFF","FFFFFF" if not CLAY else "F2E9D8","F2F2F2",st["arms"],st.get("legs",[((-.09,0,L+.20),(-.15,0,0),-.25),((.09,0,L+.20),(.15,0,0),.25)]),st.get("cuff","FFD23F"),1.15,ss=1.1)
def banane(st):
    L=.32; ye="FFD02E" if not CLAY else "F2BE3A"; fl=M("chair_b","FFF0BE" if not CLAY else "F6E3AE",.42,.12,.3); pe=M("peau_b",ye,.36,.35); inn=M("dedans","FFF3CF",.6,0,.3); br=M("brun","4A2B16",.5,.2)
    c=lambda z:(.10*math.sin((z-L)*1.7)-.02,0,z); n=60; Z=[L+.12+1.20*(1-(1-i/n)**1.8) for i in range(n+1)]; r=lambda t:.205*(min(1,(1-t)/.16)*(2-min(1,(1-t)/.16)))**.5 if t<1 else .004
    sweep([c(z) for z in Z],[max(.004,r(1-(1-i/n)**1.8)) for i in range(n+1)],fl,lambda a:1+.012*math.cos(5*a))
    ZZ=[L-.06+.66*i/30 for i in range(31)]; q=lambda t:.235*(1-(1-min(1,t/.35))**2)**.5
    sweep([c(z) for z in ZZ],[max(.01,q(i/30)) for i in range(31)],pe,lambda a:1+.035*math.cos(5*a)); lathe([(.0,-.03),(.05,-.03),(.055,.02),(.05,.04)],br,(c(L-.06)[0],0,L-.05))
    z0=L+.55; c0=V(c(z0))
    for k,ph in enumerate((-.62,-2.52,.62,2.52)):        # pans de peau rabattus comme un col
        v=[]; nt,ns=26,14; ln=(.34,.40,.32,.36)[k]
        for i in range(nt+1):
            t=i/nt; ro=.225+ln*(1-(1-t)**1.7)*.75; z=z0+.13*math.sin(min(1,t*1.55)*math.pi/2)*(1-t)-.42*ln*t**2.2*1.9; hw=.80*(1-t**2.4)**.7*(1-.35*t)
            for j in range(ns+1): s=-1+2*j/ns; a=ph+s*hw*(.235/ro)**.55; bend=.03*(1-s*s); v.append(c0+V((math.cos(a)*(ro+bend),math.sin(a)*(ro+bend),z-z0+.0)))
        o=mesh("pan",v,[(i*(ns+1)+j,i*(ns+1)+j+1,(i+1)*(ns+1)+j+1,(i+1)*(ns+1)+j) for i in range(nt) for j in range(ns)],pe); o.data.materials.append(inn); s=o.modifiers.new("s","SOLIDIFY"); s.thickness=.022; s.offset=0; s.material_offset=1; s.material_offset_rim=0; o.modifiers.new("ss","SUBSURF").render_levels=1
    S=Skin(); ze=L+1.02; cx=c(ze)[0]
    for s in (-1,1): eye((cx+s*.098,S.y(cx+s*.07,ze)+.02,ze),.105,"4A90E2",st.get("gaze",(0,0)),fl,st.get("lid",.5),st.get("lidb",1),s*st.get("tilt",0)); brow(S,cx+s*.105,L+1.175,.085,s*st.get("ba",-.45),.012,br,.026,.05)
    cz=L+.80; x=c(cz)[0]; k=st.get("mouth","talk"); lip=M("levre_b","D9A85A",.4,.2)
    if k=="talk": mouth(S,x,cz,.115,lambda u:.045-.03*u*u,lambda u:-.085*(1-u*u)**.5+.015*u*u,lip,5,.032,0,.55,.011)
    if k=="smirk": mouth(S,x+.01,cz,.11,lambda u:.004+.035*u+.02*u*u,lambda u:-.03*(1-u*u)+.035*u+.02*u*u,lip,5,.05,0,0,.011)
    limbs("EDB92B" if not CLAY else "E0AC35","FFFFFF","2E6BE6" if not CLAY else "3F78C9","FFFFFF",st["arms"],st.get("legs",[((-.08,0,L+.0),(-.13,0,0),-.3),((.06,0,L+.0),(.13,0,0),.25)]),"2E6BE6",1.0)
def tomate(st):
    L=.26; cm=dict() 
    P=prop("tomate",1.0,L+.04,None); bpy.context.view_layer.update(); bb=[o.matrix_world@V(v) for o in P for v in o.bound_box]; top=max(p.z for p in bb)
    if CLAY:
        body=max(P,key=lambda o:len(o.data.vertices)); 
        for o in P: o.data.materials[0]=M("to","E8622F") if o is body else M("tf","5FA845")
    S=Skin(); red=M("peau_t","E8361C" if not CLAY else "E8622F",.25,.6); ze=L+.50; bm=M("sourcil_t","5A1408",.5,.1)
    for s in (-1,1): eye((s*.125,S.y(s*.125,ze)+.03,ze),.135,"7A4A22",st.get("gaze",(0,0)),red,st.get("lid",.98),1,0,pupil=st.get("pupil",.72)); brow(S,s*.145,L+.70,.085,s*-.35,.03,bm,.024,.05)
    k=st.get("mouth","o"); lip=M("levre_t","A81E0C",.3,.6)
    if k=="o": mouth(S,0,L+.255,.10,lambda u:.075*(1-u*u)**.5,lambda u:-.095*(1-u*u)**.5,lip,0,0,0,.42,.018)
    limbs("C92C14" if not CLAY else "CF5327","FFFFFF","FFD23F" if not CLAY else "E9B949","FFFFFF",st["arms"],st.get("legs",[((-.13,0,L+.05),(-.17,0,0),-.3),((.13,0,L+.05),(.17,0,0),.3)]),"57A639",1.05)
