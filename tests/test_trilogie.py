"""Trilogie « The Professional » et notebook Kaggle : ce qui se vérifie sans carte graphique."""
import ast
import json

import pytest

from vidpipe.catalog import ROOT, load_catalog
from vidpipe.ia import Profil
from vidpipe.run import load_script

EPISODES = ("pro_1_bombe", "pro_2_diamant", "pro_3_pilote")
VOIX = {"marlo": {"neutral", "proud", "scared"}, "iris": {"neutral", "sly"}, "quill": {"neutral"}}


@pytest.mark.parametrize("nom", (*EPISODES, "essai_kaggle"))
def test_scenario(nom):
    s, erreurs = load_script(ROOT / "scripts" / f"{nom}.yaml", load_catalog())
    assert not erreurs
    repliques = [l for p in s.shots for l in p.lines]
    assert all(l.emotion in VOIX[l.actor] and len(l.text.split()) <= 8 for l in repliques)
    assert any(l.actor == "marlo" and l.text == "Relax. I'm a professional." for l in repliques)      # la phrase qui revient
    if nom in EPISODES:
        assert any("wink" in p.gen.image for p in s.shots) and any(l.text.startswith("A professional what") for l in repliques)


def test_profil_kaggle_garde_les_modeles_du_pc():
    a, b = Profil("p6"), Profil("kaggle")
    assert {k: v for k, v in a.brut.items() if k != "disque"} == {k: v for k, v in b.brut.items() if k != "disque"} and b.disque["min_go"] == 3


def test_notebook_kaggle():
    nb = json.loads((ROOT / "notebooks" / "kaggle_trilogie.ipynb").read_text(encoding="utf-8"))
    code = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    for c in code:
        ast.parse(c)
    assert all(e in "\n".join(code) for e in EPISODES) and nb["metadata"]["kaggle"]["isInternetEnabled"]
