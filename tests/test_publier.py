"""Export pour publication : toujours dans un dossier temporaire."""
import json
import sys

import pytest
import yaml
from PIL import Image

from vidpipe.catalog import ROOT, load_catalog
from vidpipe.run import load_script

sys.path.insert(0, str(ROOT / "tools"))
import miniature as M  # noqa: E402
import publier as P  # noqa: E402

CREDIT = "Personnage « Ellie » : © Blender Foundation | studio.blender.org (CC BY 4.0)\n"
PUB = {"ordre": 1, "publier": True, "titre": "Titre", "description": "Texte", "hashtags": ["science"], "sources": ["S1"],
       "miniature": {"plan": "s01", "texte": "TROIS MOTS ICI"}}


@pytest.fixture
def projet(tmp_path):
    def add(nom, pub, controle=True):
        o = tmp_path / "out" / nom
        (o / "controle").mkdir(parents=True)
        (tmp_path / "scripts").mkdir(exist_ok=True)
        (o / "final.mp4").write_bytes(b"video")
        Image.new("RGB", (108, 192), "red").save(o / "miniature.jpg")
        (o / "credits.txt").write_text(CREDIT, encoding="utf-8")
        (o / "timeline.json").write_text(json.dumps({"shots": [{"id": "s01", "start_frame": 1, "end_frame": 40}]}), encoding="utf-8")
        if controle:
            Image.new("RGB", (1350, 2400), "blue").save(o / "controle" / "00020.jpg")
        if pub is not None:
            (tmp_path / "scripts" / f"{nom}.publication.yaml").write_text(yaml.safe_dump(pub, allow_unicode=True), encoding="utf-8")
        return tmp_path
    return add


def test_export_complete(projet, tmp_path):
    r = projet("a", PUB)
    assert P.publier(r, tmp_path / "x") == (["a"], [])
    assert {p.name for p in (tmp_path / "x").iterdir()} == {"1_a.mp4", "1_a_miniature.jpg", "1_a_tiktok.txt", "1_a_youtube.txt"}
    for n in ("tiktok", "youtube"):
        t = (tmp_path / "x" / f"1_a_{n}.txt").read_text(encoding="utf-8")
        assert P.LICENCE in t and "modifiés" in t and "/characters/ellie/v1/" in t and "S1" in t
    assert Image.open(tmp_path / "x" / "1_a_miniature.jpg").size == (1080, 1920)


def test_held_back_and_missing(projet, tmp_path):
    projet("a", {**PUB, "publier": False, "raison": "À refaire."})
    r = projet("b", None)
    x = tmp_path / "x"
    x.mkdir()
    (x / "1_a.mp4").write_bytes(b"ancienne")
    faites, avis = P.publier(r, x)
    txt = " ".join(avis)
    assert faites == [] and "À refaire." in txt and "ancienne copie" in txt and "b : vidéo terminée sans" in txt
    assert (x / "1_a.mp4").read_bytes() == b"ancienne"


def test_thumbnail_falls_back(projet, tmp_path):
    r = projet("a", PUB, controle=False)
    faites, avis = P.publier(r, tmp_path / "x")
    assert faites == ["a"] and "image de la vidéo" in avis[0]
    assert Image.open(tmp_path / "x" / "1_a_miniature.jpg").size == (108, 192)


def test_credits_are_not_doubled():
    once = P.credits(CREDIT)
    assert P.credits(once) == once


def test_every_catalog_credit_has_a_page():
    c = load_catalog()
    for v in [*c["characters"].values(), *c.get("props", {}).values()]:
        if "Blender Foundation" in (v.get("credit") or ""):
            assert "studio.blender.org/characters/" in P.credits(v["credit"]), v["credit"]


def test_real_publication_files():
    """Chaque fiche est complète et désigne un plan qui existe."""
    cat = load_catalog()
    fiches = list((ROOT / "scripts").glob("*.publication.yaml"))
    assert len(fiches) >= 6
    for f in fiches:
        p = yaml.safe_load(f.read_text(encoding="utf-8"))
        assert P.defauts(p) == [], f.name
        assert p["publier"] or p["raison"]
        script, err = load_script(f.with_name(f.name.replace(".publication", "")), cat)
        assert err == [] and p["miniature"]["plan"] in {s.id for s in script.shots}
        assert len(M.couper(p["miniature"]["texte"])) <= 2
