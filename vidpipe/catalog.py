"""Chargement du catalogue d'assets (assets/catalog.yaml)."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG = ROOT / "assets" / "catalog.yaml"


def load_catalog(path: Path = DEFAULT_CATALOG) -> dict:
    with open(path, encoding="utf-8") as f:
        cat = yaml.safe_load(f) or {}
    for key in ("characters", "voices", "sets", "animations", "music", "sfx", "props"):
        cat.setdefault(key, {}) if cat.get(key) is not None else cat.__setitem__(key, {})
    return cat


def catalog_summary(cat: dict) -> str:
    """Résumé lisible des identifiants autorisés (à injecter dans le prompt de Claude)."""
    lines = []
    for key in ("characters", "voices", "sets", "animations", "music", "sfx", "props"):
        items = cat.get(key, {})
        if key == "sets":
            desc = ", ".join(f"{k} (repères : {', '.join(v.get('marks', []))})" for k, v in items.items())
        elif key in ("characters", "music", "props"):
            desc = ", ".join(f"{k} ({v.get('description', '')})".replace(" ()", "") for k, v in items.items())
        else:
            desc = ", ".join(items)
        lines.append(f"- {key} : {desc or '(aucun)'}")
    return "\n".join(lines)
