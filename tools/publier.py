"""Prépare A_PUBLIER/ : vidéo, miniature et texte à coller, pour chaque vidéo terminée."""
import json, shutil
from pathlib import Path
R = Path(__file__).resolve().parents[1]; D = R / "A_PUBLIER"; D.mkdir(exist_ok=True)
V = [("foret", "Ne touche jamais à ce champignon 🍄", "Il est plus grand que 1 000 terrains de foot… et tu marches peut-être dessus. Tu aurais touché ?", "#champignon #nature #science #lesaviezvous #animation3d", "Armillaria ostoyae, forêt nationale de Malheur (Oregon) : environ 965 hectares, plus de 2 000 ans (Guinness, US Forest Service)"),
     ("escargot", "Cet escargot a des milliers de dents 🐌", "Et il n'a pas oublié le beurre à l'ail. Tu en as déjà mangé ?", "#escargot #animaux #science #lesaviezvous #animation3d", "Radula (BBC Science Focus, NPR) ; dents de patelle (Univ. de Portsmouth, 2015) ; escargot du British Museum (Popular Science Monthly, 1894) ; œil qui repousse (UC Davis, Nature Communications)"),
     ("fourmis", "Le champignon qui fabrique des zombies 🧟", "Ce n'est pas un film. Tu savais que ça existait ?", "#zombie #fourmi #science #lesaviezvous #animation3d", "Ophiocordyceps : muscles envahis, pas le cerveau (Mangold et al., 2019) ; feuille fossile de 48 millions d'années (Hughes et al., 2010)"),
     ("chenille", "Elle fond vivante… et elle s'en souvient 🦋", "La nature est la plus belle et la plus dégoûtante des choses. D'accord avec Rex ?", "#papillon #chenille #science #lesaviezvous #animation3d", "Mémoire conservée après la métamorphose (Blackiston et al., PLoS ONE, 2008) ; disques imaginaux (Scientific American)"),
     ("banane", "On t'a menti sur la fraise 🍓", "La banane est une baie, pas la fraise. Tu savais ? Sois honnête.", "#fraise #banane #science #lesaviezvous #animation3d", "Définition botanique de la baie (McGill, Live Science) ; environ 200 akènes par fraise"),
     ("cerveau", "Tu vois ton nez en ce moment même 👃", "Ne regarde pas cette vidéo si tu veux respirer tranquillement. Ta langue, elle touche quoi ?", "#cerveau #illusion #science #lesaviezvous #animation3d", "Point aveugle et nez filtré par le cerveau (Live Science) ; suppression saccadique (Erdmann et Dodge, 1898)")]
n = 0
for i, (k, titre, desc, tags, src) in enumerate(V, 1):
    o = R / "out" / k
    if not (o / "credits.txt").exists(): continue
    b = f"{i}_{k}"; shutil.copy(o / "final.mp4", D / f"{b}.mp4"); shutil.copy(o / "miniature.jpg", D / f"{b}_miniature.jpg"); n += 1
    ch = [l for l in (o / "credits.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
    (D / f"{b}_texte.txt").write_text(f"TITRE\n{titre}\n\nDESCRIPTION\n{desc}\n{tags}\n\nCRÉDITS (obligatoires, à laisser dans la description)\n" + "\n".join(ch) + f"\n\nSOURCES\n{src}\n\nRÉGLAGE : cocher « contenu généré par l'IA » (voix de synthèse).\n", encoding="utf-8")
print(n, "vidéos prêtes dans", D)
