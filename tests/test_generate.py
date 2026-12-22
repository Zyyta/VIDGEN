"""Générateur de scénarios : aucun appel réel à Claude, la réponse est simulée."""
import re

import pytest

from vidpipe import generate as G
from vidpipe.catalog import ROOT, load_catalog
from vidpipe.run import load_script
from vidpipe.schema import GESTURES

GOOD = (ROOT / "scripts" / "chenille.yaml").read_text(encoding="utf-8")


@pytest.fixture
def claude(monkeypatch):
    """Remplace Claude par une liste de réponses ; garde les prompts reçus."""
    seen = []

    def install(*answers):
        it = iter(answers)
        monkeypatch.setattr(G, "ask_claude", lambda prompt, model=None, timeout=300: (seen.append(prompt), next(it))[1])
        return seen
    return install


def fence(y):
    return f"```yaml\n{y}```"


def test_valid_answer_is_written(claude, tmp_path):
    claude(fence(GOOD))
    out = G.generate("x", out=tmp_path / "x.yaml")
    assert load_script(out, load_catalog())[1] == []


def test_invalid_answer_never_reaches_scripts(claude, tmp_path):
    claude(*[fence("version: 1\n")] * 3)
    with pytest.raises(RuntimeError, match="rien n'a été écrit"):
        G.generate("x", out=tmp_path / "x.yaml")
    assert not (tmp_path / "x.yaml").exists()


def test_errors_are_sent_back(claude, tmp_path):
    long_hook = GOOD.replace("ELLE FOND VIVANTE", "ELLE FOND VIVANTE DANS SON COCON")
    seen = claude(fence(long_hook), fence(GOOD))
    G.generate("x", out=tmp_path / "x.yaml")
    assert "18 au plus" in seen[1] and len(seen) == 2


def test_existing_script_needs_force(claude, tmp_path):
    out = tmp_path / "x.yaml"
    out.write_text("à garder", encoding="utf-8")
    seen = claude(fence(GOOD))
    with pytest.raises(FileExistsError):
        G.generate("x", out=out)
    assert out.read_text(encoding="utf-8") == "à garder" and seen == []
    G.generate("x", out=out, force=True)
    assert "à garder" not in out.read_text(encoding="utf-8")


def test_old_engine_is_refused():
    cat = load_catalog()
    script, errors = load_script(ROOT / "scripts" / "venus.yaml", cat)
    assert errors == []
    text = " ".join(G.film_errors(script, cat))
    assert "personnage du moteur film" in text and "décor" in text and "fps" in text


def test_prompt_is_film_only_and_complete():
    cat = load_catalog()
    p = G.build_prompt("Les abeilles", 67, cat, "studio")
    assert not re.search(r"\{(topic|duration|words|catalog|schema|example|lessons|recent)\}", p)
    menu = p[p.index("## Catalogue"):p.index("## Schéma")]
    assert "blob" not in menu and "studio_pastel" not in menu and "voix_" not in menu
    assert all(g in menu for g in GESTURES) and "foret_jour" in menu and "papillon" in menu
    assert "Ne refais pas" in p and p.count("  - ouverture :") == 3


def test_default_universe_is_the_interrogation():
    p = G.build_prompt("Les fraises", 67, load_catalog())
    menu = p[p.index("## Catalogue"):p.index("## Schéma")]
    assert "suspecte_fraise" in menu and "commissariat" in menu and "foret_jour" not in menu and "ellie" not in menu
    assert "{univers}" not in p and "Affaire n°" in p


def test_recent_scripts_follow_publication_order():
    names = [p.stem for p in G.recent_scripts(load_catalog(), n=20)]
    pos = [names.index(k) for k in ("cerveau", "banane", "chenille", "foret")]
    assert pos == sorted(pos) and "venus" not in names and not any("publication" in n for n in names)


@pytest.mark.parametrize("name", ["banane", "chenille", "fourmis", "cerveau"])
def test_current_scripts_follow_the_rules(name):
    cat = load_catalog()
    script, errors = load_script(ROOT / "scripts" / f"{name}.yaml", cat)
    assert errors == [] and G.film_errors(script, cat) == []
    assert G.estimate_duration(script) > 60


@pytest.mark.parametrize("name", ["affaire_fraise", "affaire_fraise_v2", "une_derniere"])
def test_interrogation_script_follows_the_rules(name):
    """Estimée à 61,7 s, mais mesurée à 67,0 s avec les voix : seule la règle de durée estimée peut être signalée."""
    cat = load_catalog()
    script, errors = load_script(ROOT / "scripts" / f"{name}.yaml", cat)
    assert errors == [] and [e for e in G.film_errors(script, cat) if not e.startswith("durée estimée")] == []


def test_estimate_matches_measured_videos():
    """Vidéos dont le texte n'a pas changé depuis leur minutage (durées mesurées)."""
    cat = load_catalog()
    for name, real in {"foret": 60.33, "escargot": 63.17, "cerveau": 64.46}.items():
        script, _ = load_script(ROOT / "scripts" / f"{name}.yaml", cat)
        assert abs(G.estimate_duration(script) / real - 1) < .05, name


def test_render_runs_film_stills(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(G, "generate", lambda *a, **k: tmp_path / "x.yaml")
    monkeypatch.setattr(G.subprocess, "run", lambda cmd, **k: (calls.append(cmd), type("R", (), {"returncode": 0}))[1])
    assert G.main(["x", "--render"]) == 0
    assert "vidpipe.film" in calls[0] and calls[0][-1] == "--stills"
