# ComfyUI : versions figées

Installation à part de l'environnement `uv` du projet ; tout ce dossier est ignoré par git, sauf ce fichier, `requirements.lock.txt`, `start.ps1` et `stop.ps1`.

| Élément | Version | Commit |
|---|---|---|
| ComfyUI | v0.50.0 | `908b255d84823bcd8449ce149bdd1ef3706a6490` |
| ComfyUI-GGUF (city96) | main, 12 janvier 2026 | `6ea2651e7df66d7585f6ffee804b20e92fb38b8a` |
| Python | 3.12.13 | |
| torch / torchvision | 2.14.1+cu126 / 0.29.1+cu126 | |

Paquets exacts : `requirements.lock.txt`.

## Réinstaller
```bash
cd tools/comfy
git clone --depth 1 --branch v0.50.0 https://github.com/Comfy-Org/ComfyUI ComfyUI
git clone https://github.com/city96/ComfyUI-GGUF ComfyUI/custom_nodes/ComfyUI-GGUF
git -C ComfyUI/custom_nodes/ComfyUI-GGUF checkout 6ea2651e7df66d7585f6ffee804b20e92fb38b8a
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe --index-url https://download.pytorch.org/whl/cu126 torch==2.14.1+cu126 torchvision==0.29.1+cu126
uv pip install --python .venv/Scripts/python.exe -r requirements.lock.txt --extra-index-url https://download.pytorch.org/whl/cu126
```

## Utiliser
```powershell
powershell -ExecutionPolicy Bypass -File tools/comfy/start.ps1
uv run python -m vidpipe.comfy
powershell -ExecutionPolicy Bypass -File tools/comfy/stop.ps1
```

## À savoir
- Au démarrage, ComfyUI 0.50 avertit que les performances seront très mauvaises avec CUDA 12.6 et demande CUDA 13.0 ou plus. À régler avant de mesurer quoi que ce soit (torch 2.14.1+cu130 existe, 1,99 Go).
- `--lowvram` ne fait rien tant que la mémoire dynamique (DynamicVRAM) est active, ce qui est le cas ici. Pour comparer : `start.ps1 -Options '--disable-dynamic-vram'`.
- Les adresses de l'API commencent par `/api` ; les anciennes, sans préfixe, vont disparaître.
