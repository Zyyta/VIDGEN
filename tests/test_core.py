"""Tests du cœur : schéma, validation contre le catalogue, normalisation, timeline."""
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import yaml

from vidpipe.catalog import ROOT, load_catalog
from vidpipe.normalize import to_spoken
from vidpipe.run import load_script
from vidpipe.schema import Script
from vidpipe.timeline import build_timeline, t2f

CAT = load_catalog()


def _base() -> dict:
    return yaml.safe_load((ROOT / "scripts" / "venus.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["proto.yaml", "venus.yaml"])
def test_example_scripts_are_valid(name):
    script, errors = load_script(ROOT / "scripts" / name, CAT)
    assert errors == [] and script is not None


@pytest.mark.parametrize("mutate, expected", [
    (lambda d: d["cast"][0].update(character="inconnu"), "personnage inconnu"),
    (lambda d: d["shots"][0]["actions"][0].update(anim="backflip"), "animation inconnue"),
    (lambda d: d["shots"][1]["actions"][0].update(at="line:5"), "hors limites"),
    (lambda d: d["shots"][0]["camera"].update(shot_type="drone"), "shot_type"),
    (lambda d: d["shots"][0].update(couleur="rouge"), "couleur"),
    (lambda d: d["shots"][0]["sfx"][0].update(id="explosion"), "effet sonore inconnu"),
    (lambda d: d["shots"][1]["lines"][0].update(emphasis=["absent"]), "emphasis"),
    (lambda d: d["shots"][0].update(lines=[]), "plan muet"),
])
def test_invalid_scripts_are_rejected(tmp_path, mutate, expected):
    d = _base()
    mutate(d)
    p = tmp_path / "bad.yaml"
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    script, errors = load_script(p, CAT)
    assert script is None
    assert any(expected in e for e in errors), errors


def test_normalize_numbers():
    assert to_spoken("en 225 jours") == "en deux cent vingt-cinq jours"
    assert to_spoken("3,5 %") == "trois virgule cinq pour cent"
    assert to_spoken("le 1er tour") == "le premier tour"


def _fake_synth(durations):
    it = iter(durations)

    def synth(text, voice, out_wav: Path):
        d = next(it)
        sf.write(out_wav, np.zeros(int(22050 * d), dtype=np.float32), 22050)
        return d
    return synth


def test_timeline_audio_drives_time(tmp_path):
    script = Script.model_validate(_base())
    n_lines = sum(len(s.lines) for s in script.shots)
    durs = [2.0 + 0.1 * i for i in range(n_lines)]
    tl = build_timeline(script, CAT, tmp_path / "v",
                        synthesize=_fake_synth(durs),
                        lipsync=lambda wav, out, text=None: [{"start": 0, "end": 0.1, "value": "X"}],
                        word_times=lambda wav, say, text: [], log=lambda m: None)
    fps = tl["fps"]
    # plans contigus, images sans trou ni chevauchement
    for a, b in zip(tl["shots"], tl["shots"][1:]):
        assert a["end"] == pytest.approx(b["start"])
        assert a["end_frame"] + 1 == b["start_frame"]
    assert tl["shots"][0]["start_frame"] == 1
    assert tl["total_frames"] == round(tl["duration"] * fps)
    # chaque réplique dure exactement son audio et tient dans son plan
    for L, d in zip(tl["lines"], durs):
        assert L["end"] - L["start"] == pytest.approx(d, abs=1e-3)
        shot = next(s for s in tl["shots"] if s["id"] == L["shot"])
        assert shot["start"] <= L["start"] and L["end"] <= shot["end"] + 1e-6
    # say généré depuis le texte affiché
    assert "deux cent vingt-cinq" in tl["lines"][1]["say"]
    # ancrage line:0 → début de la réplique
    s2 = tl["shots"][1]
    assert s2["actions"][0]["frame"] == t2f(tl["lines"][1]["start"], fps)
    # durée totale = somme répliques + marges
    assert tl["duration"] == pytest.approx(sum(durs) + 6 * 0.15 + 5 * 0.25 + 0.6, abs=6 / fps)


def test_timeline_cache_reuses_audio(tmp_path):
    script = Script.model_validate(_base())
    n = sum(len(s.lines) for s in script.shots)
    kw = dict(lipsync=lambda *a, **k: [], word_times=lambda *a: [], log=lambda m: None)
    build_timeline(script, CAT, tmp_path / "v", synthesize=_fake_synth([1.0] * n), **kw)

    def boom(*a):
        raise AssertionError("ne devrait pas resynthétiser")
    tl = build_timeline(script, CAT, tmp_path / "v", synthesize=boom, **kw)
    assert len(tl["lines"]) == n


def test_tts_quality_control_retries_then_fallback(tmp_path):
    """Une synthèse qui « babille » (trop longue) est refaite, puis remplacée par la voix de secours."""
    from vidpipe.timeline import _synth_with_qa, max_plausible_duration
    say = "Tu es sérieux ?"
    calls = []

    def synth(text, voice, out_wav):
        calls.append(voice["model"])
        d = 0.9 if voice["model"] == "siwis" else max_plausible_duration(say) + 3  # mls babille toujours
        sf.write(out_wav, np.zeros(int(22050 * d), dtype=np.float32), 22050)

    voice = {"engine": "piper", "model": "mls", "fallback": {"model": "siwis"}}
    d, words, qa = _synth_with_qa(say, say, voice, {}, tmp_path / "a.wav", synth,
                                  lambda *a: [], lambda: None, lambda m: None)
    assert calls == ["mls"] * 3 + ["siwis"]
    assert qa["voice"] == "secours" and d == pytest.approx(0.9, abs=1e-3)
