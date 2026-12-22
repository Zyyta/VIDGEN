# vidpipe : vidéos courtes 3D cartoon, 100 % locales

Scénario YAML (écrit par Claude) → voix Piper → lip-sync Rhubarb → scène Blender 5.2 → sous-titres ASS + mixage → MP4 vertical 1080×1920.
Étude complète et choix techniques : [`rapport.md`](rapport.md). Formats d'échange entre modules : [`CONTRACTS.md`](CONTRACTS.md).

## Utilisation
```bash
uv run python tools/check_env.py                                   # vérifie l'installation
uv run python -m vidpipe.generate "Pourquoi le ciel est bleu"      # Claude écrit scripts/pourquoi_le_ciel_est_bleu.yaml
uv run python -m vidpipe.run scripts/proto.yaml --preview          # aperçu rapide (Workbench 540×960, ~40 s)
uv run python -m vidpipe.run scripts/proto.yaml                    # rendu final Eevee → out/proto/final.mp4
uv run python -m vidpipe.run scripts/x.yaml --validate-only        # vérifie un scénario
uv run python -m vidpipe.run scripts/x.yaml --frames 100 130       # rend quelques images (contrôle visuel)
uv run pytest                                                      # tests automatiques
```
`generate` accepte `--duration 65` (TikTok Creator Rewards : > 60 s), `--render --preview` pour enchaîner, `--print-prompt` pour voir le prompt sans appeler Claude.

## Moteur « film » (recommandé : personnages de film d'animation)

```bash
uv run python -m vidpipe.film scripts/foret.yaml --stills   # voix + une image par plan (2 à 5 min) : à regarder d'abord
uv run python -m vidpipe.film scripts/foret.yaml            # vidéo complète (environ 35 min)
bash tools/nuit.sh video1 video2 video3                     # plusieurs vidéos à la suite
uv run python tools/publier.py                              # remplit A_PUBLIER/
```

- Personnages : `rex`, `ellie`, `phil`, `sprite`, `snail` (Blender Studio, CC BY : crédit obligatoire, écrit dans `credits.txt`).
- Décors : `foret_jour`, `foret_nuit`, `foret_feu`, `foret_soir`, `foret_aube` (créés par `blender/forest_set.py --mood …`).
- Voix : Qwen3-TTS (Apache 2.0) dans `tools/qwen/` ; références par émotion dans `assets/voices/qwen/`.
- Champs en plus dans le scénario : `look`, `gesture`, `react`, `place`, `present`, `side`. Émotions `scared`, `sly`, `evil`.
- Les images restent dans `out/<vidéo>/frames` (environ 1,5 Go) : ajoute `--clean` pour les effacer après le montage.
- Conseils de réalisation, vidéo après vidéo : `lecons.md`.

## Arborescence
| Chemin | Rôle |
|---|---|
| `scripts/*.yaml` | Scénarios (`proto.yaml` : prototype ; `venus.yaml` : exemple du rapport) |
| `assets/catalog.yaml` | **Seuls identifiants autorisés** : personnages, voix, décors, animations, sons |
| `prompts/scenario.md` | Prompt de Claude (règles éditoriales) |
| `vidpipe/` | Pipeline Python : schema, timeline, tts, lipsync, words, subs_ass, mix, assemble, run, generate |
| `blender/build_scene.py` | Construit la scène dans Blender à partir de `timeline.json` et rend les images |
| `tools/` | Blender 5.2.5 portable, Rhubarb, générateurs du visage, des effets sonores et de la musique, check_env |
| `out/<vidéo>/` | Sorties : `audio/`, `timeline.json`, `subs.ass`, `mix.wav`, `frames/`, **`final.mp4`**, `miniature.jpg`, **`credits.txt`** (à coller dans la description) |

## Fonctionnement
- **L'audio fixe le temps** : chaque réplique est synthétisée, mesurée, puis les plans sont placés. Le cache (`audio/*.meta.json`) évite de tout refaire quand on modifie une réplique.
- **Contrôle qualité des voix** : whisper transcrit chaque réplique **sans connaître le texte attendu**. Si la transcription s'en éloigne trop, la réplique est refaite (3 essais), puis signalée par `[⚠ à écouter]` à la fin. Scores dans `timeline.json` → `lines[].qa`.
- **Sous-titres** : whisper (CPU) horodate les mots prononcés, réalignés sur le texte affiché (« 225 » reçoit la durée de « deux cent vingt-cinq »).
- **Rendu** : séquence PNG reprenable ; une image interrompue est détectée et refaite ; le dossier est vidé automatiquement si la timeline change.
- **Mise en scène** : `emotion` change le regard, `look_at` tourne le personnage vers un autre, `transition` accepte `cut`, `whip` (balayage flouté) et `fade` (fondu au noir), et chaque plan peut avoir son propre `set`.

## Ajouter des assets
- **Personnage** : ajoute une entrée dans `characters` (`kind: blob` + `color` pour un personnage procédural, ou `file: characters/x.glb`). Les modèles glTF n'ont pas encore de visage animé ni d'animations (voir Prochaines étapes).
- **Voix** : `engine: piper`, `model`, `speaker` (`fr_FR-upmc-medium` : 0 = Jessica, 1 = Pierre), `pitch_semitones`, `length_scale`, `fallback`.
- **Musique** : deux boucles originales (`joyeux`, `mystere`) composées par `tools/make_music.py`. Pour en ajouter une, dépose le fichier dans `assets/music/` et déclare-la dans le catalogue, avec un champ `credit` si la licence l'exige.
- **Licences** : les voix sont en CC BY 4.0 (Siwis) et CC BY-SA 4.0 (Pierre, Jessica). Usage commercial permis, **crédit obligatoire** : c'est le contenu de `credits.txt`.

## Voir le travail en direct dans Blender
```bash
uv run python -m vidpipe.run scripts/oeuf_ou_poule.yaml --watch   # la scène se joue en boucle avec le son, sans rendu
uv run python -m vidpipe.run scripts/oeuf_ou_poule.yaml --live    # rendu final visible image par image, puis montage
```
- `--watch` : Espace = pause, clic milieu et molette = tourner autour de la scène. Les sous-titres n'y sont pas (ils sont ajoutés au montage). Ferme cette fenêtre avant un rendu : elle le ralentit nettement.
- `--live` : Blender se ferme seul à la fin. Si tu fermes la fenêtre avant, relance la même commande : le rendu reprend où il en était.

## Performances mesurées (RTX 4050 Laptop 6 Go, Ryzen 5 7535HS)
Aperçu : 0,07 s par image. Final Eevee : 0,3 à 0,45 s par image, soit environ 10 à 15 min pour une vidéo d'une minute. Le rendu est réservé à la carte NVIDIA : si elle est coupée (mode « Eco »), il s'arrête aussitôt avec un message au lieu de passer sur la puce AMD (`blender/gpu_guard.py`).

## Prochaines étapes
Le pipeline est complet pour des personnages « blob ». Améliorations possibles :
1. **Personnages glTF** (Quaternius, CC0) : l'import fonctionne, mais sans visage animé ni animations du corps.
2. **Voix Chatterbox** (MIT) : plus expressives, mais il faut installer Torch (~3 Go) et enregistrer des voix de référence avec l'accord des personnes. 6 Go de VRAM : à tester.
3. **Décors 3D** : aujourd'hui un fond uni coloré ; `sets.<id>.file` (.blend) n'est pas encore lu.
