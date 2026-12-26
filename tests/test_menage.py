"""Ménage : ne supprime les images que si la vidéo finale les remplace vraiment."""
import json
import os
import subprocess
import sys

import pytest
from PIL import Image

from vidpipe import film, menage
from vidpipe.catalog import ROOT

N = 24


@pytest.fixture
def video(tmp_path):
    """Dossier « honte » (sa fiche de publication existe) avec un rendu complet dans chaque style."""
    d = tmp_path / "honte"
    d.mkdir()
    (d / "timeline.json").write_text(json.dumps({"total_frames": N, "lines": [], "shots": [{"id": "s01", "start_frame": 1, "end_frame": N}]}))
    for n in ("audio", "lipsync", "controle_2d"):
        (d / n).mkdir()
        (d / n / "x.bin").write_bytes(b"x")
    for n in ("mix.wav", "subs.ass", "credits.txt", "miniature_2d.jpg"):
        (d / n).write_bytes(b"x")
    for suf in ("", "_2d"):
        for nom in (f"frames{suf}", f"frames{suf}_ancien_20261222-180955"):
            (d / nom).mkdir()
            for i in range(1, N + 1):
                Image.new("RGB", (64, 112), (i * 9, 0, 0)).save(d / nom / f"{i:05d}.jpg")
        monter(d, suf)
    return d


def monter(d, suf, n=N, son=True):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=s=64x112:r=24", *(["-f", "lavfi", "-i", "sine"] if son else []),
                    "-frames:v", str(n), "-t", str(n / 24), str(d / f"final{suf}.mp4")], check=True)


def noms(d):
    return {p.name for p in d.iterdir()}


def test_only_final_outputs_remain(video):
    assert menage.nettoyer(video, "2d") > 0
    assert noms(video) == {"final.mp4", "final_2d.mp4", "miniature.jpg", "miniature_2d.jpg", "credits.txt"}
    assert Image.open(video / "miniature_2d.jpg").size == (1080, 1920)      # composée avant la suppression des images
    assert menage.nettoyer(video, "2d") == menage.nettoyer(video, "3d") == 0


def test_other_style_in_progress_is_untouched(video):
    (video / "final.mp4").unlink()                         # la 3D n'est pas finie : ses images et les voix restent
    avant = noms(video)
    menage.nettoyer(video, "2d")
    assert avant - noms(video) == {"frames_2d", "frames_2d_ancien_20261222-180955", "controle_2d"}


def test_only_this_video_loses_its_cached_voices(video, monkeypatch, tmp_path):
    from vidpipe import tts
    monkeypatch.setattr(tts, "ROOT", tmp_path)
    voix, v = tmp_path / "out" / "_voix", next(k for k, x in menage_catalogue().items() if x.get("engine") == "qwen")
    voix.mkdir(parents=True)
    tl = json.loads((video / "timeline.json").read_text())
    tl["lines"] = [{"say": "Bonjour.", "voice": v, "emotion": "neutral"}]
    (video / "timeline.json").write_text(json.dumps(tl))
    for texte in ("Bonjour.", "Autre vidéo."):
        for prise in (0, 1):
            open(tts._qwen_request(texte, {**menage_catalogue()[v], "emotion": "neutral"}, prise)["out"], "wb").close()
    menage.nettoyer(video, "2d")
    assert len(list(voix.iterdir())) == 2


def menage_catalogue():
    from vidpipe.catalog import load_catalog
    return load_catalog()["voices"]


@pytest.mark.parametrize("casse", ["illisible", "courte", "muette", "absente", "ancienne"])
def test_doubtful_video_keeps_everything(video, casse, capsys):
    mp4 = video / "final_2d.mp4"
    if casse == "illisible": mp4.write_bytes(mp4.read_bytes()[:900])
    if casse == "courte": monter(video, "_2d", N - 6)
    if casse == "muette": monter(video, "_2d", son=False)
    if casse == "absente": mp4.unlink()
    if casse == "ancienne": os.utime(mp4, (1, 1))
    avant = noms(video)
    assert menage.nettoyer(video, "2d") == 0 and noms(video) == avant and "images gardées" in capsys.readouterr().out


def test_unfinished_redo_is_kept(video):
    for p in list((video / "frames_2d").iterdir())[5:]:
        p.unlink()
    assert menage.a_supprimer(video, "2d")[0] == []


def test_locked_file_is_not_an_error(video, monkeypatch, capsys):
    def refuse(p): raise PermissionError("fichier utilisé")
    monkeypatch.setattr(menage, "_effacer", refuse)
    assert menage.nettoyer(video, "2d") == 0 and "incomplet" in capsys.readouterr().out


def test_extract_images(video):
    (video / "frames_2d").rename(video / "extrait_2d")
    menage.effacer_extrait(video, "2d")
    assert (video / "extrait_2d").exists()                 # pas d'extrait monté : on garde
    (video / "final_2d.mp4").rename(video / "extrait_2d.mp4")
    menage.effacer_extrait(video, "2d")
    assert not (video / "extrait_2d").exists() and (video / "extrait_2d.mp4").exists()


def test_command_simulates_by_default(video, capsys):
    avant = noms(video)
    menage.main(["--out", str(video.parent)])
    assert noms(video) == avant and "simulation" in capsys.readouterr().out
    menage.main(["--out", str(video.parent), "--supprimer"])
    assert "frames" not in noms(video) and "frames_2d" not in noms(video)


@pytest.mark.parametrize("option,appels", [([], ["2d"]), (["--garder"], [])])
def test_film_cleans_at_the_end(monkeypatch, tmp_path, option, appels):
    from vidpipe import dessin
    vu, tl = [], {"total_frames": 2, "fps": 24, "duration": 1, "lines": [], "shots": [], "cast": []}
    def rendre(t, out, frames, **k):
        for f in frames: (out / f"{f:05d}.jpg").write_bytes(b"x")
    root = film.ROOT
    monkeypatch.setattr(film, "ROOT", type("R", (type(root),), {"__truediv__": lambda s, x: tmp_path if x == "out" else root / x})(root))
    monkeypatch.setattr(film, "build_timeline", lambda *a, **k: tl)
    monkeypatch.setattr(film, "fingerprint_2d", lambda t: {})
    monkeypatch.setattr(film, "film_credits", lambda *a: "")
    monkeypatch.setattr("vidpipe.mix.mix_audio", lambda *a: None)
    monkeypatch.setattr("vidpipe.subs_ass.write_ass", lambda *a: None)
    monkeypatch.setattr("vidpipe.assemble.assemble", lambda *a, **k: None)
    monkeypatch.setattr("vidpipe.assemble.make_thumbnail", lambda *a: None)
    monkeypatch.setattr(dessin, "manquants", lambda t: [])
    monkeypatch.setattr(dessin, "rendre", rendre)
    monkeypatch.setattr(menage, "nettoyer", lambda d, style: vu.append(style))
    monkeypatch.setattr(sys, "argv", ["film", str(root / "scripts" / "honte.yaml"), "--style", "2d", *option])
    assert film.main() == 0 and vu == appels


def test_prises_de_voix_en_anglais(tmp_path, monkeypatch):
    """La prise d'une vidéo en anglais vient de la voix jumelle « X_en » : marlo n'a même pas de référence française."""
    from vidpipe import tts
    demandes = []
    monkeypatch.setattr(tts, "_qwen_request", lambda texte, voix, prise: demandes.append(voix) or {"out": str(tmp_path / f"{prise}.wav")})
    (tmp_path / "0.wav").write_bytes(b"x")
    (tmp_path / "timeline.json").write_text(json.dumps({"language": "en", "lines": [{"voice": "marlo", "say": "Hi.", "emotion": "proud"}]}), encoding="utf-8")
    assert menage.voix_en_cache(tmp_path) == [tmp_path / "0.wav"]
    assert {(v["ref"], v["language"], v["emotion"]) for v in demandes} == {("marlo_en", "English", "proud")}
