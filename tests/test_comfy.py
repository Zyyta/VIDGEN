"""Client ComfyUI contre un faux serveur : ni carte graphique, ni ComfyUI."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

from vidpipe import comfy
from vidpipe.catalog import ROOT

ID = "00000000-0000-4000-8000-000000000001"


@pytest.fixture
def faux(monkeypatch):
    """Faux serveur : ``rep[(méthode, chemin)]`` = (code, corps) ou une fonction ; ``recu`` garde les demandes."""
    rep, recu = {}, []

    class H(BaseHTTPRequestHandler):
        def _faire(self):
            corps = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            recu.append((self.command, self.path, corps))
            r = rep.get((self.command, self.path.split("?")[0].removeprefix("/api")), (404, {}))
            code, data = r() if callable(r) else r
            data = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        do_GET = do_POST = _faire

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
    monkeypatch.setenv("VIDPIPE_COMFY_URL", f"http://127.0.0.1:{srv.server_port}/")
    yield rep, recu
    srv.shutdown()
    srv.server_close()


def _file(*idents):
    return 200, {"queue_running": [[0, i, {}] for i in idents], "queue_pending": []}


def test_aller_retour(faux, tmp_path):
    rep, recu = faux
    images = [{"filename": "a.png", "subfolder": "", "type": "output"}, {"filename": "vu.png", "subfolder": "", "type": "temp"}]
    etapes = iter([{}, {ID: {"status": {"status_str": "success"}, "outputs": {"2": {"images": images, "animated": [False]}}}}])
    rep.update({("POST", "/prompt"): (200, {"prompt_id": ID}), ("GET", f"/history/{ID}"): lambda: (200, next(etapes)),
                ("GET", "/queue"): _file(ID), ("GET", "/view"): (200, b"PNG")})
    ident = comfy.queue(comfy.workflow_essai())
    faits = comfy.fetch(comfy.wait(ident, pause=.01), tmp_path / "s")
    assert [p.name for p in faits] == ["a.png"] and faits[0].read_bytes() == b"PNG"      # l'aperçu « temp » est ignoré
    assert [p.name for p in (tmp_path / "s").iterdir()] == ["a.png"]
    assert json.loads(recu[0][2])["prompt"]["1"]["class_type"] == "EmptyImage"


@pytest.mark.parametrize("type_exc, message, attendu", [
    ("torch.OutOfMemoryError", "Allocation on device", comfy.MemoireInsuffisante),
    ("RuntimeError", "CUDA error: out of memory", comfy.MemoireInsuffisante),
    ("ValueError", "taille", comfy.ComfyErreur)])
def test_erreur_pendant_le_calcul(faux, type_exc, message, attendu):
    m = {"node_id": "3", "node_type": "KSampler", "exception_type": type_exc, "exception_message": message}
    faux[0]["GET", f"/history/{ID}"] = 200, {ID: {"status": {"status_str": "error", "messages": [["execution_start", {}], ["execution_error", m]]}}}
    with pytest.raises(comfy.ComfyErreur, match="KSampler") as e:
        comfy.wait(ID, pause=.01)
    assert type(e.value) is attendu


@pytest.mark.parametrize("corps, attendu, texte", [
    ({"error": {"type": "missing_node_type", "message": "Node 'Rien' not found.", "details": "Node ID '#1'"}, "node_errors": {}}, comfy.NoeudManquant, "Rien"),
    ({"error": {"type": "prompt_outputs_failed_validation", "message": "x", "details": ""}, "node_errors": {"1": {"class_type": "VAELoader", "errors": [
        {"type": "value_not_in_list", "message": "Value not in list", "details": "vae_name: 'absent.safetensors' not in []"}]}}}, comfy.ModeleManquant, "absent.safetensors"),
    ({"error": {"type": "prompt_no_outputs", "message": "Prompt has no outputs", "details": ""}, "node_errors": {}}, comfy.ComfyErreur, "no outputs")])
def test_workflow_refuse(faux, corps, attendu, texte):
    faux[0]["POST", "/prompt"] = 400, corps
    with pytest.raises(comfy.ComfyErreur, match=texte) as e:
        comfy.queue({})
    assert type(e.value) is attendu


def test_delai_et_redemarrage(faux):
    rep, _ = faux
    rep["GET", f"/history/{ID}"] = 200, {}
    rep["GET", "/queue"] = _file(ID)
    with pytest.raises(comfy.DelaiDepasse):
        comfy.wait(ID, timeout=.05, pause=.01)
    rep["GET", "/queue"] = _file()                 # le serveur a redémarré : file et historique vides
    with pytest.raises(comfy.TravailPerdu):
        comfy.wait(ID, pause=.01)


def test_reponse_lente_n_est_pas_un_echec(faux):
    """Pendant le chargement d'un modèle, le serveur peut rester muet : le travail n'est pas perdu pour autant."""
    rep, _ = faux
    appels = []

    def lent():
        appels.append(1)
        if len(appels) == 1:
            time.sleep(.5)
        return 200, {ID: {"status": {"status_str": "success"}, "outputs": {"2": {}}}}
    rep["GET", f"/history/{ID}"] = lent
    assert comfy.wait(ID, pause=.01, reponse=.15) == {"2": {}}
    assert len(appels) == 2


def test_serveur_eteint(monkeypatch):
    monkeypatch.setenv("VIDPIPE_COMFY_URL", "http://127.0.0.1:9")
    with pytest.raises(comfy.ServeurInjoignable, match="start.ps1"):
        comfy.etat()
    with pytest.raises(comfy.ServeurInjoignable, match="start.ps1"):       # éteint pendant l'attente : échec immédiat
        comfy.wait(ID, pause=.01)


def test_envoi_image_et_free(faux, tmp_path):
    rep, recu = faux
    rep["POST", "/upload/image"] = 200, {"name": "b.png", "subfolder": "x", "type": "input"}
    rep["POST", "/free"] = 200, b""
    (tmp_path / "b.png").write_bytes(b"\x89PNG\r\n")
    assert comfy.upload_image(tmp_path / "b.png") == "x/b.png"
    assert b'filename="b.png"' in recu[0][2] and b"\x89PNG\r\n" in recu[0][2]
    comfy.free()
    assert json.loads(recu[1][2]) == {"unload_models": True, "free_memory": True}


# ---------------------------------------------------------------- workflows et profils (assets/ia)
CONTRAT = {"still": set(), "edit": {"ref1"}, "edit2": {"ref1", "ref2"}, "i2v": {"image"}, "talk": {"image", "audio"}}


@pytest.mark.parametrize("nom", CONTRAT)
def test_workflow_conforme_au_contrat(nom):
    d = ROOT / "assets" / "ia"
    wf = json.loads((d / "workflows" / f"{nom}.json").read_text(encoding="utf-8"))
    noeuds = {n["_meta"]["title"]: n["inputs"] for n in wf.values()}
    assert len(noeuds) == len(wf), "titres en double"
    assert {"prompt", "graine", "taille", "sortie"} | CONTRAT[nom] <= set(noeuds)
    assert all(v[0] in wf for n in noeuds.values() for v in n.values() if isinstance(v, list)), "lien cassé"

    cfg = yaml.safe_load((d / "profils.yaml").read_text(encoding="utf-8"))
    for titre in {"prompt", "graine", "sortie"} | CONTRAT[nom]:
        assert (cfg["entrees"] | cfg["entrees"]["par_workflow"].get(nom, {}))[titre] in noeuds[titre]
    for p in cfg["profils"].values():
        assert (p["images_max"] - 1) % 4 == 0 and p["ips"] == 16 and p["largeur"] % 16 == p["hauteur"] % 16 == 0
        assert all(e in noeuds[t] for t, champs in p[nom].items() for e in champs), "réglage de profil sans nœud"
    if nom in ("i2v", "talk"):
        assert (noeuds["taille"]["length"] - 1) % 4 == 0
    if nom == "i2v":
        assert noeuds["graine"]["end_at_step"] == noeuds["calcul_bas"]["start_at_step"]
