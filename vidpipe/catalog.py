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


LANGUES = {"fr": "French", "en": "English"}       # nom attendu par Qwen


def voix_pour(cat: dict, voice_id: str, lang: str = "fr") -> dict:
    """Entrée du catalogue pour une voix, dans la langue du scénario. En anglais : la jumelle « X_en » (tools/qwen/voix_anglaises.py).
    Jamais une voix française qui lirait l'anglais : lève une erreur s'il n'y a pas de jumelle."""
    v = {a: b for a, b in cat["voices"][voice_id].items() if a not in ("license", "credit")}
    if lang == "fr":
        return v
    ref = f"{v.get('ref')}_{lang}"
    if v.get("engine") != "qwen" or not (ROOT / "assets/voices/qwen" / f"{ref}_neutral.wav").exists():
        raise ValueError(f"la voix '{voice_id}' n'existe pas en « {lang} » (la créer avec tools/qwen/voix_anglaises.py)")
    return {**v, "ref": ref, "language": LANGUES[lang]}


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
