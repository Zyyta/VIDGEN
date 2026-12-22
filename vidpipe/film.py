"""Pipeline « film » : scénario YAML → vidéo avec les personnages Blender Studio et les voix Qwen.

    uv run python -m vidpipe.film scripts/foret.yaml            # vidéo complète
    uv run python -m vidpipe.film scripts/foret.yaml --audio    # voix + minutage seulement
    uv run python -m vidpipe.film scripts/foret.yaml --stills   # une image par plan (contrôle rapide)
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .blender_runner import BLENDER, GPU_GUARD, ROOT
from .catalog import load_catalog
from .run import credits_text, load_script


def blender(set_id: str, catalog: dict, tl: Path, out: Path, extra: list[str]) -> None:
    cmd = [str(BLENDER), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
           str(ROOT / catalog["sets"][set_id]["file"]), "-P", str(GPU_GUARD), "-P", str(ROOT / "blender" / "film.py"), "--",
           "--timeline", str(tl.resolve()), "--out", str(out.resolve()), "--set", set_id, *extra]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    tail: list[str] = []
    for line in p.stdout:
        tail = (tail + [line.rstrip()])[-40:]
        if line.startswith("[film]") or "rror:" in line:
            print("   ", line.rstrip(), flush=True)
    if p.wait():
        raise RuntimeError("Blender a échoué :\n" + "\n".join(tail))


def contact_sheet(files: list[Path], out: Path, w: int = 270, cols: int = 8) -> None:
    from PIL import Image
    h = w * 16 // 9
    m = Image.new("RGB", (w * min(cols, len(files)), h * ((len(files) + cols - 1) // cols)))
    for i, f in enumerate(files):
        m.paste(Image.open(f).convert("RGB").resize((w, h)), (w * (i % cols), h * (i // cols)))
    m.save(out, quality=90)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("script", type=Path)
    ap.add_argument("--audio", action="store_true")
    ap.add_argument("--stills", action="store_true")
    ap.add_argument("--clean", action="store_true", help="efface les images après le montage")
    ap.add_argument("--samples", default="3")
    ap.add_argument("--percent", default="125")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    t0 = time.time()
    cat = load_catalog()
    script, errors = load_script(a.script, cat)
    if errors:
        print("Scénario invalide :", *errors, sep="\n  - ")
        return 1
    d = ROOT / "out" / a.script.stem
    d.mkdir(parents=True, exist_ok=True)
    from .mix import mix_audio
    from .subs_ass import write_ass
    from .timeline import build_timeline, write_timeline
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
    q = ["--samples", a.samples, "--percent", a.percent]
    sets = list(dict.fromkeys(s["set"] for s in tl["shots"]))
    if a.stills:
        st = d / "controle"
        shutil.rmtree(st, ignore_errors=True)
        pick = {s["id"]: int(s["start_frame"] + (s["end_frame"] - s["start_frame"]) * .55) for s in tl["shots"]}
        for k in sets:
            blender(k, cat, tlp, st, [*q, "--only", ",".join(str(pick[s["id"]]) for s in tl["shots"] if s["set"] == k)])
        contact_sheet([st / f"{pick[s['id']]:05d}.jpg" for s in tl["shots"]], d / "controle.jpg")
        print(f"[controle] {d / 'controle.jpg'} en {time.time() - t0:.0f} s")
        return 0
    frames = d / "frames"
    stamp = d / "frames.stamp"
    now = tlp.read_text(encoding="utf-8")
    if not stamp.exists() or stamp.read_text(encoding="utf-8") != now:       # scénario modifié : on repart de zéro
        shutil.rmtree(frames, ignore_errors=True)
        stamp.write_text(now, encoding="utf-8")
    for k in sets:
        blender(k, cat, tlp, frames, q)
    n = len(list(frames.glob("[0-9]*.jpg")))
    if n != tl["total_frames"]:
        raise RuntimeError(f"{n} images sur {tl['total_frames']}")
    from .assemble import assemble, make_thumbnail
    mp4 = d / "final.mp4"
    assemble(d, tl["fps"], mp4, frames_pattern="frames/%05d.jpg")
    make_thumbnail(mp4, d / "miniature.jpg", 1.0)
    chars = [cat["characters"][c.character].get("credit") for c in script.cast]
    txt = credits_text(tl, cat).strip()
    (d / "credits.txt").write_text("\n".join(dict.fromkeys(x for x in [*chars, *txt.splitlines()] if x)) + "\n", encoding="utf-8")
    if a.clean:
        shutil.rmtree(frames)                                 # environ 1,5 Go par vidéo ; à faire après validation
        stamp.unlink()
    print(f"[fini] {mp4} en {time.time() - t0:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
