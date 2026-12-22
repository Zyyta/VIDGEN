"""Vérification de l'environnement (étape 0 du rapport) : uv run python tools/check_env.py"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OK, KO = "  [OK]", "  [!!]"


def run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=120).stdout
    except Exception as e:  # noqa: BLE001
        return f"ERREUR {e}"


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

    print("\nRésultat :", "tout est prêt" if not bad else f"{bad} point(s) à corriger")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
