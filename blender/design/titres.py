from PIL import Image,ImageDraw,ImageFont,ImageFilter
import random
D="C:/Users/firas/Desktop/vid/blender/design/"; P=D+"polices/"; F=lambda n,s:ImageFont.truetype(P+n,s)
OUT="C:/Users/firas/Desktop/vid/out/design/"   # rendus A, B, C de mondes.py
def word(t,f,fill,stroke=0,sc=None,pad=40):
    b=f.getbbox(t,stroke_width=stroke); im=Image.new("RGBA",(b[2]-b[0]+2*pad,b[3]-b[1]+2*pad)); ImageDraw.Draw(im).text((pad-b[0],pad-b[1]),t,font=f,fill=fill,stroke_width=stroke,stroke_fill=sc); return im
def put(im,l,c,rot=0,sh=14,op=110,blur=9):
    l=l.rotate(rot,Image.BICUBIC,expand=True); a=l.split()[3]; x,y=int(c[0]-l.width/2),int(c[1]-l.height/2)
    if sh: s=Image.new("RGBA",l.size,(0,0,0,0)); s.putalpha(a.point(lambda v:v*op//255)); im.alpha_composite(s.filter(ImageFilter.GaussianBlur(blur)),(max(0,x),y+sh))
    im.alpha_composite(l,(max(0,x),y))
def pill(w,h,c,r=40,b=None,bw=0):
    im=Image.new("RGBA",(w+40,h+40)); ImageDraw.Draw(im).rounded_rectangle((20,20,20+w,20+h),r,fill=c,outline=b,width=bw); return im
# A : autocollants
a=Image.open(OUT+"A.png").convert("RGBA")
put(a,word("LA FRAISE",F("Lilita.ttf",190),"#FFFFFF",20,"#3B0B2E"),(500,300),3); put(a,pill(690,190,"#FFD21F",46,"#3B0B2E",14),(545,480),-3); put(a,word("TE MENT !",F("Lilita.ttf",140),"#E3202E"),(545,480),-3,0)
put(a,word("La banane, elle,",F("Lilita.ttf",80),"#FFFFFF",12,"#3B0B2E"),(500,1585),0,8); put(a,word("est une baie",F("Lilita.ttf",104),"#FFD21F",14,"#3B0B2E"),(500,1685),-1.5,8); a.convert("RGB").save(OUT+"A_final.png")
# B : lettres en papier découpé
b=Image.open(OUT+"B.png").convert("RGBA"); random.seed(7); col=["#E2483D","#2F7C73","#F2A93B","#3F78C9","#FFFFFF"]
def cut(t,y,s,x0=520,k=0):
    f=F("Chango.ttf",s); w=[f.getlength(c) if c!=" " else s*.35 for c in t]; g=s*.17; x=x0-(sum(w)+g*(len(t)-1))/2
    for i,c in enumerate(t):
        if c!=" ":
            bg=col[(i*2+k)%5]; W,H=int(w[i]+s*.26),int(s*1.12); im=Image.new("RGBA",(W+20,H+20)); j=lambda:random.randint(-5,5); d=ImageDraw.Draw(im); d.polygon([(10+j(),10+j()),(W+10+j(),10+j()),(W+10+j(),H+10+j()),(10+j(),H+10+j())],fill=bg); d.text(((W+20)/2,(H+20)/2),c,font=f,fill="#3A2A22" if bg in("#FFFFFF","#F2A93B") else "#FFF6E3",anchor="mm"); put(b,im,(x+w[i]/2,y+random.randint(-7,7)),random.uniform(-6,6),9,95,5)
        x+=w[i]+g
cut("LA FRAISE",290,92); cut("TE MENT",430,110,k=1)
def strip(t,c,s,fg,bg,r):
    f=F("Sniglet.ttf",s); w=int(f.getlength(t)); im=Image.new("RGBA",(w+110,int(s*1.55)+20)); random.seed(len(t)); d=ImageDraw.Draw(im); h=im.height-10; top=[(10+i*(w+90)/14,10+random.randint(-3,3)) for i in range(15)]; bot=[(10+i*(w+90)/14,h+random.randint(-3,3)) for i in range(15)]; d.polygon(top+bot[::-1],fill=bg); d.text((im.width/2,im.height/2-2),t,font=f,fill=fg,anchor="mm"); put(b,im,c,r,9,95,6)
strip("La banane, elle,",(500,1575),68,"#3A2A22","#FFF6E3",1.2); strip("est une baie",(500,1690),84,"#FFF6E3","#E2483D",-1.4); b.convert("RGB").save(OUT+"B_final.png")
# C : dossier de police
c=Image.open(OUT+"C.png").convert("RGBA")
t=pill(430,84,"#E8D9B0",4); put(c,t,(300,250),-2,8); put(c,word("AFFAIRE N° 200",F("SpecialElite.ttf",50),"#2B1B14"),(300,253),-2,0)
put(c,word("LA FRAISE TE MENT",F("Anton.ttf",142),"#FFF3D6",6,"#120B08"),(530,400),0,10,200,12)
st=word("COUPABLE ?",F("Anton.ttf",100),"#E8303F",0,None,46); ImageDraw.Draw(st).rounded_rectangle((12,12,st.width-13,st.height-13),14,outline="#E8303F",width=10); put(c,st,(800,1470),7,0)
for s,y,z,fg,bg in (("La banane, elle,",1590,62,"#FFF3D6","#17110D"),("est une baie.",1690,74,"#17110D","#FFC23C")): f=F("SpecialElite.ttf",z); w=int(f.getlength(s)); put(c,pill(w+60,int(z*1.35),bg,6),(500,y),0,6); put(c,word(s,f,fg),(500,y+4),0,0)
c.convert("RGB").save(OUT+"C_final.png")
m=Image.new("RGB",(3*700+80,1245+40),"#F4F1EC")
for i,k in enumerate("ABC"): m.paste(Image.open(OUT+k+"_final.png").resize((700,1245),Image.LANCZOS),(20+i*720,20)); 
m.save("C:/Users/firas/Desktop/vid/out/design/trois_univers.jpg",quality=93)
for k,n in zip("ABC",("A_cuisine_pop","B_pate_a_modeler","C_interrogatoire")): Image.open(OUT+k+"_final.png").save(f"C:/Users/firas/Desktop/vid/out/design/{n}.png")
