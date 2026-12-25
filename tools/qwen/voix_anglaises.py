"""Voix anglaises des personnages : pour chaque voix Qwen française X, une jumelle X_en qui parle un anglais américain natif.

    uv run python tools/qwen/voix_anglaises.py DOSSIER_ESSAIS [voix...]        (environnement principal, carte NVIDIA)
Rien à télécharger : même modèle VoiceDesign que les voix françaises. 3 essais par émotion ; whisper (en anglais) écarte les essais infidèles.
Voix neutre = timbre le plus proche de la voix française du personnage ; émotions = timbre le plus proche de cette voix neutre.
Un scénario `meta.language: en` prend ces voix tout seul (vidpipe/catalog.py : voix_pour).
"""
import json, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
OUT = ROOT / "assets/voices/qwen"; PY = ROOT / "tools/qwen/.venv/Scripts/python.exe"
WHO = {
    "inspecteur": "Native American English male voice, 55 years old, deep and gravelly, tired film noir detective, dry irony, slow drawling delivery",
    "fraise": "Native American English female voice, 35 years old, film noir femme fatale, smooth and slightly husky, mocking, very expressive",
    "tomate": "Native American English voice of a nosy old lady next door, shrill and sharp, delighted to snitch, fast delivery, comical",
    "rex": "Native American English male voice, 25 years old, clear baritone, warm and slightly nasal, cocky sporty show-off, crisp energetic delivery, animated movie style",
    "ellie": "Native American English young female voice, 20 years old, bright and sparkling, quick, clever and a little ironic, natural fast delivery, animated movie style",
    "sprite": "Native American English voice of a mischievous little goblin, high, light and slightly raspy, playful and vaguely creepy, slow savoring delivery, animated movie style",
    "phil": "Native American English male voice, 28 years old, round, warm and drawling, naive food lover, slightly muffled, soft endearing delivery, animated movie style",
    "elder": "Native American English voice of a very old wise man, deep, rocky and warm, teller of legends, slow calm delivery with pauses, animated movie style",
}
HOW = {
    "neutral": ("natural conversational tone, like sharing a secret", "Listen carefully, because I'm not going to repeat it. What you see here is only the beginning of the story."),
    "happy": ("joyful and amused, smiling", "Ha, ha! Oh, that is brilliant! Honestly, I never thought I would see something like this in my whole life!"),
    "angry": ("annoyed and outraged, loud voice", "Are you kidding me? That is absolutely out of the question! Do you hear me? Never in a million years!"),
    "sly": ("cunning and mocking, smirking, sure of the trap", "Well, well, well… How very interesting. And you really thought I wasn't going to notice?"),
    "scared": ("frightened and embarrassed, trembling voice, caught in the act", "Uh… me? No, no, not at all. I have absolutely no idea what you are talking about."),
    "sad": ("defeated and ashamed, low voice, confessing", "Okay… fine. It's true. I have never told anyone, and it has been weighing on me for years."),
    "surprised": ("stunned, in disbelief, rising voice", "What? No way! That's not possible! Are you telling me it was true from the very beginning?"),
    "proud": ("proud and solemn, savoring every word", "Exactly! And let me tell you one more thing: nobody in this room knows it better than I do!"),
}
SEEDS = (11, 22, 33)


def main() -> None:
    TRY = Path(sys.argv[1]).resolve(); TRY.mkdir(parents=True, exist_ok=True); qui = sys.argv[2:] or list(WHO)
    need = {w: [e for e in HOW if (OUT / f"{w}_{e}.wav").exists()] for w in qui}          # les mêmes émotions qu'en français
    todo = [{"out": str(TRY / f"{w}_{e}_{s}.wav"), "text": HOW[e][1], "describe": f"{WHO[w]}. Acting: {HOW[e][0]}.", "seed": s, "language": "English"}
            for w in qui for e in need[w] for s in SEEDS if not (TRY / f"{w}_{e}_{s}.wav").exists()]
    if todo:
        (TRY / "req.json").write_text(json.dumps(todo, ensure_ascii=False), encoding="utf-8")
        subprocess.run([str(PY), "-X", "utf8", str(ROOT / "tools/qwen/worker.py"), "design", str(TRY / "req.json")], check=True)
    for w in qui: shutil.copy(OUT / f"{w}_neutral.wav", TRY / f"{w}_francais_0.wav")
    subprocess.run([str(PY), "-X", "utf8", "-c", """
import sys,json,torch; from pathlib import Path; from qwen_tts import Qwen3TTSModel
R,T=map(Path,sys.argv[1:3]); m=Qwen3TTSModel.from_pretrained(str(R/'tools/qwen/models/Base'),device_map='cuda:0',dtype=torch.bfloat16)
(T/'emb.json').write_text(json.dumps({w.stem:m.create_voice_clone_prompt(ref_audio=str(w),x_vector_only_mode=True)[0].ref_spk_embedding.float().flatten().tolist() for w in T.glob('*.wav')}))
""", str(ROOT), str(TRY)], check=True)
    import numpy as np, soundfile as sf
    from vidpipe import words
    E = {k: np.array(v) / np.linalg.norm(v) for k, v in json.loads((TRY / "emb.json").read_text()).items()}
    for w in qui:
        cible, nouveaux = E[f"{w}_francais_0"], {}
        for e in need[w]:                                    # « neutral » est le premier de HOW
            f = {s: TRY / f"{w}_{e}_{s}.wav" for s in SEEDS}
            q = {s: words.match_quality(words.transcribe_words(f[s], language="en"), HOW[e][1], "en") * (sf.info(str(f[s])).duration < 14) for s in SEEDS}      # trop long = babillage
            s = max(SEEDS, key=lambda s: (q[s] >= .9, E[f"{w}_{e}_{s}"] @ cible)); print(f"{w:11s}{e:10s} essai {s} fidélité {q[s]:.2f} timbre {E[f'{w}_{e}_{s}'] @ cible:.2f}", flush=True)
            if q[s] < .8: raise SystemExit(f"{w} {e} : aucun essai fidèle, ajouter des SEEDS")
            shutil.copy(f[s], OUT / f"{w}_en_{e}.wav"); nouveaux[f"{w}_en_{e}"] = HOW[e][1]
            if e == "neutral": cible = E[f"{w}_{e}_{s}"]
        refs = json.loads((OUT / "refs.json").read_text(encoding="utf-8")); refs.update(nouveaux)
        (OUT / "refs.json").write_text(json.dumps(refs, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
