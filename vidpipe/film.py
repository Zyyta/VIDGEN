"""Pipeline « film » : scénario YAML → vidéo avec les personnages Blender Studio et les voix Qwen.

    uv run python -m vidpipe.film scripts/foret.yaml            # vidéo complète
    uv run python -m vidpipe.film scripts/foret.yaml --audio    # voix + minutage seulement
    uv run python -m vidpipe.film scripts/foret.yaml --stills   # une image par plan (contrôle rapide)
    uv run python -m vidpipe.film scripts/foret.yaml --refaire  # nouveau rendu ; l'ancien dossier est renommé, puis supprimé une fois la nouvelle vidéo vérifiée
    uv run python -m vidpipe.film scripts/foret.yaml --garder   # garde les images ; sinon vidpipe.menage les supprime à la fin

Codes de sortie : 0 terminé, 1 échec (relancer reprend le rendu), 2 décision à prendre (relancer ne changera rien).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import menage
from .blender_runner import BLENDER, GPU_GUARD, ROOT, blender_lock
from .catalog import load_catalog
from .timeline import ScenarioError, build_timeline, write_timeline
from .run import credits_text, load_script

RENDERER = ROOT / "blender" / "film.py"
ENQUETE = ROOT / "blender" / "enquete.py"        # univers « interrogatoire » : personnages et décor construits par le script
STAMP = "empreinte.json"             # rangée DANS frames/ : elle suit le dossier quand on le renomme
LABELS = {"scenario": "le découpage, le jeu ou le minutage (scénario ou voix)", "moteur": "le moteur de rendu (blender/film.py)",
          "decor": "un décor", "personnages": "un personnage", "objets": "un objet (props)", "reglages": "les réglages --samples ou --percent"}


class Decision(RuntimeError):
    """Arrêt volontaire : à l'utilisateur de choisir, relancer la même commande ne servirait à rien."""


# --- empreinte du rendu : uniquement ce dont dépend l'image -------------------------------------------------
_NOT_PICTURE = {"description", "license", "credit", "default_voice", "qa"}
_FILES: dict[Path, str] = {}


def _file_hash(p: Path) -> str:
    if p not in _FILES:
        _FILES[p] = hashlib.sha1(p.read_bytes()).hexdigest()[:16] if p.exists() else "absent"
    return _FILES[p]


def frames_name(style: str) -> str:
    return "frames" if style == "3d" else f"frames_{style}"


def picture_fields(tl: dict, source: str) -> dict:
    """La timeline réduite aux champs que le moteur lit : ceux dont le nom est cité dans son code source.
    Sous-titres, titre, musique et effets n'y sont pas : les modifier garde les images."""
    from .words import norm_subtokens
    read = set(re.findall(r"""["'](\w+)["']""", source)) - _NOT_PICTURE
    keep = lambda d: {k: v for k, v in d.items() if k in read}
    top = keep({k: v for k, v in tl.items() if k not in ("cast", "shots", "lines", "set", "duration", "music", "captions", "title")})
    top["cast"] = [{k: c[k] for k in ("id", "character", "mark")} for c in tl["cast"]]
    top["shots"] = []
    for s in tl["shots"]:
        t = keep({k: v for k, v in s.items() if k not in ("sfx", "overlay")})
        t["set_spec"] = keep(s["set_spec"])
        if "props" in s:
            t["props"] = [{**p, "spec": {k: v for k, v in p["spec"].items() if k not in _NOT_PICTURE}} for p in s["props"]]
        top["shots"].append(t)
    top["lines"] = []
    for L in tl["lines"]:
        t = keep(L)
        if "wav" in t:
            t["wav"] = _file_hash(ROOT / L["wav"])
        if "words" in t:                      # une virgule ou un accent corrigé dans un sous-titre ne change pas l'image
            t["words"] = [[norm_subtokens(w["text"]), w["start"], w["end"]] for w in L["words"]]
        if "text" in t:
            t["text"] = norm_subtokens(L["text"])
        top["lines"].append(t)
    return top


def fingerprint_2d(tl: dict) -> dict[str, str]:
    from . import dessin
    source = "".join((ROOT / "vidpipe" / n).read_text(encoding="utf-8") for n in ("dessin.py", "dessin_nuit.py", "dessin_serie.py", "jeu.py"))
    sha = lambda x: hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    return {"scenario": sha(picture_fields(tl, source)), "moteur": sha(source), "decor": sha(sorted({s["set"] for s in tl["shots"]})),
            "personnages": sha(sorted(c["character"] for c in tl["cast"])), "objets": sha(sorted({p["id"] for s in tl["shots"] for p in s.get("props", [])})), "reglages": "2d"}


def fingerprint(tl: dict, catalog: dict, samples: str, percent: str) -> dict[str, str]:
    own = any(catalog["sets"][s["set"]].get("engine") == "enquete" for s in tl["shots"])
    source = "".join(p.read_text(encoding="utf-8") for p in ([ENQUETE, ENQUETE.parent / "design" / "kit.py"] if own else [RENDERER]))
    sha = lambda x: hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    kinds = sorted({c["character"] for c in tl["cast"]})
    files = dict(re.findall(r'"(\w+)": dict\(file="([^"]+)"', source))
    props = sorted({p["spec"]["file"] for s in tl["shots"] for p in s.get("props", [])})
    return {"scenario": sha(picture_fields(tl, source)), "moteur": sha(source),
            "decor": sha([_file_hash(ROOT / catalog["sets"][k]["file"]) if catalog["sets"][k].get("file") else k for k in sorted({s["set"] for s in tl["shots"]})]),
            "personnages": sha([_file_hash(ROOT / "assets/studio" / files[k]) if k in files else k for k in kinds]),
            "objets": sha([_file_hash(ROOT / f) for f in props]), "reglages": sha([str(samples), str(percent)])}


def prepare_frames(d: Path, now: dict[str, str], redo: bool = False, name: str = "frames") -> Path:
    """Dossier d'images prêt à compléter. N'efface jamais rien : garde, renomme (``redo``) ou s'arrête."""
    frames, old_stamp = d / name, d / f"{name}.stamp"
    n = len(list(frames.glob("[0-9]*.jpg"))) if frames.exists() else 0
    if n and redo:
        base = f"{name}_ancien_{time.strftime('%Y%m%d-%H%M%S')}"
        dst = d / base
        i = 1
        while dst.exists():
            i += 1
            dst = d / f"{base}-{i}"
        frames.rename(dst)
        if old_stamp.exists():
            old_stamp.replace(dst / old_stamp.name)
        print(f"[refaire] {n} anciennes images gardées dans {dst} (supprimées quand la nouvelle vidéo sera vérifiée, sauf avec --garder)", flush=True)
        n = 0
    if n:
        end = (f"  Rien n'a été effacé. Pour tout rendre à nouveau : ajouter --refaire ({frames.name}/ sera renommé, pas supprimé).")
        try:
            before = json.loads((frames / STAMP).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Decision(f"{n} images existent dans {frames}, mais elles datent d'avant le contrôle de reprise : "
                           f"impossible de savoir si elles vont avec la version actuelle.\n{end}") from None
        if changed := [LABELS[k] for k in now if before.get(k) != now[k]]:
            raise Decision(f"{n} images existent dans {frames}, mais ceci a changé depuis : {' ; '.join(changed)}.\n"
                           f"  Continuer mélangerait deux versions dans la même vidéo.\n{end}")
        print(f"[reprise] {n} images déjà prêtes, elles sont gardées", flush=True)
    frames.mkdir(parents=True, exist_ok=True)
    (frames / STAMP).write_text(json.dumps(now, indent=1), encoding="utf-8")
    return frames


def film_credits(tl: dict, catalog: dict) -> str:
    """Crédits obligatoires : personnages, objets, voix et musique, avec le lien de licence et la mention de modification."""
    lines = [catalog["characters"][c["character"]].get("credit") for c in tl["cast"]]
    lines += [p["spec"].get("credit") for s in tl["shots"] for p in s.get("props", [])]
    lines += credits_text(tl, catalog).splitlines()
    lines = list(dict.fromkeys(x for x in lines if x))
    if any("CC BY 4.0" in x for x in lines):
        lines += ["Personnages modifiés (poses, animation, éclairage)", "Licence CC BY 4.0 : https://creativecommons.org/licenses/by/4.0/"]
    return "\n".join(lines) + "\n"


def blender(set_id: str, catalog: dict, tl: Path, out: Path, extra: list[str]) -> None:
    cmd = [str(BLENDER), *(["--window-geometry", "80", "60", "1100", "900"] if "--live" in extra else ["-b"]), "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
           *([str(ROOT / catalog["sets"][set_id]["file"])] if catalog["sets"][set_id].get("file") else []), "-P", str(GPU_GUARD),
           "-P", str(ENQUETE if catalog["sets"][set_id].get("engine") == "enquete" else RENDERER), "--",
           "--timeline", str(tl.resolve()), "--out", str(out.resolve()), "--set", set_id, *extra]
    tail: list[str] = []
    with blender_lock() as note:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        try:
            note(p.pid)
            for line in p.stdout:
                line = line.rstrip()
                if line and not line.startswith(("Saved: ", "Time: ")):    # deux lignes par image : elles noyaient l'erreur
                    tail = (tail + [line])[-40:]
                if line.startswith("[film]") or "rror:" in line:
                    print("   ", line, flush=True)
            p.wait()
        finally:
            if p.poll() is None:                           # Ctrl+C : pas de Blender orphelin
                p.kill()
                p.wait()
    if p.returncode:
        raise RuntimeError(f"Blender a échoué (code {p.returncode}) :\n" + "\n".join(tail))


def contact_sheet(files: list[Path], out: Path, w: int = 270, cols: int = 8) -> None:
    from PIL import Image
    h = w * 16 // 9
    m = Image.new("RGB", (w * min(cols, len(files)), h * ((len(files) + cols - 1) // cols)))
    for i, f in enumerate(files):
        m.paste(Image.open(f).convert("RGB").resize((w, h)), (w * (i % cols), h * (i // cols)))
    m.save(out, quality=90)


def _main_2d(a, tl: dict, cat: dict, d: Path, t0: float) -> int:
    """Même suite que la 3D, dessinée par dessin.py ; chaque sortie porte le suffixe _2d."""
    from . import dessin, direct
    from .assemble import assemble, build_ffmpeg_cmd, make_thumbnail
    montre = direct.dire if a.live else lambda *x, **k: None
    if missing := dessin.manquants(tl):
        raise Decision(f"pas encore dessiné en 2D : {', '.join(missing)}. Utiliser --style 3d, ou ajouter le dessin dans vidpipe/dessin.py.")
    if a.stills:
        st = d / "controle_2d"
        shutil.rmtree(st, ignore_errors=True)
        pick = [int(s["start_frame"] + (s["end_frame"] - s["start_frame"]) * .55) for s in tl["shots"]]
        dessin.rendre(tl, st, pick)
        contact_sheet([st / f"{f:05d}.jpg" for f in pick], d / "controle_2d.jpg")
        montre("Une image par plan", image=d / "controle_2d.jpg", detail="vérification avant le rendu")
        print(f"[controle] {d / 'controle_2d.jpg'} en {time.time() - t0:.0f} s", flush=True)
        return 0
    if a.extrait:
        n = min(tl["total_frames"], round(a.extrait * tl["fps"]))
        shutil.rmtree(d / "extrait_2d", ignore_errors=True)
        montre("Extrait en cours de dessin", dossier=d / "extrait_2d", total=n)
        dessin.rendre(tl, d / "extrait_2d", range(1, n + 1))
        subprocess.run(build_ffmpeg_cmd(tl["fps"], "extrait_2d/%05d.jpg", d / "extrait_2d.mp4", "subs.ass", "../../assets/fonts", "mix.wav"), cwd=d, check=True)
        print(f"[extrait] {d / 'extrait_2d.mp4'} en {time.time() - t0:.0f} s", flush=True)
        if not a.garder:
            montre("Extrait terminé", detail=str(d / "extrait_2d.mp4"))
            menage.effacer_extrait(d, "2d")
        return 0
    frames = prepare_frames(d, fingerprint_2d(tl), a.refaire, frames_name("2d"))
    montre("Film en cours de dessin", dossier=frames, total=tl["total_frames"])
    dessin.rendre(tl, frames, [f for f in range(1, tl["total_frames"] + 1) if not (frames / f"{f:05d}.jpg").exists()])
    n = len(list(frames.glob("[0-9]*.jpg")))
    if n != tl["total_frames"]:
        raise RuntimeError(f"{n} images sur {tl['total_frames']}")
    assemble(d, tl["fps"], d / "final_2d.mp4", frames_pattern="frames_2d/%05d.jpg")
    make_thumbnail(d / "final_2d.mp4", d / "miniature_2d.jpg", 1.0)
    (d / "credits.txt").write_text(film_credits(tl, cat), encoding="utf-8")
    print(f"[fini] {d / 'final_2d.mp4'} en {time.time() - t0:.0f} s", flush=True)
    if not a.garder:
        montre("Film terminé", image=d / "miniature_2d.jpg", detail=str(d / "final_2d.mp4"))      # la fenêtre lâche les images avant le ménage
        menage.nettoyer(d, "2d")
    return 0


def main() -> int:
    try:
        return _main()
    except Decision as e:
        print(f"[arrêt] {e}", flush=True)
        return 2
    except ScenarioError as e:
        print(f"[scénario à corriger] {e}", flush=True)
        return 2
    except RuntimeError as e:
        print(f"[échec] {e}", flush=True)
        return 1


def _main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("script", type=Path)
    ap.add_argument("--audio", action="store_true")
    ap.add_argument("--style", choices=["2d", "3d"], help="dessin animé 2D ou rendu 3D (sinon : meta.style du scénario, puis 3d)")
    ap.add_argument("--stills", action="store_true")
    ap.add_argument("--extrait", type=float, metavar="S", help="seulement les S premières secondes, montées avec le son")
    ap.add_argument("--refaire", action="store_true", help="nouveau rendu complet ; l'ancien dossier d'images est renommé")
    ap.add_argument("--live", action="store_true", help="montre le travail en direct : fenêtre Blender en 3D, fenêtre vidpipe.direct en 2D")
    ap.add_argument("--garder", action="store_true", help="garde les images et le son intermédiaire ; par défaut, ils sont supprimés une fois la vidéo vérifiée")
    ap.add_argument("--clean", action="store_true", help=argparse.SUPPRESS)      # ancien nom de ce qui se fait maintenant par défaut
    ap.add_argument("--samples", default="3")
    ap.add_argument("--percent", default="125")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    t0 = time.time()
    cat = load_catalog()
    script, errors = load_script(a.script, cat)
    if errors:
        print("Scénario invalide :", *errors, sep="\n  - ")
        return 2
    style = a.style or script.meta.style or "3d"
    if style == "2d" and a.live:
        from . import direct
        direct.ouvrir()
    flat3d = sorted({k for g, ids in (("characters", {c.character for c in script.cast}), ("sets", {script.set, *(s.set for s in script.shots if s.set)})) for k in ids if cat[g].get(k, {}).get("flat")})
    if style == "3d" and flat3d:
        raise Decision(f"dessinés seulement en 2D : {', '.join(flat3d)}. Utiliser --style 2d.")
    d = ROOT / "out" / a.script.stem
    d.mkdir(parents=True, exist_ok=True)
    from .mix import mix_audio
    from .subs_ass import write_ass
    tl = build_timeline(script, cat, d)
    tlp = d / "timeline.json"
    write_timeline(tl, tlp)
    write_ass(tl, d / "subs.ass")
    mix_audio(tl, d / "mix.wav")
    for L in tl["lines"]:
        print(f"  {L['index']:02d} {L['actor']:7s}{L['duration']:5.2f}s fidélité {L['qa'].get('match')} {' '.join(L['qa'].get('problems', []))}")
    print(f"[audio] {tl['duration']:.1f} s, {tl['total_frames']} images, {time.time() - t0:.0f} s", flush=True)
    if a.audio:
        return 0
    if style == "2d":
        return _main_2d(a, tl, cat, d, t0)
    if flat := sorted({p["id"] for s in tl["shots"] for p in s.get("props", []) if not p["spec"].get("file")}):
        raise Decision(f"objets dessinés seulement en 2D : {', '.join(flat)}. Utiliser --style 2d, ou retirer ces objets.")
    if missing := sorted({p["spec"]["file"] for s in tl["shots"] for p in s.get("props", []) if not (ROOT / p["spec"]["file"]).exists()}):
        raise Decision(f"objets absents du disque : {', '.join(missing)}")
    q = ["--samples", a.samples, "--percent", a.percent]
    sets = list(dict.fromkeys(s["set"] for s in tl["shots"]))
    if a.live:
        q.append("--live")
    if a.stills:
        st = d / "controle"
        shutil.rmtree(st, ignore_errors=True)
        pick = {s["id"]: int(s["start_frame"] + (s["end_frame"] - s["start_frame"]) * .55) for s in tl["shots"]}
        for k in sets:
            blender(k, cat, tlp, st, [*q, "--only", ",".join(str(pick[s["id"]]) for s in tl["shots"] if s["set"] == k)])
        contact_sheet([st / f"{pick[s['id']]:05d}.jpg" for s in tl["shots"]], d / "controle.jpg")
        print(f"[controle] {d / 'controle.jpg'} en {time.time() - t0:.0f} s")
        return 0
    if a.extrait:
        from .assemble import build_ffmpeg_cmd
        ex, n = d / "extrait", min(tl["total_frames"], round(a.extrait * tl["fps"]))
        shutil.rmtree(ex, ignore_errors=True)
        for k in sets:
            if todo := [f for s in tl["shots"] if s["set"] == k for f in range(s["start_frame"], min(n, s["end_frame"]) + 1)]:
                blender(k, cat, tlp, ex, [*q, "--only", ",".join(map(str, todo))])
        cmd = build_ffmpeg_cmd(tl["fps"], "extrait/%05d.jpg", d / "extrait.mp4", "subs.ass", "../../assets/fonts", "mix.wav",
                               ["scale={}:{}:flags=lanczos".format(*tl["resolution"])])
        subprocess.run(cmd, cwd=d, check=True)
        print(f"[extrait] {d / 'extrait.mp4'} en {time.time() - t0:.0f} s", flush=True)
        if not a.garder:
            menage.effacer_extrait(d, "3d")
        return 0
    frames = prepare_frames(d, fingerprint(tl, cat, a.samples, a.percent), a.refaire)
    for k in sets:
        if any(not (frames / f"{f:05d}.jpg").exists() for s in tl["shots"] if s["set"] == k for f in range(s["start_frame"], s["end_frame"] + 1)):
            blender(k, cat, tlp, frames, q)
    n = len(list(frames.glob("[0-9]*.jpg")))
    if n != tl["total_frames"]:
        raise RuntimeError(f"{n} images sur {tl['total_frames']}")
    from .assemble import assemble, make_thumbnail
    mp4 = d / "final.mp4"
    assemble(d, tl["fps"], mp4, frames_pattern="frames/%05d.jpg")
    make_thumbnail(mp4, d / "miniature.jpg", 1.0)
    (d / "credits.txt").write_text(film_credits(tl, cat), encoding="utf-8")
    print(f"[fini] {mp4} en {time.time() - t0:.0f} s", flush=True)
    if not a.garder:
        menage.nettoyer(d, "3d")                              # jusqu'à 1,5 Go d'images par vidéo
    return 0


if __name__ == "__main__":
    sys.exit(main())
