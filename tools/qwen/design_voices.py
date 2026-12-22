"""Crée les voix des personnages : plusieurs essais par émotion, puis sélection automatique.

    uv run python tools/qwen/design_voices.py          (environnement principal)
Choix d'un essai : transcription fidèle (whisper, sans lui souffler le texte), puis timbre le plus proche
de la voix neutre du personnage (empreinte vocale), pour que les émotions restent dites par « la même personne ».
"""
import json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
OUT = ROOT / "assets/voices/qwen"; TRY = OUT / "_essais"; PY = ROOT / "tools/qwen/.venv/Scripts/python.exe"
WHO = {
    "rex": "Voix française d'homme de 25 ans, baryton clair, timbre chaud et légèrement nasal, frimeur sportif très sûr de lui, "
           "diction nette et énergique, style doublage de film d'animation",
    "ellie": "Voix française de jeune femme de 20 ans, timbre clair et pétillant, vive, futée et un peu ironique, "
             "diction naturelle et rapide, style doublage de film d'animation",
    "sprite": "Voix française de petit lutin malicieux, aiguë, légère et un peu éraillée, créature de conte espiègle et vaguement "
              "inquiétante, diction lente et savoureuse, style doublage de film d'animation",
    "phil": "Voix française d'homme de 28 ans, ronde, chaude et traînante, bon vivant gourmand et naïf, un peu étouffée, "
            "diction molle et attachante, style doublage de film d'animation",
    "elder": "Voix française de très vieux sage, grave, rocailleuse et chaleureuse, conteur de légendes, "
             "diction lente et posée avec des silences, style doublage de film d'animation",
}
HOW = {
    "neutral": ("ton naturel de conversation, complice", "Écoute-moi bien, parce que je ne vais pas le répéter. Ce que tu vois là, ce n'est que le début de l'histoire."),
    "happy": ("ton joyeux et amusé, avec le sourire", "Ha, ha ! Mais c'est génial, ça ! Franchement, je n'aurais jamais cru voir un truc pareil un jour !"),
    "scared": ("ton effrayé, souffle court, presque chuchoté", "Attends… tu as entendu ? Il y a quelque chose derrière nous. Ne bouge plus, je t'en supplie."),
    "angry": ("ton agacé et indigné, voix forte", "Non mais tu plaisantes ? C'est absolument hors de question ! Tu m'entends ? Jamais de la vie !"),
    "surprised": ("ton stupéfait, incrédule, voix qui monte", "Quoi ? Mais non ! C'est pas possible ! Tu es en train de me dire que c'est vrai depuis le début ?"),
}
SEEDS = (11, 22, 33)
reqs = [{"out": str(TRY / f"{w}_{e}_{s}.wav"), "text": t, "describe": f"{d}. Jeu : {h}.", "seed": s}
        for w, d in WHO.items() for e, (h, t) in HOW.items() for s in SEEDS]
todo = [r for r in reqs if not Path(r["out"]).exists()]
if todo:
    (TRY / "req.json").write_text(json.dumps(todo, ensure_ascii=False), encoding="utf-8")
    subprocess.run([str(PY), str(ROOT / "tools/qwen/worker.py"), "design", str(TRY / "req.json")], check=True)
(TRY / "emb.json").unlink(missing_ok=True)
subprocess.run([str(PY), "-X", "utf8", "-c", """
import sys,json,torch; from pathlib import Path; from qwen_tts import Qwen3TTSModel
R=Path(sys.argv[1]); m=Qwen3TTSModel.from_pretrained(str(R/'tools/qwen/models/Base'),device_map='cuda:0',dtype=torch.bfloat16)
E={}
for w in sorted((R/'assets/voices/qwen/_essais').glob('*.wav')):
    p=m.create_voice_clone_prompt(ref_audio=str(w),x_vector_only_mode=True)[0]; E[w.stem]=p.ref_spk_embedding.float().flatten().tolist()
(R/'assets/voices/qwen/_essais/emb.json').write_text(json.dumps(E))
""", str(ROOT)], check=True)
import numpy as np, soundfile as sf, shutil
from vidpipe import words
E = {k: np.array(v) / np.linalg.norm(v) for k, v in json.loads((TRY / "emb.json").read_text()).items()}
meta = json.loads((OUT / "refs.json").read_text(encoding="utf-8")) if (OUT / "refs.json").exists() else {}     # garde les autres voix (voix_affaire.py)
for w in WHO:
    q = {}
    for e, (_, t) in HOW.items():
        for s in SEEDS:
            f = TRY / f"{w}_{e}_{s}.wav"; words.word_times(f, t, t)
            q[e, s] = (words.LAST_STATS.get("match") or 0, sf.info(str(f)).duration)
    ok = lambda e, s: q[e, s][0] >= .9 and q[e, s][1] < 14
    # voix neutre = essai fidèle dont le timbre est le plus « central » parmi tous ceux du personnage
    cent = sum(E[f"{w}_{e}_{s}"] for e, s in q if ok(e, s)); best = max((s for s in SEEDS if ok("neutral", s)), key=lambda s: E[f"{w}_neutral_{s}"] @ cent, default=SEEDS[0])
    n = E[f"{w}_neutral_{best}"]
    for e, (_, t) in HOW.items():
        s = best if e == "neutral" else max(SEEDS, key=lambda s: (ok(e, s), E[f"{w}_{e}_{s}"] @ n))
        shutil.copy(TRY / f"{w}_{e}_{s}.wav", OUT / f"{w}_{e}.wav"); meta[f"{w}_{e}"] = t
        print(f"{w:7s}{e:10s} essai {s} fidélité {q[e,s][0]:.2f} durée {q[e,s][1]:.1f}s timbre {E[f'{w}_{e}_{s}'] @ n:.2f}", flush=True)
(OUT / "refs.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
