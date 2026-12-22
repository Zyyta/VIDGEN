"""Configuration pytest : racine du projet dans sys.path, marqueur ``slow``."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: tests lents (faster-whisper, encodage) ; -m 'not slow' pour les exclure")
