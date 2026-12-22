"""Équilibre du mixage : répliques au même niveau, musique et ambiance réglées par rapport à la voix."""
import numpy as np
import pytest
import soundfile as sf

from vidpipe import mix as M
from vidpipe.catalog import ROOT, load_catalog

SR = 48000


def noise(d, g, seed=0):
    return (np.random.default_rng(seed).standard_normal(int(d * SR)) * g).astype(np.float32)


def test_loudness_reference():
    """Sinus de 997 Hz à −20 dBFS crête : −23 LUFS en mono (EBU Tech 3341 : −20 en double mono)."""
    x = 0.1 * np.sin(2 * np.pi * 997 * np.arange(SR * 3) / SR)
    assert M.loudness(x, SR) == pytest.approx(-23.0, abs=0.1)
    assert M.loudness(np.stack([x, x], 1), SR) == pytest.approx(-20.0, abs=0.1)
    assert M.loudness(np.zeros(SR), SR) == -np.inf


@pytest.mark.parametrize("d", [0.2, 0.41, 3.0])
def test_lines_reach_target(d):
    for g in (0.03, 0.3):
        x = noise(d, g)
        assert M.loudness(x * M.voice_gain(x, SR, "neutral"), SR) == pytest.approx(M.VOICE_LUFS, abs=0.2)
    assert M.voice_gain(np.zeros(100, np.float32), SR, "neutral") == 1.0
    assert max(map(abs, M.EMOTION_LU.values())) <= 2


def _tl(tmp_path, volume_db=-20.0, sfx=()):
    sf.write(tmp_path / "a.wav", noise(3, .05), SR); sf.write(tmp_path / "b.wav", noise(3, .2, 1), SR)
    t = np.arange(4 * SR) / SR
    sf.write(tmp_path / "m.wav", .2 * np.sin(2 * np.pi * 440 * t) + .3 * np.sin(2 * np.pi * 40 * t), SR)
    sf.write(tmp_path / "amb.wav", np.stack([noise(2, .1, 2), noise(2, .1, 3)], 1), SR)
    p = lambda n: str(tmp_path / n)
    return {"duration": 12.0, "music": {"file": p("m.wav"), "volume_db": volume_db, "duck": True},
            "lines": [{"index": 0, "wav": p("a.wav"), "start": 0.5, "emotion": "neutral"}, {"index": 1, "wav": p("b.wav"), "start": 7.0, "emotion": "neutral"}],
            "shots": [{"start": 0, "end": 6, "set": "x", "sfx": list(sfx)}, {"start": 6, "end": 12, "set": "inconnu", "sfx": []}]}, {"x": p("amb.wav")}


def test_balance(tmp_path):
    tl, amb = _tl(tmp_path)
    s = M.build_stems(tl, SR, amb); at = lambda k, a, b: M.loudness(s[k][int(a * SR):int(b * SR)], SR)
    assert at("voice", .5, 3.5) == pytest.approx(at("voice", 7, 10), abs=.3)
    assert 18 <= at("voice", .5, 3.5) - at("music", 1.5, 3.3) <= 20
    assert 11.7 <= M.VOICE_LUFS - at("music", 5, 6.8) <= 14
    assert 22 < at("voice", .5, 3.5) - (at("ambiance", 1, 5) - 3.01) < 24
    assert not s["ambiance"][int(6.5 * SR):].any()                    # décor sans ambiance : rien
    assert M.build_mix(tl, SR, amb).shape == (12 * SR, 2)
    low = M.build_stems(_tl(tmp_path, -24)[0], SR, {})["music"]
    assert M.loudness(low, SR) - M.loudness(s["music"], SR) == pytest.approx(-2, abs=.1)


def test_scratch_stops_music_until_next_shot(tmp_path):
    tl, _ = _tl(tmp_path, sfx=[{"id": "scratch", "time": 4.0}])
    m = M.build_stems(tl, SR, {})["music"]
    assert not m[int(4.0 * SR):int(6.0 * SR)].any() and m[int(3 * SR):int(3.9 * SR)].any() and m[int(6.1 * SR):int(6.9 * SR)].any()


def test_catalog_ambiances_loop_without_a_click():
    amb = load_catalog()["ambiance"]
    assert set(amb) == {"foret_jour", "foret_nuit", "foret_feu", "foret_aube", "foret_soir"}
    for f in amb.values():
        x = M.load_mono(ROOT / f, SR, 2)
        step = np.abs(np.diff(x, axis=0))
        assert np.abs(x[0] - x[-1]).max() <= step.max()
