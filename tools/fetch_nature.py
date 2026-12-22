"""Télécharge les plantes, rochers et textures CC0 de Poly Haven utilisés par les décors de forêt (glTF, 1K)."""
import json, urllib.request
from pathlib import Path
OUT = Path(__file__).resolve().parent.parent / "assets" / "nature"
MODELS = ["fern_02", "tree_stump_01", "rock_moss_set_01", "dead_tree_trunk", "shrub_02", "shrub_03",
          "periwinkle_plant", "shrub_sorrel_01", "weed_plant_02"]
TEXTURES = ["bark_brown_02", "forrest_ground_01"]
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "asset-fetch"}), timeout=90).read()
def save(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(get(url))
for m in MODELS:
    g = json.loads(get(f"https://api.polyhaven.com/files/{m}"))["gltf"]["1k"]["gltf"]
    d = OUT / m
    save(g["url"], d / f"{m}.gltf")
    for rel, f in g["include"].items():
        assert ".." not in rel
        save(f["url"], d / rel)
    print("modele", m)
for t in TEXTURES:
    f = json.loads(get(f"https://api.polyhaven.com/files/{t}"))
    for k in ("Diffuse", "nor_gl", "Rough"):
        save(f[k]["1k"]["jpg"]["url"], OUT / t / f"{k}.jpg")
    print("texture", t)
h = json.loads(get("https://api.polyhaven.com/files/mossy_forest"))
save(h["hdri"]["2k"]["hdr"]["url"], OUT / "mossy_forest_2k.hdr")
