"""Format « ia » (cinématiques) : schéma, minutage, sous-titres, ménage, publication, générateur. Sans GPU ni ComfyUI."""
import copy
import json
import os
import re
import subprocess
import sys

import numpy as np
import pytest
import soundfile as sf
import yaml
from PIL import Image

from vidpipe import generate as G
from vidpipe import menage, subs_ass, timeline, tts
from vidpipe.catalog import ROOT, load_catalog
from vidpipe.run import load_script
from vidpipe.schema import Script

sys.path.insert(0, str(ROOT / "tools"))
import check_env  # noqa: E402
import miniature as M  # noqa: E402
import publier as P  # noqa: E402

CAT = load_catalog()
for _v in ("marlo", "iris", "quill"):              # voix d'essai : ces tests ne dépendent pas des extraits enregistrés
    CAT["voices"][_v] = {"engine": "qwen", "ref": "rex"}
ADDITION = yaml.safe_load((ROOT / "scripts" / "addition.yaml").read_text(encoding="utf-8"))


def charger(tmp_path, d):
    p = tmp_path / "x.yaml"
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    return load_script(p, CAT)


def construire(tmp_path, d, monkeypatch, duree=1.2):
    monkeypatch.setattr(tts, "prefetch_qwen", lambda lot: None)
    synth = lambda t, v, o: sf.write(o, np.zeros(int(16000 * duree), dtype="float32"), 16000)
    return timeline.build_timeline(Script.model_validate(d), CAT, tmp_path / "v", synthesize=synth, lipsync=lambda *a: [],
                                   word_times=lambda *a: [], log=lambda m: None)


# --- schéma et catalogue ------------------------------------------------------------------------------------

def test_addition_is_valid(tmp_path):
    script, err = charger(tmp_path, ADDITION)
    assert err == [] and len(script.shots) == 10 and script.meta.style == "ia"


def plan(d, i): return d["shots"][i]
def g(d, i): return d["shots"][i]["gen"]


@pytest.mark.parametrize("change, attendu", [
    (lambda d: plan(d, 0).pop("gen"), "'gen' est obligatoire"),
    (lambda d: g(d, 0).update(refs=["bob"]), "gen.refs inconnu 'bob'"),
    (lambda d: g(d, 0).update(refs=["marlo", "iris", "quill"]), "gen.refs"),
    (lambda d: g(d, 0).update(plate="toit"), "gen.plate 'toit' absent"),
    (lambda d: g(d, 2).update({"from": "s09"}), "doit être un plan précédent"),
    (lambda d: g(d, 2).update({"from": "s03"}), "doit être un plan précédent"),
    (lambda d: g(d, 2).update({"from": "zzz"}), "doit être un plan précédent"),
    (lambda d: g(d, 4).update(mode="talk"), "exactement une réplique (0 ici)"),
    (lambda d: plan(d, 1)["lines"].append(dict(plan(d, 1)["lines"][0])), "exactement une réplique (2 ici)"),
    (lambda d: g(d, 0).update(mode="dance"), "gen.mode"),
    (lambda d: g(d, 0).update(image=""), "gen.image"),
    (lambda d: g(d, 0).update(image="a" * 601), "gen.image"),
    (lambda d: g(d, 0).update(motion="a" * 201), "gen.motion"),
    (lambda d: g(d, 0).update(style="x"), "gen.style"),
    (lambda d: plan(d, 4).update(duration=4.9), "4.8 s au plus"),
    (lambda d: d["cast"].append({"id": "rex", "character": "rex"}), "ne pas mélanger les univers"),
    (lambda d: d.update(set="chambre"), "pas du même univers"),
    (lambda d: plan(d, 3).update(set="studio_pastel"), "pas du même univers"),
    (lambda d: d["meta"].update(style="2d"), "mettre `style: ia`"),
    (lambda d: d["meta"].pop("style"), "mettre `style: ia`"),
])
def test_each_rule_refuses(tmp_path, change, attendu):
    d = copy.deepcopy(ADDITION)
    change(d)
    script, err = charger(tmp_path, d)
    assert script is None and any(attendu in e for e in err), err


@pytest.mark.parametrize("nom, change, attendu", [
    ("venus", lambda d: d.update(set="restaurant"), "pas du même univers"),
    ("une_derniere", lambda d: d.update(set="restaurant"), "pas du même univers"),
    ("foret", lambda d: d.update(set="restaurant"), "pas du même univers"),
    ("venus", lambda d: (d["meta"].update(style="ia"), [s.update(gen={"image": "x"}) for s in d["shots"]]), "aucun personnage de cet univers"),
])
def test_other_universes_stay_out(tmp_path, nom, change, attendu):
    d = yaml.safe_load((ROOT / "scripts" / f"{nom}.yaml").read_text(encoding="utf-8"))
    change(d)
    assert any(attendu in e for e in charger(tmp_path, d)[1])


# --- timeline -----------------------------------------------------------------------------------------------

def test_timeline_carries_style_and_gen(tmp_path, monkeypatch):
    d = copy.deepcopy(ADDITION)
    g(d, 2).update({"from": "s01", "seed": 0})
    tl = construire(tmp_path, d, monkeypatch)
    assert tl["style"] == "ia" and tl["fps"] == 24 and tl["resolution"] == [1080, 1080]
    assert tl["shots"][2]["gen"] == {"mode": "talk", "image": g(d, 2)["image"], "motion": g(d, 2)["motion"], "refs": ["marlo"],
                                     "plate": "table", "from": "s01", "seed": 0}
    assert tl["shots"][0]["gen"]["from"] is None and tl["shots"][0]["gen"]["seed"] is None
    json.dumps(tl)


def test_timeline_of_other_styles_has_no_new_key(tmp_path, monkeypatch):
    """Une clé de plus changerait l'empreinte des rendus existants."""
    d = yaml.safe_load((ROOT / "scripts" / "une_derniere.yaml").read_text(encoding="utf-8"))
    for s in d["shots"]:
        s.pop("props", None)
        s["gen"] = {"image": "ignored"}
    tl = construire(tmp_path, d, monkeypatch)
    assert "style" not in tl and all("gen" not in s for s in tl["shots"])


def test_a_long_shot_is_a_scenario_error(tmp_path, monkeypatch):
    with pytest.raises(timeline.ScenarioError, match=r"s01 \(4\.8\d s\), s02"):
        construire(tmp_path, ADDITION, monkeypatch, duree=4.72)
    assert construire(tmp_path / "ok", {**ADDITION, "shots": ADDITION["shots"][:9]}, monkeypatch, duree=4.6)["total_frames"]


# --- sous-titres --------------------------------------------------------------------------------------------

def ass(lines, shots=(), res=(1080, 1080)):
    return subs_ass.build_ass({"resolution": list(res), "captions": {"style": "cutscene"}, "lines": lines, "shots": list(shots)})


def test_cutscene_subtitles_snapshot():
    t = ass([{"text": "Bring me the most expensive thing.", "start": .05, "end": 1.9, "shot": "a", "words": [], "emphasis": ["most"]},
             {"text": "He still has to wash the dishes, and I have owned this place {for} ten years.", "start": 2.0, "end": 5, "shot": "b"}],
            [{"id": "a", "start": 0, "end": 2.0}, {"id": "b", "start": 2.0, "end": 5.1}])
    assert [l for l in t.splitlines() if l.startswith(("Dialogue", "Style: cutscene"))] == [
        "Style: cutscene,Montserrat ExtraBold,65,&H0000F2FF,&H0000F2FF,&H00000000,&H96000000,0,0,0,0,100,100,0,0,1,5.4,0,5,0,0,0,1",
        r"Dialogue: 0,0:00:00.05,0:00:02.00,cutscene,,0,0,0,,{\an2\q2\pos(540,1034)}Bring me the most expensive thing.",
        r"Dialogue: 0,0:00:02.00,0:00:05.10,cutscene,,0,0,0,,{\an2\q2\pos(540,1034)}He still has to wash the dishes, and I\Nhave owned this place \{for\} ten years."]


def test_cutscene_lines_wrap_and_never_overlap():
    texte = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
    t = ass([{"text": texte, "start": 0, "end": 1}, {"text": "WWWWWWWWWWWWWWWWWW WWWWWWWWWWWWWWWWWWW", "start": 1.1, "end": 2}])
    a, b = [l for l in t.splitlines() if l.startswith("Dialogue")]
    lignes = a.split("}", 1)[1].split(r"\N")
    assert max(map(len, lignes)) <= 38 and " ".join(lignes) == texte
    assert a.split(",")[2] == b.split(",")[1]                                   # la première s'arrête quand la seconde commence
    assert int(re.search(r"\\fs(\d+)", b)[1]) < 65                             # trop large : la taille baisse au lieu de déborder


# --- ménage ------------------------------------------------------------------------------------------------

N = 12


def monter(d, suf):
    f = d / f"frames{suf}"
    f.mkdir()
    for i in range(1, N + 1):
        Image.new("RGB", (64, 64), (i * 9, 0, 0)).save(f / f"{i:05d}.jpg")
    mp4 = d / f"final{suf}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=s=64x64:r=24", "-f", "lavfi", "-i", "sine", "-frames:v", str(N),
                    "-t", str(N / 24), str(mp4)], check=True)


@pytest.fixture
def video(tmp_path):
    """Dossier « honte » (sa fiche existe) avec des rendus 2d et 3d finis et une version ia en cours."""
    d = tmp_path / "honte"
    (d / "ia" / "s01").mkdir(parents=True)
    (d / "ia" / "s01" / "cle.mp4").write_bytes(b"prise")
    (d / "ia" / "choix.json").write_text("{}")
    (d / "timeline.json").write_text(json.dumps({"total_frames": N, "lines": [], "shots": [{"id": "s01", "start_frame": 1, "end_frame": N}]}))
    for n in ("audio", "lipsync", "frames_ia", "frames_ia_ancien_20261226-120000", "controle_ia", "controle_2d", "controle"):
        (d / n).mkdir()
        (d / n / "x.bin").write_bytes(b"x")
    for n in ("mix.wav", "subs.ass", "choix.json", "controle_ia.jpg", "extrait_ia.mp4", "frames_ia.stamp", "credits.txt"):
        (d / n).write_bytes(b"x")
    monter(d, "")
    monter(d, "_2d")
    return d


GARDES = {"ia", "choix.json", "audio", "lipsync", "timeline.json", "mix.wav", "subs.ass", "frames_ia", "frames_ia_ancien_20261226-120000",
          "controle_ia", "controle_ia.jpg", "extrait_ia.mp4", "frames_ia.stamp", "credits.txt", "final.mp4", "final_2d.mp4"}


def noms(d): return {p.name for p in d.iterdir()}


@pytest.mark.parametrize("ordre", [("2d", "3d"), ("3d", "2d")])
@pytest.mark.parametrize("finie", [False, True])
def test_other_renders_never_touch_the_ia_version(video, ordre, finie):
    if finie:
        (video / "final_ia.mp4").write_bytes(b"x")
        (video / "miniature_ia.jpg").write_bytes(b"x")
    for style in ordre:
        menage.nettoyer(video, style)
    assert noms(video) - {"miniature.jpg", "miniature_2d.jpg"} == GARDES | ({"final_ia.mp4", "miniature_ia.jpg"} if finie else set())
    assert (video / "ia" / "s01" / "cle.mp4").exists() and (video / "ia" / "choix.json").exists()
    assert Image.open(video / "miniature_2d.jpg").size == (1080, 1080)          # composée avant que les images partent


def test_command_keeps_the_ia_version(video, capsys):
    menage.main(["--out", str(video.parent), "--supprimer"])
    assert GARDES <= noms(video) and "frames_2d" not in noms(video)


def test_other_style_in_progress_with_an_ia_version(video):
    (video / "final.mp4").unlink()
    avant = noms(video)
    menage.nettoyer(video, "2d")
    assert avant - noms(video) == {"frames_2d", "controle_2d"}


@pytest.mark.parametrize("style", ["ia", "inconnu"])
def test_cleaning_the_ia_style_does_nothing(video, style):
    (video / "frames").rename(video / "extrait")
    (video / "final.mp4").rename(video / "extrait.mp4")
    avant = noms(video)
    assert menage.nettoyer(video, style) == 0
    menage.effacer_extrait(video, style)
    assert noms(video) == avant


def test_voices_stay_before_the_first_ia_image(video):
    """Rendu 2d d'un scénario ia dont seules les voix sont prêtes : la timeline suffit à les protéger."""
    for p in list(video.iterdir()):
        if menage.IA.fullmatch(p.name):
            os.rename(p, video.parent / p.name)
    tl = json.loads((video / "timeline.json").read_text())
    (video / "timeline.json").write_text(json.dumps({**tl, "style": "ia"}))
    menage.nettoyer(video, "2d")
    menage.nettoyer(video, "3d")
    assert menage.COMMUNS <= noms(video)


def test_names_that_only_look_like_ia_are_not_protected():
    assert not any(menage.IA.fullmatch(n) for n in ("frames", "frames_2d", "controle_iad", "media", "timeline.json"))


# --- publication et miniature -------------------------------------------------------------------------------

def test_publication_of_the_ia_version(tmp_path):
    o = tmp_path / "out" / "a"
    (o / "ia" / "s01").mkdir(parents=True)
    (o / "ia" / "choix.json").write_text("{}")
    (o / "frames_ia").mkdir()
    Image.new("RGB", (1080, 1080), "blue").save(o / "frames_ia" / "00020.jpg")
    (o / "final.mp4").write_bytes(b"3d")
    (o / "final_ia.mp4").write_bytes(b"ia")
    (o / "credits.txt").write_text("Voix : Qwen\n", encoding="utf-8")
    (o / "timeline.json").write_text(json.dumps({"shots": [{"id": "s01", "start_frame": 20, "end_frame": 20}]}))
    (tmp_path / "scripts").mkdir()
    x = tmp_path / "x"
    assert any("version ia terminée sans" in a for a in P.publier(tmp_path, x)[1])
    fiche = {"ordre": 1, "publier": True, "style": "ia", "langue": "en", "titre": "The Bill", "description": "d", "hashtags": ["comedy"],
             "miniature": {"plan": "s01", "texte": "THE BILL"}}
    (tmp_path / "scripts" / "a.publication.yaml").write_text(yaml.safe_dump(fiche), encoding="utf-8")
    assert P.publier(tmp_path, x) == (["a"], [])                                 # une fiction n'a pas de sources
    assert (x / "1_a.mp4").read_bytes() == b"ia" and Image.open(x / "1_a_miniature.jpg").size == (1080, 1080)
    assert {p.name for p in x.iterdir()} == {"1_a.mp4", "1_a_miniature.jpg", "1_a_tiktok.txt", "1_a_youtube.txt"}
    for n in ("tiktok", "youtube"):
        t = (x / f"1_a_{n}.txt").read_text(encoding="utf-8")
        assert "images, mouvements et voix" in t and "source" not in t.lower()


# --- environnement ------------------------------------------------------------------------------------------

def test_check_env_lists_models(tmp_path, capsys):
    ia, modeles = tmp_path / "ia", tmp_path / "models"
    (ia / "workflows").mkdir(parents=True)
    assert check_env.verifier_modeles(ia, modeles) == 0                         # pas encore de profils.yaml : simple information
    (ia / "workflows" / "still.json").write_text(json.dumps({
        "1": {"_meta": {"title": "unet"}, "inputs": {"unet_name": "gros.gguf"}}, "2": {"_meta": {"title": "vae"}, "inputs": {"vae_name": "vae.safetensors"}}}))
    (ia / "profils.yaml").write_text(yaml.safe_dump({"profils": {"p6": {"largeur": 480, "still": {"unet": {"unet_name": "petit.gguf"}}}}}))
    (modeles / "vae").mkdir(parents=True)
    (modeles / "vae" / "vae.safetensors").write_bytes(b"x")
    (modeles / "petit.gguf.part").write_bytes(b"x")                             # téléchargement en cours : pas présent
    assert set(check_env.modeles_voulus(ia)) == {"petit.gguf", "vae.safetensors"}
    assert check_env.verifier_modeles(ia, modeles) == 1 and "petit.gguf" in capsys.readouterr().out
    (modeles / "petit.gguf").write_bytes(b"x")
    assert check_env.verifier_modeles(ia, modeles) == 0


def test_stopped_comfyui_is_not_an_error(monkeypatch, capsys):
    monkeypatch.setenv("VIDPIPE_COMFY_URL", "http://127.0.0.1:9")
    assert check_env.verifier_comfy() == 0 and "[!!]" not in capsys.readouterr().out


# --- générateur ---------------------------------------------------------------------------------------------

def test_cutscene_prompt():
    p = G.build_prompt("A job interview", 65, CAT, "cutscene")
    menu = p[p.index("## Catalogue"):p.index("## Schéma")]
    assert not re.search(r"\{(topic|duration|words|catalog|schema|example|lessons|recent|univers|langue)\}", p)
    assert "A job interview" in p and "marlo" in menu and "window" in menu and "commissariat" not in menu and "rex" not in menu
    assert "The Bill" in p and '"Gen"' in p
    autre = G.build_prompt("x", 65, CAT)
    assert "## Style IA" in G.lecons(True) and "## Style IA" not in G.lecons(False) and "## Style 2D" in G.lecons(False)
    assert '"Gen"' not in autre and '"gen"' not in autre and "cutscene" not in autre


def long_scenario():
    d = copy.deepcopy(ADDITION)
    d["shots"] = [{**copy.deepcopy(s), "id": f"{s['id']}_{k}"} for k in range(4) for s in ADDITION["shots"]]
    return d


def test_cutscene_rules(tmp_path):
    script, err = charger(tmp_path, long_scenario())
    assert err == [] and G.cutscene_errors(script, CAT) == []
    d = long_scenario()
    d["meta"].update(fps=30, resolution=[1080, 1920], language="fr")
    g(d, 1)["refs"] = []
    plan(d, 2)["lines"][0]["text"] = "this line has far too many words in it for such a very short shot"
    d["shots"] = d["shots"][:20]
    txt = " ".join(G.cutscene_errors(Script.model_validate(d), CAT))
    for mot in ("meta.fps", "meta.resolution", "meta.language", "20 plans", "gen.refs doit contenir 'iris'", "réplique de 15 mots", "durée estimée"):
        assert mot in txt


def test_silent_shots_count_for_their_duration_only():
    d = copy.deepcopy(ADDITION)
    d["shots"] = [plan(d, 4), plan(d, 5), plan(d, 8)]
    assert G.estimate_duration(Script.model_validate(d)) == pytest.approx(1.1 + 1.8 + 2.2)


def test_generator_writes_a_cutscene(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "load_catalog", lambda: CAT)
    monkeypatch.setattr(G, "ask_claude", lambda prompt, model=None: f"```yaml\n{yaml.safe_dump(long_scenario())}```")
    out = G.generate("x", out=tmp_path / "x.yaml", univers="cutscene")
    assert load_script(out, CAT)[0].meta.style == "ia"
