"""Fenêtre « en direct » du style 2D : montre le travail pendant qu'il se fait.

    uv run python -m vidpipe.direct            # ouvre la fenêtre (une seule à la fois)
    direct.dire("Rendu", dossier=..., total=1600)   # ce qu'elle doit montrer
Avec `dossier`, elle joue les images dans l'ordre dès qu'elles sont dessinées ; avec `image`, elle recharge le fichier à chaque changement ; avec `log`, elle montre les dernières lignes.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from .catalog import ROOT

ETAT, VIE = ROOT / "out" / "_direct.json", ROOT / "out" / "_direct.vivant"


def dire(etape: str, **quoi) -> None:
    ETAT.parent.mkdir(exist_ok=True)
    tmp = ETAT.with_suffix(".tmp")
    tmp.write_text(json.dumps({"etape": etape, "n": time.time(), **{k: str(v) if isinstance(v, Path) else v for k, v in quoi.items()}}, ensure_ascii=False), encoding="utf-8")
    for _ in range(20):                    # Windows refuse le remplacement pendant que la fenêtre lit
        try:
            tmp.replace(ETAT)
            return
        except PermissionError:
            time.sleep(.05)


def ouvrir() -> None:
    """Ouvre la fenêtre si elle ne l'est pas déjà ; elle reste ouverte à la fin du travail."""
    if VIE.exists() and time.time() - VIE.stat().st_mtime < 4:
        return
    subprocess.Popen([sys.executable, "-m", "vidpipe.direct"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def main() -> None:
    import tkinter as tk

    from PIL import Image, ImageTk
    r = tk.Tk()
    r.title("vidpipe en direct")
    r.configure(bg="#15101C")
    hh = min(960, r.winfo_screenheight() - 190)
    r.geometry(f"{max(560, hh * 9 // 16 + 40)}x{hh + 100}+40+20")
    r.attributes("-topmost", True)
    r.after(2500, lambda: r.attributes("-topmost", False))
    titre = tk.Label(r, fg="#FFC928", bg="#15101C", font=("Segoe UI", 16, "bold"), text="En direct")
    info = tk.Label(r, fg="#FFF9EC", bg="#15101C", font=("Segoe UI", 11))
    vue = tk.Label(r, bg="#15101C", fg="#FFF9EC", font=("Consolas", 11), justify="left")
    titre.pack(pady=(8, 0)); info.pack(); vue.pack(expand=True)
    s = dict(n=None, e={}, f=1, vu=None)

    def montre(p):
        with Image.open(p) as im:
            im = im.convert("RGB")
            im.thumbnail((r.winfo_width() - 16, r.winfo_height() - 90))
            s["photo"] = ImageTk.PhotoImage(im)
        vue.configure(image=s["photo"], text="")

    def tour():
        t0 = time.time()
        try:
            VIE.touch()
            if ETAT.exists():
                e = json.loads(ETAT.read_text(encoding="utf-8"))
                if e["n"] != s["n"]:
                    s.update(n=e["n"], e=e, f=1, vu=None)
                    titre.configure(text=e["etape"]); info.configure(text=e.get("detail", ""))
            e = s["e"]
            if e.get("dossier"):
                p = Path(e["dossier"]) / f"{s['f']:05d}.jpg"
                if p.exists():
                    montre(p); info.configure(text=f"image {s['f']} / {e['total']}"); s["f"] += 1
            elif e.get("image") and (m := Path(e["image"]).stat().st_mtime) != s["vu"]:
                montre(e["image"]); s["vu"] = m
            elif e.get("log") and Path(e["log"]).exists():
                vue.configure(image="", text="\n".join(x[:62] for x in Path(e["log"]).read_text(encoding="utf-8", errors="replace").splitlines()[-28:]))
        except (OSError, ValueError):
            pass                                   # fichier en cours d'écriture : au tour suivant
        r.after(max(1, int(1000 * (1 / 24 if s["e"].get("dossier") else .3) - 1000 * (time.time() - t0))), tour)

    tour()
    r.mainloop()
    VIE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
