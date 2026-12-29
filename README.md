# vidpipe : vidéos courtes 3D cartoon, 100 % locales

Scénario YAML (écrit par Claude) → voix Qwen3-TTS (ou Piper) → lip-sync Rhubarb → scène Blender 5.2 → sous-titres ASS + mixage → MP4 vertical 1080×1920.
Étude complète et choix techniques : [`rapport.md`](rapport.md). Formats d'échange entre modules : [`CONTRACTS.md`](CONTRACTS.md).

Deux moteurs : **`vidpipe.film`** (personnages Blender Studio, à utiliser) et `vidpipe.run` (ancien moteur « blob », qui refuse les scénarios du premier).

## Ancien moteur « blob »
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
uv run python -m vidpipe.film scripts/foret.yaml --refaire  # nouveau rendu ; les anciennes images sont supprimées une fois la nouvelle vidéo vérifiée
bash tools/nuit.sh [--refaire] video1 video2 video3         # plusieurs vidéos à la suite ; affiche OK ou ECHEC
uv run python tools/publier.py                              # remplit A_PUBLIER/
```

- **Deux styles pour l'interrogatoire** : `--style 3d` (Blender, par défaut, environ 30 min) ou `--style 2d` (dessin animé, `vidpipe/dessin.py`, environ 2 min, sans carte graphique). Même scénario, mêmes voix, même son. `meta.style: 2d` dans un scénario fixe son style habituel ; l'option l'emporte. Les sorties 2D portent le suffixe `_2d` et ne remplacent jamais la 3D. `--live` ouvre une fenêtre qui joue le film pendant qu'il se dessine (`vidpipe/direct.py`). Les objets `fleur` et `avocat` n'existent qu'en 2D. Pour publier la version dessinée : `style: 2d` dans la fiche `.publication.yaml`.
- **Univers « chambre »** (2D seulement, `vidpipe/dessin_nuit.py`) : le Cerveau, le Téléphone et le Réveil, la nuit. Épisode : `scripts/une_derniere.yaml`. Série « Ton cerveau la nuit » (`vidpipe/dessin_serie.py`) : `baillement`, `chanson`, `sursaut`, `moustique`, `honte`. `VIDPIPE_2D_PROCESSUS=4` limite le nombre de processus de dessin quand la mémoire manque.
- **Vidéos en anglais** (dessin animé 2D) : `language: en` dans `meta`, et des textes en anglais ; rien d'autre à changer. La voix de chaque personnage est remplacée par sa jumelle anglaise (`X_en`, créée par `tools/qwen/voix_anglaises.py`), les nombres sont lus en anglais, whisper contrôle en anglais et les textes dessinés sont traduits (table `ANGLAIS` de `vidpipe/dessin.py`, à compléter pour un nouveau dessin : `tests/test_anglais.py` signale les oublis). Exemple : `scripts/une_derniere_en.yaml`. Nouveau scénario : `python -m vidpipe.generate "sujet en anglais" --lang en`. Pour publier : `langue: en` dans la fiche. En 3D, le décor garde ses inscriptions en français.
- Ajouter un dessin : une fonction dans `PERSONNAGES` ou `OBJETS` (`vidpipe/dessin.py`) et, pour un personnage, une ligne dans `GEO` (`vidpipe/jeu.py`).
- **Deux univers** : « interrogatoire » (à utiliser : aliments suspects, décor `commissariat`, moteur `blender/enquete.py`, tout est original donc sans crédit de personnage) et « studio » (forêt, `blender/film.py`). Un scénario reste dans un seul univers. Exemple : `scripts/affaire_fraise.yaml`.
- **Extrait** : `--extrait 12` rend et monte les 12 premières secondes avec le son.
- Nouveau suspect : une classe avec `corps()` dans `blender/enquete.py`, une ligne dans `KINDS`, une entrée `kind: enquete` dans le catalogue.
- Personnages « studio » : `rex`, `ellie`, `phil`, `sprite`, `snail` (Blender Studio, CC BY : crédit obligatoire, écrit dans `credits.txt`).
- Décors : `foret_jour`, `foret_nuit`, `foret_feu`, `foret_soir`, `foret_aube` (créés par `blender/forest_set.py --mood …`).
- Voix : Qwen3-TTS (Apache 2.0) dans `tools/qwen/` ; références par émotion dans `assets/voices/qwen/`.
- **Reprise** : relancer la même commande continue un rendu interrompu. Si le jeu, le moteur, un décor, un personnage ou les réglages ont changé, le programme s'arrête et l'explique : rien n'est effacé, `--refaire` relance de zéro. Modifier un sous-titre, la musique ou un effet sonore garde les images (tant que le ménage n'est pas passé).
- **Un seul Blender à la fois** : un deuxième rendu est refusé (`out/blender.lock`, libéré même après un plantage).
- **Objets à l'écran** : `props: [{ id: fraise, at: "word:fraise", duration: 1.3, mode: insert }]` dans un plan. `insert` = plan de coupe, `float` = à côté du personnage. `at` accepte `start`, `end`, `line:N`, `word:mot` ou des secondes. Identifiants : section `props` du catalogue.
- Champs en plus dans le scénario : `look`, `gesture`, `react`, `place`, `present`, `side`. Émotions `scared`, `sly`, `evil`.
- **Ménage automatique** (`vidpipe/menage.py`) : à la fin d'un rendu complet, si la vidéo est lisible, complète et sonore, il ne reste dans `out/<vidéo>/` que `final.mp4`, `miniature.jpg` et `credits.txt` (ou leurs versions `_2d`). Images, voix, son, sous-titres et timeline sont supprimés. `--garder` conserve tout : à utiliser si une retouche ou `tools/remix.py` est prévu, car sinon toute modification refait la vidéo entière, voix comprises.
- `uv run python -m vidpipe.menage` montre ce qui peut partir pour les vidéos déjà faites ; `--supprimer` le supprime.
- Conseils de réalisation, vidéo après vidéo : `lecons.md`.

## Style « ia » : cinématique de jeu vidéo

Fiction en anglais, format carré 1080×1080, 24 images par seconde, sous-titres jaunes. Les images et les mouvements sont calculés sur ce PC par ComfyUI (`tools/comfy/`, à part), puis **c'est toi qui choisis** les meilleurs. Plan d'origine : `PLAN_CUTSCENE_AI.md`.

Une fois : installer ComfyUI (`tools/comfy/VERSIONS.md`), télécharger les modèles (git ne les contient pas ; `uv run python tools/check_env.py` liste ceux qui manquent), puis fabriquer les feuilles de personnages et les vues du décor.
```bash
uv run python -m vidpipe.ia feuilles                        # 3 candidats par vue manquante ; à regarder : candidats/planche.jpg
uv run python -m vidpipe.ia choisir marlo face 2            # prend le candidat n° 2, puis relancer « feuilles » pour la suite
uv run python -m vidpipe.ia feuilles --auto                 # ou : choix provisoires, sans attendre
```
Pour chaque vidéo :
```bash
uv run python -m vidpipe.film scripts/addition.yaml --stills    # voix, puis une image par plan : controle_ia.jpg
uv run python -m vidpipe.film scripts/addition.yaml --choisir   # page locale : choisir les images
uv run python -m vidpipe.film scripts/addition.yaml             # prises des plans dont l'image est choisie (3 par plan)
uv run python -m vidpipe.film scripts/addition.yaml --choisir   # choisir les prises
uv run python -m vidpipe.film scripts/addition.yaml             # montage : out/addition/final_ia.mp4
```
- **Options** : `--takes N` (prises par plan), `--images N` (images par plan), `--auto` (va au bout seul ; ses choix sont marqués « provisoire » et se revoient avec `--choisir`), `--profil p6_mini` (clips plus petits si la mémoire manque), `--port`, `--attente S` (patience si la carte est prise). `--extrait`, `--refaire` et `--live` n'existent pas dans ce style.
- **Choix provisoires** : sans `--auto`, la commande de montage s'arrête tant qu'il reste des choix faits par la machine. Avec `--auto`, elle les garde et ne recalcule rien.
- **Place sur le disque** : 16 Go libres pour commencer un clip, arrêt propre sous 8 Go (le fichier d'échange de Windows grossit pendant le calcul). Les prises finies sont gardées, relancer reprend. Seuils : `disque` dans `assets/ia/profils.yaml`.
- **Page de choix** : `1` `2` `3` choisir, `V` valider le choix provisoire (garde aussi son réglage) et passer au suivant, `Entrée` plan suivant sans rien valider, `Espace` rejouer avec le son, `+` `-` décaler le début de la prise, `R` rejeter et demander une autre graine, calculée au lancement suivant. Chaque choix est enregistré aussitôt. La page n'utilise pas la carte graphique. Ne pas choisir pendant qu'un lancement `--auto` tourne : les deux écrivent le même fichier.
- **Carte graphique** : un seul travail à la fois. Le programme attend son tour, démarre ComfyUI, l'arrête et rend la carte ; rien à lancer à la main. `uv run python -m vidpipe.gpu` dit qui l'utilise. Pour lancer soi-même un autre travail lourd : `uv run python -m vidpipe.gpu --nom essai -- commande`.
- **Reprise** : relancer la même commande continue. Un résultat déjà calculé n'est jamais refait tant que la demande est la même (texte, modèle, graine, images de départ, durée). Un arrêt perd au plus le travail en cours.
- **Ménage** : rien n'est jamais supprimé automatiquement. `out/<vidéo>/ia/` (toutes les prises et `choix.json`), les voix et la timeline restent, même après `vidpipe.menage --supprimer`. Pour faire de la place, supprimer le dossier de la vidéo à la main.
- **Écrire un scénario** : chaque plan a un bloc `gen` (`mode` : `silent`, `talk` ou `hold` ; `image`, `motion`, `refs`, `plate`, `from`, `seed`) et dure 4,8 s au plus. Exemple : `scripts/addition.yaml`. Avec Claude : `uv run python -m vidpipe.generate "sujet" --univers cutscene`.
- **Du mini-film à l'histoire entière** : `scripts/addition_complete.yaml` (brouillon) reprend les dix plans de `addition.yaml`. Copier `out/addition/ia/` dans `out/addition_complete/ia/` avant le premier lancement garde leurs images, leurs prises et les choix.
- **Publier** : `style: ia` dans la fiche `.publication.yaml`. Activer l'étiquette « contenu généré par l'IA » de TikTok ; `credits.txt` cite les modèles et leurs licences.

## Arborescence
| Chemin | Rôle |
|---|---|
| `scripts/*.yaml` | Scénarios (`proto.yaml` : prototype ; `venus.yaml` : exemple du rapport) |
| `assets/catalog.yaml` | **Seuls identifiants autorisés** : personnages, voix, décors, animations, sons |
| `prompts/scenario.md` | Prompt de Claude (règles éditoriales) |
| `vidpipe/` | Pipeline Python : schema, timeline, tts, lipsync, words, subs_ass, mix, assemble, run, generate |
| `blender/build_scene.py` | Construit la scène dans Blender à partir de `timeline.json` et rend les images |
| `tools/` | Blender 5.2.5 portable, Rhubarb, générateurs du visage, des effets sonores et de la musique, check_env |
| `assets/ia/` | Style ia : workflows ComfyUI, `profils.yaml`, feuilles des personnages (`cast/`) et vues des décors (`sets/`) |
| `out/<vidéo>/` | **`final.mp4`**, `miniature.jpg`, **`credits.txt`** (à coller dans la description) ; pendant le rendu ou avec `--garder` : `audio/`, `timeline.json`, `subs.ass`, `mix.wav`, `frames/` |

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

## Rendre la trilogie sur Kaggle
`notebooks/kaggle_trilogie.ipynb` fait tout seul les trois épisodes de « The Professional » (`scripts/pro_*.yaml`) : installation, modèles, essai de deux plans, voix, décors, images, clips, montage. Accélérateur **GPU T4 x2**, Internet activé, puis *Save Version → Save & Run All*. Il clone la branche `cutscene-ia` : pousser avant de lancer. Profil `kaggle` de `assets/ia/profils.yaml`, scripts Linux `tools/comfy/start.sh` et `stop.sh`.
