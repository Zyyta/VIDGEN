"""Génération d'un scénario par Claude Code en mode non interactif (`claude -p`), avec
validation (schéma + catalogue) et nouvel essai en renvoyant les erreurs à Claude.

    uv run python -m vidpipe.generate "Pourquoi le ciel est bleu" --duration 65
    uv run python -m vidpipe.generate "..." --render --preview   # enchaîne avec le pipeline

Utilise l'abonnement Claude de la session `claude` déjà connectée (pas de clé d'API).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

from .catalog import ROOT, catalog_summary, load_catalog
from .run import load_script
from .schema import Script

PROMPT_FILE = ROOT / "prompts" / "scenario.md"
EXAMPLE_FILE = ROOT / "scripts" / "venus.yaml"
_YAML_BLOCK = re.compile(r"```ya?ml\s*\n(.*?)```", re.S)


def slugify(text: str, max_len: int = 40) -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_").lower()
    return s[:max_len].rstrip("_") or "video"


def build_prompt(topic: str, duration: float, catalog: dict) -> str:
    template = PROMPT_FILE.read_text(encoding="utf-8")
    example = EXAMPLE_FILE.read_text(encoding="utf-8")
    schema = json.dumps(Script.model_json_schema(), ensure_ascii=False, indent=1)
    return (template.replace("{topic}", topic)
            .replace("{duration}", f"{duration:.0f}")
            .replace("{words}", f"{duration * 2.6:.0f}")
            .replace("{catalog}", catalog_summary(catalog))
            .replace("{schema}", schema)
            .replace("{example}", example))


def extract_yaml(answer: str) -> str:
    m = _YAML_BLOCK.search(answer)
    return (m.group(1) if m else answer).strip() + "\n"


def ask_claude(prompt: str, model: str | None = None, timeout: int = 300) -> str:
    exe = shutil.which("claude")
    if not exe:
        raise FileNotFoundError("CLI `claude` introuvable dans le PATH")
    # Aucun outil : on veut seulement du texte. Le prompt passe par stdin (pas de limite de taille).
    cmd = [exe, "-p", "--output-format", "text", "--tools", ""]
    if model:
        cmd += ["--model", model]
    res = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                         encoding="utf-8", timeout=timeout, cwd=ROOT)
    if res.returncode != 0:
        raise RuntimeError(f"claude a échoué ({res.returncode}) : {res.stderr[-2000:]}")
    return res.stdout


def generate(topic: str, duration: float = 65, out: Path | None = None,
             max_attempts: int = 3, model: str | None = None) -> Path:
    catalog = load_catalog()
    out = out or ROOT / "scripts" / f"{slugify(topic)}.yaml"
    prompt = build_prompt(topic, duration, catalog)
    for attempt in range(1, max_attempts + 1):
        print(f"[claude] essai {attempt}/{max_attempts}…", flush=True)
        text = extract_yaml(ask_claude(prompt, model=model))
        out.write_text(text, encoding="utf-8")
        script, errors = load_script(out, catalog)
        if not errors:
            n_words = sum(len(l.text.split()) for s in script.shots for l in s.lines)
            print(f"[ok] {out} : {len(script.shots)} plans, {n_words} mots (~{n_words / 2.6:.0f} s)")
            return out
        print("[invalide]", *errors, sep="\n  - ")
        prompt += (f"\n\n## Ta réponse précédente était invalide\n```yaml\n{text}```\n"
                   f"Erreurs à corriger :\n" + "\n".join(f"- {e}" for e in errors)
                   + "\nRenvoie le fichier YAML complet corrigé, seul, dans un bloc ```yaml.")
    raise RuntimeError(f"scénario toujours invalide après {max_attempts} essais (dernier : {out})")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Génère un scénario YAML avec Claude")
    ap.add_argument("topic")
    ap.add_argument("--duration", type=float, default=65, help="durée visée en s (TikTok Rewards : > 60)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--model")
    ap.add_argument("--print-prompt", action="store_true", help="affiche le prompt sans appeler Claude")
    ap.add_argument("--render", action="store_true", help="lance ensuite le pipeline complet")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args(argv)
    if args.print_prompt:
        sys.stdout.reconfigure(encoding="utf-8")
        print(build_prompt(args.topic, args.duration, load_catalog()))
        return 0
    path = generate(args.topic, args.duration, args.out, model=args.model)
    print("⚠ Relis le scénario et VÉRIFIE LES FAITS avant de publier.")
    if args.render:
        from .run import main as run_main
        return run_main([str(path)] + (["--preview"] if args.preview else []))
    return 0


if __name__ == "__main__":
    sys.exit(main())
