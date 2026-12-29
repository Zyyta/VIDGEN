"""Verrou de la carte graphique, entre de vrais processus."""
import subprocess
import sys

import pytest

from vidpipe import gpu
from vidpipe.catalog import ROOT

CODE = "import sys\nfrom vidpipe import gpu\ntry:\n    with gpu.carte('b', 0, sys.argv[1]): print('pris')\nexcept gpu.CarteOccupee as e: print('occupe', e)"


def _autre(chemin):
    env = {k: v for k, v in gpu.os.environ.items() if k != gpu.TENU}
    return subprocess.run([sys.executable, "-c", CODE, str(chemin)], cwd=ROOT, env=env, capture_output=True, text=True).stdout


def test_un_seul_a_la_fois(tmp_path, monkeypatch):
    monkeypatch.delenv(gpu.TENU, raising=False)
    f = tmp_path / "gpu.lock"
    with gpu.carte("rendu A", chemin=f):
        assert "occupe" in (s := _autre(f)) and "rendu A" in s
        with gpu.carte("imbriqué", chemin=f):          # réentrant
            pass
        assert "occupe" in _autre(f)
    assert "pris" in _autre(f)


def test_rendu_meme_apres_une_erreur(tmp_path, monkeypatch):
    monkeypatch.delenv(gpu.TENU, raising=False)
    f = tmp_path / "gpu.lock"
    with pytest.raises(ValueError), gpu.carte("a", chemin=f):
        raise ValueError
    assert "pris" in _autre(f)


def test_scripts_comfy_selon_le_systeme(monkeypatch):
    monkeypatch.setattr(gpu.sys, "platform", "linux")
    assert gpu.commande_script("start.ps1") == ["bash", str(gpu.COMFY / "start.sh")]
    assert all((gpu.COMFY / f"{s}.sh").exists() for s in ("start", "stop"))
    monkeypatch.setattr(gpu.sys, "platform", "win32")
    assert gpu.commande_script("stop.ps1")[0] == "powershell" and gpu.commande_script("stop.ps1")[-1].endswith("stop.ps1")
