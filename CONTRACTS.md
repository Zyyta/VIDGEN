# Contrats entre modules (vidpipe)

Référence technique partagée. Tout module doit respecter ces formats. Voir `rapport.md` pour le contexte.

## Environnement
- Racine projet : `C:/Users/firas/Desktop/vid` (chemins en `/` dans le code, `pathlib.Path`).
- Python pipeline : venv uv Python 3.12 → `uv run python -m vidpipe.run <script.yaml>`.
- Blender : `tools/blender/blender.exe` (5.2.5 LTS portable). Python embarqué : **aucune dépendance externe**, seulement stdlib + bpy.
- Rhubarb : `tools/rhubarb/rhubarb.exe` (v1.14.0).
- FFmpeg : dans le PATH (8.1 full build).
- Voix Piper : `assets/voices/fr_FR-siwis-medium.onnx`, `assets/voices/fr_FR-upmc-medium.onnx` (`speaker` 0 = Jessica, 1 = Pierre).

## Arborescence
```
vidpipe/            package Python (pipeline, hors Blender)
  schema.py         modèles Pydantic du scénario + validation catalogue
  catalog.py        chargement assets/catalog.yaml
  normalize.py      texte affiché → texte prononcé (nombres…)
  timeline.py       construction de timeline.json
  tts.py            synthèse par réplique
  lipsync.py        Rhubarb → mouth cues
  words.py          horodatage des mots (faster-whisper CPU + alignement)
  subs_ass.py       génération des sous-titres ASS
  mix.py            mixage audio final
  assemble.py       encodage FFmpeg final
  blender_runner.py lancement de Blender en sous-processus
  run.py            orchestrateur CLI
blender/build_scene.py   exécuté DANS Blender
tools/make_face_atlas.py génère assets/faces/*.png
assets/catalog.yaml, assets/faces/, assets/fonts/, assets/music/, assets/sfx/
scripts/*.yaml      scénarios
out/<video_id>/     sorties (audio/, lipsync/, frames/, timeline.json, words.json, subs.ass, mix.wav, final.mp4)
tests/
```

## Conventions de temps
- Toutes les durées en **secondes (float)**, depuis le début de la vidéo (« absolu »), sauf `mouth_cues` et `words` qui sont **relatifs au début de la réplique**.
- Conversion image : `frame = round(t * fps) + 1` (images 1-based), toujours via `vidpipe.timeline.t2f`.
- `fps` = 30, résolution 1080×1920 (aperçu : 540×960). Style ia : 24 et 1080×1080, à écrire dans `meta`.

## timeline.json (produit par `timeline.py`, lu par Blender, mix, subs)
```json
{
  "video_id": "proto",
  "fps": 30,
  "resolution": [1080, 1920],
  "duration": 18.4,
  "total_frames": 552,
  "set": {"id": "studio_pastel", "file": null, "background": [0.98, 0.85, 0.75], "marks": ["left","center","right"]},
  "cast": [
    {"id": "bob", "character": "bob", "mark": "center",
     "spec": {"file": null, "kind": "blob", "color": [0.3, 0.6, 1.0], "face": "default", "height": 1.6}}
  ],
  "music": {"id": "x", "file": "assets/music/x.ogg", "volume_db": -20, "duck": true} ,
  "captions": {"style": "tiktok_bold", "words_per_screen": 3},
  "shots": [
    {"id": "s1", "index": 0, "start": 0.0, "end": 4.1, "start_frame": 1, "end_frame": 123,
     "camera": {"shot_type": "closeup", "target": ["bob"], "move": "push_in", "angle": "eye"},
     "transition": "cut",
     "overlay": {"text": "1 JOUR > 1 AN ?!", "style": "hook"},
     "actions": [{"actor": "bob", "anim": "surprised", "time": 0.0, "frame": 1, "look_at": null}],
     "sfx": [{"id": "whoosh", "file": "assets/sfx/whoosh.wav", "time": 0.0}],
     "line_indices": [0]}
  ],
  "lines": [
    {"index": 0, "shot": "s1", "actor": "bob", "text": "Sur Vénus, 1 jour…", "say": "Sur Vénus, un jour…",
     "emotion": "excited", "emphasis": ["1 jour"],
     "wav": "out/proto/audio/line_00.wav", "start": 0.15, "end": 3.71, "duration": 3.56,
     "start_frame": 6, "end_frame": 112,
     "mouth_cues": [{"start": 0.0, "end": 0.12, "value": "X"}, {"start": 0.12, "end": 0.2, "value": "B"}],
     "words": [{"text": "Sur", "start": 0.02, "end": 0.18}]}
  ]
}
```
- `mouth_cues[].value` ∈ `A B C D E F G H X` (formes Rhubarb étendues). Rempli par `lipsync.py` (liste vide si indisponible).
- `words` : mots du texte **affiché** (`text`), rempli par `words.py`.
- Chemins (`wav`, `file`) relatifs à la racine du projet.

## Style « ia »
Clés de `timeline.json` présentes **seulement** si `meta.style` vaut `ia` (les ajouter ailleurs changerait l'empreinte des rendus existants) :
```json
{"style": "ia", "fps": 24, "resolution": [1080, 1080],
 "shots": [{"gen": {"mode": "talk", "image": "close-up of iris", "motion": "Static camera.", "refs": ["iris"], "plate": "window", "from": null, "seed": null}}]}
```
- `mode` : `silent`, `talk` (exactement une réplique) ou `hold` (image fixe, zoom lent). `refs` : 2 au plus, dans le cast. `plate` : une des `plates` du décor. `from` : un plan **précédent**, dont on reprend la dernière image montrée. Plan de 4,8 s au plus (`schema.PLAN_IA_MAX`).
- Catalogue : personnages et décors `kind: ia`, avec `prompt` (description anglaise envoyée au modèle). Pas de mélange avec un autre univers.
- `assets/ia/cast/<personnage>/{face,q_gauche,q_droit,pied,expr1,expr2}.png` et `assets/ia/sets/<décor>/<plate>.png`.
- `assets/ia/workflows/{still,edit,edit2,i2v}.json` (et `talk.json` s'il existe), au format API de ComfyUI. Nœuds trouvés par `_meta.title`, unique : `prompt`, `graine`, `taille`, `ref1`, `ref2`, `image`, `audio`, `sortie`.
- `assets/ia/profils.yaml` : `entrees` (nom de l'entrée à remplir pour chaque titre) et `profils.<nom>` (`largeur`, `hauteur`, `images_max`, `ips`, puis `<workflow>.<titre>.<entrée>: valeur`). `talk.json` ne sert que si le profil contient `parole: talk`.

Sorties, dans `out/<vidéo>/` :
- `ia/<plan>/<clé>.png|.mp4`, avec `<clé>.json` à côté (demande complète, graine, modèles, durée du calcul). La clé est l'empreinte du workflow rempli ; les images et le son y entrent par leur contenu.
- `ia/<plan>/etat.json` : `images` et `prises`, empreintes de la demande sans la graine. Un résultat n'est proposé que si son `base` y correspond.
- `ia/choix.json` : `images` et `prises` (`{plan: {cle, fichier, decalage, vitesse, provisoire?}}`), `rejets`, `en_file`, `anciens`.
- `frames_ia/%05d.jpg` (exactement `total_frames`), `final_ia.mp4`, `miniature_ia.jpg`, `controle_ia.jpg`. Hors de `ia/`, tout nom propre à ce style contient `_ia` : c'est ce que `menage.py` protège.

Carte graphique : tout travail passe par `vidpipe.gpu.carte(nom, attente)` ou `python -m vidpipe.gpu --nom X -- commande` (verrou `out/gpu.lock`, rendu par Windows si le programme meurt). ComfyUI garde de la mémoire GPU : le démarrer, l'utiliser et l'arrêter sous le même verrou.

Codes de sortie de `vidpipe.film` : 0 terminé, 1 échec (relancer reprend), 2 décision attendue, par exemple un choix à faire.

## Signatures Python
```python
# vidpipe/tts.py
def synthesize_line(text: str, voice: dict, out_wav: Path) -> float  # renvoie la durée (s); voice = entrée catalogue voices[...]
# voice: {"engine": "piper", "model": "assets/voices/fr_FR-siwis-medium.onnx", "speaker": null, "length_scale": 1.0, "pitch_semitones": 0}

# vidpipe/lipsync.py
def mouth_cues(wav: Path, out_json: Path, text: str | None = None) -> list[dict]  # Rhubarb -r phonetic; repli RMS si rhubarb absent

# vidpipe/words.py
def word_times(wav: Path, say: str, text: str) -> list[dict]  # [{text,start,end}] relatifs à la réplique, mots de `text`

# vidpipe/subs_ass.py
def write_ass(timeline: dict, out_ass: Path) -> None

# vidpipe/mix.py
def mix_audio(timeline: dict, out_wav: Path, sample_rate: int = 48000) -> None  # voix + sfx + musique (ducking) + loudnorm -14 LUFS

# vidpipe/assemble.py
def assemble(video_dir: Path, fps: int, out_mp4: Path, frames_pattern: str = "frames/%04d.png", fonts_dir: Path = Path("assets/fonts")) -> None

# vidpipe/blender_runner.py
def render(timeline_json: Path, frames_dir: Path, preview: bool = False) -> None
```

## Blender (`blender/build_scene.py`)
Appel : `tools/blender/blender.exe -b --factory-startup --python-exit-code 1 -P blender/build_scene.py -- --timeline <abs json> --out <abs frames dir> [--preview] [--frames START END]`
- Construit la scène **procéduralement** à partir de `timeline.json` (pas de .blend obligatoire). Si `cast[].spec.file` est un .glb/.gltf, l'importe ; sinon crée un personnage « blob » cartoon procédural.
- Visage : plans « bouche » et « yeux » avec atlas `assets/faces/mouth_atlas.png` (3×3, ordre `A B C D E F G H X` lu ligne par ligne depuis le haut-gauche) et `assets/faces/eyes_atlas.png` (3×3 : open, half, closed, surprised, happy, angry, sad, proud, excited).
- Images de sortie : `<out>/####.png` numérotées comme la timeline (1-based). Final : Eevee 1080×1920 ; `--preview` : Workbench 540×960.
- Vue colorimétrique `Standard`. Pas d'audio dans Blender.
- Couleurs (`set.background`, `spec.color`) : valeurs **sRGB d'affichage** (0–1), converties en linéaire par build_scene.py.
- Options supplémentaires : `--save-blend <abs .blend>`, `--no-render`, `--root <racine>`.
