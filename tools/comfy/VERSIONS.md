# ComfyUI : versions figées

Installation à part de l'environnement `uv` du projet ; tout ce dossier est ignoré par git, sauf ce fichier, `requirements.lock.txt`, `start.ps1` et `stop.ps1`.

| Élément | Version | Commit |
|---|---|---|
| ComfyUI | v0.50.0 | `908b255d84823bcd8449ce149bdd1ef3706a6490` |
| ComfyUI-GGUF (city96) | main, 12 janvier 2026 | `6ea2651e7df66d7585f6ffee804b20e92fb38b8a` |
| Python | 3.12.13 | |
| torch / torchvision | 2.14.1+cu130 / 0.29.1+cu130 | |

Paquets exacts : `requirements.lock.txt`.

## Réinstaller
```bash
cd tools/comfy
git clone --depth 1 --branch v0.50.0 https://github.com/Comfy-Org/ComfyUI ComfyUI
git clone https://github.com/city96/ComfyUI-GGUF ComfyUI/custom_nodes/ComfyUI-GGUF
git -C ComfyUI/custom_nodes/ComfyUI-GGUF checkout 6ea2651e7df66d7585f6ffee804b20e92fb38b8a
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe --index-url https://download.pytorch.org/whl/cu130 torch==2.14.1+cu130 torchvision==0.29.1+cu130
uv pip install --python .venv/Scripts/python.exe -r requirements.lock.txt --extra-index-url https://download.pytorch.org/whl/cu130
```

## Utiliser
```powershell
powershell -ExecutionPolicy Bypass -File tools/comfy/start.ps1
uv run python -m vidpipe.comfy
powershell -ExecutionPolicy Bypass -File tools/comfy/stop.ps1
```

## À savoir
- Torch doit rester en CUDA 13.0 ou plus : avec cu126, ComfyUI 0.50 avertit que « les performances seront très mauvaises ». L'avertissement a disparu avec cu130 (vérifié le 26 décembre 2026).
- Ne jamais lancer `start.ps1` dans un tube ou une redirection PowerShell (`| ...`, `> fichier`) : ComfyUI hérite du tube et la commande ne rend pas la main. `tools/banc_ia.py` s'en charge.
- `--lowvram` ne fait rien tant que la mémoire dynamique (DynamicVRAM) est active, ce qui est le cas ici. Pour comparer : `start.ps1 -Options '--disable-dynamic-vram'`.
- Les adresses de l'API commencent par `/api` ; les anciennes, sans préfixe, vont disparaître.

## Modèles
`bash tools/comfy/telecharger.sh klein` puis `wan`, et `parole` pour l'essai S2V (reprenable, taille et SHA256 vérifiés). Licences lues sur les pages Hugging Face le 26 décembre 2026.

| Fichier | Dossier | Source | Octets | Licence |
|---|---|---|---|---|
| `flux-2-klein-4b-Q5_K_M.gguf` | unet | unsloth/FLUX.2-klein-4B-GGUF | 3 073 368 640 | Apache 2.0 |
| `qwen_3_4b_fp4_flux2.safetensors` | text_encoders | Comfy-Org/Flux-2-Klein-4B | 3 848 213 998 | Apache 2.0 |
| `flux2-vae.safetensors` | vae | Comfy-Org/Flux-2-Klein-4B | 336 211 292 | Apache 2.0 |
| `Wan2.2-I2V-A14B-{High,Low}Noise-Q3_K_S.gguf` | unet | QuantStack/Wan2.2-I2V-A14B-GGUF | 2 x 6 515 012 096 | Apache 2.0 |
| `wan2.2_i2v_A14b_high_noise_lora_rank64_lightx2v_4step_1022.safetensors` | loras | lightx2v/Wan2.2-Distill-Loras | 634 645 944 | Apache 2.0 |
| `wan2.2_i2v_A14b_low_noise_lora_rank64_lightx2v_4step_1022.safetensors` | loras | lightx2v/Wan2.2-Distill-Loras | 739 472 104 | Apache 2.0 |
| `umt5-xxl-encoder-Q5_K_M.gguf` | text_encoders | city96/umt5-xxl-encoder-gguf | 4 145 878 880 | Apache 2.0 |
| `wan_2.1_vae.safetensors` | vae | Comfy-Org/Wan-2.2 | 253 815 318 | Apache 2.0 |
| `Wan2.2-S2V-14B-Q2_K.gguf` (essai parole) | unet | QuantStack/Wan2.2-S2V-14B-GGUF | 9 510 925 920 | Apache 2.0 |
| `wav2vec2_large_english_fp16.safetensors` (essai parole) | audio_encoders | Comfy-Org/Wan-2.2 | 630 997 322 | Apache 2.0 |
| `wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors` (essai parole) | loras | Comfy-Org/Wan-2.2, d'après lightx2v/Wan2.2-Lightning | 1 226 977 424 | Apache 2.0 |

Deux dépôts Comfy-Org ont été renommés : `flux2-klein-4B` → `Flux-2-Klein-4B`, `Wan_2.2_ComfyUI_Repackaged` → `Wan-2.2`.
