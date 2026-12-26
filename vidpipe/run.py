"""Orchestrateur : script.yaml → final.mp4.

Exemples :
    uv run python -m vidpipe.run scripts/proto.yaml --preview
    uv run python -m vidpipe.run scripts/proto.yaml               # rendu final Eevee
    uv run python -m vidpipe.run scripts/proto.yaml --validate-only
    uv run python -m vidpipe.run scripts/proto.yaml --skip-render  # ré-assemble seulement
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import yaml
from pydantic import ValidationError

from .catalog import ROOT, load_catalog
from .schema import Script, validate_against_catalog
from .timeline import build_timeline, write_timeline


def load_script(path: Path, catalog: dict) -> tuple[Script | None, list[str]]:
    """Charge et valide un scénario. Renvoie (script, erreurs) ; les erreurs sont formulées
    pour être renvoyées telles quelles à Claude."""
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        return None, [f"YAML invalide : {e}"]
    try:
        script = Script.model_validate(data)
    except ValidationError as e:
        return None, [f"{'.'.join(map(str, err['loc']))} : {err['msg']}" for err in e.errors()]
    errors = validate_against_catalog(script, catalog)
    return (script if not errors else None), errors


def credits_text(timeline: dict, catalog: dict) -> str:
    """Crédits obligatoires (voix et musique réellement utilisées), à coller dans la description."""
    used = [catalog["voices"][L["voice"]] for L in timeline["lines"]]
    if timeline.get("music"):
        m = catalog["music"][timeline["music"]["id"]]
        used.append(m if isinstance(m, dict) else {})
    return "\n".join(dict.fromkeys(c["credit"] for c in used if c.get("credit"))) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pipeline vidéo 3D : scénario YAML → MP4 vertical")
    ap.add_argument("script", type=Path)
    ap.add_argument("--preview", action="store_true", help="rendu rapide Workbench 540×960")
    ap.add_argument("--watch", action="store_true",
                    help="ouvre la scène dans Blender et la joue avec le son, sans rendu")
    ap.add_argument("--live", action="store_true", help="rendu final visible image par image dans Blender")
    ap.add_argument("--validate-only", action="store_true")
    ap.add_argument("--skip-render", action="store_true", help="réutilise les images déjà rendues (gardées avec --garder)")
    ap.add_argument("--frames", type=int, nargs=2, metavar=("DEBUT", "FIN"), help="rend seulement ces images")
    ap.add_argument("--garder", action="store_true", help="garde les images après le montage final")
    ap.add_argument("--out", type=Path, default=ROOT / "out")
    args = ap.parse_args(argv)

    t0 = time.time()
    if hasattr(sys.stdout, "reconfigure"):        # console Windows : pas d'erreur sur les accents
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    catalog = load_catalog()
    script, errors = load_script(args.script, catalog)
    if errors:
        print("Scénario invalide :", *[f"  - {e}" for e in errors], sep="\n", file=sys.stderr)
        return 1
    print(f"[ok] scénario valide : {script.meta.title} ({len(script.shots)} plans)")
    if args.validate_only:
        return 0
    if any(catalog["characters"][c.character].get("kind") in ("studio", "enquete", "ia") for c in script.cast):
        print("Ce scénario utilise les personnages du moteur film. Rien n'a été touché. Lancer plutôt :\n"
              f"  uv run python -m vidpipe.film {args.script.as_posix()} --stills", file=sys.stderr)
        return 1

    video_dir = args.out / args.script.stem
    video_dir.mkdir(parents=True, exist_ok=True)

    # 1-4. Voix, lip-sync, mots, timeline
    timeline = build_timeline(script, catalog, video_dir)
    tl_path = video_dir / "timeline.json"
    write_timeline(timeline, tl_path)
    print(f"[timeline] {timeline['duration']:.2f} s, {timeline['total_frames']} images, "
          f"{len(timeline['lines'])} répliques")

    # 5. Sous-titres et audio
    from .mix import mix_audio
    from .subs_ass import write_ass
    write_ass(timeline, video_dir / "subs.ass")
    mix_audio(timeline, video_dir / "mix.wav")
    print("[audio] subs.ass + mix.wav")

    if args.watch:
        from .blender_runner import watch
        watch(tl_path, video_dir / "mix.wav", video_dir / "scene.blend")
        print("[watch] Blender s'ouvre : la scène se joue en boucle (Espace = pause, fermer la fenêtre = fin)")
        return 0

    # 6. Rendu Blender
    frames_name = "frames_preview" if args.preview else "frames"
    if not args.skip_render:
        from .blender_runner import render
        render(tl_path, video_dir / frames_name, preview=args.preview, live=args.live,
               frames=tuple(args.frames) if args.frames else None)
    if args.frames:
        print("[stop] rendu partiel : pas d'assemblage")
        return 0

    # 7. Assemblage
    from .assemble import assemble, make_thumbnail
    out_mp4 = video_dir / ("preview.mp4" if args.preview else "final.mp4")
    assemble(video_dir, timeline["fps"], out_mp4, frames_pattern=f"{frames_name}/%04d.png")
    first = timeline["shots"][0]
    thumb_at = min(first["start"] + 1.0, (first["start"] + first["end"]) / 2)
    make_thumbnail(out_mp4, video_dir / "miniature.jpg", thumb_at)
    (video_dir / "credits.txt").write_text(credits_text(timeline, catalog), encoding="utf-8")
    for L in timeline["lines"]:
        if L.get("qa", {}).get("problems"):
            print(f"[⚠ à écouter] réplique {L['index']} « {L['text']} » : {', '.join(L['qa']['problems'])}")
    print(f"[fini] {out_mp4} en {time.time() - t0:.0f} s")
    if not args.preview and not args.garder:
        from .menage import nettoyer
        nettoyer(video_dir, "3d")
    return 0


if __name__ == "__main__":
    sys.exit(main())
