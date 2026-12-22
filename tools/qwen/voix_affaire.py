"""Voix de l'univers « interrogatoire », choisies à l'oreille par Firas (candidats du 22/12/2026) : ajoute les émotions du jeu.

    uv run python tools/qwen/voix_affaire.py
La voix neutre est le candidat choisi, tel quel. Pour chaque émotion : 3 essais, puis le timbre le plus proche du neutre parmi les essais fidèles.
"""
import json, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
OUT = ROOT / "assets/voices/qwen"; TRY = ROOT / "out/voix_candidates/emotions"; PY = ROOT / "tools/qwen/.venv/Scripts/python.exe"; TRY.mkdir(parents=True, exist_ok=True)
NEUTRE = "Écoute-moi bien, parce que je ne vais pas le répéter. Ce que tu vois là, ce n'est que le début de l'histoire."
WHO = {
    "inspecteur": ("inspecteur_1", "Voix française d'homme de 55 ans, grave et rocailleuse, inspecteur de film noir fatigué, ironie sèche, diction lente et traînante, style doublage de film policier des années 50"),
    "fraise": ("fraise_3", "Voix française de femme de 35 ans, femme fatale de film noir, timbre suave et légèrement voilé, moqueuse, très expressive"),
    "tomate": ("tomate_2", "Voix française de vieille voisine commère, aigre et perçante, ravie de dénoncer, débit rapide, comique"),
}
HOW = {
    "angry": ("agacé et indigné, voix forte", "Non mais tu plaisantes ? C'est absolument hors de question ! Tu m'entends ? Jamais de la vie !"),
    "sly": ("rusé et moqueur, sourire en coin, sûr de son piège", "Tiens, tiens, tiens… Comme c'est intéressant. Et tu pensais vraiment que je n'allais rien remarquer ?"),
    "scared": ("effrayé et gêné, voix qui tremble, pris en faute", "Euh… moi ? Non, non, pas du tout. Je ne vois absolument pas de quoi vous voulez parler."),
    "sad": ("abattu et honteux, voix basse, il avoue", "Bon… d'accord. C'est vrai. Je ne l'ai jamais dit à personne, et ça me pèse depuis des années."),
    "surprised": ("stupéfait, incrédule, voix qui monte", "Quoi ? Mais non ! C'est pas possible ! Tu es en train de me dire que c'est vrai depuis le début ?"),
    "proud": ("fier et solennel, savoure chaque mot", "Parfaitement ! Et je vais même vous dire une chose : personne, ici, ne le sait mieux que moi !"),
}
NEED = {"inspecteur": ("angry", "sly", "scared", "sad", "proud"), "fraise": ("angry", "sly", "scared", "surprised", "proud"), "tomate": ("angry", "sly", "proud")}
SEEDS = (11, 22, 33); PAIRS = [(w, e, s) for w in WHO for e in NEED[w] for s in SEEDS]
todo = [{"out": str(TRY / f"{w}_{e}_{s}.wav"), "text": HOW[e][1], "describe": f"{WHO[w][1]}. Jeu : {HOW[e][0]}.", "seed": s} for w, e, s in PAIRS if not (TRY / f"{w}_{e}_{s}.wav").exists()]
if todo:
    (TRY / "req.json").write_text(json.dumps(todo, ensure_ascii=False), encoding="utf-8")
    subprocess.run([str(PY), "-X", "utf8", str(ROOT / "tools/qwen/worker.py"), "design", str(TRY / "req.json")], check=True)
for w, (c, _) in WHO.items(): shutil.copy(ROOT / "out/voix_candidates" / f"{c}.wav", TRY / f"{w}_neutral_0.wav")
subprocess.run([str(PY), "-X", "utf8", "-c", """
import sys,json,torch; from pathlib import Path; from qwen_tts import Qwen3TTSModel
R,T=map(Path,sys.argv[1:3]); m=Qwen3TTSModel.from_pretrained(str(R/'tools/qwen/models/Base'),device_map='cuda:0',dtype=torch.bfloat16)
(T/'emb.json').write_text(json.dumps({w.stem:m.create_voice_clone_prompt(ref_audio=str(w),x_vector_only_mode=True)[0].ref_spk_embedding.float().flatten().tolist() for w in T.glob('*.wav')}))
""", str(ROOT), str(TRY)], check=True)
import numpy as np, soundfile as sf
from vidpipe import words
E = {k: np.array(v) / np.linalg.norm(v) for k, v in json.loads((TRY / "emb.json").read_text()).items()}
refs = json.loads((OUT / "refs.json").read_text(encoding="utf-8"))
for w in WHO:
    shutil.copy(TRY / f"{w}_neutral_0.wav", OUT / f"{w}_neutral.wav"); refs[f"{w}_neutral"] = NEUTRE
    for e in NEED[w]:
        q = {}
        for s in SEEDS:
            words.word_times(TRY / f"{w}_{e}_{s}.wav", HOW[e][1], HOW[e][1]); q[s] = (words.LAST_STATS.get("match") or 0) * (sf.info(str(TRY / f"{w}_{e}_{s}.wav")).duration < 14)       # trop long = babillage
        s = max(SEEDS, key=lambda s: (q[s] >= .9, E[f"{w}_{e}_{s}"] @ E[f"{w}_neutral_0"])); shutil.copy(TRY / f"{w}_{e}_{s}.wav", OUT / f"{w}_{e}.wav"); refs[f"{w}_{e}"] = HOW[e][1]
        print(f"{w:11s}{e:10s} essai {s} fidélité {q[s]:.2f} timbre {E[f'{w}_{e}_{s}'] @ E[f'{w}_neutral_0']:.2f}", flush=True)
(OUT / "refs.json").write_text(json.dumps(refs, ensure_ascii=False, indent=1), encoding="utf-8")
