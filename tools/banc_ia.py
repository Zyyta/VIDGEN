"""Banc d'essai de ComfyUI : lance une liste de travaux, mesure le temps et la mémoire.

    uv run --no-sync python tools/banc_ia.py out/_ia_bench/1.1/travaux.yaml            # prend la carte, lance et arrête ComfyUI
    uv run --no-sync python tools/banc_ia.py --surveille 7200                          # mesure la machine pendant le travail d'un autre, sans verrou
    uv run --no-sync python tools/banc_ia.py --verifie                                 # workflows et profils contre /object_info (lance aussi ComfyUI)

travaux.yaml : {test: "1.1", profil: p6, travaux: [{nom, workflow, prompt, graine, image: "@autre_travail", taille: {width: 480}}]}
« @nom » reprend la sortie d'un travail précédent. Une clé connue de profils.yaml (entrees) est un texte ou un nombre,
un autre titre de nœud est un dictionnaire {entrée: valeur}. Résultats : out/_ia_bench/<test>/ et out/_ia_bench/bench.jsonl.
"""
from __future__ import annotations

import argparse
import copy
import ctypes
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vidpipe import comfy, gpu                                                          # noqa: E402

IA = ROOT / "assets" / "ia"
BANC = ROOT / "out" / "_ia_bench"
OUTILS = ROOT / "tools" / "comfy"
FICHIERS = ("image", "ref1", "ref2", "audio")


def profils() -> dict:
    return yaml.safe_load((IA / "profils.yaml").read_text(encoding="utf-8"))


def par_titre(wf: dict) -> dict:
    return {n["_meta"]["title"]: n for n in wf.values()}


def preparer(nom: str, profil: str, valeurs: dict, cfg: dict | None = None) -> dict:
    """Workflow rempli : réglages du profil, puis valeurs du travail."""
    cfg = cfg or profils()
    wf = json.loads((IA / "workflows" / f"{nom}.json").read_text(encoding="utf-8"))
    noeuds = par_titre(wf)
    entrees = cfg["entrees"] | (cfg["entrees"].get("par_workflow") or {}).get(nom, {})
    demandes = copy.deepcopy(cfg["profils"][profil].get(nom, {}))
    for titre, v in valeurs.items():
        demandes.setdefault(titre, {}).update(v if isinstance(v, dict) else {entrees[titre]: v})
    for titre, champs in demandes.items():
        for entree, v in champs.items():
            if entree not in noeuds[titre]["inputs"]:
                raise KeyError(f"{nom} : le nœud « {titre} » n'a pas d'entrée {entree}")
            noeuds[titre]["inputs"][entree] = v
    return wf


# ---------------------------------------------------------------- mesures
class _Memoire(ctypes.Structure):
    _fields_ = [("taille", ctypes.c_ulong), ("charge", ctypes.c_ulong)] + [(x, ctypes.c_ulonglong) for x in
                ("ram", "ram_libre", "engage_max", "engage_libre", "v", "v_libre", "ext")]


def memoire() -> tuple[int, int]:
    """RAM utilisée et mémoire engagée (RAM + fichier d'échange), en Mo, pour tout l'ordinateur."""
    m = _Memoire(taille=ctypes.sizeof(_Memoire))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return (m.ram - m.ram_libre) >> 20, (m.engage_max - m.engage_libre) >> 20


class Surveille:
    """Pics de mémoire et de température pendant le bloc (toute la machine, pas seulement ComfyUI)."""

    def __enter__(self):
        self.pics = {"vram_pic_mo": 0, "temp_max": 0, "ram_pic_mo": 0, "engage_pic_mo": 0}
        self.fin = threading.Event()
        self.t = threading.Thread(target=self._lire, daemon=True)
        self.t.start()
        return self.pics

    def _lire(self):
        while not self.fin.is_set():
            r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,temperature.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True)
            vals = [round(float(x)) for x in r.stdout.split(",") if r.returncode == 0] + list(memoire())   # température parfois décimale
            if len(vals) == 4:
                self.pics.setdefault("vram_debut_mo", vals[0])
                for k, v in zip(("vram_pic_mo", "temp_max", "ram_pic_mo", "engage_pic_mo"), vals):
                    self.pics[k] = max(self.pics[k], v)
            self.fin.wait(.4)

    def __exit__(self, *_):
        self.fin.set()
        self.t.join(5)
        if not self.pics["vram_pic_mo"]:                                                # mieux vaut rien qu'un faux zéro
            self.pics.update(dict.fromkeys(self.pics), note="pics non mesurés")


def _ps(script: str, *args: str) -> tuple[int, str]:
    """Lance un script de tools/comfy. Sortie dans un fichier : ComfyUI hériterait d'un tube et bloquerait la lecture."""
    journal = BANC / f"{script}.log"
    with open(journal, "wb") as f:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(OUTILS / f"{script}.ps1"), *args],
                           stdout=f, stderr=subprocess.STDOUT)
    return r.returncode, journal.read_text(encoding="utf-8", errors="replace").strip()


def _journal(debut: int = 0) -> tuple[str, int]:
    brut = (OUTILS / "comfy.err.log").read_bytes()
    return re.sub(r"\x1b\[[0-9;]*m", "", brut[debut:].decode("utf-8", "replace")).replace("\r", "\n"), len(brut)


def _caches(ident: str) -> list[str]:
    h = comfy._json(f"/history/{ident}")[ident]
    return next((m.get("nodes", []) for nom, m in h["status"]["messages"] if nom == "execution_cached"), [])


@contextmanager
def serveur(options: str = "", nom_agent: str = "moteur"):
    """Prend la carte, lance ComfyUI, puis l'arrête toujours avant de rendre la carte."""
    with gpu.carte(nom_agent, 3600 * 3):
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)                      # pas de veille pendant le calcul
        try:
            t0 = time.monotonic()
            code, texte = _ps("start", *(["-Options", options] if options else []))
            print(texte, f"({time.monotonic() - t0:.0f} s)", flush=True)
            if code:
                raise comfy.ServeurInjoignable("ComfyUI n'a pas démarré")
            yield
        finally:
            print(_ps("stop")[1], flush=True)
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


def lancer(plan: dict, options: str = "", nom_agent: str = "moteur") -> int:
    cfg, test = profils(), str(plan["test"])
    d = BANC / test
    d.mkdir(parents=True, exist_ok=True)
    faits: dict[str, Path] = {}
    echecs, vus = 0, set()
    with serveur(options, nom_agent):
        for t in plan["travaux"]:
            t = dict(t)
            nom, wfn, profil = t.pop("nom"), t.pop("workflow"), t.pop("profil", plan.get("profil", "p6"))
            prefixe = t.pop("sortie", f"vidpipe/{test}_{nom}")
            ligne = {"date": time.strftime("%Y-%m-%d %H:%M:%S"), "test": test, "nom": nom, "workflow": wfn, "profil": profil,
                     "options": options, "chaud": wfn in vus}
            debut, t0 = _journal()[1], time.monotonic()
            try:
                for k in FICHIERS:
                    if k in t:
                        src = faits[t[k][1:]] if str(t[k]).startswith("@") else ROOT / t[k]
                        t[k] = comfy.upload_image(src, f"{test}_{k}_{src.name}")
                wf = preparer(wfn, profil, t | {"sortie": prefixe}, cfg)
                par = {k: v["inputs"] for k, v in par_titre(wf).items()}
                ligne |= {"modele": [v["unet_name"] for v in par.values() if "unet_name" in v], "largeur": par["taille"]["width"],
                          "hauteur": par["taille"]["height"], "images": par["taille"].get("length", 1),
                          "pas": (par.get("pas") or par["graine"])["steps"], "graine": par["graine"].get("noise_seed", par["graine"].get("seed")),
                          "prompt": par["prompt"]["text"]}
                with Surveille() as pics:
                    t0 = time.monotonic()
                    ident = comfy.queue(wf)
                    sorties = comfy.wait(ident, timeout=2400, pause=.3, reponse=120)
                    ligne["secondes"] = round(time.monotonic() - t0, 1)
                recu = comfy.fetch(sorties, d)[0]
                cible = d / f"{nom}{recu.suffix}"
                recu.replace(cible)
                faits[nom] = cible
                vus.add(wfn)
                ligne |= pics | {"noeuds_en_cache": sorted(wf[i]["_meta"]["title"] for i in _caches(ident) if i in wf),
                                 "fichier": cible.relative_to(ROOT).as_posix(), "ok": True}
            except (comfy.ComfyErreur, KeyError, OSError, IndexError) as e:
                echecs += 1
                ligne |= {"secondes": round(time.monotonic() - t0, 1), "ok": False, "erreur": f"{type(e).__name__} : {e}"[:600]}
            (d / f"{nom}.log").write_text(_journal(debut)[0], encoding="utf-8")
            with open(BANC / "bench.jsonl", "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
            print(json.dumps({k: v for k, v in ligne.items() if k not in ("prompt", "modele", "date")}, ensure_ascii=False), flush=True)
            if not ligne["ok"] and "ServeurInjoignable" in ligne["erreur"]:
                break
    return 1 if echecs else 0


def surveiller(duree: float) -> int:
    """Pics par tranche de 30 s dans out/_ia_bench/surveille.jsonl, sans prendre la carte (endurance d'une vraie série de prises)."""
    fin, total = time.monotonic() + duree, {}
    while time.monotonic() < fin:
        with Surveille() as pics:
            time.sleep(min(30, max(1, fin - time.monotonic())))
        ligne = {"date": time.strftime("%Y-%m-%d %H:%M:%S"), **pics, "disque_libre_go": round(shutil.disk_usage(ROOT).free / 1e9, 1)}
        with open(BANC / "surveille.jsonl", "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        total = {k: max(total.get(k, 0), pics.get(k) or 0) for k in ("vram_pic_mo", "temp_max", "ram_pic_mo", "engage_pic_mo")}
    print(json.dumps(total))
    return 0


def verifier(info: dict, fichiers: bool = True) -> list[str]:
    """Écarts entre les workflows (profil par profil) et les nœuds du serveur."""
    pb, cfg = [], profils()
    for profil in cfg["profils"]:
        for f in sorted((IA / "workflows").glob("*.json")):
            wf = preparer(f.stem, profil, {}, cfg)
            titres = [n["_meta"]["title"] for n in wf.values()]
            pb += [f"{f.name} : titre en double {t}" for t in {t for t in titres if titres.count(t) > 1}]
            for i, n in wf.items():
                ou, t = f"{profil}/{f.name} {i} {n['class_type']}", info.get(n["class_type"])
                if not t:
                    pb.append(f"{ou} : nœud absent")
                    continue
                connues = {k: v for groupe in ("required", "optional") for k, v in t["input"].get(groupe, {}).items()}
                pb += [f"{ou} : entrée inconnue {k}" for k in n["inputs"] if k.split(".")[0] not in connues]
                pb += [f"{ou} : entrée manquante {k}" for k in t["input"].get("required", {}) if k not in n["inputs"]]
                for k, v in n["inputs"].items():
                    if isinstance(v, list):
                        if v[0] not in wf or v[1] >= len(info[wf[v[0]]["class_type"]]["output"]):
                            pb.append(f"{ou} : lien cassé {k}")
                    elif k in connues and n["class_type"] not in ("LoadImage", "LoadAudio"):
                        genre, reste = connues[k][0], connues[k][1] if len(connues[k]) > 1 else {}
                        choix = genre if isinstance(genre, list) else reste.get("options") if genre == "COMBO" else None
                        if choix is not None and v not in choix and (fichiers or not str(v).endswith((".gguf", ".safetensors"))):
                            pb.append(f"{ou} : {k} = {v} absent des choix")
    return pb


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("travaux", nargs="?", type=Path)
    ap.add_argument("--options", default="", help="options de plus pour ComfyUI, par exemple --options=--disable-dynamic-vram")
    ap.add_argument("--nom", default="moteur", help="nom affiché par le verrou de la carte")
    ap.add_argument("--verifie", action="store_true", help="compare les workflows à /object_info")
    ap.add_argument("--surveille", type=float, metavar="SECONDES", help="mesure la machine pendant ce temps, sans prendre la carte")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if a.surveille:
        return surveiller(a.surveille)
    if a.verifie:
        with serveur(a.options, a.nom):
            info = comfy.node_types()
        (BANC / "object_info.json").write_text(json.dumps(info), encoding="utf-8")
        pb = verifier(info)
        print("\n".join(pb) or "workflows et profils conformes au serveur")
        return bool(pb)
    if not a.travaux:
        ap.error("donner travaux.yaml ou --verifie")
    return lancer(yaml.safe_load(a.travaux.read_text(encoding="utf-8")), a.options, a.nom)


if __name__ == "__main__":
    sys.exit(main())
