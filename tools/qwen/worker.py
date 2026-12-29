"""Voix Qwen3-TTS (Apache 2.0), lancé dans son propre environnement : tools/qwen/.venv.

    python worker.py design  demandes.json   # crée des voix de référence depuis une description
    python worker.py speak   demandes.json   # dit des répliques avec une voix de référence

design : [{"out": wav, "text": str, "describe": str, "seed": int}]
speak  : [{"out": wav, "text": str, "ref": wav, "ref_text": str, "seed": int}]
« language » est facultatif dans une demande : "French" par défaut, "English" pour l'anglais.
Toutes les demandes d'un lot passent dans un seul chargement du modèle (4 Go de mémoire vidéo).
"""
import json, os, sys, time
from pathlib import Path
os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
import numpy as np, soundfile as sf, torch
from qwen_tts import Qwen3TTSModel, Qwen3TTSTokenizer
HERE = Path(__file__).resolve().parent
# Le codec audio (speech_tokenizer, 0,7 Go) est le même pour Base et VoiceDesign : un seul fichier de poids, dans Base.
_codec = Qwen3TTSTokenizer.from_pretrained
Qwen3TTSTokenizer.from_pretrained = lambda d, *a, **k: _codec(d if (Path(d) / "model.safetensors").exists() else str(HERE / "models" / "Base" / "speech_tokenizer"), *a, **k)
mode, reqs = sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
if not torch.cuda.is_available() or (os.name == "nt" and "NVIDIA" not in torch.cuda.get_device_name(0)):      # sous Linux, la carte peut s'appeler « Tesla T4 »
    sys.exit("Synthèse refusée : carte NVIDIA indisponible")
m = Qwen3TTSModel.from_pretrained(str(HERE / "models" / ("VoiceDesign" if mode == "design" else "Base")),
                                  device_map="cuda:0", dtype=torch.bfloat16, attn_implementation="sdpa")
prompts = {}
for r in reqs:
    t = time.time(); torch.manual_seed(r.get("seed", 0)); torch.cuda.manual_seed_all(r.get("seed", 0))
    limit = 40 + int(len(r["text"]) * 2.2)                 # 12 jetons/s : coupe court à un éventuel babillage sans fin
    if mode == "design":
        w, sr = m.generate_voice_design(text=r["text"], instruct=r["describe"], language=r.get("language", "French"), max_new_tokens=limit)
    else:
        if r["ref"] not in prompts:
            prompts[r["ref"]] = m.create_voice_clone_prompt(ref_audio=r["ref"], ref_text=r["ref_text"])
        w, sr = m.generate_voice_clone(text=r["text"], language=r.get("language", "French"), voice_clone_prompt=prompts[r["ref"]], max_new_tokens=limit)
    a = np.asarray(w[0], dtype=np.float32); Path(r["out"]).parent.mkdir(parents=True, exist_ok=True); sf.write(r["out"], a, sr)
    print(f"[voix] {Path(r['out']).name} {len(a)/sr:.2f}s en {time.time()-t:.1f}s vram {torch.cuda.max_memory_allocated()/1e9:.1f}Go", flush=True)
