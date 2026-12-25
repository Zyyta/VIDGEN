"""Vidéos en anglais : voix, prononciation, textes dessinés. Le français ne doit pas bouger."""
import copy

import pytest
import skia

from vidpipe import dessin, generate, tts, words
from vidpipe.catalog import ROOT, load_catalog, voix_pour
from vidpipe.normalize import to_spoken
from vidpipe.run import load_script
from vidpipe.schema import validate_against_catalog

CAT = load_catalog()


@pytest.mark.parametrize("text, spoken", [
    ("40 videos", "forty videos"), ("2:47!", "two forty-seven!"), ("At 7:00", "At seven o'clock"), ("At 7:00 AM", "At seven AM"), ("3:05", "three oh five"),
    ("1,000 people", "one thousand people"), ("3.5 km", "three point five kilometers"), ("The 2nd", "The second"), ("70%", "seventy percent"),
    ("in 2014", "in twenty fourteen"), ("$5", "five dollars"), ("I don't know", "I don't know")])
def test_english_pronunciation(text, spoken):
    assert to_spoken(text, "en") == spoken
    assert to_spoken(spoken, "en") == spoken


def test_french_pronunciation_is_unchanged():
    assert to_spoken("3,5 km et 70 % le 1er") == "trois virgule cinq kilomètres et soixante-dix pour cent le premier"


def test_whisper_check_reads_numbers_in_english():
    heard = [{"word": w} for w in "2:47 and we get up at 7".split()]
    assert words.match_quality(heard, "two forty-seven and we get up at seven", "en") == 1.0
    assert words.match_quality([{"word": "247!"}], "two forty-seven!", "en") == 1.0          # whisper oublie les deux-points
    assert words.match_quality([{"word": "300 people"}], "three hundred people", "en") == 1.0


def test_an_english_script_never_gets_a_french_voice():
    assert voix_pour(CAT, "voix_rex") == {"engine": "qwen", "ref": "rex"}
    v = voix_pour(CAT, "voix_rex", "en")
    assert (v["ref"], v["language"]) == ("rex_en", "English")
    with pytest.raises(ValueError, match="n'existe pas"):
        voix_pour(CAT, "voix_bob", "en")
    script, errors = load_script(ROOT / "scripts" / "une_derniere_en.yaml", CAT)
    assert errors == [] and script.meta.language == "en"
    bad = copy.deepcopy(script)
    bad.cast[0].voice = "voix_bob"
    assert any("n'existe pas" in e for e in validate_against_catalog(bad, CAT))


def test_the_request_to_qwen_names_the_language():
    assert tts._qwen_request("Bonjour", {**voix_pour(CAT, "voix_rex"), "emotion": "happy"}, 0)["language"] == "French"
    r = tts._qwen_request("Hello", {**voix_pour(CAT, "voix_rex", "en"), "emotion": "happy"}, 0)
    assert r["language"] == "English" and r["ref"].endswith("rex_en_happy.wav") and r["ref_text"].startswith("Ha, ha! Oh")


def test_every_french_voice_has_its_english_twin():
    refs = ROOT / "assets/voices/qwen"
    for f in refs.glob("*.wav"):
        ref, emo = f.stem.rsplit("_", 1)
        if not ref.endswith("_en"):
            assert (refs / f"{ref}_en_{emo}.wav").exists(), f.stem


def test_every_drawn_text_is_translated():
    """Dessine chaque objet, personnage et décor en anglais, à plusieurs instants : aucun texte ne doit rester en français."""
    from vidpipe import dessin_serie
    dessin.SANS_TRADUCTION.clear()
    dessin.LANGUE[0] = "en"
    try:
        for nom, f in dessin.OBJETS.items():
            for u in (.02, .15, .3, .45, .6, .75, .9, 1.):
                f(skia.Surface(108, 192).getCanvas(), u, u * 3)
        for f, _ in dessin.PERSONNAGES.values():
            f(skia.Surface(108, 192).getCanvas(), dessin_serie.pose())
        for fond, avant in dessin.DECORS.values():
            fond(skia.Surface(108, 192).getCanvas(), {}, 0.)
            avant()
        assert dessin.SANS_TRADUCTION == set()
        assert dessin.traduire("7 SUR 10") == "7 OUT OF 10"
    finally:
        dessin.LANGUE[0] = "fr"
    assert dessin.traduire("7 SUR 10") == "7 SUR 10"


def test_the_generator_can_ask_for_english():
    en, fr = (generate.build_prompt("sleep", 67, CAT, lang=x) for x in ("en", "fr"))
    assert "language: en" in en and "en anglais" in en and "{langue}" not in en + fr
    assert "verticales courtes (TikTok, YouTube Shorts) en français" in fr
