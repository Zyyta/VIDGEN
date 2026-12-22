"""Moteur film sans Blender : validation, objets, minutage, reprise des images, verrou."""
import copy
import subprocess
import sys

import numpy as np
import pytest
import soundfile as sf
import yaml

from vidpipe import blender_runner, film, run, timeline
from vidpipe.blender_runner import blender_lock
from vidpipe.catalog import ROOT, load_catalog
from vidpipe.run import load_script
from vidpipe.schema import Script, validate_against_catalog

CAT = load_catalog()
DATA = {
    "version": 1, "meta": {"title": "T", "fps": 24}, "set": "foret_jour",
    "cast": [{"id": "ellie", "character": "ellie", "mark": "left"}, {"id": "phil", "character": "phil", "mark": "right"}],
    "shots": [{"id": "a", "camera": {"shot_type": "medium", "target": "ellie"}, "duration": 4,
               "lines": [{"actor": "ellie", "text": "Non, la fraise te ment !"}, {"actor": "phil", "text": "L'été, oui."}]}],
}


def _script(**shot):
    d = copy.deepcopy(DATA)
    d["shots"][0].update(shot)
    return Script.model_validate(d)


def _build(tmp_path, script):
    def synth(text, voice, out):
        sf.write(out, np.zeros(24000, dtype="float32"), 24000)

    def words(wav, say, text):
        w = text.split()
        return [{"text": x, "start": i / len(w), "end": (i + 1) / len(w)} for i, x in enumerate(w)]
    import vidpipe.tts
    vidpipe.tts.prefetch_qwen, old = (lambda batch: None), vidpipe.tts.prefetch_qwen
    try:
        return timeline.build_timeline(script, CAT, tmp_path / "v", synthesize=synth, lipsync=lambda *a: [], word_times=words, log=lambda m: None)
    finally:
        vidpipe.tts.prefetch_qwen = old


@pytest.mark.parametrize("path", sorted((ROOT / "scripts").glob("*.yaml")), ids=lambda p: p.stem)
def test_all_scripts_validate(path):
    if path.name.endswith(".publication.yaml"):
        pytest.skip("fiche de publication")
    assert load_script(path, CAT)[1] == []


@pytest.mark.parametrize("change, word", [
    ({"lines": [{"actor": "ellie", "text": "a", "gesture": "danse"}]}, "geste inconnu"),
    ({"lines": [{"actor": "ellie", "text": "a", "look": "rex"}]}, "look inconnu"),
    ({"react": {"rex": "happy"}}, "react"),
    ({"props": [{"id": "licorne"}]}, "objet inconnu"),
    ({"set": "ferme"}, "moteur film"),
])
def test_bad_references_are_refused(change, word):
    errors = validate_against_catalog(_script(**change), CAT)
    assert len(errors) == 1 and word in errors[0]


def test_unknown_word_anchor_is_refused():
    with pytest.raises(ValueError, match="mot absent"):
        _script(props=[{"id": "fraise", "at": "word:kiwi"}])


def test_props_land_on_the_word(tmp_path):
    tl = _build(tmp_path, _script(props=[{"id": "fraise", "at": "word:FRAISÉ"}, {"id": "banane", "at": "word:ete", "duration": 6, "mode": "float"}]))
    shot = tl["shots"][0]
    a, b = shot["props"]
    assert a["start_frame"] == timeline.t2f(tl["lines"][0]["words"][2]["start"] + .15, 24) and a["mode"] == "insert"
    assert a["end_frame"] - a["start_frame"] + 1 in (31, 32)
    assert b["end_frame"] == shot["end_frame"] and b["spec"]["file"].endswith("banane.blend")
    assert "props" not in _build(tmp_path, _script())["shots"][0]


def test_overlapping_inserts_are_refused(tmp_path):
    with pytest.raises(timeline.ScenarioError, match="chevauchent"):
        _build(tmp_path, _script(props=[{"id": "fraise", "at": 0.5}, {"id": "banane", "at": 1}]))


def test_reference_voice_in_cache(tmp_path, monkeypatch):
    """Un ancien cache sans empreinte est accepté puis complété ; une référence remplacée fait rejouer la réplique."""
    import json
    _build(tmp_path, _script())
    meta = tmp_path / "v" / "audio" / "line_00.meta.json"
    old = json.loads(meta.read_text(encoding="utf-8"))
    ref = old.pop("ref")
    meta.write_text(json.dumps(old), encoding="utf-8")
    assert timeline._cached_line(meta, old["key"], {"engine": "qwen", "ref": "ellie"})
    assert json.loads(meta.read_text(encoding="utf-8"))["ref"] == ref
    monkeypatch.setattr(timeline, "_ref_stamp", lambda v: "autre")
    assert timeline._cached_line(meta, old["key"], {"engine": "qwen", "ref": "ellie"}) is None


@pytest.mark.parametrize("scores, kept, problems", [
    ([.97], .97, False), ([.85, .90, .82], .90, False), ([.5, .6, .4], .6, True), ([timeline.NO_CHECK] * 3, None, True), ([timeline.NO_CHECK, .96], .96, False)])
def test_voice_check_keeps_best_try(tmp_path, scores, kept, problems):
    it = iter(scores)
    _, _, qa = timeline._synth_with_qa("Bonjour", "Bonjour", {}, {}, tmp_path / "a.wav",
                                       lambda t, v, o: sf.write(o, np.zeros(2400), 24000), lambda *a: [], lambda: next(it), lambda m: None)
    assert qa["match"] == kept and bool(qa["problems"]) is problems and next(it, None) is None


# --- reprise ---
def _fp(tl):
    return film.fingerprint(tl, CAT, "3", "125")


def test_fingerprint_ignores_sound_and_subtitles(tmp_path):
    tl = _build(tmp_path, _script())
    ref = _fp(tl)
    t = copy.deepcopy(tl)
    t["title"] = "X"; t["music"] = {"id": "joyeux"}; t["captions"] = {}
    t["shots"][0]["sfx"] = [{"id": "pop"}]; t["shots"][0]["overlay"] = {"text": "x"}
    t["lines"][0]["text"] = "Non : la fraise te ment."; t["lines"][0]["qa"] = {}
    assert _fp(t) == ref
    for edit in (lambda x: x["shots"][0]["camera"].update(angle="low"), lambda x: x["lines"][0].update(emotion="sad"),
                 lambda x: x["lines"][0].update(start_frame=9), lambda x: x["cast"][0].update(mark="center")):
        t = copy.deepcopy(tl)
        edit(t)
        assert [k for k in ref if _fp(t)[k] != ref[k]] == ["scenario"]
    assert film.fingerprint(tl, CAT, "8", "125")["reglages"] != ref["reglages"]


def test_frames_are_never_deleted(tmp_path, capsys):
    now = {k: "1" for k in film.LABELS}
    frames = film.prepare_frames(tmp_path, now)
    (frames / "00001.jpg").write_bytes(b"x")
    assert film.prepare_frames(tmp_path, now) == frames and (frames / "00001.jpg").exists()
    with pytest.raises(film.Decision, match="un décor"):
        film.prepare_frames(tmp_path, {**now, "decor": "2"})
    (frames / film.STAMP).unlink()                          # images d'avant le nouveau contrôle
    (tmp_path / "frames.stamp").write_text("{}")
    with pytest.raises(film.Decision, match="--refaire"):
        film.prepare_frames(tmp_path, now)
    assert (frames / "00001.jpg").exists()
    film.prepare_frames(tmp_path, now, redo=True)
    old = [p for p in tmp_path.iterdir() if p.name.startswith("frames_ancien_")]
    assert len(old) == 1 and (old[0] / "00001.jpg").exists() and (old[0] / "frames.stamp").exists()
    assert not list(frames.glob("*.jpg"))


def test_old_engine_refuses_film_scripts(tmp_path, capsys):
    p = tmp_path / "x.yaml"
    p.write_text(yaml.safe_dump(DATA), encoding="utf-8")
    assert run.main([str(p), "--out", str(tmp_path / "out")]) == 1
    assert "vidpipe.film" in capsys.readouterr().err and not (tmp_path / "out").exists()


def test_old_engine_never_clears_film_frames(tmp_path):
    (tmp_path / "frames").mkdir()
    (tmp_path / "frames" / "00001.jpg").write_bytes(b"x")
    tl = tmp_path / "t.json"
    tl.write_text("{}")
    with pytest.raises(RuntimeError, match="rien n'a été effacé"):
        blender_runner._prepare_frames_dir(tl, tmp_path / "frames", False)
    assert (tmp_path / "frames" / "00001.jpg").exists()


# --- verrou ---
def test_lock_excludes_and_survives_a_crash(tmp_path, monkeypatch):
    lock = tmp_path / "l.lock"
    code = (f"import sys,os;sys.path.insert(0,{str(ROOT)!r})\nfrom vidpipe.blender_runner import blender_lock\n"
            f"with blender_lock({str(lock)!r}) as note:\n note(999999); print('pris',flush=True); sys.stdin.readline(); os._exit(1)")
    p = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "pris"
    with pytest.raises(RuntimeError, match="déjà en cours"):
        with blender_lock(lock):
            pass
    p.communicate("\n")                                     # mort brutale : le verrou n'est pas rendu proprement
    with blender_lock(lock) as note:
        note(4242)
        assert lock.read_bytes()[:4] == b"4242"
    lock.write_bytes(b"4242".ljust(20))
    monkeypatch.setattr(blender_runner, "_is_blender", lambda pid: pid == 4242)
    with pytest.raises(RuntimeError, match="PID 4242"):
        with blender_lock(lock):
            pass


def test_credits_mention_license_and_changes(tmp_path):
    tl = _build(tmp_path, _script(props=[{"id": "papillon"}]))
    txt = film.film_credits(tl, CAT)
    assert "Butterfly" in txt and "creativecommons.org/licenses/by/4.0/" in txt and "Personnages modifiés" in txt


# ---------------------------------------------------------------- univers « interrogatoire »
def _affaire(tmp_path):
    script, errors = load_script(ROOT / "scripts" / "affaire_fraise.yaml", CAT)
    assert errors == []
    return script, _build(tmp_path, script)


def test_enquete_and_forest_do_not_mix():
    d = copy.deepcopy(DATA)
    d["set"] = "commissariat"
    assert any("même univers" in e for e in validate_against_catalog(Script.model_validate(d), CAT))
    script, _ = load_script(ROOT / "scripts" / "affaire_fraise.yaml", CAT)
    script.set = "foret_jour"
    assert any("même univers" in e for e in validate_against_catalog(script, CAT))


def test_enquete_uses_its_own_renderer(tmp_path, monkeypatch):
    _, tl = _affaire(tmp_path)
    now = film.fingerprint(tl, CAT, "3", "125")
    monkeypatch.setattr(film, "RENDERER", tmp_path / "absent.py")          # l'autre moteur n'est même pas lu
    assert film.fingerprint(tl, CAT, "3", "125") == now
    tl["shots"][1]["camera"]["shot_type"] = "wide"
    assert film.fingerprint(tl, CAT, "3", "125")["scenario"] != now["scenario"]


def test_dossier_captions(tmp_path):
    from vidpipe.subs_ass import build_ass
    ass = build_ass(_affaire(tmp_path)[1])
    assert "AFFAIRE N° 200" in ass and "LA FRAISE TE MENT" in ass and "Special Elite" in ass
    stamps = [l for l in ass.splitlines() if l.startswith("Dialogue") and ",stamp," in l]
    assert len(stamps) == 8 and not any("m -" in l for l in stamps)        # 3 formes et 1 texte par tampon, sans coordonnée négative
