"""Style 2D : option à côté de la 3D, jamais à sa place."""
import json
import sys

import pytest

from vidpipe import dessin, film, jeu
from vidpipe.catalog import ROOT, load_catalog
from vidpipe.run import load_script
from test_film import _build

CAT = load_catalog()


@pytest.fixture(scope="module")
def tl(tmp_path_factory):
    script, errors = load_script(ROOT / "scripts" / "affaire_fraise_v2.yaml", CAT)
    assert errors == []
    return _build(tmp_path_factory.mktemp("v2"), script)


def _run(monkeypatch, tmp_path, tl, script, *args):
    """Lance la commande sans voix ni rendu ; renvoie (code, appels 2D, appels Blender)."""
    two, three = [], []
    (tmp_path / "out").mkdir()
    monkeypatch.setattr(film, "build_timeline", lambda *a, **k: tl)
    monkeypatch.setattr("vidpipe.mix.mix_audio", lambda *a: None)
    monkeypatch.setattr(film, "contact_sheet", lambda *a, **k: None)
    monkeypatch.setattr(dessin, "rendre", lambda t, out, frames, **k: two.append(out.name))
    monkeypatch.setattr(film, "blender", lambda *a, **k: three.append(a[3].name))
    monkeypatch.setattr(sys, "argv", ["film", str(ROOT / "scripts" / script), *args])
    root = film.ROOT
    monkeypatch.setattr(film, "ROOT", type("R", (type(root),), {"__truediv__": lambda s, x: tmp_path / "out" if x == "out" else root / x})(root))
    return film.main(), two, three


def test_3d_stays_the_default(monkeypatch, tmp_path, tl):
    t = json.loads(json.dumps(tl))
    for s in t["shots"]:
        s["props"] = []
    assert _run(monkeypatch, tmp_path, t, "affaire_fraise.yaml", "--stills") == (0, [], ["controle"])


def test_script_style_then_flag(monkeypatch, tmp_path, tl):
    assert _run(monkeypatch, tmp_path, tl, "affaire_fraise_v2.yaml", "--stills") == (0, ["controle_2d"], [])


def test_flag_wins_and_2d_only_objects_are_explained(monkeypatch, tmp_path, tl, capsys):
    code, two, three = _run(monkeypatch, tmp_path, tl, "affaire_fraise_v2.yaml", "--stills", "--style", "3d")
    assert (code, two, three) == (2, [], []) and "avocat, fleur" in capsys.readouterr().out


def test_live_opens_the_2d_window(monkeypatch, tmp_path, tl):
    vu = []
    monkeypatch.setattr("vidpipe.direct.ouvrir", lambda: vu.append("fenêtre"))
    monkeypatch.setattr("vidpipe.direct.dire", lambda e, **k: vu.append(sorted(k)))
    assert _run(monkeypatch, tmp_path, tl, "affaire_fraise_v2.yaml", "--stills", "--live")[0] == 0 and vu == ["fenêtre", ["detail", "image"]]


def test_2d_only_universe_is_refused_in_3d(monkeypatch, tmp_path, tl, capsys):
    code, two, three = _run(monkeypatch, tmp_path, tl, "une_derniere.yaml", "--stills", "--style", "3d")
    assert (code, two, three) == (2, [], []) and "cerveau, chambre, reveil, telephone" in capsys.readouterr().out


def test_frames_are_shared_out_without_loss(monkeypatch, tmp_path, tl):
    """Le partage entrelacé entre processus dessine chaque image une fois et une seule."""
    vu = []

    class Faux:
        def __init__(s, *a, **k): pass
        def __enter__(s): return s
        def __exit__(s, *a): pass
        def map(s, f, outs, lots): vu.extend(x for l in lots for x in l); return [len(l) for l in lots]
    monkeypatch.setattr(dessin, "ProcessPoolExecutor", Faux)
    dessin.rendre(tl, tmp_path, range(1, 1628), workers=8)
    assert sorted(vu) == list(range(1, 1628))


def test_missing_drawing_is_named(tl):
    assert dessin.manquants(tl) == []
    t = json.loads(json.dumps(tl))
    t["cast"][0]["character"], t["shots"][0]["set"] = "ellie", "foret_jour"
    t["shots"][0]["props"] = [{"id": "papillon", "mode": "insert"}, {"id": "fleur", "mode": "float"}]
    assert dessin.manquants(t) == ["décor foret_jour", "objet fleur (mode float)", "objet papillon", "personnage ellie"]


def test_2d_never_touches_3d_frames(tmp_path, tl):
    (tmp_path / "frames").mkdir()
    (tmp_path / "frames" / "00001.jpg").write_bytes(b"3d")
    now = film.fingerprint_2d(tl)
    d = film.prepare_frames(tmp_path, now, False, film.frames_name("2d"))
    (d / "00001.jpg").write_bytes(b"2d")
    film.prepare_frames(tmp_path, now, True, film.frames_name("2d"))
    assert (tmp_path / "frames" / "00001.jpg").read_bytes() == b"3d" and list(tmp_path.glob("frames_2d_ancien_*/00001.jpg")) and not list(tmp_path.glob("frames_ancien_*"))


def test_same_image_twice_and_out_of_order(tl):
    s = tl["shots"][3]
    f = s["start_frame"] + 9
    a = dessin.image(dessin.Film(tl), f).tobytes()
    film2 = dessin.Film(tl)
    dessin.image(film2, s["start_frame"])
    assert dessin.image(film2, f).tobytes() == a


def test_every_shot_and_cutaway_draws(tl):
    fl = dessin.Film(tl)
    for s in tl["shots"]:
        for f in {s["start_frame"], s["end_frame"], *(p["start_frame"] for p in s.get("props") or [])}:
            assert dessin.image(fl, f).width() == 1080


def test_mouth_shuts_on_p_b_m():
    t = {"video_id": "x", "fps": 24, "total_frames": 48, "cast": [{"id": "f", "character": "suspecte_fraise"}],
         "shots": [{"start_frame": 1, "end_frame": 48, "present": ["f"], "react": {}}],
         "lines": [{"actor": "f", "start_frame": 1, "end_frame": 48, "emotion": "neutral", "look": "camera", "gesture": None, "emphasis": [], "words": [],
                    "mouth_cues": [{"start": 0, "end": .8, "value": "D"}, {"start": .8, "end": .86, "value": "A"}, {"start": .86, "end": 2, "value": "D"}]}]}
    op = [p["op"] for f, p in sorted(jeu.jouer(t)["f"].items())]
    assert max(op) > .9 and min(op[6:14]) < .06


SERIE = ["baillement", "chanson", "sursaut", "moustique", "honte"]


@pytest.mark.parametrize("name", SERIE)
def test_series_episode_is_fully_drawn(name):
    """Chaque épisode est valide, et tout ce qu'il demande a un dessin et une place."""
    script, errors = load_script(ROOT / "scripts" / f"{name}.yaml", CAT)
    assert errors == [] and script.meta.style == "2d"
    assert {c.character for c in script.cast} <= set(dessin.PERSONNAGES) & set(jeu.GEO) & set(dessin.VISAGE)
    assert {p.id for s in script.shots for p in s.props} <= set(dessin.OBJETS)


def test_every_2d_only_prop_draws_from_start_to_end():
    import skia
    for k, v in CAT["props"].items():
        if not v.get("file"):
            for u in (0., .5, 1.):
                dessin.OBJETS[k](skia.Surface(108, 192).getCanvas(), u, u * 2)
