"""Moteur ia contre un faux ComfyUI : vraies petites images, vrais petits mp4, ni carte graphique, ni modèle."""
import argparse
import copy
import http.client
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
import yaml
from PIL import Image

from vidpipe import comfy, film, gpu, ia, ia_choix, menage
from vidpipe.catalog import ROOT
from vidpipe.timeline import ScenarioError

COTE = 64
CAT = {"characters": {"a": {}, "b": {}, "c": {}}, "voices": {"marlo": {"credit": "Voix : Qwen"}}, "music": {}}
_CLIPS: dict[int, bytes] = {}


def _clip(n: int, dossier) -> bytes:
    if n not in _CLIPS:
        f = dossier / f"clip{n}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={COTE}x{COTE}:r=16", "-frames:v", str(n), "-pix_fmt", "yuv420p", "-preset", "ultrafast", str(f)], check=True)
        _CLIPS[n] = f.read_bytes()
    return _CLIPS[n]


def _noeud(classe, titre, **entrees):
    return {"class_type": classe, "inputs": entrees, "_meta": {"title": titre}}


def _workflows() -> dict:
    image = {"1": _noeud("Texte", "prompt", text=""), "2": _noeud("Bruit", "graine", noise_seed=0, positif=["1", 0]),
             "3": _noeud("Sauver", "sortie", images=["2", 0], filename_prefix="x"), "4": _noeud("Unet", "unet", unet_name="flux-2-klein-4b-Q5.gguf")}
    r1, r2 = _noeud("LoadImage", "ref1", image="a.png"), _noeud("LoadImage", "ref2", image="b.png")
    video = {"1": _noeud("Texte", "prompt", text=""), "2": _noeud("KSampler", "graine", noise_seed=0), "3": _noeud("LoadImage", "image", image="a.png"),
             "4": _noeud("Wan", "taille", width=0, height=0, length=33), "5": _noeud("SaveVideo", "sortie", video=["2", 0]), "6": _noeud("Unet", "unet", unet_name="?")}
    return {"still": image, "edit": {**image, "5": r1}, "edit2": {**image, "5": r1, "6": r2}, "i2v": video}


class Faux:
    """ComfyUI minuscule. ``avant(workflow, numéro)`` peut renvoyer une erreur d'exécution, ou lever."""

    def __init__(self, tmp):
        self.recus, self.envois, self.fichiers, self.histoire, self.avant, self.tmp = [], set(), {}, {}, None, tmp
        self.autres = []

    def prompt(self, wf):
        self.recus.append(wf)
        ident, n = f"id{len(self.recus)}", len(self.recus)
        titres = ia.par_titre(wf, "recu")
        for t in ("image", "ref1", "ref2", "audio"):
            if t in titres:
                assert next(iter(titres[t]["inputs"].values())) in self.envois, "fichier jamais envoyé"
        if self.avant and (e := self.avant(wf, n)):
            self.histoire[ident] = {"status": {"status_str": "error", "messages": [["execution_error", {"node_type": "KSampler", "node_id": "2", **e}]]}}
            return ident
        if "taille" in titres:
            nom, brut = f"{n}.mp4", _clip(titres["taille"]["inputs"]["length"], self.tmp)
        else:
            t = io.BytesIO()
            Image.new("RGB", (COTE, COTE), (n * 37 % 256, n * 91 % 256, 90)).save(t, "PNG")
            nom, brut = f"{n}.png", t.getvalue()
        self.fichiers[nom] = brut
        sortie = next(i for i, x in wf.items() if x["_meta"]["title"] == "sortie")
        self.histoire[ident] = {"status": {"status_str": "success"}, "outputs": {sortie: {"images": [{"filename": nom, "subfolder": "", "type": "output"}]}}}
        return ident


@pytest.fixture
def monde(tmp_path, monkeypatch):
    faux = Faux(tmp_path)

    class H(BaseHTTPRequestHandler):
        def _faire(self):
            corps = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            u = urllib.parse.urlsplit(self.path.removeprefix("/api"))
            code, rep = 200, {}
            if u.path == "/prompt":
                rep = faux.prompt(json.loads(corps)["prompt"])
                code, rep = rep if isinstance(rep, tuple) else (200, {"prompt_id": rep})
            elif u.path == "/upload/image":
                nom = re.search(rb'filename="([^"]+)"', corps)[1].decode()
                faux.envois.add(nom)
                rep = {"name": nom, "subfolder": "", "type": "input"}
            elif u.path.startswith("/history/"):
                i = u.path.split("/")[-1]
                rep = {i: faux.histoire[i]} if i in faux.histoire else {}
            elif u.path == "/view":
                rep = faux.fichiers[urllib.parse.parse_qs(u.query)["filename"][0]]
            else:
                faux.autres.append(u.path)
                rep = {"queue_running": [], "queue_pending": []}
            data = rep if isinstance(rep, bytes) else json.dumps(rep).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        do_GET = do_POST = _faire

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
    monkeypatch.setenv("VIDPIPE_COMFY_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.delenv(gpu.TENU, raising=False)
    monkeypatch.setattr(gpu, "VERROU", tmp_path / "gpu.lock")
    monkeypatch.setattr(ia, "PAUSE", .005)
    monkeypatch.setattr(ia, "PAUSE_ERREUR", 0)
    monkeypatch.setattr(ia, "PAUSE_PARTAGE", 0)
    monkeypatch.setattr(ia, "PAUSE_PLACE", 0)
    monkeypatch.setattr(ia, "ATTENTE_PLACE", .05)
    monkeypatch.setattr(ia, "espace_libre", lambda d: 100.0)            # les tests ne dépendent pas du vrai disque
    faux.demarrages, faux.arrets = [], []
    monkeypatch.setattr(ia, "demarrer_comfy", lambda: faux.demarrages.append(1) or True)
    monkeypatch.setattr(ia, "arreter_comfy", lambda: faux.arrets.append(1))
    assets = tmp_path / "assets"
    monkeypatch.setattr(ia, "ASSETS", assets)
    (assets / "workflows").mkdir(parents=True)
    for nom, wf in _workflows().items():
        (assets / "workflows" / f"{nom}.json").write_text(json.dumps(wf), encoding="utf-8")
    profil = {"entrees": {"prompt": "text", "graine": "noise_seed", "taille": {"largeur": "width", "hauteur": "height", "images": "length"}, "par_workflow": {}},
              "profils": {"p6": {"largeur": COTE, "hauteur": COTE, "images_max": 81, "ips": 16, "i2v": {"unet": {"unet_name": "Wan2.2-I2V-A14B-Q3.gguf"}}}}}
    (assets / "profils.yaml").write_text(yaml.safe_dump(profil), encoding="utf-8")
    for i, f in enumerate(["cast/a/face", "cast/a/pied", "cast/b/face", "cast/b/pied", "cast/c/face", "cast/c/pied", "sets/resto/wide"]):
        (assets / f).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 32), (i * 30, 10, 10)).save(assets / f"{f}.png")
    d = tmp_path / "video"
    d.mkdir()
    sf.write(d / "l0.wav", np.full(12000, .25, dtype="float32"), 24000)
    tl = _tl(d)
    (d / "timeline.json").write_text(json.dumps(tl), encoding="utf-8")
    sf.write(d / "mix.wav", np.zeros(round(tl["duration"] * 24000), dtype="float32"), 24000)
    yield SimpleNamespace(faux=faux, tl=tl, d=d, ia=d / "ia", assets=assets, tmp=tmp_path)
    srv.shutdown()
    srv.server_close()


def _tl(d) -> dict:
    """Quatre plans de 0,5 s : trois personnages, parole, suite du premier, image fixe."""
    def plan(i, mode, image, refs=(), cible=("a",), type_="medium", **g):
        return {"id": f"s{i + 1}", "index": i, "set": "resto", "set_spec": {"kind": "ia", "prompt": "rooftop restaurant"}, "start": i / 2, "end": (i + 1) / 2,
                "start_frame": 12 * i + 1, "end_frame": 12 * i + 12, "transition": "cut", "line_indices": [0] if mode == "talk" else [],
                "camera": {"shot_type": type_, "target": list(cible), "move": "static", "angle": "low", "side": None},
                "gen": {"mode": mode, "image": image, "motion": "a waves.", "refs": list(refs), "plate": None, "from": None, "seed": None, **g}}
    return {"video_id": "v", "title": "V", "style": "ia", "fps": 24, "resolution": [96, 96], "duration": 2.0, "total_frames": 48, "music": None,
            "cast": [{"id": i, "character": i, "spec": {"kind": "ia", "prompt": p}} for i, p in (("a", "big man, bald"), ("b", "tall woman, red gloves"), ("c", "old waiter, tray"))],
            "lines": [{"index": 0, "text": "Hello.", "voice": "marlo", "start": .55, "end": .95, "wav": str(d / "l0.wav")}],
            "shots": [plan(0, "silent", "c serves a and b", ["a", "b"], plate="wide"), plan(1, "talk", "close-up of a", ["a"], type_="closeup"),
                      plan(2, "silent", "a again", ["a"], **{"from": "s1"}), plan(3, "hold", "empty silver tray")]}


def _args(**k):
    return argparse.Namespace(**{"script": ROOT / "scripts" / "v.yaml", "stills": False, "takes": None, "images": None, "choisir": False, "auto": False,
                                 "profil": "p6", "port": 0, "attente": 0, **k})


def _lancer(m, **k):
    return film._main_ia(_args(**k), m.tl, CAT, m.d, 0.0)


def _film(m, **k):
    return ia.FilmIa(m.tl, m.d, ia.Atelier("essai", 0), ia.Profil(), **k)


# --- calculs purs ---
@pytest.mark.parametrize("images, attendu", [(12, 33), (43, 33), (44, 37), (72, 53), (115, 81)])
def test_nombre_d_images(images, attendu):
    assert ia.nb_images(images, 24) == attendu and attendu % 4 == 1


def test_plan_trop_long():
    with pytest.raises(ScenarioError, match="couper"):
        ia.nb_images(116, 24)
    with pytest.raises(ScenarioError, match="ce profil"):
        ia.nb_images(72, 24, 33)


def test_vitesse_et_decalage_bornes():
    info = {"images": 33, "ips": 16}
    assert ia.borner(9, 9, 1.0, info, parle=False, synchro=False) == (.5, 1.5)
    assert ia.borner(.5, 1.5, 1.0, info, parle=True, synchro=False) == (.5, 1.0)          # un plan parlé n'est jamais accéléré
    assert ia.borner(.5, 1.5, 1.0, info, parle=True, synchro=True) == (0.0, 1.0)


def test_etapes_troisieme_personnage(monde):
    f = _film(monde)
    e = f.etapes(monde.tl["shots"][0])
    assert [(x["wf"], [i and i.parent.name for i in x["images"]]) for x in e] == [("edit2", ["resto", "a"]), ("edit2", [None, "b"]), ("edit2", [None, "c"])]
    assert "low camera angle" in e[0]["prompt"] and "Exactly 1 person" in e[0]["prompt"]
    assert "waiter" not in e[0]["prompt"] + e[1]["prompt"] and "woman" not in e[0]["prompt"]      # un absent cité serait dessiné
    assert "The old waiter serves the big man and the tall woman".lower() in e[2]["prompt"].lower() and ia.STYLE in e[2]["prompt"]
    monde.tl["shots"][0]["gen"]["image"] = "a sits on the left | b sits on the right | c serves a and b"
    e = [x["prompt"] for x in f.etapes(monde.tl["shots"][0])]
    assert "The big man sits on the left." in e[0] and "The tall woman sits on the right." in e[1] and "sits" not in e[2] and "Exactly 3 people" in e[2]
    assert [x["wf"] for x in f.etapes(monde.tl["shots"][1])] == ["edit"]
    assert [x["wf"] for x in f.etapes(monde.tl["shots"][3])] == ["still"]


@pytest.mark.parametrize("type_", list(ia.CADRES))
def test_plan_d_objet_sans_visage_ni_corps(monde, type_):
    p = monde.tl["shots"][3]
    p["camera"]["shot_type"] = type_
    for decor in (None, "wide"):
        p["gen"]["plate"] = decor
        texte = " ".join(e["prompt"] for e in _film(monde).etapes(p))
        assert "Empty silver tray." in texte and "early-2000s" in texte
        assert not re.search(r"\b(faces?|hair|heads?|shoulders?|waist|body|bodies|people|persons?)\b", texte, re.I)


def test_le_workflow_refuse_ce_qu_il_ne_connait_pas(monde):
    p = ia.Profil()
    with pytest.raises(ia.IaErreur, match="ref2"):
        ia.remplir(p, "edit", {"ref2": "x.png"})
    p.brut["still"] = {"graine": {"positif": 3}}
    with pytest.raises(ia.IaErreur, match="reliée"):
        ia.remplir(p, "still", {})
    p.brut["still"] = {"prompt": {"texte": 3}}
    with pytest.raises(ia.IaErreur, match="pas d'entrée"):
        ia.remplir(p, "still", {})


def test_vrais_workflows_du_depot():
    """Les fichiers livrés acceptent bien les valeurs du moteur (aucun nœud n'est exécuté)."""
    if not (ia.ASSETS / "profils.yaml").exists():
        pytest.skip("assets/ia absent")
    for nom in yaml.safe_load((ia.ASSETS / "profils.yaml").read_text(encoding="utf-8"))["profils"]:
        p = ia.Profil(nom)
        for wf in ("still", "edit", "edit2", "i2v"):
            v = {"prompt": "P", "graine": 7, **{t: "vidpipe_x.png" for t in p.places(wf)}, **({"taille": {"images": 49}} if wf == "i2v" else {})}
            titres = ia.par_titre(ia.remplir(p, wf, v), wf)
            assert "P" in titres["prompt"]["inputs"].values() and 7 in titres["graine"]["inputs"].values()
            if wf == "i2v":
                assert titres["taille"]["inputs"] | {"width": p.brut["largeur"], "height": p.brut["hauteur"], "length": 49} == titres["taille"]["inputs"]
    assert ia.Profil().places("edit2") == ["ref1", "ref2"]


# --- bout en bout ---
def test_bout_en_bout_puis_rien_a_refaire(monde, capsys, monkeypatch):
    m = monde
    assert _lancer(m, auto=True, takes=2) == 0
    # images : 3 éditions + 1 + 1 (le plan « from » n'en a pas) ; prises : 3 plans x 2
    genres = ["prise" if "taille" in ia.par_titre(w, "") else "image" for w in m.faux.recus]
    assert genres == ["image"] * 5 + ["prise"] * 6
    assert menage.lire(m.d / "final_ia.mp4") == (48, True)
    assert ia.video_info(m.d / "final_ia.mp4") | {"ips": 24.0, "largeur": 96, "hauteur": 96} == ia.video_info(m.d / "final_ia.mp4")
    assert [f.name for f in sorted((m.d / "frames_ia").glob("*.jpg"))] == [f"{i:05d}.jpg" for i in range(1, 49)]
    ch = json.loads((m.ia / "choix.json").read_text(encoding="utf-8"))
    assert set(ch["prises"]) == {"s1", "s2", "s3"} and all(c["provisoire"] is True for s in ia.SORTES for c in ch[s].values())
    credits = (m.d / "credits.txt").read_text(encoding="utf-8")
    assert "FLUX.2 Klein 4B" in credits and "Wan 2.1 / 2.2" in credits
    assert (m.d / "miniature_ia.jpg").exists() and (m.d / "controle_ia.jpg").exists() and "PROVISOIRES" in capsys.readouterr().out
    assert (len(m.faux.demarrages), len(m.faux.arrets)) == (2, 2)           # un redémarrage après 4 prises
    with gpu.carte("libre", 0):                                 # la carte est rendue
        # deuxième lancement : ni travail, ni ComfyUI, ni carte (prise ici par un autre)
        monkeypatch.delenv(gpu.TENU)
        dates = {f: f.stat().st_mtime_ns for f in (m.d / "frames_ia").glob("*.jpg")}
        assert _lancer(m, auto=True, takes=2) == 0
        monkeypatch.setenv(gpu.TENU, "libre")
    assert len(m.faux.recus) == 11 and len(m.faux.demarrages) == 2
    assert dates == {f: f.stat().st_mtime_ns for f in (m.d / "frames_ia").glob("*.jpg")}


def test_montage_montre_le_bon_moment(monde):
    """Clip dont le gris vaut 7 x numéro d'image : le début, la vitesse et la dernière image se lisent dans les pixels."""
    m, clip = monde, monde.tmp / "rampe.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=black:s={COTE}x{COTE}:r=16", "-vf", "geq=lum='16+7*N*219/255':cb=128:cr=128",
                    "-frames:v", "33", "-pix_fmt", "yuv420p", "-crf", "1", str(clip)], check=True)
    _CLIPS_AVANT = dict(_CLIPS)
    _CLIPS[33] = clip.read_bytes()
    try:
        assert _lancer(m, auto=True, takes=1) == 0
        gris = lambda f: float(np.asarray(Image.open(f).convert("L")).mean()) / 7
        c = ia.lire_choix(m.ia)["prises"]["s1"]
        for decalage, vitesse in ((0, 1), (.5, 1), (.5, 1.5)):
            ia.choisir(m.ia, "s1", "prises", c["cle"], decalage=decalage, vitesse=vitesse)
            assert _lancer(m, auto=True, takes=1) == 0
            vus = [gris(m.d / "frames_ia" / f"{i:05d}.jpg") for i in range(1, 13)]
            attendus = [16 * (decalage + vitesse * i / 24) for i in range(12)]
            assert max(abs(a - b) for a, b in zip(vus, attendus)) < 1, (decalage, vitesse, vus)
            depart = max((m.ia / "s3").glob("depart_*.png"), key=lambda f: f.stat().st_mtime_ns)
            assert abs(gris(depart) - attendus[-1]) < 1.2          # « from » repart de la dernière image montrée, pas de la fin du clip
    finally:
        _CLIPS.clear()
        _CLIPS.update(_CLIPS_AVANT)


@pytest.fixture
def entree(monde, monkeypatch):
    """film.main() avec le vrai scénario, le vrai catalogue, le vrai mixage et les vrais sous-titres ; seules les voix et ComfyUI sont faux."""
    from vidpipe import catalog, lipsync, timeline, tts, words
    m = monde
    monkeypatch.setattr(film, "ROOT", m.tmp)
    monkeypatch.setattr(catalog, "voix_pour", lambda *a: {"engine": "faux"})
    monkeypatch.setattr(timeline, "voix_pour", lambda *a: {"engine": "faux"})
    monkeypatch.setattr(tts, "synthesize_line", lambda t, v, f: sf.write(f, .3 * np.sin(np.arange(int(24000 * (.4 + len(t) / 16))) * .06), 24000))
    monkeypatch.setattr(lipsync, "mouth_cues", lambda *a: [])

    def mots(wav, say, text, **k):
        words.LAST_STATS["match"] = 1.0
        w = text.split()
        return [{"text": x, "start": i * .1, "end": i * .1 + .1} for i, x in enumerate(w)]
    monkeypatch.setattr(words, "word_times", mots)
    for s in ia._sujets(catalog.load_catalog(), toutes=True).values():
        s["dossier"].mkdir(parents=True, exist_ok=True)
        for v in s["vues"]:
            Image.new("RGB", (16, 16), (len(v) * 20, 60, 60)).save(s["dossier"] / f"{v}.png")
    d = yaml.safe_load((ROOT / "scripts" / "addition.yaml").read_text(encoding="utf-8"))
    script = m.tmp / "essai.yaml"

    def lancer(*options, plans=3):
        script.write_text(yaml.safe_dump({**d, "shots": d["shots"][:plans]}, allow_unicode=True), encoding="utf-8")
        monkeypatch.setattr(sys, "argv", ["film", str(script), *options])
        return film.main()
    return SimpleNamespace(lancer=lancer, d=m.tmp / "out" / "essai", m=m)


def test_commande_complete(entree, monkeypatch):
    e = entree
    assert e.lancer("--auto", "--takes", "1") == 0
    tl = json.loads((e.d / "timeline.json").read_text(encoding="utf-8"))
    info = ia.video_info(e.d / "final_ia.mp4")
    assert (info["images"], info["ips"], info["largeur"], info["hauteur"]) == (tl["total_frames"], 24, 1080, 1080) and menage.lire(e.d / "final_ia.mp4")[1]
    # sous-titres jaunes en bas de l'image, au milieu de la première réplique
    L = tl["lines"][0]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str((L["start"] + L["end"]) / 2), "-i", str(e.d / "final_ia.mp4"), "-frames:v", "1", str(e.d / "vue.png")], check=True)
    x = np.asarray(Image.open(e.d / "vue.png").convert("RGB")).astype(int)
    brut = np.asarray(Image.open(e.d / "frames_ia" / f"{round((L['start'] + L['end']) * 12) + 1:05d}.jpg").convert("RGB")).astype(int)
    jaune = lambda a: ((a[..., 0] > 220) & (a[..., 1] > 200) & (a[..., 2] < 80))[850:].sum()
    assert jaune(x) - jaune(brut) > 1000
    # --choisir pendant un film : ne réécrit ni son, ni sous-titres, ni timeline
    fichiers = [e.d / n for n in ("timeline.json", "mix.wav", "subs.ass")]
    dates = [f.stat().st_mtime_ns for f in fichiers]
    vus = []
    monkeypatch.setattr(film, "build_timeline", lambda *a, **k: pytest.fail("ne doit rien recalculer"))
    monkeypatch.setattr(ia_choix, "servir", lambda tl, d, port: vus.append((tl["style"], d.name, port)))
    assert e.lancer("--choisir", "--port", "0") == 0
    assert vus == [("ia", "essai", 0)] and dates == [f.stat().st_mtime_ns for f in fichiers]


def test_choisir_avant_tout_rendu(entree):
    assert entree.lancer("--choisir") == 2 and not entree.d.exists()


def test_minutage_change_ne_laisse_pas_d_images_en_trop(monde):
    m = monde
    assert _lancer(m, auto=True, takes=1) == 0
    recus = len(m.faux.recus)
    m.tl["shots"].pop()
    m.tl.update(total_frames=36, duration=1.5)
    (m.d / "timeline.json").write_text(json.dumps(m.tl), encoding="utf-8")
    assert _lancer(m, auto=True, takes=1) == 0
    assert len(m.faux.recus) == recus and len(list((m.d / "frames_ia").glob("*.jpg"))) == 36


@pytest.mark.parametrize("coupe", [2, 5, 8])
def test_interruption_perd_un_travail_au_plus(monde, monkeypatch, coupe):
    m, vrai, n = monde, comfy.wait, []

    def wait(*a, **k):
        n.append(1)
        if len(n) == coupe:
            raise KeyboardInterrupt
        return vrai(*a, **k)
    monkeypatch.setattr(comfy, "wait", wait)
    with pytest.raises(KeyboardInterrupt):
        _lancer(m, auto=True, takes=1)
    assert "/interrupt" in m.faux.autres and len(m.faux.arrets) == 1 and not os.environ.get(gpu.TENU)
    assert _lancer(m, auto=True, takes=1) == 0
    assert len(m.faux.recus) == 8 + 1


def test_fichier_abime_est_refait(monde):
    m = monde
    assert _lancer(m, stills=True) == 0
    n = len(m.faux.recus)
    f = next(f for f in (m.ia / "s2").glob("*.png"))
    f.write_bytes(f.read_bytes()[:40])
    assert _lancer(m, stills=True) == 0
    assert len(m.faux.recus) == n + 1 and ia.lisible(f)


def test_memoire_insuffisante_puis_reussite(monde):
    m = monde
    m.faux.avant = lambda wf, n: {"exception_type": "torch.OutOfMemoryError", "exception_message": "x"} if n == 2 else None
    assert _lancer(m, stills=True) == 0
    assert len(m.faux.recus) == 6 and "/free" in m.faux.autres


def test_un_plan_en_echec_n_arrete_pas_les_autres(monde):
    m = monde
    graine = _film(m).graine(m.tl["shots"][0], 0)                 # toutes les prises de s1 échouent
    m.faux.avant = lambda wf, n: {"exception_type": "torch.OutOfMemoryError", "exception_message": "x"} \
        if "taille" in (t := ia.par_titre(wf, "")) and t["graine"]["inputs"]["noise_seed"] == graine else None
    with pytest.raises(RuntimeError, match="s1 : s1 prise 1 : échec après 3 essais : mémoire insuffisante") as e:
        _lancer(m, auto=True, takes=1)
    assert "s2" not in str(e.value) and ia.lire_choix(m.ia)["prises"].keys() == {"s2"}
    assert not (m.d / "final_ia.mp4").exists()
    m.faux.avant = None
    n = len(m.faux.recus)
    assert _lancer(m, auto=True, takes=1) == 0 and len(m.faux.recus) == n + 2      # s1, puis s3 qui en dépend


def test_modele_manquant_n_est_pas_retente(monde):
    m = monde
    vrai = m.faux.prompt

    def refuse(wf):
        vrai(wf)
        return 400, {"error": {"type": "prompt_outputs_failed_validation", "message": "x"}, "node_errors": {"1": {"class_type": "Unet", "errors": [
            {"type": "value_not_in_list", "message": "absent", "details": "klein.gguf"}]}}}
    m.faux.prompt = refuse
    with pytest.raises(RuntimeError, match="klein.gguf"):
        _lancer(m, stills=True)
    assert len(m.faux.recus) == 3                                 # une fois par workflow : edit2, edit, still


def test_feuille_absente(monde):
    (monde.assets / "cast/c/face.png").unlink()
    with pytest.raises(film.Decision, match=r"cast/c/face.png[\s\S]*vidpipe.ia feuilles"):
        _lancer(monde, auto=True)
    assert not monde.faux.recus


def test_la_cle_suit_le_contenu_des_images(monde):
    m = monde
    _lancer(m, stills=True)
    n = len(m.faux.recus)
    Image.new("RGB", (32, 32), "white").save(m.assets / "cast/c/face.png")
    _lancer(m, stills=True)
    assert len(m.faux.recus) == n + 1                             # seule la dernière étape de s1 utilise cette feuille


# --- choix ---
def test_sans_auto_chaque_etape_attend_un_choix(monde):
    m = monde
    with pytest.raises(film.Decision, match="s1 : image à choisir"):
        _lancer(m)
    assert len(m.faux.recus) == 5
    for p in ("s1", "s2", "s4"):
        base = ia.lire_json(m.ia / p / "etat.json")["images"]
        ia.choisir(m.ia, p, "images", ia.candidats(m.ia, p, "images", base)[0]["cle"])
    with pytest.raises(film.Decision, match="s3 : attend le plan s1"):
        _lancer(m, takes=2)
    assert len(m.faux.recus) == 9

    def prendre(p, k, **r):
        base = ia.lire_json(m.ia / p / "etat.json")["prises"]
        ia.choisir(m.ia, p, "prises", ia.candidats(m.ia, p, "prises", base)[k]["cle"], **r)
    prendre("s1", 1, decalage=.5, vitesse=1.2)
    prendre("s2", 0)
    with pytest.raises(film.Decision, match="s3 : prise à choisir"):
        _lancer(m, takes=2)
    prendre("s3", 0)
    assert _lancer(m) == 0                                       # sans --takes, un plan choisi ne redemande rien
    assert len(m.faux.recus) == 11
    assert not any(c.get("provisoire") for s in ia.SORTES for c in ia.lire_choix(m.ia)[s].values())
    assert _lancer(m, auto=True) == 0 and len(m.faux.recus) == 11 and ia.lire_choix(m.ia)["prises"]["s1"]["decalage"] == .5
    ancien = {f.name for f in (m.ia / "s3").glob("depart_*.png")}
    prendre("s1", 0)                                             # autre prise : s3 doit repartir de sa nouvelle dernière image
    assert _lancer(m, auto=True, takes=1) == 0 and len(m.faux.recus) == 12
    assert len({f.name for f in (m.ia / "s3").glob("depart_*.png")} - ancien) == 1


def test_choix_provisoire_ne_vaut_pas_un_vrai_choix(monde):
    assert _lancer(monde, auto=True, takes=1) == 0
    with pytest.raises(film.Decision, match="image à choisir"):
        _lancer(monde)


def test_deux_programmes_ne_perdent_aucun_choix(tmp_path):
    """La page (--choisir) et un film (--auto) écrivent choix.json en même temps."""
    code = "import sys; from pathlib import Path; from vidpipe import ia\nfor k in range(25): ia.choisir(Path(sys.argv[1]), f'{sys.argv[2]}{k}', 'images', 'c')"
    ps = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path / "ia"), nom], cwd=ROOT) for nom in "abc"]
    assert [p.wait(60) for p in ps] == [0, 0, 0]
    assert len(ia.lire_choix(tmp_path / "ia")["images"]) == 75


def test_choix_illisible_n_est_pas_ecrase(monde):
    monde.ia.mkdir()
    (monde.ia / "choix.json").write_text("{abime", encoding="utf-8")
    with pytest.raises(ia.IaErreur, match="illisible"):
        _lancer(monde, auto=True)
    assert (monde.ia / "choix.json").read_text(encoding="utf-8") == "{abime"


# --- parole synchronisée ---
def test_talk_recoit_la_voix_du_plan(monde):
    m = monde
    wf = {**_workflows()["i2v"], "7": _noeud("LoadAudio", "audio", audio="a.wav")}
    (m.assets / "workflows" / "talk.json").write_text(json.dumps(wf), encoding="utf-8")
    assert not _film(m).synchro(m.tl["shots"][1])                # le profil ne l'active pas
    f = _film(m)
    f.profil.brut["parole"] = "talk"
    assert f.synchro(m.tl["shots"][1])
    x, sr = sf.read(f.voix(m.tl["shots"][1], 33 / 16))
    assert len(x) == 33 * sr // 16 and abs(x[:1190]).max() == 0 and x[1300] > .2 and abs(x[14000:]).max() == 0      # voix à 0,05 s, silence autour
    t = f._travail_prise(m.tl["shots"][1], m.assets / "cast/a/face.png", 0)
    assert t.nom == "talk" and len(t.fichiers) == 2 and t.info["synchro"]


# --- session GPU ---
def test_la_carte_est_rendue_entre_deux_travaux_apres_la_tranche(monde):
    m = monde
    with ia.Atelier("essai", 0, tranche=-1) as a:
        f = ia.FilmIa(m.tl, m.d, a, ia.Profil())
        f.faire_images()
        assert a.faits == 5
    assert len(m.faux.demarrages) == len(m.faux.arrets) == 5


def test_carte_prise_par_un_autre(monde, monkeypatch):
    with gpu.carte("autre", 0):
        monkeypatch.delenv(gpu.TENU)
        with pytest.raises(gpu.CarteOccupee):
            _lancer(monde, stills=True)
        monkeypatch.setenv(gpu.TENU, "autre")
    assert not monde.faux.recus


@pytest.fixture
def scripts(tmp_path, monkeypatch):
    """Faux start.ps1 et stop.ps1 : ``lances`` garde les appels, ``comfy.pid`` est écrit comme le vrai."""
    monkeypatch.delenv(gpu.TENU, raising=False)
    monkeypatch.delenv("VIDPIPE_COMFY_URL", raising=False)
    monkeypatch.setattr(gpu, "VERROU", tmp_path / "gpu.lock")
    monkeypatch.setattr(gpu, "COMFY", tmp_path)
    s = SimpleNamespace(lances=[], avant_retour=lambda: None, vivant=False)

    def script(nom):
        s.lances.append(nom)
        s.vivant = nom == "start.ps1"
        if s.vivant:
            (tmp_path / "comfy.pid").write_text("42\n")
            s.avant_retour()
        else:
            (tmp_path / "comfy.pid").unlink(missing_ok=True)
        return 0, ""

    def etat():
        if not s.vivant:
            raise comfy.ServeurInjoignable("éteint")
        return {}
    monkeypatch.setattr(gpu, "script_comfy", script)
    monkeypatch.setattr(comfy, "etat", etat)
    return s


def test_comfy_d_un_autre_n_est_jamais_a_nous(scripts, tmp_path):
    scripts.vivant = True
    (tmp_path / "comfy.pid").write_text("77\n")
    assert ia.demarrer_comfy() is False
    ia.ecrire(gpu.marque(), {"pid": "42"})                       # vieille marque, autre PID
    assert ia.demarrer_comfy() is False
    with gpu.carte("film", 0):
        assert scripts.lances == [] and not gpu.marque().exists()


def test_ctrl_c_pendant_le_demarrage_arrete_comfy(scripts):
    def coupe():
        assert gpu.comfy_a_nous()                                 # déjà reconnaissable avant la fin du démarrage
        raise KeyboardInterrupt
    scripts.avant_retour = coupe
    with pytest.raises(KeyboardInterrupt):
        ia.demarrer_comfy()
    assert scripts.lances == ["start.ps1", "stop.ps1"] and not gpu.marque().exists()


def test_film_tue_le_suivant_arrete_l_orphelin(scripts):
    assert ia.demarrer_comfy() is True and gpu.marque().exists()   # puis le film est tué : ni fermer(), ni stop.ps1
    with gpu.carte("voix", 0):
        assert scripts.lances == ["start.ps1", "stop.ps1"] and not gpu.marque().exists()


def test_tue_pendant_le_demarrage_le_suivant_arrete_l_orphelin(scripts, tmp_path):
    ia.ecrire(gpu.marque(), {"pid": None, "debut": time.time()})
    (tmp_path / "comfy.pid").write_text("42\n")
    with gpu.carte("voix", 0):
        assert scripts.lances == ["stop.ps1"]
    ia.ecrire(gpu.marque(), {"pid": None, "debut": time.time() - 3600})      # PID écrit bien plus tard : lancé par un autre
    (tmp_path / "comfy.pid").write_text("77\n")
    with gpu.carte("voix", 0):
        assert scripts.lances == ["stop.ps1"]


def test_serveur_distant_jamais_demarre(monkeypatch):
    monkeypatch.setenv("VIDPIPE_COMFY_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(gpu, "script_comfy", lambda s: pytest.fail("ne doit rien lancer"))
    with pytest.raises(comfy.ServeurInjoignable):
        ia.demarrer_comfy()


def test_voix_sous_verrou_seulement_si_qwen_travaille(tmp_path, monkeypatch):
    from vidpipe import tts
    monkeypatch.delenv(gpu.TENU, raising=False)
    monkeypatch.setattr(gpu, "VERROU", tmp_path / "gpu.lock")
    vus = []
    monkeypatch.setattr(tts, "_qwen_run", brut := lambda reqs: vus.append(os.environ.get(gpu.TENU)))
    (tmp_path / "a.wav").write_bytes(b"x")
    with film.voix_sous_verrou(0, False):
        tts._qwen_run([{"out": str(tmp_path / "a.wav")}])
        tts._qwen_run([{"out": str(tmp_path / "b.wav")}])
    assert vus == [None, "voix Qwen"] and tts._qwen_run is brut


# --- feuilles et décors ---
def test_feuilles_et_decors(monde):
    m = monde
    cat = {"characters": {"z": {"kind": "ia", "prompt": "small robot, green"}, "autre": {"kind": "studio"}}, "sets": {"quai": {"kind": "ia", "prompt": "empty train platform"}}}
    sujets = ia._sujets(cat)
    with ia.Atelier("feuilles", 0) as a:
        assert ia.fabriquer_feuilles(sujets, ia.Profil(), a, nb=2) == (["z face", "quai wide"], [])      # la première vue d'abord : les autres en dépendent
        assert len(m.faux.recus) == 4 and not (m.assets / "cast/z/face.png").exists()
        cands = ia._candidats_feuille(m.assets / "cast/z", "face")
        ia.installer(m.assets / "cast/z", "face", cands[1].stem, ia.lire_json(cands[1].with_suffix(".json"))["base"], False)
        reste, echecs = ia.fabriquer_feuilles(sujets, ia.Profil(), a, nb=2, auto=True)
        assert (reste, echecs) == ([], [])
        n = len(m.faux.recus)
        assert n == 4 + 2 * 1 + 2 * 3
        ia.fabriquer_feuilles(sujets, ia.Profil(), a, nb=2, auto=True)
        assert len(m.faux.recus) == n
    assert {f.stem for f in (m.assets / "cast/z").glob("*.png")} == {"face", "pied"} and {f.stem for f in (m.assets / "sets/quai").glob("*.png")} == set(ia.VUES_DECOR)
    ch = ia.lire_json(m.assets / "cast/z/choix.json")
    assert "provisoire" not in ch["face"] and ch["pied"]["provisoire"] is True and (m.assets / "cast/z/candidats/planche.jpg").exists()
    assert (m.assets / "cast/z/face.png").read_bytes() == cands[1].read_bytes() and len(list((m.assets / "cast/z/candidats/face").glob("*.png"))) == 2


def test_toutes_les_vues_sur_demande_seulement():
    cat = {"characters": {"z": {"kind": "ia", "prompt": "small robot"}}, "sets": {}}
    assert list(ia._sujets(cat)["z"]["vues"]) == ["face", "pied"] and list(ia._sujets(cat, toutes=True)["z"]["vues"]) == list(ia.VUES)


def test_pas_d_accessoire_de_main_dans_un_gros_plan(monde):
    cat = {"characters": {"z": {"kind": "ia", "prompt": "big man, 45, red coat, large gold ring with a green stone"}}, "sets": {}}
    t = ia._sujets(cat)["z"]["textes"]
    assert "ring" not in t["face"].replace("early", "") and "red coat" in t["face"] and "gold ring" in t["pied"]


def test_une_feuille_deposee_a_la_main_est_gardee(monde):
    dossier, avant = monde.assets / "cast/a", (monde.assets / "cast/a/face.png").read_bytes()
    (dossier / "candidats/face").mkdir(parents=True)
    Image.new("RGB", (8, 8)).save(dossier / "candidats/face/n.png")
    ia.installer(dossier, "face", "n", None, False)
    assert any(f.read_bytes() == avant for f in (dossier / "candidats/face").glob("ancien_*.png"))


# --- page de choix ---
@pytest.fixture
def page(monde):
    f = _film(monde, auto=True, prises=2)
    with f.atelier:
        f.faire_images()
        assert f.faire_prises() == {}
    ia_choix.exporter_sons(monde.tl, monde.d)
    s = ia_choix.Serveur(monde.tl, monde.d)
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()

    def demander(methode, chemin, corps=None, **entetes):
        c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=5)
        h = {"Host": f"127.0.0.1:{s.server_port}", **({"Origin": f"http://127.0.0.1:{s.server_port}", "Content-Type": "application/json"} if methode == "POST" else {}),
             **{k.replace("_", "-"): v for k, v in entetes.items()}}
        c.request(methode, chemin, None if corps is None else json.dumps(corps), h)
        r = c.getresponse()
        out = r.status, r.read(), dict(r.getheaders())
        c.close()
        return out
    yield SimpleNamespace(m=monde, demander=demander, port=s.server_port)
    s.shutdown()
    s.server_close()


def _travail(page, plan, sorte):
    return next(t for t in json.loads(page.demander("GET", "/api/etat")[1])["travaux"] if (t["plan"], t["sorte"]) == (plan, sorte))


def test_page_choisir_decaler_rejeter(page):
    m = page.m
    t = _travail(page, "s1", "prises")
    assert len(t["candidats"]) == 2 and t["choix"]["provisoire"] and t["son"] and t["accelerable"]
    assert not _travail(page, "s2", "prises")["accelerable"]
    cle = t["candidats"][1]["cle"]
    assert page.demander("POST", "/api/choisir", {"plan": "s1", "sorte": "prises", "cle": cle, "decalage": 99, "vitesse": 1.5})[0] == 200
    c = ia.lire_choix(m.ia)["prises"]["s1"]
    assert c == {"cle": cle, "fichier": f"s1/{cle}.mp4", "decalage": 1.25, "vitesse": 1.5}
    assert page.demander("POST", "/api/rejeter", {"plan": "s1", "sorte": "prises", "cle": cle})[0] == 200
    t = _travail(page, "s1", "prises")
    assert t["choix"] is None and t["en_file"] == 1 and [x["rejete"] for x in t["candidats"]] == [False, True]
    assert page.demander("POST", "/api/choisir", {"plan": "s1", "sorte": "prises", "cle": cle})[0] == 409
    n = len(m.faux.recus)
    assert _lancer(m, auto=True, takes=2) == 0                    # la graine demandée est calculée, la prise rejetée reste sur le disque
    assert len(m.faux.recus) == n + 1 and (m.ia / "s1" / f"{cle}.mp4").exists()
    t = _travail(page, "s1", "prises")
    assert t["en_file"] == 0 and [x["numero"] for x in t["candidats"]] == [1, 2, 3]


def test_page_medias(page):
    f = _travail(page, "s1", "prises")["candidats"][0]["fichier"]
    brut = (page.m.ia / f).read_bytes()
    code, corps, h = page.demander("GET", f"/media/{f}")
    assert (code, corps, h["Content-Type"]) == (200, brut, "video/mp4")
    code, corps, h = page.demander("GET", f"/media/{f}", Range="bytes=5-9")
    assert (code, corps, h["Content-Range"]) == (206, brut[5:10], f"bytes 5-9/{len(brut)}")
    assert page.demander("GET", "/media/s1/son.wav")[0] == 200
    assert page.demander("GET", f"/media/{f}", Range=f"bytes={len(brut)}-")[0] == 416


INTERDITS = ("/media/../timeline.json", "/media/s1/../choix.json", "/media/s1/%2e%2e%2fchoix.json", "/media/s1/etat.json", "/media/..%5cmix.wav",
                                    "/media/s1/..%5c..%5cmix.wav", "/media/inconnu/son.wav", "/media/s1/C:%5ca.png", "/choix.json")


def test_page_ne_sert_rien_d_autre(page):
    assert {c: page.demander("GET", c)[0] for c in INTERDITS} == dict.fromkeys(INTERDITS, 404)


def test_page_refuse_les_autres_sites(page):
    t = _travail(page, "s1", "prises")
    corps = {"plan": "s1", "sorte": "prises", "cle": t["candidats"][1]["cle"]}
    assert page.demander("GET", "/", Host="exemple.com")[0] == 403
    assert page.demander("POST", "/api/choisir", corps, Origin="http://exemple.com")[0] == 403
    assert page.demander("POST", "/api/choisir", corps, Origin="null")[0] == 403
    assert page.demander("POST", "/api/choisir", corps, Content_Type="text/plain")[0] == 415
    assert page.demander("POST", "/api/choisir", {**corps, "plan": "../s1"})[0] == 400
    assert page.demander("POST", "/api/choisir", [1])[0] == 400
    assert ia.lire_choix(page.m.ia)["prises"]["s1"]["provisoire"] is True


def test_plan_from_un_plan_fixe(monde):
    m = monde
    s = copy.deepcopy(m.tl["shots"])
    m.tl["shots"][2]["gen"]["from"] = "s4"                        # l'ordre n'est pas vérifié ici : c'est le rôle du schéma
    assert _lancer(m, auto=True, takes=1) == 0
    assert len(list((m.ia / "s3").glob("depart_*.png"))) == 1 and s[2]["gen"]["from"] == "s1"


def test_raison_du_choix_gardee(tmp_path):
    """La raison d'un choix provisoire reste dans choix.json ; un choix sans raison n'écrit pas de champ vide."""
    ia.choisir(tmp_path, "s1", "prises", "a", provisoire=True, raison="bouche plus vive")
    ia.choisir(tmp_path, "s2", "prises", "b")
    ch = ia.lire_choix(tmp_path)["prises"]
    assert ch["s1"]["raison"] == "bouche plus vive" and ch["s1"]["provisoire"] and "raison" not in ch["s2"]


# --- disque presque plein ---------------------------------------------------------------------------------------
def _disque(monkeypatch, valeurs):
    """Espace libre à chaque contrôle ; la dernière valeur dure."""
    reste = list(valeurs)
    monkeypatch.setattr(ia, "espace_libre", lambda d: reste.pop(0) if len(reste) > 1 else reste[0])


def _prises_prevues(m, takes):
    """Images déjà faites : il ne reste que des prises à calculer."""
    assert _lancer(m, stills=True, auto=True) == 0
    m.faux.recus.clear(), m.faux.demarrages.clear(), m.faux.arrets.clear()
    return {"auto": True, "takes": takes}


def test_disque_plein_avant_un_travail_ne_demarre_rien(monde, monkeypatch, capsys):
    m = monde
    _disque(monkeypatch, [7.9])
    with pytest.raises(ia.DisquePlein, match="7.9 Go libres, il en faut 17"):
        _lancer(m, stills=True)
    assert not m.faux.recus and not m.faux.demarrages and not os.environ.get(gpu.TENU)
    assert issubclass(ia.DisquePlein, RuntimeError) and not issubclass(ia.DisquePlein, film.Decision)      # donc code 1


def test_disque_plein_rend_le_code_1(monkeypatch, capsys):
    def plein():
        raise ia.DisquePlein("disque presque plein")
    monkeypatch.setattr(film, "_main", plein)
    assert film.main() == 1 and "disque presque plein" in capsys.readouterr().out


def test_disque_bas_pendant_un_clip_puis_place_revenue(monde, monkeypatch, capsys):
    """Le clip est coupé, ComfyUI arrêté, puis le même clip est refait. Même avec un seul essai permis : ce n'est pas un échec."""
    m = monde
    k = _prises_prevues(m, 1)
    monkeypatch.setattr(ia, "ESSAIS", 1)
    vrai, n = comfy.wait, []

    def wait(ident, **kw):
        n.append(ident)
        if len(n) == 1:
            raise comfy.DelaiDepasse("tranche finie, calcul en cours")
        return vrai(ident, **kw)
    monkeypatch.setattr(comfy, "wait", wait)
    _disque(monkeypatch, [50, 50, 7, 14, 30])                    # avant, départ, pendant (coupe), pas encore assez, revenu
    assert _lancer(m, **k) == 0
    sortie = capsys.readouterr().out
    assert len(m.faux.recus) == 3 + 1 and "/interrupt" in m.faux.autres
    assert len(m.faux.demarrages) == len(m.faux.arrets) == 2
    assert "raté" not in sortie and "reprise" in sortie and "au plus bas : 7.0 Go" in sortie


def test_disque_reste_plein_arrete_tout_et_relancer_reprend(monde, monkeypatch, capsys):
    m = monde
    k = _prises_prevues(m, 1)
    _disque(monkeypatch, [50, 50, 7])                            # le premier clip passe, plus rien ensuite
    with pytest.raises(ia.DisquePlein, match="relancer la même commande"):
        _lancer(m, **k)
    assert len(m.faux.recus) == 1 and len(m.faux.arrets) == 1    # aucun autre plan tenté, ComfyUI arrêté
    assert "abandonné" not in capsys.readouterr().out and not os.environ.get(gpu.TENU)
    _disque(monkeypatch, [50])
    assert _lancer(m, **k) == 0
    assert len(m.faux.recus) == 3                                # le premier clip n'est pas refait


def test_deux_arrets_de_suite_sur_le_meme_clip(monde, monkeypatch):
    m = monde
    k = _prises_prevues(m, 1)

    def wait(ident, **kw):
        raise comfy.DelaiDepasse("tranche finie")
    monkeypatch.setattr(comfy, "wait", wait)
    _disque(monkeypatch, [50, 50, 7, 50, 50, 50, 7])                   # coupé, revenu, recoupé
    with pytest.raises(ia.DisquePlein, match="2 arrêts sans pouvoir finir"):
        _lancer(m, **k)
    assert len(m.faux.recus) == 2 and len(m.faux.arrets) == 2


@pytest.mark.parametrize("tous,demarrages", [(4, 2), (0, 1), (2, 3)])
def test_comfy_redemarre_toutes_les_n_prises(monde, tous, demarrages):
    m = monde
    k = _prises_prevues(m, 2)                                    # 6 prises
    f = m.assets / "profils.yaml"
    d = yaml.safe_load(f.read_text(encoding="utf-8"))
    d["profils"]["p6"]["disque"] = {"redemarrer_prises": tous}
    f.write_text(yaml.safe_dump(d), encoding="utf-8")
    assert _lancer(m, **k) == 0
    assert len(m.faux.recus) == 6 and len(m.faux.demarrages) == len(m.faux.arrets) == demarrages


def test_place_au_depart_exigee_pour_une_prise_seulement(monde, monkeypatch):
    m = monde
    _disque(monkeypatch, [15.9])
    assert _lancer(m, stills=True, auto=True) == 0              # les images fixes n'en ont pas besoin
    m.faux.demarrages.clear()
    n = len(m.faux.recus)
    with pytest.raises(ia.DisquePlein, match="15.9 Go libres, il en faut 16 au départ"):
        _lancer(m, auto=True, takes=1)
    assert len(m.faux.recus) == n and not m.faux.demarrages and not os.environ.get(gpu.TENU)


def test_comfy_deja_lance_le_seuil_de_calcul_suffit(monde, monkeypatch):
    """Le fichier d'échange a déjà grossi : 11,7 Go au milieu d'une série est normal."""
    m = monde
    k = _prises_prevues(m, 1)
    _disque(monkeypatch, [19, 19, 11.7])
    assert _lancer(m, **k) == 0
    assert len(m.faux.recus) == 3 and len(m.faux.demarrages) == 1


def test_place_au_depart_verifiee_apres_un_redemarrage(monde, monkeypatch):
    m = monde
    k = _prises_prevues(m, 2)
    monkeypatch.setattr(ia, "espace_libre", lambda d: 12.0 if len(m.faux.recus) >= 4 else 19.0)
    with pytest.raises(ia.DisquePlein, match="au départ"):
        _lancer(m, **k)
    assert len(m.faux.recus) == 4 and len(m.faux.demarrages) == 1 and len(m.faux.arrets) == 1


def test_comfy_d_un_autre_n_est_pas_redemarre(monde, monkeypatch):
    m = monde
    k = _prises_prevues(m, 2)
    monkeypatch.setattr(ia, "demarrer_comfy", lambda: m.faux.demarrages.append(1) and False)
    assert _lancer(m, **k) == 0
    assert len(m.faux.demarrages) == 1 and not m.faux.arrets and "/free" in m.faux.autres


def test_delai_total_garde_malgre_les_tranches(monde, monkeypatch):
    """Un calcul qui ne finit jamais est toujours abandonné au bout de DELAI."""
    monkeypatch.setattr(ia, "DELAI", .05)
    monkeypatch.setattr(ia, "CONTROLE", .01)
    monkeypatch.setattr(comfy, "_json", lambda chemin, *a, **k: {"queue_running": [[0, "x"]], "queue_pending": []} if chemin == "/queue" else {})
    with pytest.raises(comfy.DelaiDepasse, match="pas fini"):
        ia.Atelier("essai", 0)._attendre("x", monde.d)


def test_reglages_disque_du_depot_et_refus():
    p = ia.Profil("p6")
    assert p.disque == {"depart_go": 16, "min_go": 8, "reprise_go": 17, "redemarrer_prises": 4} == ia.Profil("p6_mini").disque
    for faux in ({"mini": 3}, {"min_go": 16.5}, {"depart_go": 18}):
        p.brut = {"disque": faux}
        with pytest.raises(ia.IaErreur, match="disque"):
            p.disque
    assert 0 < ia.espace_libre(ROOT) < 1e6
