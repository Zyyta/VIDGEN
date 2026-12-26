"""Voix anglaises originales du style « cutscene » (marlo, iris, quill) : candidats, mesures, choix, références, répliques d'essai.

    uv run --no-sync python tools/qwen/voix_cutscene.py candidats            # candidats x 3 lignes par personnage (carte NVIDIA)
    uv run --no-sync python tools/qwen/voix_cutscene.py mesures              # whisper sans prompt, hauteur, débit, niveau… (processeur)
    uv run --no-sync python tools/qwen/voix_cutscene.py choisir marlo=2 iris=1 quill=3
        # crée les émotions du scénario, installe assets/voices/qwen/<perso>_en_*.wav, joue les 7 répliques et refait la page

La ligne longue du candidat choisi devient telle quelle la référence neutre : ce qu'on écoute est ce qui sera cloné.
Émotions : 4 essais, on garde les fidèles puis le timbre le plus proche de cette référence. La carte est prise par vidpipe.gpu.
Tout reste dans out/_ia_bench/voix/ (page A_ECOUTER.html).
"""
import html, json, shutil, subprocess, sys
from functools import partial
from pathlib import Path
import numpy as np, soundfile as sf, yaml
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from vidpipe import gpu, timeline, tts, words
from vidpipe.catalog import load_catalog, voix_pour
from vidpipe.normalize import to_spoken
from voix_anglaises import HOW
REFS = ROOT / "assets/voices/qwen"; PY = ROOT / "tools/qwen/.venv/Scripts/python.exe"
B = ROOT / "out/_ia_bench/voix"; JEU = B / "repliques"
FIN = "original fictional video game character, clean studio recording"
WHO = {       # description de la section 5 du plan, avec une nuance par candidat
    "marlo": ["Native American English male voice, 45 years old, huge man, very deep and gravelly, slow and overconfident delivery",
              "Native American English male voice, 45 years old, very deep bass, thick gravelly chest voice, slow, boastful and self-satisfied",
              "Native American English male voice, 45 years old, very low, rough and gravelly, big and heavy, overconfident tough guy, unhurried",
              # 4 à 6 : les trois premiers sortaient trop aigus et trop rapides sur la ligne longue
              "Extremely deep male bass voice, lowest register, native American English, 45 years old, gravelly, speaks slowly, heavy and overconfident",
              "Very low-pitched rumbling bass voice of a giant 45 year old American man, gravelly, slow drawl, every word weighed, smug",
              "Male, 45, American accent, sub-bass chest voice, rough gravel, low pitch throughout, slow pace, relaxed and arrogant"],
    "iris": ["Native American English female voice, 35 years old, cool, dry and amused, precise articulation",
             "Native American English female voice, 35 years old, low-key and cool, dry wit, clipped precise consonants, quietly amused",
             "Native American English female voice, 35 years old, clear and cold, elegant, deadpan, amused, very precise diction"],
    "quill": ["Native English male voice, 70 years old, elderly waiter, polite, very calm, slightly nasal",
              "Native English male voice, 70 years old, thin old voice, slightly nasal, courteous butler manners, very calm and even",
              "Native English male voice, 70 years old, light, dry and aged, a little nasal, perfectly polite and composed",
              # 4 à 6 : clonées, les premières devenaient graves (proches de marlo) et trop rapides
              "Old man, 70 years old, high-pitched thin tenor voice, slightly nasal, native English, speaks slowly and very calmly, polite waiter",
              "Elderly male, 70 years old, light reedy high voice, nasal, native English, slow measured pace, gentle, courteous and serene",
              "Thin frail old man's voice, 70 years old, high register, slightly nasal, native English, unhurried, every word clearly separated, polite"],
}
JOUER = {"courte": "calm and natural, in character", "longue": "calm conversational tone, neutral, in character", "colere": "angry and outraged, loud, in character"}
TEXTES = {
    "marlo": {"courte": "Sit down. Dinner is on me.", "longue": "I have been coming to this city for twenty years, and believe me, nobody here has ever told me what I can order.",
              "colere": "Are you kidding me? Do you have any idea who you are talking to? Take it back, right now!"},
    "iris": {"courte": "How very generous of you.", "longue": "I like this table. You can see the whole city from here, and you can also see exactly who is about to make a mistake.",
             "colere": "That is enough! I asked you one simple question, and you lied to my face twice!"},
    "quill": {"courte": "Your table is ready, madam.", "longue": "Good evening, and welcome. The kitchen closes at ten, the view is free, and I will be at your service for the whole evening.",
              "colere": "No, sir! Absolutely not! In fifty years of service, I have never been spoken to like that!"},
}
EMOTIONS = {"marlo": ["proud", "scared"], "iris": ["sly"], "quill": []}      # celles du scénario, en plus de neutral
GRAINES = (11, 22, 33, 44)
VOISINES = ["inspecteur", "elder", "rex", "phil", "fraise", "tomate", "ellie", "sprite"]
HAUTEUR = """
import sys,json,librosa,numpy as np; r={}
for w in json.load(open(sys.argv[1],encoding='utf-8')):
    x,sr=librosa.load(w,sr=16000); f=librosa.pyin(x,fmin=50,fmax=500,sr=sr)[0]; f=f[~np.isnan(f)]
    r[w]=[float(np.mean(f)),float(np.median(f))] if len(f) else [0.,0.]
json.dump(r,open(sys.argv[2],'w',encoding='utf-8'))
"""
EMPREINTES = """
import sys,json,torch; from qwen_tts import Qwen3TTSModel
m=Qwen3TTSModel.from_pretrained(sys.argv[1],device_map='cuda:0',dtype=torch.bfloat16)
json.dump({w:m.create_voice_clone_prompt(ref_audio=w,x_vector_only_mode=True)[0].ref_spk_embedding.float().flatten().tolist() for w in json.load(open(sys.argv[2],encoding='utf-8'))},open(sys.argv[3],'w',encoding='utf-8'))
"""


def lire(p: Path, defaut=None):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else ({} if defaut is None else defaut)


def ecrire(p: Path, d) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8"); return p


def rel(p: Path) -> str: return Path(p).relative_to(B).as_posix()


def python_qwen(*a): subprocess.run([str(PY), "-X", "utf8", *map(str, a)], check=True)


def creer(demandes: list[dict], a_comparer: list[Path]) -> None:
    """VoiceDesign puis empreintes de timbre, en une seule prise de la carte."""
    demandes = [d for d in demandes if not Path(d["out"]).exists()]
    E = lire(B / "empreintes.json"); neufs = [str(w) for w in a_comparer if str(w) not in E or str(w) in {d["out"] for d in demandes}]
    if not demandes and not neufs: return
    with gpu.carte("voix", 3600):
        if demandes: python_qwen(ROOT / "tools/qwen/worker.py", "design", ecrire(B / "demandes.json", demandes))
        python_qwen("-c", EMPREINTES, ROOT / "tools/qwen/models/Base", ecrire(B / "liste.json", neufs), B / "neuves.json")
    ecrire(B / "empreintes.json", {**E, **lire(B / "neuves.json")})


def timbre() -> dict:
    """Empreintes centrées : brutes, elles se ressemblent toutes à plus de 0,94 et ne séparent même pas marlo de quill."""
    E = {k: np.array(v) for k, v in lire(B / "empreintes.json").items()}
    centre = np.mean([np.mean([v for k, v in E.items() if Path(k).parent.name == d], axis=0) for d in {Path(k).parent.name for k in E}], axis=0)      # chaque personnage pèse autant
    return {k: (v - centre) / np.linalg.norm(v - centre) for k, v in E.items()}


def mesurer(fichiers: dict[Path, str]) -> dict:
    """fichier → texte attendu ; tout se fait sur le processeur."""
    M = lire(B / "mesures.json"); neufs = {w: t for w, t in fichiers.items() if M.get(rel(w), {}).get("mtime") != w.stat().st_mtime_ns}
    if neufs:
        python_qwen("-c", HAUTEUR, ecrire(B / "liste.json", [str(w) for w in neufs]), B / "hauteurs.json"); H = lire(B / "hauteurs.json")
    for w, t in neufs.items():
        x, sr = sf.read(str(w), dtype="float32"); mots = words.transcribe_words(w, language="en"); utile = len(tts.trim_silence(x, sr)) / sr
        pauses = words.silences(words.load_16k(w)); pic = float(np.abs(x).max())
        M[rel(w)] = {"mtime": w.stat().st_mtime_ns, "texte": t, "entendu": "".join(m["word"] for m in mots).strip(), "fidelite": round(words.match_quality(mots, t, "en"), 3),
                     "duree": round(utile, 2), "debit": round(len(t) / utile, 1), "hauteur": round(H[str(w)][0]), "hauteur_mediane": round(H[str(w)][1]),
                     "niveau_db": round(float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)), 1), "pic_db": round(float(20 * np.log10(pic + 1e-9)), 1),
                     "ecretes": int((np.abs(x) >= .999).sum()), "pauses": [round(float(b - a), 2) for a, b in pauses]}
    ecrire(B / "mesures.json", M); return M


def numeros(w: str) -> range: return range(1, len(WHO[w]) + 1)


def fichier(w: str, n: int, ligne: str) -> Path: return B / w / f"{w}_{n}_{ligne}.wav"


def candidats() -> None:
    dem = [{"out": str(fichier(w, n, l)), "text": TEXTES[w][l], "describe": f"{WHO[w][n - 1]}. {FIN}. Acting: {JOUER[l]}.", "seed": 100 * n + 7, "language": "English"}
           for w in WHO for n in numeros(w) for l in JOUER]
    creer(dem, [Path(d["out"]) for d in dem] + [REFS / f"{v}_en_neutral.wav" for v in VOISINES])


def mesures() -> None:
    M = mesurer({fichier(w, n, l): TEXTES[w][l] for w in WHO for n in numeros(w) for l in JOUER}); E = timbre()
    for w in WHO:
        for n in numeros(w):
            for l in JOUER:
                m = M[rel(fichier(w, n, l))]
                print(f"{w}{n} {l:7s} fid {m['fidelite']:.2f} F0 {m['hauteur']}/{m['hauteur_mediane']} Hz {m['duree']}s {m['debit']} car/s RMS {m['niveau_db']} pic {m['pic_db']} écrêtés {m['ecretes']} pauses {m['pauses']}" + (f"  « {m['entendu']} »" if m["fidelite"] < .95 else ""))
            L = E[str(fichier(w, n, "longue"))]
            proches = sorted(((float(L @ E[str(REFS / f"{v}_en_neutral.wav")]), v) for v in VOISINES), reverse=True)[:2]
            autres = {f"{x}{k}": round(float(L @ E[str(fichier(x, k, 'longue'))]), 2) for x in WHO if x != w for k in numeros(x)}
            print(f"   timbre : avec courte {L @ E[str(fichier(w, n, 'courte'))]:.2f}, colère {L @ E[str(fichier(w, n, 'colere'))]:.2f} ; voix du dépôt {[(v, round(s, 2)) for s, v in proches]} ; autres persos {autres}")


def choisir(choix: dict[str, int]) -> None:
    """Émotions du scénario, installation des références, répliques d'essai, page."""
    choix = {**lire(B / "choix.json").get("choix", {}), **choix}
    if set(choix) != set(WHO): raise SystemExit(f"donner un candidat pour chacun : {' '.join(w + '=1' for w in WHO)}")
    ess = {(w, e, s): B / w / f"emotion_{e}_{choix[w]}_{s}.wav" for w in WHO for e in EMOTIONS[w] for s in GRAINES}
    creer([{"out": str(f), "text": HOW[e][1], "describe": f"{WHO[w][choix[w] - 1]}. {FIN}. Acting: {HOW[e][0]}.", "seed": s, "language": "English"} for (w, e, s), f in ess.items()], list(ess.values()))
    M = mesurer({f: HOW[e][1] for (w, e, s), f in ess.items()}); E = timbre()
    refs = {}; detail = {}
    for w in WHO:
        neutre = fichier(w, choix[w], "longue"); refs[f"{w}_en_neutral"] = (neutre, TEXTES[w]["longue"])
        for e in EMOTIONS[w]:
            fid = {s: M[rel(ess[w, e, s])]["fidelite"] for s in GRAINES}; tim = {s: float(E[str(ess[w, e, s])] @ E[str(neutre)]) for s in GRAINES}
            s = max(GRAINES, key=lambda s: (fid[s] >= .9, tim[s])); f = ess[w, e, s]
            print(f"{w} {e} : essai {s}, fidélité {fid[s]:.2f}, timbre {tim[s]:.2f}  (tous : {[(k, round(fid[k], 2), round(tim[k], 2)) for k in GRAINES]})")
            if fid[s] < .8: raise SystemExit(f"{w} {e} : aucun essai fidèle, ajouter des GRAINES")
            refs[f"{w}_en_{e}"] = (f, HOW[e][1]); detail[f"{w}_en_{e}"] = {"essai": rel(f), "timbre": round(tim[s], 2)}
    for nom, (f, _) in refs.items():
        if not (REFS / f"{nom}.wav").exists() or (REFS / f"{nom}.wav").read_bytes() != f.read_bytes(): shutil.copyfile(f, REFS / f"{nom}.wav")
    R = lire(REFS / "refs.json"); R.update({nom: t for nom, (_, t) in refs.items()})
    (REFS / "refs.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
    ecrire(B / "choix.json", {"provisoire": True, "note": "choix fait sur mesures, par un agent qui n'entend pas ; à confirmer à l'oreille", "choix": choix, "emotions": detail})
    repliques(); page()


def repliques() -> None:
    """Les répliques du scénario, par le chemin du film : tts.synthesize_line sous le contrôle qualité de timeline."""
    plan = (ROOT / "PLAN_CUTSCENE_AI.md").read_text(encoding="utf-8").split("## 10. ")[1]
    cat = load_catalog(); L = []
    for s in yaml.safe_load(plan.split("```yaml")[1].split("```")[0])["shots"]:
        for l in s.get("lines", []):
            v = {**voix_pour(cat, l["actor"], "en"), "emotion": l["emotion"]}
            if tts.qwen_emotion(v) != l["emotion"]: raise SystemExit(f"référence manquante : {l['actor']} {l['emotion']}")
            L.append((s["id"], l, to_spoken(l["text"], "en"), v))
    with gpu.carte("voix", 3600):             # toutes les prises possibles d'un coup : ensuite, plus besoin de la carte
        tts._qwen_run([tts._qwen_request(say, v, k) for _, _, say, v in L for k in range(timeline.MAX_ATTEMPTS)])
    JEU.mkdir(parents=True, exist_ok=True); tts._TAKE.clear(); R = []
    for sid, l, say, v in L:
        wav = JEU / f"{sid}_{l['actor']}.wav"
        duree, mots, qa = timeline._synth_with_qa(say, l["text"], v, {}, wav, tts.synthesize_line, partial(words.word_times, language="en"),
                                                  lambda: words.LAST_STATS.pop("match", timeline.NO_CHECK), print)
        R.append({"plan": sid, "acteur": l["actor"], "emotion": l["emotion"], "texte": l["text"], "wav": rel(wav), "duree": round(duree, 2),
                  "duree_max": round(timeline.max_plausible_duration(say), 2), "qa": qa, "mots": mots})
        print(f"{sid} {l['actor']} {l['emotion']} {duree:.2f}s (max {R[-1]['duree_max']}) match {qa['match']} essai {qa['attempt']} {qa['problems']}  {l['text']}", flush=True)
    mesurer({B / r["wav"]: r["texte"] for r in R}); ecrire(JEU / "repliques.json", R)


def page() -> None:
    M, C, E, h = lire(B / "mesures.json"), lire(B / "choix.json"), timbre(), html.escape

    def ligne(titre: str, f: Path, plus: str = "") -> str:
        m = M[rel(f)]; mal = m["fidelite"] < .9
        return (f"<tr><td>{titre}</td><td><audio controls preload=none src='{h(rel(f))}'></audio><p>{h(m['texte'])}</p></td><td class='{'mal' if mal else ''}'>{m['fidelite']:.2f}"
                + (f"<p>entendu : {h(m['entendu'])}</p>" if m["fidelite"] < .95 else "") + f"</td><td>{str(m['hauteur']) + ' / ' + str(m['hauteur_mediane']) if m['hauteur'] else 'non mesurable'}</td><td>{m['debit']}</td><td>{m['duree']}</td>"
                f"<td>{m['niveau_db']} / {m['pic_db']}</td><td>{m['ecretes']}</td><td>{', '.join(map(str, m['pauses'])) or 'aucune'}</td><td>{plus}</td></tr>")
    tete = "<table><tr><th>Ligne<th>Écoute<th>Fidélité<th>Hauteur moy. / méd. (Hz)<th>Débit (car/s)<th>Durée (s)<th>Niveau / pic (dB)<th>Éch. écrêtés<th>Pauses (s)<th>Notes</tr>"
    o = ["<!doctype html><html lang=fr><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Voix à écouter</title><style>body{font:16px/1.5 system-ui;margin:2rem auto;max-width:1200px;padding:0 1rem;color:#222;background:#fafafa}"
         "table{border-collapse:collapse;width:100%;font-size:14px;background:#fff}td,th{border:1px solid #ddd;padding:.4rem .6rem;text-align:left;vertical-align:top}td p{margin:.2rem 0;color:#555}.mal{background:#fde2dd}"
         "section{margin:1.5rem 0;overflow-x:auto}.oui{border-left:6px solid #2a7;padding-left:1rem}code{background:#eee;padding:.1rem .3rem}</style>",
         "<h1>Voix de Marlo, Iris et Quill</h1><p><b>Choix provisoire, fait sur des mesures : personne n'a encore écouté ces voix.</b> Écoutez les candidats de chaque personnage. Pour en changer :</p>"
         f"<p><code>uv run --no-sync python tools/qwen/voix_cutscene.py choisir {' '.join(f'{w}={n}' for w, n in C['choix'].items())}</code> (remplacer les numéros)</p>",
         "<p>Fidélité : ressemblance entre le texte et ce que whisper entend sans aide, de 0 à 1. Timbre : ressemblance de voix, de -1 à 1 (à lire en comparant, ce n'est pas une note).</p>",
         "<h2>Les 7 répliques du scénario, avec les voix provisoires</h2><section>", tete]
    o += [ligne(f"{r['plan']} {r['acteur']}<br>{r['emotion']}", B / r["wav"], f"prise {r['qa']['attempt']}, max {r['duree_max']} s" + "".join(f"<br><b>{h(p)}</b>" for p in r["qa"]["problems"])) for r in lire(JEU / "repliques.json", [])]
    o.append("</table></section>")
    for w in WHO:
        o.append(f"<h2>{w.capitalize()}</h2>")
        for n in numeros(w):
            oui = C["choix"][w] == n; long = E[str(fichier(w, n, "longue"))]
            o += [f"<section class='{'oui' if oui else ''}'><h3>Candidat {n}{' : choix provisoire' if oui else ''}</h3><p>{h(WHO[w][n - 1])}</p>", tete]
            o += [ligne(l, fichier(w, n, l), "devient la référence neutre" if l == "longue" else f"timbre {long @ E[str(fichier(w, n, l))]:.2f} avec la longue") for l in JOUER]
            if oui: o += [ligne(k.rsplit("_", 1)[1], B / d["essai"], f"référence d'émotion, timbre {d['timbre']} avec la neutre") for k, d in C["emotions"].items() if k.startswith(w + "_")]
            o.append("</table></section>")
    (B / "A_ECOUTER.html").write_text("\n".join(o), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    etape = sys.argv[1] if len(sys.argv) > 1 else ""
    if etape == "choisir": choisir({a: int(b) for a, b in (x.split("=") for x in sys.argv[2:])})
    elif etape in ("candidats", "mesures", "page"): globals()[etape]()
    else: raise SystemExit(__doc__)
