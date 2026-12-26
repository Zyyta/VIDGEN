"""Non-régression : bugs réellement rencontrés et fonctions que le rendu ignorait en silence."""
import re
from pathlib import Path
from typing import get_args

from PIL import Image

from vidpipe import words
from vidpipe.assemble import transition_filters
from vidpipe.blender_runner import purge_broken_frames
from vidpipe.catalog import ROOT, load_catalog
from vidpipe.run import credits_text
from vidpipe.schema import Emotion


def _rec(text):
    return [{"word": w, "start": 0.0, "end": 0.1} for w in text.split()]


def test_quality_rejects_babble_and_accepts_homophones():
    say = "Et en plus, leur sang est bleu !"
    assert words.match_quality(_rec("un... un... une... un..."), say) < 0.5
    assert words.match_quality(_rec("Et en plus leur sang est bleu"), say) > 0.95
    assert words.match_quality(_rec("de cœur envoie le sang"), "Deux cœurs envoient le sang") > 0.8
    assert words.match_quality(_rec("en 225 jours"), "en deux cent vingt-cinq jours") > 0.95


def test_quality_is_measured_without_prompt(tmp_path, monkeypatch):
    """Souffler le texte à Whisper lui faisait valider du babillage (score 1,00 à tort)."""
    import numpy as np
    import soundfile as sf
    wav = tmp_path / "a.wav"
    sf.write(wav, np.zeros(22050, dtype="float32"), 22050)
    monkeypatch.setattr(words, "transcribe_words",
                        lambda w, prompt=None, model_name=None, language="fr": _rec(prompt or "un un une un"))
    words.word_times(wav, "Leur sang est bleu", "Leur sang est bleu")
    assert words.LAST_STATS["match"] < 0.5


def test_interrupted_frames_are_purged(tmp_path):
    good = tmp_path / "0001.png"
    Image.new("RGB", (64, 64), "red").save(good)
    (tmp_path / "0002.png").write_bytes(b"")                                # placeholder de Blender
    (tmp_path / "0003.png").write_bytes(good.read_bytes()[:-20] + b"x" * 5)  # écriture coupée
    assert purge_broken_frames(tmp_path) == 2
    assert [p.name for p in tmp_path.glob("*.png")] == ["0001.png"]


def test_transitions_produce_filters():
    shots = [{"start_frame": 1, "transition": "fade"}, {"start_frame": 31, "transition": "cut"},
             {"start_frame": 61, "transition": "whip"}, {"start_frame": 91, "transition": "fade"}]
    f = transition_filters({"fps": 30, "shots": shots})
    assert [x.split("=")[0] for x in f] == ["gblur", "fade", "fade"]   # rien sur le premier plan


def test_every_emotion_has_an_eye_cell():
    src = (ROOT / "blender" / "build_scene.py").read_text(encoding="utf-8")
    cells = set(re.findall(r'"(\w+)": \d', src[src.index("EYE_CELLS"):src.index("EYES_N")]))
    # scared, sly et evil n'existent que dans le moteur « film » (visages 3D)
    assert set(get_args(Emotion)) - {"neutral", "scared", "sly", "evil"} <= cells


def test_catalog_files_exist_and_voices_are_credited():
    cat = load_catalog()
    files = [v["model"] for v in cat["voices"].values() if "model" in v] + [m["file"] for m in cat["music"].values()]
    files += list(cat["sfx"].values())
    assert [f for f in files if not Path(ROOT / f).exists()] == []
    tl = {"lines": [{"voice": v} for v in cat["voices"]], "music": None}
    assert credits_text(tl, cat).count("CC BY") >= 3


def test_captions_do_not_spill_into_next_shot():
    from vidpipe.subs_ass import build_ass
    tl = {"resolution": [1080, 1920], "shots": [{"id": "a", "start": 0, "end": 1.5}, {"id": "b", "start": 1.5, "end": 3}],
          "lines": [{"shot": "a", "start": 0.1, "words": [{"text": "gâteau !", "start": 0, "end": 1.2}]},
                    {"shot": "b", "start": 1.65, "words": [{"text": "Non ?", "start": 0, "end": 0.4}]}]}
    ends = [l.split(",")[2] for l in build_ass(tl).splitlines() if l.startswith("Dialogue")]
    assert ends[0] <= "0:00:01.50"


def test_word_before_a_pause_keeps_its_time():
    """« Raté. (pause) C'est un bout… » : whisper donnait 0,04 s à « Raté. » et étirait « C'est » sur la pause."""
    from vidpipe.words import silences, snap_to_silences
    w = [{"text": "Raté.", "start": 0.0, "end": .04}, {"text": "C'est", "start": .04, "end": 1.6}, {"text": "un", "start": 1.6, "end": 1.74}]
    got = snap_to_silences(w, [(.4, 1.26)])
    assert (got[0]["end"], got[1]["start"], got[2]) == (.4, 1.26, w[2]) and w[0]["end"] == .04
    good = [{"text": "Non.", "start": 0.0, "end": .42}, {"text": "Si", "start": 1.2, "end": 1.6}]
    assert snap_to_silences(good, [(.4, 1.26)]) == good
    import numpy as np
    x = np.concatenate([np.full(6400, .3), np.zeros(12800), np.full(8000, .3)]).astype("float32")
    assert silences(x) == [(.4, 1.2)]


def test_spoken_hours_match_their_short_form():
    """whisper écrit « 2h47 » quand la voix dit « deux heures quarante-sept » : ce n'est pas une erreur de voix."""
    from vidpipe.words import match_quality
    heard = [{"word": w} for w in "2h47 et on se lève à 7h.".split()]
    assert match_quality(heard, "Deux heures quarante-sept ! Et on se lève à sept heures !") > .95
