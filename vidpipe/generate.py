"""Génération d'un scénario « film » par Claude Code en mode non interactif (`claude -p`), avec
validation (schéma, catalogue, règles du moteur film) et nouvel essai en renvoyant les erreurs.

    uv run python -m vidpipe.generate "Pourquoi le ciel est bleu"
    uv run python -m vidpipe.generate "..." --render     # enchaîne avec une image de contrôle par plan
    uv run python -m vidpipe.generate "..." --univers cutscene   # fiction en anglais pour le moteur ia (cinématique de jeu vidéo)
    uv run python -m vidpipe.generate "..." --force      # remplace un scénario existant

Utilise l'abonnement Claude de la session `claude` déjà connectée (pas de clé d'API).
Le fichier n'est écrit dans scripts/ qu'une fois valide ; un brouillon refusé reste dans le dossier temporaire.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

import yaml

from .catalog import ROOT, load_catalog
from .run import load_script
from .schema import GESTURES, PLAN_IA_MAX, Script

PROMPT_FILE = ROOT / "prompts" / "scenario.md"
PROMPT_CUTSCENE = ROOT / "prompts" / "univers_cutscene.md"      # consigne complète : scenario.md demande l'inverse (vertical, faits vrais, accroche écrite)
EXAMPLES = {"enquete": ROOT / "scripts" / "affaire_fraise_v2.yaml", "studio": ROOT / "scripts" / "chenille.yaml", "cutscene": ROOT / "scripts" / "addition.yaml"}
LANGUE_EN = """en anglais

## Langue du fichier : ANGLAIS
Cette consigne l'emporte sur les autres. Tout ce que le spectateur lit ou entend (`title`, `text`, `say`, `overlay`, `emphasis`, `word:xxx`) est en anglais américain naturel et parlé, pensé en anglais et non traduit mot à mot ; ponctuation anglaise (pas d'espace avant ? et !).
Mets `language: en` et `style: 2d` dans `meta`. Les identifiants du catalogue et les commentaires `# À VÉRIFIER` restent tels quels, en français.
Suite de la consigne"""
UNIVERS = "enquete"                # interrogatoire ; « studio » = forêt et personnages Blender Studio ; « cutscene » = moteur ia
KINDS = {"cutscene": "ia"}         # `kind` du catalogue quand il ne porte pas le nom de l'univers
PLANS_MIN, PLANS_MAX = 28, 45      # cutscene : 60 à 70 s de plans de 1 à 4 s
CUTSCENE_MIN, CUTSCENE_MAX = 62, 75
MOTS_MAX = 12                      # cutscene : mots par réplique (8 demandés dans la consigne)
EXAMPLE_EN = ROOT / "scripts" / "une_derniere_en.yaml"
LESSONS_FILE = ROOT / "lecons.md"
SCRIPTS = ROOT / "scripts"
FPS = 24
HOOK_MAX = 18                      # au-delà, l'accroche passe sur deux lignes et couvre les yeux
DURATION_MIN, DURATION_MAX = 62, 75
CHARS_PER_S = 15.0                 # caractères affichés par seconde de vidéo, silences compris (6 vidéos mesurées : 14,3 à 15,9)
CHARS_PER_WORD = 5.3
_YAML_BLOCK = re.compile(r"```ya?ml\s*\n(.*?)```", re.S)


def lecons(cutscene: bool) -> str:
    """Leçons pour le prompt. Les parties « ## Style IA » parlent de réglages que les autres univers n'ont pas : gardées pour « cutscene » seulement."""
    if not LESSONS_FILE.exists():
        return "(aucune)"
    parties = re.split(r"(?m)^(?=## )", LESSONS_FILE.read_text(encoding="utf-8"))
    return "".join(p for p in parties if cutscene or not p.startswith("## Style IA")).strip()


def slugify(text: str, max_len: int = 40) -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_").lower()
    return s[:max_len].rstrip("_") or "video"


def estimate_duration(script: Script) -> float:
    """Durée probable (s) avant synthèse. Calée sur les 6 vidéos existantes : erreur de 5 % au plus."""
    lines = [l for s in script.shots for l in s.lines]
    pads = sum(s.pad_before + s.pad_after for s in script.shots if s.lines)          # la timeline ignore ces marges sur un plan muet
    silent = sum(s.duration or 0 for s in script.shots if not s.lines)
    return (sum(len(l.text) for l in lines) * .0625 + len(lines) * .15 + pads) * .915 + silent


def film_catalog(catalog: dict, univers: str = "studio") -> dict:
    """Catalogue réduit à un univers : « studio » (forêt), « enquete » (interrogatoire) ou « cutscene » (moteur ia)."""
    chars = {k: v for k, v in catalog["characters"].items() if v.get("kind") == KINDS.get(univers, univers)}
    if univers == "cutscene":
        return {**catalog, "characters": chars, "sets": {k: v for k, v in catalog["sets"].items() if v.get("kind") == "ia"}, "props": {}}
    sets = {k: v for k, v in catalog["sets"].items() if (v.get("engine") == "enquete" if univers == "enquete" else v.get("file"))}
    return {**catalog, "characters": chars, "sets": sets}


def universe(cast: list[str], catalog: dict) -> str:
    return "enquete" if any(catalog["characters"].get(c, {}).get("kind") == "enquete" for c in cast) else "studio"


def film_summary(catalog: dict, univers: str = UNIVERS) -> str:
    cat = film_catalog(catalog, univers)
    name = lambda d: ", ".join(f"{k} ({v['description']})" if isinstance(v, dict) and v.get("description") else k for k, v in d.items())
    if univers == "cutscene":
        decors = ", ".join(f"{k} ({v['description']} ; vues `plate` : {', '.join(v['plates'])})" for k, v in cat["sets"].items())
        return "\n".join([f"- personnages : {name(cat['characters'])}", f"- décors : {decors}", f"- musiques : {name(cat['music'])}",
                          f"- effets sonores : {', '.join(cat['sfx'])}"])
    sets = ", ".join(f"{k} (repères : {', '.join(v.get('marks', []))})" for k, v in cat["sets"].items())
    return "\n".join([f"- personnages : {name(cat['characters'])}", f"- décors : {sets}", f"- gestes : {', '.join(GESTURES)}",
                      f"- objets (`props`) : {name(cat.get('props', {})) or '(aucun)'}", f"- musiques : {name(cat['music'])}",
                      f"- effets sonores : {', '.join(cat['sfx'])}"])


def film_errors(script: Script, catalog: dict) -> list[str]:
    """Règles du moteur film que le schéma général ne vérifie pas."""
    cat = film_catalog(catalog, universe([c.character for c in script.cast], catalog))
    err = [f"cast {c.id} : '{c.character}' n'est pas un personnage du moteur film (possibles : {sorted(cat['characters'])})"
           for c in script.cast if c.character not in cat["characters"]]
    err += [f"décor '{k}' indisponible dans le moteur film (possibles : {sorted(cat['sets'])})"
            for k in sorted({script.set, *(s.set for s in script.shots if s.set)}) if k not in cat["sets"]]
    if script.meta.fps != FPS:
        err.append(f"meta.fps : {script.meta.fps} au lieu de {FPS}")
    hook = script.shots[0].overlay
    if hook is None:
        err.append("premier plan : il manque l'accroche (`overlay`, style hook ou affaire)")
    err += [f"plan {s.id} : accroche « {s.overlay.text} » trop longue ({len(s.overlay.text)} caractères, {HOOK_MAX} au plus)"
            for s in script.shots if s.overlay and s.overlay.style in ("hook", "affaire") and len(s.overlay.text) > HOOK_MAX]
    if any(s.actions for s in script.shots):
        err.append("`actions` n'est pas utilisé par le moteur film : employer `gesture`, `react` et `props`")
    d = estimate_duration(script)
    if not DURATION_MIN <= d <= DURATION_MAX:
        err.append(f"durée estimée {d:.0f} s, attendue entre {DURATION_MIN} et {DURATION_MAX} s : {'allonger' if d < DURATION_MIN else 'raccourcir'} le texte")
    return err


def cutscene_errors(script: Script, catalog: dict) -> list[str]:
    """Règles du format cutscene que le schéma général ne vérifie pas."""
    m, err = script.meta, []
    for nom, lu, voulu in (("style", m.style, "ia"), ("language", m.language, "en"), ("fps", m.fps, FPS),
                           ("resolution", list(m.resolution), [1080, 1080]), ("captions.style", m.captions.style, "cutscene")):
        if lu != voulu:
            err.append(f"meta.{nom} : {lu} au lieu de {voulu}")
    if not PLANS_MIN <= len(script.shots) <= PLANS_MAX:
        err.append(f"{len(script.shots)} plans, attendu entre {PLANS_MIN} et {PLANS_MAX}")
    for s in script.shots:
        d = max(sum(len(l.text) * .0625 + .15 for l in s.lines) + s.pad_before + s.pad_after if s.lines else 0, s.duration or 0)
        if d > PLAN_IA_MAX:
            err.append(f"plan {s.id} : environ {d:.1f} s, {PLAN_IA_MAX} s au plus : couper ce plan en deux")
        err += [f"plan {s.id} : réplique de {n} mots, {MOTS_MAX} au plus" for l in s.lines if (n := len(l.text.split())) > MOTS_MAX]
        if s.actions or s.props or s.react or s.place or any(l.gesture for l in s.lines):
            err.append(f"plan {s.id} : `actions`, `props`, `react`, `place` et `gesture` ne servent pas au moteur ia : tout décrire dans `gen`")
        if s.gen and s.gen.mode == "talk" and s.lines[0].actor not in s.gen.refs:
            err.append(f"plan {s.id} : gen.refs doit contenir '{s.lines[0].actor}', qui parle à l'image")
    d = estimate_duration(script)
    if not CUTSCENE_MIN <= d <= CUTSCENE_MAX:
        err.append(f"durée estimée {d:.0f} s, attendue entre {CUTSCENE_MIN} et {CUTSCENE_MAX} s : {'allonger' if d < CUTSCENE_MIN else 'raccourcir'} l'histoire")
    return err


def recent_scripts(catalog: dict, n: int = 3, folder: Path | None = None, kinds: tuple[str, ...] = ("studio", "enquete")) -> list[Path]:
    """Les `n` derniers scénarios film. L'ordre vient de publication.yaml ; sans ce fichier, un scénario est plus récent encore."""
    known = {k for k, v in catalog["characters"].items() if v.get("kind") in kinds}
    found = []
    for p in (folder or SCRIPTS).glob("*.yaml"):
        if p.name.endswith(".publication.yaml"):
            continue
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8"))
            if not all(c["character"] in known for c in d["cast"]):
                continue
        except (yaml.YAMLError, KeyError, TypeError):
            continue
        pub = p.with_suffix(".publication.yaml")
        order = (yaml.safe_load(pub.read_text(encoding="utf-8")) or {}).get("ordre") if pub.exists() else None
        found.append((order is None, order or p.stat().st_mtime, p))
    return [p for *_, p in sorted(found)[-n:]][::-1]


def recipe(path: Path) -> str:
    """Résumé d'un scénario passé : ce que le suivant ne doit pas refaire."""
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    sh = d["shots"]
    desc = lambda s: f"{s['camera']['shot_type']} {s['camera'].get('move', 'static')}, {s['lines'][0]['actor']} {s['lines'][0].get('emotion', 'neutral')} : « {s['lines'][0]['text']} »" if s.get("lines") else "plan muet"
    return (f"- « {d['meta']['title']} » : décor {d['set']}, musique {(d['meta'].get('music') or {}).get('id', 'aucune')}, "
            f"personnages {', '.join(c['character'] for c in d['cast'])}\n  - ouverture : {desc(sh[0])}\n"
            f"  - deuxième plan : {desc(sh[1]) if len(sh) > 1 else '-'}\n  - fin : {desc(sh[-1])}")


def build_prompt(topic: str, duration: float, catalog: dict, univers: str = UNIVERS, lang: str = "fr") -> str:
    cutscene = univers == "cutscene"
    schema = Script.model_json_schema()
    if not cutscene:                                     # `gen` ne concerne que le moteur ia : ne pas le proposer ailleurs
        schema["$defs"].pop("Gen", None)
        schema["$defs"]["Shot"]["properties"].pop("gen", None)
    recents = recent_scripts(catalog, kinds=("ia",)) if cutscene else recent_scripts(catalog)
    values = {
        "topic": topic, "langue": LANGUE_EN if lang == "en" else "en français", "duration": f"{duration:.0f}", "words": f"{duration * CHARS_PER_S / CHARS_PER_WORD:.0f}",
        "catalog": film_summary(catalog, univers), "univers": "" if cutscene else (ROOT / "prompts" / f"univers_{univers}.md").read_text(encoding="utf-8").strip(), "lessons": lecons(cutscene),
        "recent": "\n".join(recipe(p) for p in recents) or "(aucune)",
        "schema": json.dumps(schema, ensure_ascii=False, indent=1),
        "example": (EXAMPLE_EN if lang == "en" and not cutscene else EXAMPLES[univers]).read_text(encoding="utf-8").strip(),
    }
    # une seule passe : un texte inséré qui contient « {topic} » n'est pas remplacé à son tour
    return re.sub(r"\{(%s)\}" % "|".join(values), lambda m: values[m[1]], (PROMPT_CUTSCENE if cutscene else PROMPT_FILE).read_text(encoding="utf-8"))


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


def generate(topic: str, duration: float = 67, out: Path | None = None,
             max_attempts: int = 3, model: str | None = None, force: bool = False, lang: str = "fr", univers: str = UNIVERS) -> Path:
    lang = "en" if univers == "cutscene" else lang
    catalog = load_catalog()
    out = Path(out) if out else SCRIPTS / f"{slugify(topic)}.yaml"
    if out.exists() and not force:                       # avant l'appel : inutile de payer une réponse qu'on jetterait
        raise FileExistsError(f"{out} existe déjà : choisir un autre nom avec --out, ou ajouter --force pour le remplacer")
    base = build_prompt(topic, duration, catalog, univers, lang=lang)
    prompt, draft = base, Path(tempfile.mkdtemp(prefix="vidpipe_scenario_")) / out.name
    for attempt in range(1, max_attempts + 1):
        print(f"[claude] essai {attempt}/{max_attempts}…", flush=True)
        text = extract_yaml(ask_claude(prompt, model=model))
        draft.write_text(text, encoding="utf-8", newline="\n")
        script, errors = load_script(draft, catalog)
        if script is not None:
            errors = (cutscene_errors if univers == "cutscene" else film_errors)(script, catalog)
            if script.meta.language != lang:
                errors.append(f"meta.language : {script.meta.language} au lieu de {lang}")
        if not errors:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8", newline="\n")
            shutil.rmtree(draft.parent, ignore_errors=True)
            print(f"[ok] {out} : {len(script.shots)} plans, environ {estimate_duration(script):.0f} s")
            return out
        print("[invalide]", *errors, sep="\n  - ")
        prompt = (f"{base}\n\n## Ta réponse précédente était invalide\n```yaml\n{text}```\n"
                  "Erreurs à corriger :\n" + "\n".join(f"- {e}" for e in errors)
                  + "\nRenvoie le fichier YAML complet corrigé, seul, dans un bloc ```yaml.")
    raise RuntimeError(f"scénario toujours invalide après {max_attempts} essais ; rien n'a été écrit dans {out}. Dernier brouillon : {draft}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Génère un scénario film avec Claude")
    ap.add_argument("topic")
    ap.add_argument("--duration", type=float, default=67, help="durée visée en s (TikTok Rewards : > 60)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--model")
    ap.add_argument("--lang", choices=["fr", "en"], default="fr", help="langue de la vidéo (en : anglais américain, dessin animé 2D)")
    ap.add_argument("--univers", choices=sorted(EXAMPLES), default=UNIVERS, help="cutscene : fiction en anglais, format carré, moteur ia")
    ap.add_argument("--force", action="store_true", help="remplace un scénario existant")
    ap.add_argument("--print-prompt", action="store_true", help="affiche le prompt sans appeler Claude")
    ap.add_argument("--render", action="store_true", help="enchaîne avec les images de contrôle (vidpipe.film --stills)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.print_prompt:
        print(build_prompt(args.topic, args.duration, load_catalog(), args.univers, lang=args.lang))
        return 0
    try:
        path = generate(args.topic, args.duration, args.out, model=args.model, force=args.force, lang=args.lang, univers=args.univers)
    except (FileExistsError, FileNotFoundError, RuntimeError) as e:
        print(f"[arrêt] {e}", file=sys.stderr)
        return 1
    print("⚠ Relis le scénario avant de lancer les images." if args.univers == "cutscene" else
          "⚠ Relis le scénario et VÉRIFIE LES FAITS (les sources citées en tête n'ont pas été ouvertes).")
    if args.render:
        return subprocess.run([sys.executable, "-X", "utf8", "-m", "vidpipe.film", str(path), "--stills"], cwd=ROOT).returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
