"""Vérification de l'environnement (étape 0 du rapport) : uv run python tools/check_env.py"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OK, KO, INFO = "  [OK]", "  [!!]", "  [--]"
IA = ROOT / "assets" / "ia"
MODELES = ROOT / "tools" / "comfy" / "ComfyUI" / "models"
POIDS = (".safetensors", ".gguf", ".pth", ".pt", ".ckpt", ".bin", ".onnx")
LIBRE_MIN = 12                     # Go à garder libres sur le disque


def run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=120).stdout
    except Exception as e:  # noqa: BLE001
        return f"ERREUR {e}"


def _textes(x) -> list[str]:
    """Toutes les chaînes d'une structure JSON ou YAML."""
    if isinstance(x, dict):
        x = list(x.values())
    return [t for v in x for t in _textes(v)] if isinstance(x, list) else [x] if isinstance(x, str) else []


def modeles_voulus(ia: Path = IA, profil: str = "p6") -> dict[str, list[str]] | None:
    """{fichier de modèle: workflows qui s'en servent} pour un profil ; None sans profils.yaml ou sans ce profil."""
    import yaml
    f = ia / "profils.yaml"
    p = ((yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("profils") or {}).get(profil) if f.exists() else None
    if p is None:
        return None
    wf = {w.stem: json.loads(w.read_text(encoding="utf-8")) for w in sorted((ia / "workflows").glob("*.json"))}
    out: dict[str, list[str]] = {}
    for nom in sorted({*wf, *(k for k, v in p.items() if isinstance(v, dict))}):
        reglages = p.get(nom) or {}
        entrees = [{**n.get("inputs", {}), **(reglages.get((n.get("_meta") or {}).get("title")) or {})}
                   for n in wf.get(nom, {}).values() if isinstance(n, dict)]
        for t in _textes([entrees, reglages]):
            if t.lower().endswith(POIDS) and nom not in out.setdefault(t, []):
                out[t].append(nom)
    return out


def verifier_modeles(ia: Path = IA, modeles: Path = MODELES, profil: str = "p6") -> int:
    voulus = modeles_voulus(ia, profil)
    if voulus is None:
        print(INFO, f"Modèles ia : pas de profil {profil} dans assets/ia/profils.yaml")
        return 0
    presents = {f.name for f in modeles.rglob("*") if f.is_file()} if modeles.is_dir() else set()
    absents = {m: w for m, w in voulus.items() if Path(m.replace("\\", "/")).name not in presents}
    for m, w in absents.items():
        print(KO, f"Modèle ia absent : {m} (workflows {', '.join(w)})")
    if not absents:
        print(OK, f"Modèles ia ({profil}) : {len(voulus)} fichiers présents")
    return len(absents)


def verifier_comfy() -> int:
    """ComfyUI n'est allumé que pendant un rendu : éteint, ce n'est pas une erreur."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from vidpipe import comfy
    try:
        print(OK, "ComfyUI", comfy.etat().get("system", {}).get("comfyui_version", "?"), "répond sur", comfy.url_base())
    except comfy.ServeurInjoignable:
        installe = (MODELES.parent / "main.py").exists()
        print(INFO, "ComfyUI éteint (normal hors rendu ; tools/comfy/start.ps1)" if installe else "ComfyUI non installé (nécessaire seulement au style ia)")
    except comfy.ComfyErreur as e:
        print(KO, "ComfyUI répond mal :", e)
        return 1
    return 0


def verifier_disque() -> int:
    libre = shutil.disk_usage(ROOT).free / 1e9
    print(OK if libre >= LIBRE_MIN else KO, f"Espace libre : {libre:.0f} Go ({LIBRE_MIN} Go à garder)")
    return int(libre < LIBRE_MIN)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    bad = 0
    print("Python pipeline :", sys.version.split()[0])

    # GPU NVIDIA
    smi = shutil.which("nvidia-smi")
    if smi:
        print(OK, "NVIDIA :", run([smi, "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"]).strip())
    else:
        out = run(["powershell", "-NoProfile", "-Command",
                   "(Get-CimInstance Win32_VideoController).Name -join ', '"]).strip()
        print(KO, f"nvidia-smi introuvable. Cartes vues par Windows : {out}")
        print("       → Sur ce portable : désactiver le mode GPU « Eco » (Armoury Crate / G-Helper),")
        print("         puis installer le pilote NVIDIA Studio si la RTX n'apparaît toujours pas.")
        bad += 1

    blender = ROOT / "tools" / "blender" / "blender.exe"
    if blender.exists():
        v = run([str(blender), "-b", "--factory-startup", "--python-expr",
                 "import bpy;print('BLV',bpy.app.version_string);"
                 "p=bpy.context.preferences.addons['cycles'].preferences;"
                 "[print('DEV',t,[d.name for d in p.get_devices_for_type(t)]) for t in ('OPTIX','CUDA','HIP')]"])
        for line in v.splitlines():
            if line.startswith(("BLV", "DEV")):
                print(OK, "Blender", line[4:])
    else:
        print(KO, "Blender absent :", blender); bad += 1

    rh = ROOT / "tools" / "rhubarb" / "rhubarb.exe"
    print(OK if rh.exists() else KO, "Rhubarb", run([str(rh), "--version"]).strip() if rh.exists() else "absent")
    bad += not rh.exists()

    ff = shutil.which("ffmpeg")
    if ff:
        filters = run([ff, "-hide_banner", "-filters"])
        missing = [f for f in ("ass", "rubberband", "loudnorm", "sidechaincompress") if f" {f} " not in filters]
        print(OK if not missing else KO, "FFmpeg", "filtres manquants : " + ", ".join(missing) if missing else "filtres OK")
        bad += bool(missing)
    else:
        print(KO, "FFmpeg absent"); bad += 1

    for v in ("fr_FR-siwis-medium", "fr_FR-upmc-medium"):
        p = ROOT / "assets" / "voices" / f"{v}.onnx"
        print(OK if p.exists() else KO, "Voix", v); bad += not p.exists()

    try:
        import torch  # noqa: F401  (étape 5, Chatterbox)
        print(OK, "torch", torch.__version__, "CUDA" if torch.cuda.is_available() else "CPU seulement")
    except ImportError:
        print("  [--] torch non installé (nécessaire seulement pour Chatterbox, étape 5)")

    bad += verifier_disque() + verifier_comfy() + verifier_modeles()

    print("\nRésultat :", "tout est prêt" if not bad else f"{bad} point(s) à corriger")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
