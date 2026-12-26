"""Moteur « ia » : images fixes (Klein), prises (Wan), puis frames_ia/ pour assemble.py. ComfyUI fait le calcul, à part.

    uv run python -m vidpipe.ia feuilles --auto                    # fabrique les feuilles de personnages et les décors manquants
    uv run python -m vidpipe.ia feuilles --perso marlo --candidats 4
    uv run python -m vidpipe.ia choisir marlo face 2               # prend le candidat n° 2 (personnage ou décor)

Le film lui-même se lance par vidpipe.film (--style ia). Chaque travail a une clé : le contenu exact de ce qui est demandé
(workflow, modèles, textes, graine, contenu des images et du son). Un résultat lisible portant cette clé n'est jamais refait.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import comfy, gpu
from .catalog import ROOT, load_catalog
from .timeline import ScenarioError

ASSETS = ROOT / "assets" / "ia"

ESSAIS = 3
IPS = 16                    # Wan 2.2 A14B
DUREE_MAX = 4.8             # secondes, section 8.5 du plan
DELAI = 3600.0              # secondes laissées à un seul travail
PAUSE = 1.0                 # entre deux questions à ComfyUI
PAUSE_ERREUR = 3.0
PAUSE_PARTAGE = 5.0         # plus long que la pause de gpu.carte : un programme qui attend peut prendre la carte
DISQUE = {"depart_go": 16, "min_go": 8, "reprise_go": 17, "redemarrer_prises": 4}      # « disque » du profil l'emporte
CONTROLE = 3.0              # secondes entre deux contrôles de l'espace libre pendant un calcul
PAUSE_PLACE = 5.0
ATTENTE_PLACE = 120.0       # après l'arrêt de ComfyUI, le fichier d'échange de Windows rend la place en quelques secondes
COUPURES_MAX = 2            # arrêts dus au disque sans finir le même travail
SUITE = ("Les résultats finis sont gardés : libérer de la place, puis relancer la même commande, elle reprend où elle en était. "
         "Seuils : « disque » dans assets/ia/profils.yaml.")
VITESSE_MAX = 1.5
MONTAGE = 1                 # à augmenter si le post-traitement change

STYLE = ("in-engine cutscene from an early-2000s console action game, real-time 3D render, low-poly sculpted faces with visible facets, "
         "hand-painted diffuse textures, hair made of flat polygon strips, stiff cloth, simple baked shadows, soft bloom, warm evening light, "
         "slightly low-resolution textures, no text, no logo")
STYLE_OBJET = STYLE.replace("low-poly sculpted faces with visible facets", "low-poly shapes with visible facets").replace("hair made of flat polygon strips, stiff cloth, ", "")
CADRES = {"wide": "Wide shot, full bodies and the location visible", "medium": "Medium shot cropped at the waist, the person fills most of the picture, legs out of frame",
          "closeup": "Close-up, head and shoulders", "extreme_closeup": "Extreme close-up, the face fills the frame",
          "two_shot": "Two-shot, both people visible from the waist up"}
CADRES_OBJET = {"wide": "Wide shot of the empty location", "medium": "Medium shot of the object in its surroundings",
                "closeup": "Close-up of the object", "extreme_closeup": "Extreme close-up, the object fills the frame",
                "two_shot": "Medium shot of the objects side by side"}      # plan sans personnage : ni visage, ni corps
ANGLES = {"low": "low camera angle, looking slightly up", "high": "high camera angle, looking slightly down"}
COTES = {"left": "camera placed on the left side", "right": "camera placed on the right side"}
MOUVEMENTS = {"push_in": "Slow push in.", "pull_out": "Slow pull out.", "orbit_left": "Camera slowly orbits left.", "orbit_right": "Camera slowly orbits right.",
              "pan_left": "Camera slowly pans left.", "pan_right": "Camera slowly pans right.", "shake": "Slight camera shake.", "static": "Static camera."}
WORKFLOWS = ("still", "edit", "edit2", "i2v", "talk")
ENTREES = {"prompt": ("text", "prompt", "string", "value"), "graine": ("seed", "noise_seed"), "ref1": ("image",), "ref2": ("image",),
           "image": ("image",), "audio": ("audio",)}
VUES = {"face": "neutral front view, head and shoulders, looking straight at the camera, mouth closed",
        "q_gauche": "three-quarter view turned to the left, head and shoulders, mouth closed",
        "q_droit": "three-quarter view turned to the right, head and shoulders, mouth closed",
        "pied": "full body from head to feet, standing, front view, arms relaxed",
        "expr1": "front view, head and shoulders, proud confident smile",
        "expr2": "front view, head and shoulders, worried and surprised, eyebrows raised"}
VUES_UTILES = ("face", "pied")          # les seules lues par les plans ; les autres sur demande (--toutes), la carte est rare
VUES_DECOR = {"wide": "wide view of the whole place", "table": "The camera is close to one empty table, seen at the eye level of a seated guest: the tabletop fills the bottom of the picture, the rest is out of focus behind",
              "window": "The camera faces the windows straight on: what is seen through them fills the picture, no table in the foreground",
              "reverse": "The camera looks at the inside of the place, away from the windows, warm light coming from behind the camera"}      # « vues » d'un décor du catalogue l'emporte : plus c'est concret, plus l'angle change
LICENCES = [(r"flux-?2-klein.*4b", "FLUX.2 Klein 4B (Black Forest Labs), licence Apache 2.0"), (r"flux2-vae", "FLUX.2 VAE (Black Forest Labs), licence Apache 2.0"),
            (r"qwen_?3", "Qwen3 (Alibaba), licence Apache 2.0"), (r"lightx2v", "LightX2V Wan2.2-Distill-Loras, licence Apache 2.0"),
            (r"wan_?2\.[12]", "Wan 2.1 / 2.2 (Alibaba), licence Apache 2.0"), (r"umt5", "UMT5-XXL (Google), licence Apache 2.0")]


class IaErreur(RuntimeError):
    """Échec du moteur ia, message lisible."""


class FeuilleManquante(IaErreur):
    """Une feuille de personnage ou un décor n'existe pas encore."""


class DisquePlein(IaErreur):
    """Plus assez de place : tout s'arrête, contrairement à un plan raté. Relancer reprend."""


class _PlaceBasse(Exception):
    """L'espace libre est passé sous le seuil : arrêter ComfyUI, ce n'est pas un essai raté."""


class AChoisir(IaErreur):
    """Rien n'est cassé : une décision est attendue de l'utilisateur."""


# --- petits outils -------------------------------------------------------------------------------------------
def sha(x) -> str:
    brut = x if isinstance(x, bytes) else json.dumps(x, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(brut).hexdigest()[:20]


def ecrire(chemin: Path, contenu: bytes | dict | list) -> None:
    """Écriture atomique : le fichier est complet, ou absent."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    brut = contenu if isinstance(contenu, bytes) else json.dumps(contenu, ensure_ascii=False, indent=1).encode()
    tmp = chemin.with_name(f"{chemin.name}.{os.getpid()}.{threading.get_ident()}.part")
    tmp.write_bytes(brut)
    remplacer(tmp, chemin)


def remplacer(source: Path, cible: Path) -> None:
    for essai in range(5):                      # Windows refuse tant qu'un autre programme (la page de choix) lit la cible
        try:
            source.replace(cible)
            return
        except PermissionError:
            if essai == 4:
                raise
            time.sleep(.2)


def lire_json(chemin: Path) -> dict:
    try:
        d = json.loads(chemin.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def nom_contenu(p: Path) -> str:
    return f"vidpipe_{sha(Path(p).read_bytes())}{Path(p).suffix.lower()}"


def video_info(p: Path) -> dict:
    """{images, ips, duree, largeur, hauteur} ; images = 0 si la vidéo est absente ou illisible."""
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries", "stream=nb_read_packets,r_frame_rate,width,height",
                        "-of", "json", str(p)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    flux = (json.loads(r.stdout or "{}").get("streams") or []) if r.returncode == 0 else []
    if not flux:
        return {"images": 0, "ips": IPS, "duree": 0.0, "largeur": 0, "hauteur": 0}
    a, b = map(int, flux[0]["r_frame_rate"].split("/"))
    n, ips = int(flux[0].get("nb_read_packets") or 0), a / (b or 1) or IPS
    return {"images": n, "ips": ips, "duree": n / ips, "largeur": flux[0]["width"], "hauteur": flux[0]["height"]}


def lisible(p: Path) -> bool:
    if not p.is_file() or not p.stat().st_size:
        return False
    if p.suffix == ".mp4":
        return video_info(p)["images"] > 0
    from PIL import Image
    try:
        with Image.open(p) as im:
            im.load()
        return True
    except (OSError, ValueError, SyntaxError):
        return False


# --- profils et workflows ------------------------------------------------------------------------------------
class Profil:
    def __init__(self, nom: str = "p6"):
        f = ASSETS / "profils.yaml"
        if not f.exists():
            raise IaErreur(f"fichier absent : {f}")
        d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        if nom not in (d.get("profils") or {}):
            raise IaErreur(f"profil '{nom}' absent de {f.name} (connus : {', '.join(d.get('profils') or {})})")
        self.nom, self.brut, self.entrees = nom, d["profils"][nom] or {}, d.get("entrees") or {}

    def existe(self, wf: str) -> bool:
        return (ASSETS / "workflows" / f"{wf}.json").exists()

    def modele(self, wf: str) -> dict:
        f = ASSETS / "workflows" / f"{wf}.json"
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise IaErreur(f"workflow {f} absent ou illisible : {e}") from None

    def titres(self, wf: str) -> dict[str, dict]:
        return par_titre(self.modele(wf), wf)

    def places(self, wf: str) -> list[str]:
        """Emplacements d'image du workflow, dans l'ordre où on les remplit."""
        return [t for t in ("image", "ref1", "ref2") if t in self.titres(wf)]

    def reglage(self, cle: str, wf: str, defaut=None):
        return (self.brut.get(wf) or {}).get(cle, self.brut.get(cle, defaut))

    def cotes(self, wf: str) -> dict[str, str]:
        """Noms des entrées de « taille » : {largeur, hauteur, images} → nom dans le nœud."""
        return {"largeur": "width", "hauteur": "height", "images": "length", **(self.entrees.get("taille") or {}),
                **(((self.entrees.get("par_workflow") or {}).get(wf) or {}).get("taille") or {})}

    def entree(self, wf: str, titre: str, noeud: dict) -> str:
        nom = ((self.entrees.get("par_workflow") or {}).get(wf) or {}).get(titre) or self.entrees.get(titre)
        if nom:
            return nom
        trouve = [e for e in ENTREES[titre] if e in noeud["inputs"]]
        if len(trouve) != 1:
            raise IaErreur(f"{wf}.json : entrée du nœud « {titre} » introuvable, l'écrire dans « entrees: » de profils.yaml (possibles : {', '.join(noeud['inputs'])})")
        return trouve[0]

    @property
    def parole_synchro(self) -> bool:
        """Vrai si le profil active talk.json (« parole: talk »). Sinon la bouche bouge sans synchronisation (M1)."""
        return self.brut.get("parole") == "talk" and self.existe("talk")

    @property
    def disque(self) -> dict:
        d = {**DISQUE, **(self.brut.get("disque") or {})}
        if inconnus := set(d) - set(DISQUE):
            raise IaErreur(f"profils.yaml, « disque » : réglage inconnu {', '.join(sorted(inconnus))} (possibles : {', '.join(DISQUE)})")
        if not d["min_go"] <= d["depart_go"] <= d["reprise_go"]:
            raise IaErreur("profils.yaml, « disque » : il faut min_go <= depart_go <= reprise_go")
        return d

    @property
    def images_max(self) -> int:
        m = min(81, int(self.reglage("images_max", "i2v", 81)))
        return (m - 1) // 4 * 4 + 1


def par_titre(wf: dict, nom: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for ident, n in wf.items():
        t = (n.get("_meta") or {}).get("title") or ident
        if t in out:
            raise IaErreur(f"{nom}.json : deux nœuds portent le titre « {t} »")
        out[t] = n
    return out


def remplir(profil: Profil, nom: str, valeurs: dict) -> dict:
    """Workflow prêt à envoyer. ``valeurs`` : {titre: valeur}, et {"taille": {"images": n}}. Rien n'est deviné : un titre ou une entrée absents font échouer."""
    wf = copy.deepcopy(profil.modele(nom))
    titres = par_titre(wf, nom)

    def poser(titre: str, entree: str, valeur) -> None:
        if titre not in titres:
            raise IaErreur(f"{nom}.json : pas de nœud intitulé « {titre} » (titres : {', '.join(titres)})")
        ins = titres[titre]["inputs"]
        if entree not in ins:
            raise IaErreur(f"{nom}.json : le nœud « {titre} » n'a pas d'entrée « {entree} » (entrées : {', '.join(ins)})")
        if isinstance(ins[entree], list):
            raise IaErreur(f"{nom}.json : l'entrée « {entree} » de « {titre} » est reliée à un autre nœud, elle ne peut pas être remplacée")
        ins[entree] = valeur

    section = profil.brut.get(nom) or {}
    noms = profil.cotes(nom)
    for c in ("largeur", "hauteur"):          # une image fixe garde la taille de son workflow, plus grande que celle des clips
        if v := profil.reglage(c, nom) if nom in ("i2v", "talk") else section.get(c):
            poser("taille", noms[c], v)
    for titre, reglages in section.items():
        if isinstance(reglages, dict):
            for e, v in reglages.items():
                poser(titre, e, v)
    for titre, v in valeurs.items():
        if titre == "taille":
            for c, x in v.items():
                poser(titre, noms[c], x)
        elif titre not in titres:
            raise IaErreur(f"{nom}.json : pas de nœud intitulé « {titre} » (titres : {', '.join(titres)})")
        else:
            poser(titre, profil.entree(nom, titre, titres[titre]), v)
    if "sortie" not in titres:
        raise IaErreur(f"{nom}.json : pas de nœud intitulé « sortie »")
    return wf


def cle_workflow(wf: dict) -> str:
    return sha({i: [n["class_type"], n["inputs"]] for i, n in wf.items()})


def modeles(wf: dict) -> list[str]:
    return sorted({v for n in wf.values() for v in n["inputs"].values() if isinstance(v, str) and re.search(r"\.(safetensors|gguf|sft|ckpt|pth?|bin)$", v)})


def nb_images(images: int, fps: int, maxi: int = 81) -> int:
    """Images à générer à 16 ips pour un plan de ``images`` images à ``fps`` (section 8.5)."""
    if images / fps > DUREE_MAX + 1e-6:
        raise ScenarioError(f"plan de {images / fps:.1f} s : {DUREE_MAX} s au plus en ia, le couper en deux")
    besoin = math.ceil(images * IPS / fps - 1e-9)
    n = min(maxi, max(33, 4 * math.ceil((besoin + 3) / 4) + 1))
    if n < besoin:
        raise ScenarioError(f"plan de {images / fps:.1f} s : ce profil s'arrête à {maxi} images ({maxi / IPS:.1f} s), raccourcir le plan")
    return n


# --- ComfyUI : démarrage, arrêt, travaux ----------------------------------------------------------------------
def demarrer_comfy() -> bool:
    """Démarre ComfyUI s'il ne tourne pas. Vrai si c'est à nous de l'arrêter."""
    try:
        comfy.etat()
        return gpu.comfy_a_nous()             # reste d'un film tué sous un verrou hérité ; sinon gpu.carte l'a déjà arrêté
    except comfy.ServeurLent:
        return gpu.comfy_a_nous()
    except comfy.ServeurInjoignable:
        if comfy.url_base() != comfy.URL_DEFAUT:
            raise
    print("[ia] démarrage de ComfyUI", flush=True)
    ecrire(gpu.marque(), {"pid": None, "debut": time.time()})      # avant de lancer : un arrêt pendant le démarrage ne laisse pas un ComfyUI inconnu
    try:
        code, texte = gpu.script_comfy("start.ps1")
        if code:
            raise comfy.ServeurInjoignable(f"ComfyUI n'a pas démarré : {texte[-1200:]}")
        ecrire(gpu.marque(), {"pid": gpu.pid_comfy()})
    except BaseException:                     # échec, ou Ctrl+C : le processus est peut-être déjà là
        if gpu.comfy_a_nous():
            arreter_comfy()
        raise
    return True


def arreter_comfy() -> None:
    code, texte = gpu.script_comfy("stop.ps1")
    if code:
        print(f"[ia] ATTENTION, ComfyUI n'a pas pu être arrêté, il garde de la mémoire GPU : {texte}", flush=True)
    else:
        gpu.marque().unlink(missing_ok=True)


def espace_libre(dossier: Path) -> float:
    """Go libres sur le disque le plus plein, entre celui des résultats et celui de Windows (son fichier d'échange grossit pendant Wan)."""
    libres = []
    for d in {Path(dossier).resolve().anchor, os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/"}:
        try:
            libres.append(shutil.disk_usage(d).free / 2**30)
        except OSError:
            pass
    return min(libres, default=math.inf)


@dataclass
class Travail:
    nom: str                          # nom du workflow
    wf: dict
    dossier: Path
    suffixe: str
    libelle: str
    fichiers: list[Path] = field(default_factory=list)      # images et son à envoyer (sous leur nom_contenu)
    info: dict = field(default_factory=dict)                # écrit dans le .json à côté
    duree_min: float = 0.0

    @property
    def cle(self) -> str:
        return cle_workflow(self.wf)

    @property
    def cible(self) -> Path:
        return self.dossier / f"{self.cle}{self.suffixe}"


class Atelier:
    """Session GPU paresseuse : la carte et ComfyUI ne sont pris qu'au premier travail vraiment à faire."""

    def __init__(self, nom: str, attente: float = 7200, tranche: float = 1800, disque: dict | None = None):
        self.nom, self.attente, self.tranche = nom, attente, tranche
        self.disque = {**DISQUE, **(disque or {})}
        self.faits = 0
        self.libre_min = math.inf           # Go libres, au plus bas
        self._libre_travail = math.inf      # la même chose, pour le travail en cours
        self._prises = 0                    # depuis le démarrage de ComfyUI
        self._carte = None
        self._a_nous = self._herite = False
        self._envoyes: set[str] = set()
        self._famille = None
        self._bloques: dict[str, IaErreur] = {}

    def __enter__(self) -> "Atelier":
        return self

    def __exit__(self, *exc) -> None:
        self.fermer()
        if self.libre_min < math.inf:
            print(f"[ia] espace libre au plus bas : {self.libre_min:.1f} Go", flush=True)

    def _libre(self, dossier: Path) -> float:
        libre = espace_libre(dossier)
        self.libre_min = min(self.libre_min, libre)
        self._libre_travail = min(self._libre_travail, libre)
        return libre

    def _attendre_depart(self, dossier: Path) -> None:
        """Avant de lancer ComfyUI pour une prise : il faut la place que Windows prendra pendant le calcul. Un ComfyUI qui vient de s'arrêter la rend en quelques secondes."""
        t0, seuil = time.monotonic(), self.disque["depart_go"]
        while (libre := self._libre(dossier)) < seuil:
            if time.monotonic() - t0 >= ATTENTE_PLACE:
                self.fermer()
                raise DisquePlein(f"pas assez de place pour lancer une prise vidéo : {libre:.1f} Go libres, il en faut {seuil} au départ "
                                  f"(Windows en prend environ 7 pendant le calcul, puis les rend). {SUITE}")
            time.sleep(PAUSE_PLACE)

    def _verifier_place(self, dossier: Path) -> None:
        if (libre := self._libre(dossier)) < self.disque["min_go"]:
            raise _PlaceBasse(f"{libre:.1f} Go libres, sous le seuil de {self.disque['min_go']} Go")

    def _recuperer_place(self, dossier: Path, raison: str, coupures: int) -> None:
        """Arrête ComfyUI et rend la carte, puis attend que la place revienne. DisquePlein sinon."""
        print(f"[ia] disque : {raison}. Arrêt de ComfyUI, les résultats finis sont gardés.", flush=True)
        self.fermer()
        if coupures >= COUPURES_MAX:
            raise DisquePlein(f"disque presque plein : {coupures} arrêts sans pouvoir finir le même travail ({raison}). {SUITE}")
        t0 = time.monotonic()
        while (libre := self._libre(dossier)) < self.disque["reprise_go"]:
            if time.monotonic() - t0 >= ATTENTE_PLACE:
                raise DisquePlein(f"disque presque plein : {libre:.1f} Go libres, il en faut {self.disque['reprise_go']} pour reprendre. {SUITE}")
            time.sleep(PAUSE_PLACE)
        print(f"[ia] disque : {libre:.1f} Go libres après {time.monotonic() - t0:.0f} s, reprise", flush=True)

    def _redemarrer(self, t: Travail) -> None:
        """ComfyUI repart à neuf toutes les quelques prises, carte gardée : sa mémoire engagée fait grossir le fichier d'échange."""
        n, self._prises = self._prises, 0
        self._envoyes.clear()
        self._famille = None
        if not self._a_nous:                # ouvert par quelqu'un d'autre : on ne l'arrête pas
            self._discret(comfy.free)
            return
        t0 = time.monotonic()
        arreter_comfy()
        self._a_nous = False
        if t.suffixe == ".mp4":
            self._attendre_depart(t.dossier)
        self._a_nous = demarrer_comfy()
        print(f"[ia] ComfyUI redémarré après {n} prises, en {time.monotonic() - t0:.0f} s", flush=True)

    def _attendre(self, ident: str, dossier: Path) -> dict:
        """comfy.wait par petites tranches, pour surveiller le disque pendant le calcul."""
        fin = time.monotonic() + DELAI
        while True:
            try:
                return comfy.wait(ident, timeout=max(0.0, min(CONTROLE, fin - time.monotonic())), pause=PAUSE)
            except comfy.DelaiDepasse:
                if time.monotonic() >= fin:
                    raise comfy.DelaiDepasse(f"travail {ident} pas fini après {DELAI:.0f} s") from None
            self._verifier_place(dossier)

    def _ouvrir(self, t: Travail) -> None:
        if self._carte and self.tranche and not self._herite and time.monotonic() - self._debut > self.tranche:
            print(f"[ia] {self.tranche / 60:.0f} min passées : la carte est rendue un instant aux autres programmes", flush=True)
            self.fermer()
            time.sleep(PAUSE_PARTAGE)
        if self._carte:
            if self.disque["redemarrer_prises"] and self._prises >= self.disque["redemarrer_prises"]:
                self._redemarrer(t)
            return
        if t.suffixe == ".mp4":
            self._attendre_depart(t.dossier)
        self._prises = 0
        self._herite = bool(os.environ.get(gpu.TENU))
        c = gpu.carte(self.nom, self.attente)
        c.__enter__()
        self._carte, self._debut = c, time.monotonic()
        self._a_nous = demarrer_comfy()

    def fermer(self) -> None:
        if not self._carte:
            return
        try:
            if self._a_nous:
                arreter_comfy()
            else:
                self._discret(comfy.free)
        finally:
            c, self._carte = self._carte, None
            self._a_nous, self._famille = False, None
            self._envoyes.clear()
            c.__exit__(None, None, None)

    @staticmethod
    def _discret(f, *a) -> None:
        try:
            f(*a)
        except comfy.ComfyErreur:
            pass

    def _interrompre(self, ident: str | None) -> None:
        if ident:
            self._discret(comfy._json, "/queue", {"delete": [ident]})
            self._discret(comfy._json, "/interrupt", {"prompt_id": ident})

    def _apres_erreur(self, e: comfy.ComfyErreur, ident: str | None) -> None:
        self._envoyes.clear()
        if isinstance(e, comfy.MemoireInsuffisante):
            self._discret(comfy.free)
        elif isinstance(e, comfy.DelaiDepasse):
            self._interrompre(ident)
        if isinstance(e, (comfy.ServeurInjoignable, comfy.DelaiDepasse)) and not isinstance(e, comfy.ServeurLent) and self._carte:
            if self._a_nous:
                arreter_comfy()
            try:
                self._a_nous = demarrer_comfy() or self._a_nous
            except comfy.ComfyErreur as e2:
                print(f"[ia] {e2}", flush=True)
        time.sleep(PAUSE_ERREUR)

    def executer(self, t: Travail) -> Path:
        cible = t.cible
        if lisible(cible):
            avant = lire_json(cible.with_suffix(".json"))
            if any(avant.get(k) != v for k, v in t.info.items()):
                mesure = video_info(cible) if t.suffixe == ".mp4" else {}
                ecrire(cible.with_suffix(".json"), {**avant, **mesure, "cle": t.cle, "modeles": modeles(t.wf), **t.info})
            return cible
        if t.nom in self._bloques:
            raise self._bloques[t.nom]
        essai, coupures = 1, 0
        while essai <= ESSAIS:
            ident = None
            try:
                self._libre_travail = math.inf
                self._verifier_place(t.dossier)             # avant de démarrer ComfyUI pour rien
                self._ouvrir(t)
                if lisible(cible):                          # fait par un autre programme pendant l'attente de la carte
                    return cible
                famille = "image" if t.nom in ("still", "edit", "edit2") else t.nom
                if self._famille not in (None, famille):
                    self._discret(comfy.free)               # les modèles d'images ne servent plus : la mémoire vive manque vite
                self._famille = famille
                t0 = time.monotonic()
                wf = copy.deepcopy(t.wf)
                for f in t.fichiers:
                    nom = nom_contenu(f)
                    if nom not in self._envoyes and comfy.upload_image(f, nom) != nom:
                        raise comfy.ComfyErreur(f"ComfyUI a renommé le fichier envoyé {nom}")
                    self._envoyes.add(nom)
                ident = comfy.queue(wf)
                sorties = self._attendre(ident, t.dossier)
                self._recevoir(t, sorties, time.monotonic() - t0)
                self.faits += 1
                self._prises += t.suffixe == ".mp4"
                print(f"[ia] {t.libelle} : prêt en {time.monotonic() - t0:.0f} s" + (f", disque au plus bas {self._libre_travail:.1f} Go" if t.suffixe == ".mp4" else ""), flush=True)
                return cible
            except _PlaceBasse as e:                                       # ne compte pas comme un essai raté
                coupures += 1
                self._interrompre(ident)
                self._recuperer_place(t.dossier, str(e), coupures)
            except (comfy.NoeudManquant, comfy.ModeleManquant) as e:       # recommencer n'y changerait rien
                self._bloques[t.nom] = IaErreur(f"{t.nom}.json ne peut pas tourner : {e}")
                raise self._bloques[t.nom] from None
            except comfy.ComfyErreur as e:
                derniere = e
                print(f"[ia] {t.libelle} : essai {essai}/{ESSAIS} raté : {e}", flush=True)
                if essai < ESSAIS or isinstance(e, comfy.DelaiDepasse):
                    self._apres_erreur(e, ident)
                essai += 1
            except BaseException:                                           # Ctrl+C : ne pas laisser la carte travailler pour rien
                self._interrompre(ident)
                raise
        raise IaErreur(f"{t.libelle} : échec après {ESSAIS} essais : {derniere}")

    def _recevoir(self, t: Travail, sorties: dict, secondes: float) -> None:
        ident = next(i for i, n in t.wf.items() if (n.get("_meta") or {}).get("title", i) == "sortie")
        recu = t.dossier / f".{t.cle}.tmp"
        shutil.rmtree(recu, ignore_errors=True)
        try:
            fichiers = [p for p in comfy.fetch({ident: sorties.get(ident) or {}}, recu) if p.suffix.lower() == t.suffixe]
            if not fichiers or not lisible(fichiers[0]):
                raise comfy.ComfyErreur(f"le nœud « sortie » n'a pas rendu de fichier {t.suffixe} lisible")
            mesure = {}
            if t.suffixe == ".mp4":
                mesure = video_info(fichiers[0])
                if mesure["duree"] + 1e-6 < t.duree_min:
                    raise comfy.ComfyErreur(f"vidéo trop courte : {mesure['duree']:.2f} s au lieu de {t.duree_min:.2f} s")
            ecrire(t.cible.with_suffix(".json"), {**t.info, **mesure, "cle": t.cle, "workflow": t.nom, "modeles": modeles(t.wf), "secondes": round(secondes, 1),
                                                  "date": time.strftime("%Y-%m-%d %H:%M:%S"), "envoye": t.wf})
            remplacer(fichiers[0], t.cible)
        finally:
            shutil.rmtree(recu, ignore_errors=True)


# --- textes ---------------------------------------------------------------------------------------------------
def description(spec: dict, qui: str) -> str:
    d = spec.get("prompt")
    if not d:
        raise IaErreur(f"« {qui} » n'a pas de description en anglais dans assets/catalog.yaml (champ « prompt »)")
    return str(d).strip().rstrip(".")


def sans_mains(desc: str) -> str:
    """Description sans ce qui se porte ou se tient à la main. Dans un gros plan, le modèle mettrait la bague ou le plateau sur la veste."""
    return ", ".join(x for x in desc.split(", ") if not re.search(r"\b(rings?|gloves?|trays?|bracelets?|watch)\b", x, re.I))


def court(desc: str) -> str:
    """« huge broad-shouldered man, 45, … » → « the huge broad-shouldered man » : le modèle ne connaît pas les prénoms."""
    return "the " + re.sub(r"^(an?|the)\s+", "", desc.split(",")[0].strip(), flags=re.I)


def nommer(texte: str, cast: dict[str, str]) -> str:
    for qui, desc in cast.items():
        texte = re.sub(rf"\b(the\s+)?{re.escape(qui)}\b", lambda m, d=desc: court(d), texte, flags=re.I)
    return texte


def cadrage(cam: dict, objet: bool = False) -> str:
    return ", ".join(x for x in ((CADRES_OBJET if objet else CADRES)[cam["shot_type"]], ANGLES.get(cam.get("angle")), COTES.get(cam.get("side"))) if x)


def personnages(plan: dict, cast: dict[str, str]) -> list[str]:
    """Personnages dessinés : les refs, puis ceux que l'image cite ou que la caméra vise."""
    g = plan["gen"]
    cites = [c for c in cast if re.search(rf"\b{re.escape(c)}\b", g["image"], re.I)]
    return list(dict.fromkeys([*(g.get("refs") or []), *cites, *(plan["camera"]["target"] if g.get("refs") else [])]))


def prompt_mouvement(plan: dict, cast: dict[str, str]) -> str:
    g = plan["gen"]
    m = nommer(g.get("motion") or "", cast).strip()
    if g["mode"] == "talk" and not re.search(r"\b(speak|talk|say)", m, re.I):
        m = f"The character is speaking. {m}".strip()
    if "camera" not in m.lower() and not re.search(r"\b(push in|pull out|zoom)", m, re.I):
        m = f"{m} {MOUVEMENTS[plan['camera'].get('move') or 'static']}".strip()
    return f"{m[:1].upper()}{m[1:]} Stiff video game animation."


# --- choix (out/<video>/ia/choix.json) --------------------------------------------------------------------------
_VERROU_CHOIX = threading.RLock()
_TENUS: dict[str, int] = {}          # dossiers dont ce programme tient déjà le verrou (réentrant)
SORTES = ("images", "prises")


@contextmanager
def verrou_choix(ia: Path, attente: float = 30):
    """Lire, modifier, écrire choix.json sans rien perdre : la page de choix et un film en cours sont deux programmes différents."""
    ia = Path(ia).resolve()
    with _VERROU_CHOIX:
        if _TENUS.get(str(ia)):
            yield
            return
        ia.mkdir(parents=True, exist_ok=True)
        fd = os.open(ia / "choix.lock", os.O_RDWR | os.O_CREAT)
        try:
            fin = time.monotonic() + attente
            while not gpu._verrouiller(fd):
                if time.monotonic() >= fin:
                    raise IaErreur(f"choix.json est occupé par un autre programme depuis {attente:.0f} s")
                time.sleep(.02)
            _TENUS[str(ia)] = 1
            try:
                yield
            finally:
                _TENUS.pop(str(ia), None)
        finally:
            os.close(fd)                 # rend aussi le verrou


def lire_choix(ia: Path) -> dict:
    f = ia / "choix.json"
    d = {}
    if f.exists():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            raise IaErreur(f"{f} est illisible. Il contient des choix : le réparer ou le renommer, il ne sera pas écrasé.") from None
    return {**d, **{s: d.get(s) or {} for s in SORTES}, "rejets": d.get("rejets") or [], "en_file": {s: (d.get("en_file") or {}).get(s) or {} for s in SORTES}}


def modifier_choix(ia: Path, f) -> dict:
    with verrou_choix(ia):
        d = lire_choix(ia)
        f(d)
        ecrire(ia / "choix.json", d)
        return d


def candidats(ia: Path, plan: str, sorte: str, base: str | None, rejets: list[str] = ()) -> list[dict]:
    """Résultats de ce plan encore valables (même demande, graines différentes), dans l'ordre des graines."""
    out = []
    for j in (ia / plan).glob("*.json"):
        d = lire_json(j)
        f = j.with_suffix(".mp4" if sorte == "prises" else ".png")
        if base and d.get("sorte") == sorte and d.get("base") == base and d.get("cle") == j.stem and j.stem not in rejets and f.is_file():
            out.append({**d, "fichier": f"{plan}/{f.name}"})
    return sorted(out, key=lambda c: c["indice"])


def choisir(ia: Path, plan: str, sorte: str, cle: str, *, decalage: float = 0.0, vitesse: float = 1.0, provisoire: bool = False, raison: str | None = None) -> dict:
    e = {"cle": cle, "fichier": f"{plan}/{cle}.{'mp4' if sorte == 'prises' else 'png'}"}
    if sorte == "prises":
        e |= {"decalage": round(float(decalage), 4), "vitesse": round(float(vitesse), 3)}
    if provisoire:
        e["provisoire"] = True
    if raison:
        e["raison"] = raison

    def f(d: dict) -> None:
        avant = d[sorte].get(plan)
        if avant and not avant.get("provisoire") and avant["cle"] != cle:
            d.setdefault("anciens", []).append({"plan": plan, "sorte": sorte, **avant})
        d[sorte][plan] = e
    modifier_choix(ia, f)
    return e


def rejeter(ia: Path, plan: str, sorte: str, cle: str, base: str) -> int:
    """Écarte un résultat (le fichier reste) et demande une graine de plus au prochain lancement. Renvoie le numéro de la graine demandée."""
    indices = [c["indice"] for c in candidats(ia, plan, sorte, base)]
    nouveau = []

    def f(d: dict) -> None:
        q = d["en_file"][sorte].get(plan) or {}
        q = q if q.get("base") == base else {"base": base, "indices": []}
        if cle not in d["rejets"]:
            d["rejets"].append(cle)
            q["indices"].append(max([-1, *indices, *q["indices"]]) + 1)
        d["en_file"][sorte][plan] = q
        if (d[sorte].get(plan) or {}).get("cle") == cle:
            del d[sorte][plan]
        nouveau.append(q["indices"][-1] if q["indices"] else -1)
    modifier_choix(ia, f)
    return nouveau[0]


def borner(decalage: float, vitesse: float, duree: float, info: dict, *, parle: bool, synchro: bool) -> tuple[float, float]:
    """Décalage et vitesse possibles pour cette prise. Un plan parlé n'est jamais accéléré ; un plan synchronisé n'est jamais décalé."""
    dispo = max(duree, (info["images"] - 1) / info["ips"])
    v = 1.0 if parle or synchro else min(max(1.0, float(vitesse)), VITESSE_MAX, dispo / duree)
    return (0.0 if synchro else min(max(0.0, float(decalage)), max(0.0, dispo - duree * v))), v


# --- le film ----------------------------------------------------------------------------------------------------
class FilmIa:
    def __init__(self, tl: dict, d: Path, atelier: Atelier, profil: Profil, *, auto: bool = False, images: int | None = None, prises: int | None = None):
        self.tl, self.d, self.ia, self.atelier, self.profil, self.auto = tl, Path(d), Path(d) / "ia", atelier, profil, auto
        self.nb = {"images": images, "prises": prises}
        self.plans = tl["shots"]
        self.par_id = {p["id"]: p for p in self.plans}
        if sans := [p["id"] for p in self.plans if not p.get("gen")]:
            raise AChoisir(f"plans sans bloc « gen » : {', '.join(sans)}. Ce scénario n'est pas écrit pour --style ia.")
        if mauvais := [i for i in self.par_id if not re.fullmatch(r"[\w-]+", i)]:
            raise ScenarioError(f"identifiants de plan impossibles comme noms de dossier : {', '.join(mauvais)}")
        self.cast = {c["id"]: description(c["spec"], c["id"]) for c in tl["cast"]}
        self.dossier_perso = {c["id"]: ASSETS / "cast" / c["character"] for c in tl["cast"]}
        self.echecs: dict[str, str] = {}
        l, h = profil.reglage("largeur", "i2v"), profil.reglage("hauteur", "i2v")
        L, H = tl["resolution"]
        if l and h and abs(l / h - L / H) > .02 * L / H:
            raise AChoisir(f"le profil {profil.nom} calcule en {l}x{h}, le scénario demande {L}x{H} : mettre « resolution: [1080, 1080] » dans meta")
        self._verifier_feuilles()
        for p in self.plans:
            if p["gen"]["mode"] != "hold":
                try:
                    nb_images(self.images(p), tl["fps"], profil.images_max)
                except ScenarioError as e:
                    raise ScenarioError(f"{p['id']} : {e}") from None

    # -- mesures d'un plan
    @staticmethod
    def images(p: dict) -> int:
        return p["end_frame"] - p["start_frame"] + 1

    def duree(self, p: dict) -> float:
        return self.images(p) / self.tl["fps"]

    def synchro(self, p: dict) -> bool:
        return p["gen"]["mode"] == "talk" and self.profil.parole_synchro

    @staticmethod
    def parle(p: dict) -> bool:
        return p["gen"]["mode"] == "talk" or bool(p["line_indices"])

    def graine(self, p: dict, indice: int) -> int:
        fixe = p["gen"].get("seed")
        return (fixe if fixe is not None else int(sha([self.tl["video_id"], p["id"]]), 16) % 2**31) + indice

    # -- images fixes
    def _feuille(self, p: dict, qui: str) -> Path:
        return self.dossier_perso[qui] / ("pied.png" if p["camera"]["shot_type"] == "wide" else "face.png")

    def _decor(self, p: dict) -> Path | None:
        return ASSETS / "sets" / p["set"] / f"{p['gen']['plate']}.png" if p["gen"].get("plate") else None

    def _verifier_feuilles(self) -> None:
        voulus = [f for p in self.plans if not p["gen"].get("from") for f in [self._decor(p), *(self._feuille(p, q) for q in personnages(p, self.cast))] if f]
        if absents := list(dict.fromkeys(f for f in voulus if not lisible(f))):
            liste = "\n".join(f"  - {f.relative_to(ASSETS).as_posix()}" for f in absents)
            raise FeuilleManquante(f"feuilles de personnage ou décors absents (ou illisibles) dans {ASSETS} :\n{liste}\n"
                                   "  Les fabriquer : uv run python -m vidpipe.ia feuilles   (--auto pour un choix provisoire)")

    def etapes(self, p: dict) -> list[dict]:
        """Suite d'éditions menant à l'image du plan : décor ou image courante d'abord, puis autant de feuilles que le workflow a de places.
        À plusieurs personnages, « image » peut décrire chaque étape, séparées par « | » : pose du premier | pose du deuxième | image finale."""
        g, reste = p["gen"], personnages(p, self.cast)
        cadre = cadrage(p["camera"], objet=not reste)
        style = STYLE if reste else STYLE_OBJET
        desc = sans_mains if p["camera"]["shot_type"] in ("closeup", "extreme_closeup") else str
        parties, decor = [nommer(x, self.cast).strip().rstrip(".") for x in g["image"].split("|")], self._decor(p)
        parties = [x[:1].upper() + x[1:] for x in parties]
        texte = parties[-1]
        if len(reste) > 2 and p["camera"]["shot_type"] == "two_shot":
            cadre = cadre.replace(CADRES["two_shot"], f"Group shot, all {len(reste)} people visible from the waist up")
        lieu = f"Location: {description(p['set_spec'], p['set'])}."
        if not reste and not decor:
            return [{"wf": "still", "images": [], "prompt": f"{cadre}. {texte}. {lieu} {style}."}]
        etapes, dedans, premier = [], [], True
        while premier or reste:
            fond = [decor] if premier and decor else [] if premier else [None]          # None : l'image de l'étape précédente
            total = len(fond) + len(reste)
            wf = "edit" if total <= len(self.profil.places("edit")) else "edit2"
            place = len(self.profil.places(wf)) - len(fond)
            if place < 1 and reste:
                raise IaErreur(f"{wf}.json : il faut au moins deux images en entrée (titres « ref1 » et « ref2 »)")
            pris, reste = reste[:place], reste[place:]
            dedans += pris
            phrases = []
            if fond:
                phrases.append("Image 1 is the location: keep its architecture, furniture and light, and reframe it." if premier else "Keep the people and the location of image 1.")
            for k, q in enumerate(pris, len(fond) + 1):
                phrases.append(f"{'Add' if fond else 'Show'} {court(self.cast[q])} from image {k}, same face, same hair, same clothes ({desc(self.cast[q])}).")
            if reste:
                if len(etapes) < len(parties) - 1:
                    phrases.append(f"{parties[len(etapes)]}.")          # ne jamais citer les absents : le modèle les dessinerait
            else:
                phrases.append(f"{texte}.")
            if len(dedans) > 1 or reste:
                phrases.append(f"Exactly {len(dedans)} {'person' if len(dedans) == 1 else 'people'} in the whole picture, nobody else.")
            if not decor:
                phrases.append(lieu)
            etapes.append({"wf": wf, "images": fond + [self._feuille(p, q) for q in pris], "prompt": f"{cadre}. {' '.join(phrases)} {style}."})
            premier = False
        return etapes

    def _workflow_etape(self, e: dict, graine: int, noms: list[str]) -> dict:
        return remplir(self.profil, e["wf"], {"prompt": e["prompt"], "graine": graine, **dict(zip(self.profil.places(e["wf"]) if noms else [], noms))})

    def base_image(self, p: dict) -> str:
        """Empreinte de la demande sans la graine : deux candidats comparables ont la même."""
        return sha([cle_workflow(self._workflow_etape(e, 0, ["precedente.png" if f is None else nom_contenu(f) for f in e["images"]])) for e in self.etapes(p)])

    def _image(self, p: dict, indice: int, base: str) -> Path:
        etapes, courante = self.etapes(p), None
        for k, e in enumerate(etapes, 1):
            fichiers = [courante if f is None else f for f in e["images"]]
            g, fin = self.graine(p, indice), k == len(etapes)
            info = {"plan": p["id"], "sorte": "images" if fin else "etape", "base": base, "indice": indice, "graine": g, "prompt": e["prompt"]}
            courante = self.atelier.executer(Travail(e["wf"], self._workflow_etape(e, g, [nom_contenu(f) for f in fichiers]), self.ia / p["id"], ".png",
                                                     f"{p['id']} image {indice + 1}" + (f" (étape {k}/{len(etapes)})" if len(etapes) > 1 else ""), fichiers, info))
        return courante

    # -- choix et graines
    def _choisi(self, p: dict, sorte: str, base: str) -> dict | None:
        with verrou_choix(self.ia):              # un vrai choix fait à l'instant dans la page ne doit pas être remplacé par un provisoire
            ch = lire_choix(self.ia)
            cles = [c["cle"] for c in candidats(self.ia, p["id"], sorte, base, ch["rejets"])]
            c = ch[sorte].get(p["id"])
            if c and c["cle"] in cles and (self.auto or not c.get("provisoire")):
                return c
            return choisir(self.ia, p["id"], sorte, cles[0], provisoire=True) if self.auto and cles else None

    def _indices(self, p: dict, sorte: str, base: str) -> list[int]:
        """Graines à calculer. Un plan déjà choisi par l'utilisateur ne redemande rien, sauf nombre donné explicitement."""
        ch = lire_choix(self.ia)
        c, q = ch[sorte].get(p["id"]) or {}, ch["en_file"][sorte].get(p["id"]) or {}
        n = self.nb[sorte]
        valide = c and not c.get("provisoire") and any(x["cle"] == c["cle"] for x in candidats(self.ia, p["id"], sorte, base, ch["rejets"]))
        n = n if n is not None else 0 if valide else 1 if sorte == "images" else 3
        return list(dict.fromkeys([*range(n), *(q.get("indices", []) if q.get("base") == base else [])]))

    def _etat(self, p: dict, **maj) -> None:
        f = self.ia / p["id"] / "etat.json"
        avant = lire_json(f)
        neuf = {**avant, "plan": p["id"], "mode": p["gen"]["mode"], "duree": self.duree(p), "parle": self.parle(p), "synchro": self.synchro(p), **maj}
        if neuf != avant:
            ecrire(f, neuf)

    def _tournees(self, plans: list[dict], sorte: str, bases: dict[str, str], faire) -> None:
        """Première graine de tous les plans, puis la deuxième, etc. : un arrêt laisse un film complet plutôt que trois prises du même plan."""
        indices = {p["id"]: self._indices(p, sorte, bases[p["id"]]) for p in plans}
        for tour in range(max(map(len, indices.values()), default=0)):
            for p in plans:
                if tour < len(indices[p["id"]]) and p["id"] not in self.echecs:
                    try:
                        faire(p, indices[p["id"]][tour], bases[p["id"]])
                    except DisquePlein:                      # les autres plans n'y arriveraient pas non plus
                        raise
                    except (IaErreur, comfy.ComfyErreur) as e:
                        self.echecs[p["id"]] = str(e)
                        print(f"[ia] {p['id']} : abandonné pour cette fois, les autres plans continuent", flush=True)

    # -- étape 1 : images fixes
    def faire_images(self) -> dict[str, dict | None]:
        """Une image par plan (ou plus). Renvoie le choix de chaque plan, None s'il reste à faire. Les plans « from » n'ont pas d'image à eux."""
        plans = [p for p in self.plans if not p["gen"].get("from")]
        bases = {p["id"]: self.base_image(p) for p in plans}
        for p in self.plans:
            self._etat(p, images=bases.get(p["id"]))
        self._tournees(plans, "images", bases, self._image)
        for p in plans:
            if p["id"] in self.echecs and candidats(self.ia, p["id"], "images", bases[p["id"]], lire_choix(self.ia)["rejets"]):
                print(f"[ia] {p['id']} : une image manque ({self.echecs.pop(p['id'])})", flush=True)
        return {p["id"]: self._choisi(p, "images", bases[p["id"]]) for p in plans}

    def image_choisie(self, p: dict) -> Path | None:
        c = self._choisi(p, "images", self.base_image(p))
        return self.ia / c["fichier"] if c else None

    # -- étape 2 : prises
    def prise_choisie(self, p: dict) -> dict | None:
        base = lire_json(self.ia / p["id"] / "etat.json").get("prises")
        return self._choisi(p, "prises", base) if base else None

    def _reglage_prise(self, p: dict, c: dict) -> tuple[Path, dict, float, float]:
        f = self.ia / c["fichier"]
        info = video_info(f)
        return f, info, *borner(c.get("decalage", 0), c.get("vitesse", 1), self.duree(p), info, parle=self.parle(p), synchro=self.synchro(p))

    def depart(self, p: dict, finis: set[str]) -> Path | None:
        """Image de départ du plan : la sienne, ou la dernière image MONTRÉE du plan cité par « from ». None si elle n'existe pas encore."""
        if not (source := p["gen"].get("from")):
            return self.image_choisie(p)
        s = self.par_id[source]
        if source not in finis:
            return None
        if s["gen"]["mode"] == "hold":
            im = self.depart(s, finis)
            if im is None:
                return None
            cible = self.ia / p["id"] / f"depart_{sha([nom_contenu(im), s['camera'].get('move')])}.png"
            if not lisible(cible):
                tampon = io.BytesIO()
                zoom(im, 1.0, s["camera"].get("move")).save(tampon, "PNG")
                ecrire(cible, tampon.getvalue())
            return cible
        if not (c := self.prise_choisie(s)):
            return None
        f, info, dec, v = self._reglage_prise(s, c)
        k = max(0, min(info["images"], math.ceil((dec + self.duree(s) * v) * info["ips"] - 1e-6)) - 1)
        cible = self.ia / p["id"] / f"depart_{sha([c['cle'], k])}.png"
        if not lisible(cible):
            cible.parent.mkdir(parents=True, exist_ok=True)
            ecrire(cible, _ffmpeg("-i", str(f), "-vf", f"select=eq(n\\,{k})", "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"))
        return cible

    def _travail_prise(self, p: dict, depart: Path, indice: int, base: str = "") -> Travail:
        n = nb_images(self.images(p), self.tl["fps"], self.profil.images_max)
        nom, texte, g = "talk" if self.synchro(p) else "i2v", prompt_mouvement(p, self.cast), self.graine(p, indice)
        valeurs, fichiers = {"prompt": texte, "graine": g, "taille": {"images": n}, "image": nom_contenu(depart)}, [depart]
        if nom == "talk":
            son = self.voix(p, n / IPS)
            valeurs["audio"] = nom_contenu(son)
            fichiers.append(son)
        info = {"plan": p["id"], "sorte": "prises", "base": base, "indice": indice, "graine": g, "prompt": texte, "synchro": nom == "talk"}
        return Travail(nom, remplir(self.profil, nom, valeurs), self.ia / p["id"], ".mp4", f"{p['id']} prise {indice + 1}", fichiers, info, self.duree(p))

    def _base_prise(self, p: dict, depart: Path) -> str:
        wf = self._travail_prise(p, depart, 0).wf
        t = par_titre(wf, "prise")["graine"]
        t["inputs"][self.profil.entree("talk" if self.synchro(p) else "i2v", "graine", t)] = 0
        return cle_workflow(wf)

    def voix(self, p: dict, duree: float) -> Path:
        """Voix seules du plan (sans musique), placées comme dans le film : l'instant 0 du son est l'instant 0 du plan."""
        import numpy as np
        import soundfile as sf
        piste, sr0 = None, 0
        for i in p["line_indices"]:
            L = self.tl["lines"][i]
            x, sr = sf.read(ROOT / L["wav"], dtype="float32", always_2d=True)
            x = x.mean(axis=1)
            if piste is None:
                sr0, piste = sr, np.zeros(math.ceil(duree * sr), dtype="float32")
            if sr != sr0:
                x = np.interp(np.arange(int(len(x) * sr0 / sr)) * sr / sr0, np.arange(len(x)), x).astype("float32")
            a = max(0, round((L["start"] - p["start"]) * sr0))
            x = x[:max(0, len(piste) - a)]
            piste[a:a + len(x)] += x
        if piste is None:
            raise ScenarioError(f"{p['id']} : mode « talk » sans réplique")
        tampon = io.BytesIO()
        sf.write(tampon, np.clip(piste, -1, 1), sr0, format="WAV", subtype="PCM_16")
        cible = self.ia / p["id"] / f"voix_{sha(tampon.getvalue())}.wav"
        if not cible.exists():
            ecrire(cible, tampon.getvalue())
        return cible

    def faire_prises(self) -> dict[str, str]:
        """Toutes les prises muettes possibles, puis les parlées, puis ce qu'elles ont débloqué (« from »). Renvoie {plan: raison} des plans sans prise utilisable."""
        finis: set[str] = set()
        en_attente: dict[str, str] = {}
        while True:
            departs = {p["id"]: x for p in self.plans if p["id"] not in finis and p["id"] not in self.echecs and (x := self.depart(p, finis))}
            fixes = [p for p in self.plans if p["id"] in departs and p["gen"]["mode"] == "hold"]
            if fixes:
                finis |= {p["id"] for p in fixes}
                continue
            prets = [p for p in self.plans if p["id"] in departs]
            groupe = [p for p in prets if p["gen"]["mode"] == "silent"] or prets
            if not groupe:
                break
            bases = {p["id"]: self._base_prise(p, departs[p["id"]]) for p in groupe}
            for p in groupe:
                self._etat(p, prises=bases[p["id"]])
            self._tournees(groupe, "prises", bases, lambda p, k, b: self.atelier.executer(self._travail_prise(p, departs[p["id"]], k, b)))
            for p in groupe:
                ch = lire_choix(self.ia)
                if candidats(self.ia, p["id"], "prises", bases[p["id"]], ch["rejets"]):
                    if p["id"] in self.echecs:                 # une graine a échoué, mais une autre a donné une prise
                        print(f"[ia] {p['id']} : une prise manque ({self.echecs.pop(p['id'])})", flush=True)
                    if not self._choisi(p, "prises", bases[p["id"]]):
                        en_attente[p["id"]] = "prise à choisir"
                elif p["id"] not in self.echecs:
                    en_attente[p["id"]] = "toutes les prises sont rejetées, en demander d'autres (R, ou --takes plus grand)"
                finis.add(p["id"])
        for p in self.plans:
            if p["id"] not in finis and p["id"] not in self.echecs:
                en_attente[p["id"]] = f"attend le plan {p['gen']['from']}" if p["gen"].get("from") else "image à choisir"
        return en_attente

    # -- étape 3 : frames_ia/
    def faire_frames(self) -> Path:
        """Remplit frames_ia/ avec exactement total_frames images. Seuls les plans dont le choix ou le minutage a changé sont refaits."""
        dst, total = self.d / "frames_ia", self.tl["total_frames"]
        dst.mkdir(parents=True, exist_ok=True)
        suivi, tous = dst / "plans.json", {p["id"] for p in self.plans}
        faits = lire_json(suivi)
        L, H = self.tl["resolution"]
        for p in self.plans:
            hold = p["gen"]["mode"] == "hold"
            if hold:
                source, reglage = self.depart(p, tous), [p["camera"].get("move")]
            else:
                source, info, dec, v = self._reglage_prise(p, self.prise_choisie(p))
                reglage = [dec, v]
            a, b, n = p["start_frame"], p["end_frame"], self.images(p)
            marque = sha([MONTAGE, nom_contenu(source), reglage, a, b, self.tl["fps"], L, H])
            if faits.get(p["id"]) == marque and all((dst / f"{f:05d}.jpg").exists() for f in range(a, b + 1)):
                continue
            faits.pop(p["id"], None)
            ecrire(suivi, faits)
            tmp = dst / f"tmp_{p['id']}"
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir()
            if hold:
                for k in range(n):
                    recadrer(zoom(source, k / max(1, n - 1), p["camera"].get("move")), L, H).save(tmp / f"{k + 1:05d}.jpg", quality=95)
            else:
                filtres = [f"trim=start={dec:.4f}", f"setpts=(PTS-STARTPTS)/{v:.4f}"]
                if abs(info["ips"] * v - self.tl["fps"]) > .01:
                    filtres.append(f"minterpolate=fps={self.tl['fps']}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")
                filtres.append(f"fps={self.tl['fps']}")
                filtres += [f"scale={L}:{H}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={L}:{H}", "tpad=stop_mode=clone:stop=-1"]
                _ffmpeg("-i", str(source), "-an", "-vf", ",".join(filtres), "-frames:v", str(n), "-q:v", "2", "-start_number", "1", str(tmp / "%05d.jpg"))
            if (m := len(list(tmp.glob("*.jpg")))) != n:
                raise IaErreur(f"{p['id']} : {m} images montées au lieu de {n}")
            for k in range(n):
                remplacer(tmp / f"{k + 1:05d}.jpg", dst / f"{a + k:05d}.jpg")
            shutil.rmtree(tmp, ignore_errors=True)
            faits[p["id"]] = marque
            ecrire(suivi, faits)
            print(f"[ia] {p['id']} : {n} images montées", flush=True)
        for f in dst.glob("*.jpg"):                                # restes d'un minutage plus long : assemble.py les ajouterait à la fin
            if not (f.stem.isdigit() and 1 <= int(f.stem) <= total):
                f.unlink()
        if (m := len(list(dst.glob("*.jpg")))) != total:
            raise IaErreur(f"{m} images dans {dst} au lieu de {total}")
        return dst

    def modeles_utilises(self) -> list[str]:
        ch = lire_choix(self.ia)
        noms: set[str] = set()
        for p in self.plans:
            for sorte in SORTES:
                if c := ch[sorte].get(p["id"]):
                    noms |= set(lire_json((self.ia / c["fichier"]).with_suffix(".json")).get("modeles") or [])
        return sorted(noms)

    def provisoires(self) -> list[str]:
        ch = lire_choix(self.ia)
        return [p["id"] for p in self.plans if any((ch[s].get(p["id"]) or {}).get("provisoire") for s in SORTES)]


def credits_modeles(noms: list[str]) -> list[str]:
    """Une ligne par modèle, avec sa licence ; un fichier inconnu est signalé au lieu d'être passé sous silence."""
    out = []
    for n in noms:
        base = re.split(r"[\\/]", n)[-1]
        out.append(next((c for motif, c in LICENCES if re.search(motif, base, re.I)), f"{base} : licence à vérifier"))
    return ["Images et mouvements générés par IA sur ordinateur, avec :", *dict.fromkeys(out)] if out else []


def _ffmpeg(*args: str) -> bytes:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args], capture_output=True)
    if r.returncode:
        raise IaErreur(f"ffmpeg a échoué : {r.stderr.decode(errors='replace')[-800:]}")
    return r.stdout


def zoom(image: Path, t: float, move: str | None = None, force: float = .08):
    """Image fixe à l'instant ``t`` (0 à 1) d'un zoom lent, au sous-pixel (zoompan tremble)."""
    from PIL import Image
    with Image.open(image) as src:
        im = src.convert("RGB")
    k = 1 + force * ((1 - t) if move == "pull_out" else t)
    w, h = im.size
    dx, dy = w * (1 - 1 / k) / 2, h * (1 - 1 / k) / 2
    return im.resize((w, h), Image.LANCZOS, box=(dx, dy, w - dx, h - dy))


def recadrer(im, L: int, H: int):
    from PIL import Image
    w, h = im.size
    k = max(L / w, H / h)
    dx, dy = (w - L / k) / 2, (h - H / k) / 2
    return im.resize((L, H), Image.LANCZOS, box=(dx, dy, w - dx, h - dy))


# --- feuilles de personnages et décors (tâches 2.1 et 2.2) --------------------------------------------------------
def _sujets(cat: dict, toutes: bool = False) -> dict[str, dict]:
    """{id: {dossier, vues, textes}} pour les personnages et décors de type ia du catalogue. ``toutes`` : aussi les profils et expressions."""
    out = {}
    for i, c in cat["characters"].items():
        if c.get("kind") == "ia":
            d = description(c, i)
            out[i] = {"dossier": ASSETS / "cast" / i, "vues": VUES if toutes else VUES_UTILES, "sorte": "perso",
                      "textes": {v: f"Character sheet, one person only: {d if v == 'pied' else sans_mains(d)}. {t}. Plain light grey background, even soft light. {STYLE}." for v, t in VUES.items()},
                      "suite": "Same person as image 1, same face, same hair, same clothes."}
    for i, s in cat["sets"].items():
        if "ia" in (s.get("kind"), s.get("engine")):
            d = description(s, i)
            out[i] = {"dossier": ASSETS / "sets" / i, "vues": VUES_DECOR, "sorte": "decor",
                      "textes": {v: (f"Empty location without any people: {d}. {t}." if v == "wide" else f"{t}.") + f" {STYLE_OBJET}." for v, t in {**VUES_DECOR, **(s.get("vues") or {})}.items()},
                      "suite": "New camera position in the location of image 1, same materials and same light, no people."}      # redonner la description ferait recopier la vue large
    return out


def installer(dossier: Path, vue: str, cle: str, base: str | None, provisoire: bool) -> Path:
    """Copie un candidat à sa place. Une image déjà là et absente des candidats y est d'abord rangée : rien n'est perdu."""
    cands, cible = dossier / "candidats" / vue, dossier / f"{vue}.png"
    if cible.exists():
        brut = cible.read_bytes()
        if not any(f.read_bytes() == brut for f in cands.glob("*.png")):
            ecrire(cands / f"ancien_{sha(brut)}.png", brut)
    ecrire(cible, (cands / f"{cle}.png").read_bytes())
    ch = lire_json(dossier / "choix.json")
    ch[vue] = {"cle": cle, "base": base, **({"provisoire": True} if provisoire else {})}
    ecrire(dossier / "choix.json", ch)
    return cible


def fabriquer_feuilles(sujets: dict[str, dict], profil: Profil, atelier: Atelier, *, nb: int = 3, auto: bool = False) -> tuple[list[str], list[str]]:
    """Complète les vues manquantes. Renvoie (à choisir, échecs). La première vue sert de référence aux autres : elle doit être choisie avant."""
    a_choisir, echecs = [], []
    for ident, s in sujets.items():
        dossier, premiere = s["dossier"], next(iter(s["vues"]))
        for vue in s["vues"]:
            ref = None if vue == premiere else dossier / f"{premiere}.png"
            nom = "still" if ref is None else "edit"
            texte = s["textes"][vue] if ref is None else f"{s['suite']} {s['textes'][vue]}"

            def wf(graine: int) -> dict:
                v = {"prompt": texte, "graine": graine}
                return remplir(profil, nom, v if ref is None else {**v, profil.places(nom)[0]: nom_contenu(ref)})
            base = cle_workflow(wf(0))
            cible, ch = dossier / f"{vue}.png", lire_json(dossier / "choix.json").get(vue)
            if lisible(cible) and (not ch or ch.get("base") == base or not ch.get("provisoire")):
                if ch and ch.get("base") != base:
                    print(f"[feuilles] {ident}/{vue} : gardée, mais faite avec une ancienne référence ou un ancien réglage", flush=True)
                continue                                         # déposée à la main, ou choisie par l'utilisateur : jamais remplacée ici
            cles = []
            for k in range(nb):
                g = int(sha([ident, vue]), 16) % 2**31 + k
                try:
                    f = atelier.executer(Travail(nom, wf(g), dossier / "candidats" / vue, ".png", f"{ident}/{vue} candidat {k + 1}", [ref] if ref else [],
                                                 {"sujet": ident, "vue": vue, "base": base, "indice": k, "graine": g, "prompt": texte}))
                    cles.append(f.stem)
                except DisquePlein:
                    raise
                except (IaErreur, comfy.ComfyErreur) as e:
                    echecs.append(f"{ident}/{vue} : {e}")
                    break
            if cles and auto:
                installer(dossier, vue, cles[0], base, True)
            elif cles:
                a_choisir.append(f"{ident} {vue}")
            if vue == premiere and (not lisible(cible) or not auto):       # les autres vues partiront de celle qui sera choisie
                break
        planche(dossier)
    return a_choisir, echecs


def _candidats_feuille(dossier: Path, vue: str) -> list[Path]:
    """Candidats de la demande la plus récente, dans l'ordre des graines."""
    c = [(lire_json(f.with_suffix(".json")), f) for f in (dossier / "candidats" / vue).glob("*.png") if f.with_suffix(".json").exists()]
    if not c:
        return []
    recente = max(c, key=lambda x: (x[0].get("date", ""), x[1].stat().st_mtime))[0].get("base")
    return [f for d, f in sorted(((d, f) for d, f in c if d.get("base") == recente), key=lambda x: x[0].get("indice", 0))]


def planche(dossier: Path, cote: int = 256) -> Path | None:
    """Une ligne par vue, un candidat par colonne (n° 1 à gauche) : candidats/planche.jpg."""
    from PIL import Image, ImageDraw
    lignes = [(v, c) for v in (*VUES, *VUES_DECOR) if (c := _candidats_feuille(dossier, v))]
    if not lignes:
        return None
    m = Image.new("RGB", (cote * max(len(c) for _, c in lignes), cote * len(lignes)))
    crayon = ImageDraw.Draw(m)
    for y, (vue, c) in enumerate(lignes):
        for x, f in enumerate(c):
            with Image.open(f) as im:
                im = im.convert("RGB")
                im.thumbnail((cote, cote))
                m.paste(im, (x * cote, y * cote))
            crayon.text((x * cote + 6, y * cote + 6), f"{vue} {x + 1}", fill="yellow", stroke_width=2, stroke_fill="black")
    tampon = io.BytesIO()
    m.save(tampon, "JPEG", quality=90)
    ecrire(dossier / "candidats" / "planche.jpg", tampon.getvalue())
    return dossier / "candidats" / "planche.jpg"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Feuilles de personnages et décors du moteur ia")
    sous = ap.add_subparsers(dest="action", required=True)
    f = sous.add_parser("feuilles", help="fabrique ce qui manque")
    f.add_argument("--perso", nargs="*", help="seulement ces personnages")
    f.add_argument("--decor", nargs="*", help="seulement ces décors")
    f.add_argument("--candidats", type=int, default=3)
    f.add_argument("--toutes", action="store_true", help="aussi q_gauche, q_droit, expr1 et expr2, que le film ne lit pas encore")
    f.add_argument("--auto", action="store_true", help="prend le premier candidat, marqué provisoire")
    f.add_argument("--profil", default="p6")
    f.add_argument("--attente", type=float, default=7200, help="secondes d'attente si la carte est prise")
    c = sous.add_parser("choisir", help="met un candidat à sa place")
    c.add_argument("sujet")
    c.add_argument("vue")
    c.add_argument("numero", type=int, help="numéro dans candidats/planche.jpg")
    c.add_argument("--provisoire", action="store_true", help="choix fait en attendant l'avis de l'utilisateur")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sujets = _sujets(load_catalog(), toutes=a.action == "choisir" or a.toutes)
        if a.action == "choisir":
            if a.sujet not in sujets or a.vue not in sujets[a.sujet]["vues"]:
                raise AChoisir(f"inconnu : {a.sujet} {a.vue} (sujets : {', '.join(sujets)})")
            dossier = sujets[a.sujet]["dossier"]
            cands = _candidats_feuille(dossier, a.vue)
            if not 1 <= a.numero <= len(cands):
                raise AChoisir(f"{len(cands)} candidats pour {a.sujet} {a.vue}, numéro {a.numero} impossible")
            choisi = cands[a.numero - 1]
            print(f"[choisi] {installer(dossier, a.vue, choisi.stem, lire_json(choisi.with_suffix('.json')).get('base'), a.provisoire)}")
            return 0
        if a.perso is not None or a.decor is not None:
            voulus = [*(a.perso or []), *(a.decor or [])]
            if inconnus := [x for x in voulus if x not in sujets]:
                raise AChoisir(f"inconnus dans le catalogue ia : {', '.join(inconnus)} (connus : {', '.join(sujets)})")
            sujets = {k: s for k, s in sujets.items() if k in voulus or (a.perso == [] and s["sorte"] == "perso") or (a.decor == [] and s["sorte"] == "decor")}
        if not sujets:
            raise AChoisir("aucun personnage ni décor de type ia dans assets/catalog.yaml")
        profil = Profil(a.profil)
        with Atelier("feuilles ia", a.attente, disque=profil.disque) as atelier:
            reste, echecs = fabriquer_feuilles(sujets, profil, atelier, nb=max(1, a.candidats), auto=a.auto)
        for e in echecs:
            print(f"[échec] {e}", flush=True)
        if reste:
            print("[à choisir] voir candidats/planche.jpg dans chaque dossier, puis relancer cette commande :", flush=True)
            for r in reste:
                print(f"  uv run python -m vidpipe.ia choisir {r} <numéro>", flush=True)
        return 1 if echecs else 2 if reste else 0
    except AChoisir as e:
        print(f"[arrêt] {e}", flush=True)
        return 2
    except RuntimeError as e:
        print(f"[échec] {e}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
