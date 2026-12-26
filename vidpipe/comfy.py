"""Client HTTP minimal de ComfyUI (bibliothèque standard seulement).

ComfyUI tourne dans un processus à part (tools/comfy/start.ps1) et n'est jamais importé ici.
Adresse : VIDPIPE_COMFY_URL, par défaut http://127.0.0.1:8188.

    uv run python -m vidpipe.comfy        # essai sans modèle : une image unie fait l'aller-retour
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

URL_DEFAUT = "http://127.0.0.1:8188"


class ComfyErreur(RuntimeError):
    """Erreur de ComfyUI, avec un message lisible."""


class ServeurInjoignable(ComfyErreur):
    """Le serveur ne répond pas."""


class ServeurLent(ServeurInjoignable):
    """Le serveur est là mais n'a pas répondu à temps (chargement d'un modèle, mémoire saturée)."""


class MemoireInsuffisante(ComfyErreur):
    """Mémoire de la carte graphique dépassée."""


class NoeudManquant(ComfyErreur):
    """Le workflow utilise un nœud absent de cette installation."""


class ModeleManquant(ComfyErreur):
    """Un fichier (ou un choix de liste) demandé par le workflow est absent du serveur."""


class TravailPerdu(ComfyErreur):
    """Le serveur ne connaît plus le travail : il a redémarré, ou le travail a été annulé."""


class DelaiDepasse(ComfyErreur):
    """Le travail n'est pas fini dans le temps donné (il continue sur le serveur)."""


def url_base() -> str:
    return os.environ.get("VIDPIPE_COMFY_URL", URL_DEFAUT).rstrip("/")


def _appel(chemin: str, donnees: bytes | None = None, type_mime: str = "application/json", timeout: float = 30) -> bytes:
    req = urllib.request.Request(url_base() + "/api" + chemin,       # sans « /api », les adresses sont dépréciées
                                  data=donnees, headers={"Content-Type": type_mime} if donnees is not None else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise _erreur_http(e.code, e.read()) from None
    except OSError as e:                    # URLError, connexion coupée, délai réseau
        if isinstance(getattr(e, "reason", e), TimeoutError):
            raise ServeurLent(f"ComfyUI n'a pas répondu en {timeout:.0f} s sur {url_base()}") from None
        raise ServeurInjoignable(f"ComfyUI ne répond pas sur {url_base()} ({getattr(e, 'reason', e)}). Le lancer : tools/comfy/start.ps1") from None


def _json(chemin: str, corps: dict | None = None, timeout: float = 30) -> dict:
    brut = _appel(chemin, None if corps is None else json.dumps(corps).encode(), timeout=timeout)
    return json.loads(brut) if brut else {}


def _erreur_http(code: int, brut: bytes) -> ComfyErreur:
    """Traduit un refus de /prompt : {"error": {type, message, details}, "node_errors": {id: {class_type, errors}}}."""
    try:
        d = json.loads(brut)
        err = d.get("error") or {}
        noeuds = d.get("node_errors") or {}
    except (ValueError, AttributeError):
        return ComfyErreur(f"ComfyUI a répondu {code} : {brut[:300].decode(errors='replace')}")
    if not isinstance(err, dict):
        return ComfyErreur(f"ComfyUI a répondu {code} : {err}")
    if err.get("type") == "missing_node_type":
        return NoeudManquant(f"nœud absent de ComfyUI : {err.get('message')} {err.get('details', '')}".strip())
    details = [(n.get("class_type", "?"), x) for n in (noeuds.values() if isinstance(noeuds, dict) else []) for x in n.get("errors", [])]
    texte = " ; ".join(f"{c} : {x.get('message')} ({x.get('details')})" for c, x in details) or f"{err.get('message')} {err.get('details', '')}".strip()
    if any(x.get("type") == "value_not_in_list" for _, x in details):
        return ModeleManquant(f"fichier ou choix absent du serveur : {texte}")
    return ComfyErreur(f"workflow refusé ({code}) : {texte}")


def _erreur_execution(statut: dict) -> ComfyErreur:
    for nom, m in statut.get("messages", []):
        if nom == "execution_interrupted":
            return ComfyErreur(f"travail interrompu dans le nœud {m.get('node_type')}")
        if nom == "execution_error":
            texte = f"{m.get('node_type')} (nœud {m.get('node_id')}) : {m.get('exception_type')} : {str(m.get('exception_message')).strip()}"
            if "outofmemory" in str(m.get("exception_type")).lower() or "out of memory" in texte.lower():
                return MemoireInsuffisante(f"mémoire insuffisante : {texte}")
            return ComfyErreur(texte)
    return ComfyErreur("échec sans explication, voir tools/comfy/comfy.err.log")


def etat() -> dict:
    """Version du serveur, mémoire et cartes vues (/system_stats)."""
    return _json("/system_stats")


def node_types() -> dict:
    """Nœuds disponibles et leurs entrées (/object_info). Seule source fiable des noms de nœuds."""
    return _json("/object_info", timeout=120)


def upload_image(image: Path, nom: str | None = None) -> str:
    """Envoie une image et renvoie le nom à donner au nœud LoadImage."""
    image = Path(image)
    lim = uuid.uuid4().hex
    nom = (nom or image.name).replace('"', "_")
    corps = (f'--{lim}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
             f'--{lim}\r\nContent-Disposition: form-data; name="image"; filename="{nom}"\r\n'
             "Content-Type: application/octet-stream\r\n\r\n").encode() + image.read_bytes() + f"\r\n--{lim}--\r\n".encode()
    r = json.loads(_appel("/upload/image", corps, f"multipart/form-data; boundary={lim}", timeout=120))
    return f"{r['subfolder']}/{r['name']}" if r.get("subfolder") else r["name"]


def queue(workflow: dict) -> str:
    """Met un workflow (format API) en file et renvoie son identifiant."""
    return _json("/prompt", {"prompt": workflow})["prompt_id"]


def _en_file(ident: str, timeout: float = 30) -> bool:
    q = _json("/queue", timeout=timeout)
    return any(ident in x for x in q.get("queue_running", []) + q.get("queue_pending", []))


def wait(ident: str, timeout: float = 3600, pause: float = 1.0, reponse: float = 30) -> dict:
    """Attend la fin d'un travail et renvoie ses sorties ({nœud: {"images": [...]}}).

    Une réponse qui tarde plus de ``reponse`` secondes n'est pas un échec : le calcul continue peut-être."""
    fin = time.monotonic() + timeout
    absences = 0
    while True:
        try:
            h = _json(f"/history/{ident}", timeout=reponse).get(ident)
            # Entre la file et l'historique, un travail peut n'être nulle part un instant : trois absences de suite pour conclure.
            absences = 0 if h or _en_file(ident, reponse) else absences + 1
        except ServeurLent:
            h = None
        if h:
            statut = h.get("status") or {}
            if statut.get("status_str") == "error":
                raise _erreur_execution(statut)
            return h.get("outputs", {})
        if absences >= 3:
            raise TravailPerdu(f"ComfyUI ne connaît plus le travail {ident} : il a sans doute redémarré, le remettre en file")
        if time.monotonic() >= fin:
            raise DelaiDepasse(f"travail {ident} pas fini après {timeout:.0f} s")
        time.sleep(pause)


def fetch(sorties: dict, dest: Path) -> list[Path]:
    """Télécharge les fichiers finaux (pas les aperçus) dans ``dest``. Un fichier n'apparaît que complet."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    faits = []
    for noeud in sorties.values():
        for f in (x for liste in noeud.values() if isinstance(liste, list) for x in liste if isinstance(x, dict) and "filename" in x):
            if f.get("type") == "temp":
                continue
            q = urllib.parse.urlencode({k: f.get(k, "") for k in ("filename", "subfolder", "type")})
            cible = dest / Path(f["filename"]).name
            tmp = cible.with_name(cible.name + ".part")
            tmp.write_bytes(_appel(f"/view?{q}", timeout=300))
            tmp.replace(cible)
            faits.append(cible)
    return faits


def free() -> None:
    """Demande à ComfyUI de décharger ses modèles (avant Qwen ou Blender)."""
    _json("/free", {"unload_models": True, "free_memory": True})


def workflow_essai(cote: int = 256) -> dict:
    """Image unie, sans aucun modèle : vérifie le client et le serveur."""
    return {"1": {"class_type": "EmptyImage", "inputs": {"width": cote, "height": cote, "batch_size": 1, "color": 0xFFB347}, "_meta": {"title": "image"}},
            "2": {"class_type": "SaveImage", "inputs": {"images": ["1", 0], "filename_prefix": "vidpipe_essai"}, "_meta": {"title": "sortie"}}}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from .catalog import ROOT
    try:
        s = etat()
        print(f"ComfyUI {s['system'].get('comfyui_version')} : {s['devices'][0]['name']}")
        for p in fetch(wait(queue(workflow_essai()), timeout=60, pause=.2), ROOT / "out" / "_ia_bench" / "essai"):
            print(f"image reçue : {p} ({p.stat().st_size} octets)")
    except ComfyErreur as e:
        print(f"ERREUR : {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
