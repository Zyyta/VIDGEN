"""Arrête Blender si le rendu ne se ferait pas sur la carte NVIDIA (chargé avant le script de scène).

Séparé de build_scene.py exprès : le contenu de ce dernier entre dans l'empreinte des images déjà rendues.
"""
import os

import bpy
import gpu

if bpy.app.background:
    gpu.init()                      # obligatoire en -b avant d'interroger gpu.platform
card, kind = gpu.platform.renderer_get(), gpu.platform.device_type_get()
wanted = os.environ.get("VIDPIPE_GPU", "NVIDIA")        # ne sert qu'à tester le refus
if kind != wanted:
    raise RuntimeError(f"Rendu refusé : Blender utilise « {card} » ({kind}) au lieu de la carte {wanted}. "
                       "Désactiver le mode GPU Eco, puis relancer.")
print(f"[build_scene] GPU : {card}", flush=True)
