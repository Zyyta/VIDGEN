# Pipeline local de vidéos courtes 3D automatisées : étude et plan

> **Mise à jour du 17/12/2026, après réalisation et mesures sur la machine.** La carte graphique réellement présente est une **RTX 4050 Laptop (6 Go)**, et non une RTX 5060 (8 Go) : les passages sur Blackwell / sm_120 ne s'appliquent donc pas. Mesures : Eevee 1080×1920 à environ **0,3 à 0,45 s par image**, aperçu Workbench à 0,07 s. Les voix Piper retenues sont `siwis` (1 voix) et `upmc` (Jessica et Pierre), toutes deux sur la liste officielle « Commercial use » de Piper. `mls` est abandonnée : elle ne prononce pas le bon texte sur les phrases courtes. L'état du code est décrit dans `README.md`.

## 0. En bref

| Brique | Choix recommandé | Pourquoi |
|---|---|---|
| Moteur 3D et rendu | **Blender 5.2 LTS**, moteur **Eevee** (Workbench pour les aperçus) | Version LTS supportée jusqu'en juillet 2028, API Python complète, rendu cartoon de quelques dizaines de minutes par vidéo sur une RTX 4050 Laptop |
| Personnages et animations | **Quaternius Universal Base Characters + Universal Animation Library 1 et 2** (CC0, un seul squelette) | Pas de retargeting, licence CC0 sans conditions, style stylisé |
| Visage et lip-sync | **Bouche et yeux 2D en sprites** (atlas de textures) collés sur le visage 3D, pilotés par **Rhubarb Lip Sync** (MIT, `-r phonetic`) | Fonctionne sur n'importe quel personnage, et même sur des objets qui parlent ; c'est le look cartoon de TikTok |
| Voix (prototype) | **Piper** `fr_FR-siwis-medium` | Installation en une commande, tourne sur le CPU, licence CC BY 4.0 (à vérifier) |
| Voix (V1, plusieurs voix) | **Chatterbox Multilingual** (MIT, français, clonage à partir d'un court extrait) + extraits de référence enregistrés **avec consentement** | Voix vraiment distinctes, réglage de l'émotion, usage commercial autorisé |
| Sous-titres | **faster-whisper** (horodatage mot par mot) aligné sur le texte du script → **ASS** incrusté par FFmpeg | Sous-titres animés mot par mot, orthographe exacte |
| Musique et effets sonores | FreePD et Kenney (CC0), Freesound filtré en CC0, Incompetech (CC BY) | Licences claires ; attention aux revendications Content ID |
| Assemblage | **FFmpeg** (déjà installé) piloté par Python | Mixage, ducking, normalisation du volume, sous-titres, encodage 9:16 |
| Orchestration | Python 3.12 (venv `uv`) qui appelle `blender -b` en sous-processus | Isole le Python de Blender des bibliothèques de ML |
| Scénario | YAML validé par **Pydantic**, généré par **Claude Code en mode non interactif** (`claude -p`) avec un **catalogue d'assets** | Claude ne peut citer que des assets qui existent ; les erreurs de validation lui sont renvoyées |

**Trois corrections majeures à ton architecture :**
1. **L'audio fixe le temps.** Claude n'écrit pas de timings absolus. On génère les voix, on mesure leurs durées, puis on calcule la timeline (plans, animations, caméra).
2. **Un catalogue d'assets fermé.** Le scénario ne cite que des identifiants (`lea`, `space_studio`, `wave`…) présents dans `catalog.yaml`. Les décors contiennent des **repères nommés** (`mark_left`, `mark_center`…), donc Claude n'écrit jamais de coordonnées.
3. **Un pipeline par étapes mises en cache.** Chaque étape écrit ses fichiers (`audio/`, `timeline.json`, `lipsync/`, `frames/`) et peut être relancée seule. Le rendu sort en séquence PNG, qu'on peut reprendre après un plantage, et FFmpeg encode à la fin.

---

## 1. Recherche : comment ces vidéos sont produites aujourd'hui

### 1.1 Les formats qui dominent
| Format | Exemple type | Production habituelle |
|---|---|---|
| Explication « Et si… » / « Que se passe-t-il quand… » | corps humain, espace, physique | Blender ou Cinema 4D, rendus soignés, voix off, montage CapCut |
| Objet ou animal qui parle | « Je suis Vénus et… » | Modèle simple + bouche et yeux 2D, voix TTS ; très efficace et peu coûteux |
| Mini-histoire à personnages récurrents | sketchs, POV, séries | Blender ou Unreal, personnages Mixamo, VRoid ou faits main, animations de bibliothèques ou mocap |
| Machinima | Garry's Mod, Source Filmmaker, Roblox, Unreal | Moteurs de jeu, assets du jeu (licences souvent floues) |
| Vidéo IA (texte ou image → vidéo) | en forte hausse depuis 2024 | **Exclu chez toi.** C'est aussi un avantage : personnages cohérents d'une vidéo à l'autre, contrôle total, pas d'artefacts |

### 1.2 Le flux de travail typique d'un créateur
Script → voix (souvent un TTS payant) → animatique → assemblage d'assets existants (Sketchfab, Mixamo, BlenderKit) → animation par bibliothèques de mocap ou mocap maison → rendu Eevee ou Unreal → montage CapCut (sous-titres automatiques, sons tendance, zooms).

Les codes de rétention à intégrer dans tes **gabarits** :
- **une accroche dans les 1 à 2 premières secondes** (question, chiffre choc, image surprenante) ;
- un plan qui change toutes les 1,5 à 3 s ;
- des sous-titres mot par mot, gros et centrés, avec les mots clés en couleur ;
- un effet sonore à chaque coupe, des « zooms coups de poing » ;
- une fin qui boucle sur le début.

### 1.3 Ce qu'il est réaliste d'automatiser
| Tâche | Automatisable ? | Remarque |
|---|---|---|
| Écriture du scénario et des variantes d'accroche | ✅ | Claude + validation ; **la vérification des faits reste humaine** |
| Voix, sous-titres, mixage, assemblage | ✅ | Entièrement scriptable |
| Caméra (cadrages et mouvements prédéfinis) | ✅ | Bibliothèque de presets paramétrés |
| Placement des personnages dans un décor préparé | ✅ | Grâce aux repères nommés |
| Jeu d'acteur du corps | 🟡 | Limité aux clips du catalogue (idle, geste, salut, surprise…) qu'on fait tourner |
| Lip-sync cartoon | ✅ | Rhubarb + sprites ; le rendu « cartoon » pardonne les approximations |
| Expressions faciales | 🟡 | Jeux de sprites par émotion (joyeux, surpris, fâché) |
| Interactions physiques (saisir un objet, contacts entre personnages) | ❌ / 🟡 | Difficile : contraintes, IK, cas particuliers. À éviter au début |
| Décors ou objets nouveaux pour chaque sujet | ❌ | **C'est le vrai goulot.** On restreint les formats et on agrandit la bibliothèque petit à petit |
| Juger la qualité, choisir le sujet | ❌ | Humain : c'est aussi ce qui protège ta monétisation (voir §7.2) |

**Stratégie :** quelques **gabarits de format** (narrateur face caméra, duo narrateur + objet qui parle, dialogue à deux) et une bibliothèque d'assets qui grandit avec les sujets. Une **série à personnages récurrents** vaut mieux qu'une vidéo à chaque fois différente.

### 1.4 Pourquoi Blender plutôt qu'Unreal
Unreal est gratuit et propose MetaHuman avec un lip-sync audio local. Mais il est lourd pour 16 Go de RAM, son automatisation du Sequencer en Python est plus pénible, et le style MetaHuman est réaliste. Blender est léger, se pilote entièrement en Python en ligne de commande, et Eevee convient très bien au cartoon.

---

## 2. Architecture corrigée

```
 sujet ──► [1] Claude (claude -p) ──► script.yaml
                                           │  validation Pydantic + catalogue
                                           │  (erreurs renvoyées à Claude, 2-3 essais)
                                           ▼
           [2] Normalisation du texte (nombres, sigles → texte prononçable)
           [3] TTS par réplique ──► audio/line_XX.wav  (+ post-traitement : pitch, trim, gain)
           [4] Résolution de la timeline (durées audio + marges) ──► timeline.json
           [5] Lip-sync (Rhubarb)  ──► lipsync/line_XX.json
               Horodatage des mots (faster-whisper + alignement sur le texte) ──► words.json
           [6] Blender -b : scène = gabarit .blend + assets + repères + caméra + animations
               ──► frames/shot_XX/####.png   (aperçu Workbench ou rendu final Eevee)
           [7] Audio : voix placées sur la timeline + musique avec ducking + SFX + loudnorm ──► mix.wav
           [8] Sous-titres ASS mot par mot + textes d'accroche ──► subs.ass
           [9] FFmpeg : plans + mix + ASS ──► final.mp4 (1080×1920, 30 i/s, H.264, AAC)
           [10] Relecture humaine (liste de contrôle) → publication manuelle
```

Principes :
- **Deux environnements Python séparés.** Le venv `uv` en Python 3.12 contient Torch, TTS et whisper. Le Python embarqué de Blender ne reçoit **aucune** bibliothèque de ML. Ils échangent uniquement des fichiers JSON et WAV.
- **Le processus Blender est lancé en sous-processus**, une fois par vidéo ou par plan : `blender.exe -b --factory-startup --python-exit-code 1 -P build_scene.py -- --timeline out/xxx/timeline.json --shot 3`.
- **Cache par empreinte.** Chaque étape calcule un hash de ses entrées et ne se relance que si elles ont changé. Modifier une réplique ne refait que son audio, puis la suite.
- **Deux modes de rendu :** `--preview` (Workbench, 540×960, quelques minutes) pour itérer, `--final` (Eevee 1080×1920).
- **Gabarits `.blend` faits à la main.** Chaque décor est un fichier `.blend` déjà éclairé, avec ses repères et ses presets de caméra. Le script n'invente pas la mise en scène : il remplit un gabarit.

---

## 3. Choix des outils

### 3.1 Moteur 3D et rendu
| Option | Avantages | Limites | Verdict |
|---|---|---|---|
| **Blender 5.2 LTS + Eevee** | Rapide, style toon réussi, GPU | Ombres et réflexions moins justes que Cycles (sans importance en cartoon) | ✅ Rendu final |
| Blender + Workbench | Quasi instantané | Pas de matériaux réalistes | ✅ Aperçus et animatiques |
| Blender + Cycles (OptiX) | Photoréalisme | De 10 à 40 fois plus lent | ❌ Sauf plans ponctuels |
| Unreal Engine 5 | Temps réel, MetaHuman | Lourd, automatisation pénible | ❌ Pour ce projet |

Prends **Blender 5.2 LTS** (sortie le 14 juillet 2026, supportée jusqu'en juillet 2028). La prise en charge des RTX 50 (Blackwell) existe dans Cycles depuis la 4.4. Utilise la version **portable (zip)** pour figer la version.

**Temps de rendu estimés** avant mesure, pour une scène cartoon simple. Ce sont **des ordres de grandeur à mesurer à l'étape 0** :

| Réglage | s / image (estimation) | 60 s = 1 800 images |
|---|---|---|
| Workbench 540×960 (aperçu) | 0,05 – 0,15 | 2 – 5 min |
| Eevee 1080×1920, 16–32 échantillons, ombres, sans raytracing | 0,3 – 1,5 | 10 – 45 min |
| Eevee avec raytracing activé | 1 – 3 | 30 – 90 min |
| Cycles OptiX, 64 échantillons + débruitage | 5 – 20 | 2,5 – 10 h |

À cela s'ajoute le temps de chargement de la scène (de 10 à 60 s par processus). Conclusion : **une vidéo d'une minute se rend en moins d'une heure avec Eevee**, et des lots peuvent tourner la nuit.

### 3.2 Personnages riggés et animations
| Source | Licence | Commercial | Points forts | Limites |
|---|---|---|---|---|
| **Quaternius Universal Base Characters** | CC0 | ✅ | 6 personnages stylisés sur le même squelette que l'UAL ; version « Standard » gratuite | Pas de rig facial, d'où les sprites 2D |
| **Quaternius Universal Animation Library 1 & 2** | CC0 | ✅ | 120+ et 130+ clips sur **un seul squelette** (la version Standard gratuite de l'UAL 2 contient environ 70 % des clips) | Ce sont des animations « jeu vidéo » ; on les combine dans le NLA |
| Kenney / KayKit | CC0 | ✅ | Personnages chibi ou en blocs, très lisibles sur mobile | Style marqué |
| Mixamo (Adobe) | Conditions Adobe : libre de redevances, redistribution des fichiers bruts interdite | ✅ | Énorme bibliothèque d'animations, rigging automatique | Compte Adobe ; squelette différent de l'UAL (**retargeting nécessaire**) ; pas de visage |
| VRoid Studio (export VRM) | Les éléments prédéfinis sont utilisables commercialement ; vérifier les métadonnées VRM des modèles tiers | ✅ | Style anime, shape keys de bouche et d'yeux incluses (noms à vérifier à l'import), add-on VRM officiel | Autre squelette : retargeting nécessaire pour les animations |
| Blender Studio (Rain, Snow…) | CC BY | ✅ avec crédit | Rigs pro avec visage | Lourds, complexes pour débuter |

**Règle d'or : un seul écosystème de squelette au début (Quaternius UBC + UAL).** Le retargeting entre squelettes (Mixamo vers UAL, VRM…) est le piège n°1 du débutant. Plus tard, un script maison (contraintes *Copy Rotation* + *bake*) ou un add-on gratuit de retargeting permettra d'importer des clips Mixamo.

Plus tard, pour tes propres animations : **FreeMoCap** (AGPL, capture de mouvement par webcam, pas de génération vidéo) pour enregistrer des gestes spécifiques.

### 3.3 Visage et lip-sync
| Méthode | Qualité | Difficulté | Utilisation |
|---|---|---|---|
| **Amplitude (RMS) → ouverture de la bouche** | Correcte en cartoon | Très facile, du pur traitement du signal | Solution de secours, objets qui « grésillent » |
| **Rhubarb Lip Sync `-r phonetic`** → 9 formes (A–H, X) → **atlas de sprites** | Bonne en cartoon | Facile | ✅ **Choix principal** |
| Montreal Forced Aligner (MIT, modèle français) → phonèmes → visèmes | Très bonne | Installation lourde (conda) | Amélioration en V2 si Rhubarb ne suffit pas |
| Shape keys VRoid (bouche A/I/U/E/O) pilotées par les visèmes | Bonne, style anime | Moyenne | Si tu choisis VRoid |

- **Rhubarb** (MIT) : son reconnaisseur par défaut ne gère que l'anglais. Le mode `phonetic`, indépendant de la langue, est **recommandé pour le français**. Il produit en JSON des `mouthCues` (`start`, `end`, `value`).
- **Sprites** : dessine toi-même 9 bouches (A–H + X) dans Krita ou Inkscape (une heure de travail, et une licence à toi) et range-les dans un atlas 3×3. Ajoute 2 ou 3 états d'yeux (ouverts, clignement, surpris). Ces bouches s'appliquent aussi aux **objets qui parlent** (une planète, un aliment…), un format très porteur pour les faits étonnants.
- Astuce d'animateur : décale la bouche de **1 image en avance** sur le son ; l'image paraît alors mieux synchronisée.

### 3.4 Décors et objets
| Source | Licence | Commercial | Contenu |
|---|---|---|---|
| **Poly Haven** | CC0 | ✅ | HDRI, textures, modèles ; API de téléchargement |
| **ambientCG** | CC0 | ✅ | Matériaux PBR |
| **Kenney** | CC0 | ✅ | Kits low-poly (ville, espace, nature, intérieur) |
| **Quaternius** | CC0 | ✅ | Nature, science-fiction, bâtiments, animaux stylisés |
| **KayKit** | CC0 (packs gratuits) | ✅ | Donjon, ville, mobilier |
| Sketchfab | Variable selon le modèle | ✅ seulement en CC0 / CC BY (avec crédit) | Énorme choix ; **exclure les NC** et vérifier chaque modèle |
| BlenderKit (gratuit) | « Royalty Free » | ✅, redistribution interdite | Add-on intégré, compte requis |

Garde le style cohérent : choisis 1 ou 2 familles (par exemple Kenney + Quaternius) et une palette commune. La génération de modèles 3D par IA (TRELLIS…) n'est pas utile en V1. Attention : la licence **Hunyuan3D exclut l'UE**.

### 3.5 Synthèse vocale en français
Distingue **trois licences** : celle du **moteur** (le code), celle des **poids de la voix** et celle de **l'audio de référence** (pour le clonage). L'audio que tu génères n'est pas couvert par la GPL du moteur.

| Modèle | Licence (moteur / poids) | Commercial | Français | Voix distinctes | VRAM | Verdict |
|---|---|---|---|---|---|---|
| **Piper** `fr_FR-siwis-medium` | GPL-3 / CC BY 4.0 (*à vérifier sur la page « commercial use » de Piper*) | ✅ avec crédit | Bonne, un peu robotique | 1 voix | CPU | ✅ Prototype |
| Piper `fr_FR-mls-medium` | CC BY 4.0 (vérifié) | ✅ avec crédit | **Inutilisable sur les phrases courtes** (babillage mesuré) | 125 locuteurs | CPU | ❌ |
| **Piper `fr_FR-upmc-medium`** | CC BY-SA 4.0 (vérifié, liste officielle) | ✅ avec crédit | Bonne | **2 voix : Jessica et Pierre** | CPU | ✅ Retenue |
| Piper `tom` | AGPLv3 | ❌ par prudence | – | 1 voix | CPU | ❌ |
| Kokoro-82M `ff_siwis` | Apache 2.0 | ✅ | Bonne | **Même locutrice que Piper siwis** | ~1 Go | 🟡 Alternative, pas une deuxième voix |
| **Chatterbox Multilingual** (Resemble AI) | MIT | ✅ | Bonne à très bonne | **Clonage à partir d'environ 10 s d'audio** ; réglage de l'« exaggeration » (émotion) | quelques Go (à mesurer) | ✅ **V1** |
| XTTS-v2 (Coqui) | CPML non commerciale (et licence plus achetable) | ❌ | Très bonne | Clonage | ~4 Go | ❌ Exclu |
| F5-TTS | Code MIT / **poids CC BY-NC** | ❌ | Très bonne (fine-tunes FR) | Clonage | ~4 Go | ❌ Exclu |

**Obtenir plusieurs voix distinctes de façon légale :** enregistre des extraits de référence de 10 à 20 s (ta voix, celles d'amis qui ont donné un **consentement écrit**) et passe-les à Chatterbox. Ajoute un post-traitement de hauteur et de formants (filtre `rubberband` de FFmpeg ou librosa, ±2 à 4 demi-tons) pour différencier encore les personnages, en particulier les objets qui parlent. **Ne clone jamais une voix célèbre.** Chatterbox ajoute un tatouage audio inaudible (Perth), ce qui va dans le sens de la transparence.

**Normalisation du texte :** les nombres, unités et sigles doivent être écrits en toutes lettres avant le TTS (`num2words` en `lang="fr"`, plus un dictionnaire maison). C'est pourquoi le scénario a un champ `say` facultatif (le texte prononcé) distinct de `text` (le texte affiché).

### 3.6 Sous-titres, musique, effets sonores
**Sous-titres**
- On connaît déjà le texte. Il manque seulement **le temps de chaque mot**. On fait tourner **faster-whisper** (MIT) avec `word_timestamps=True` sur chaque réplique.
  - **Alignement en deux temps.** On aligne d'abord les mots reconnus sur `say`, qui est le texte réellement prononcé. Puis les *opcodes* de `difflib` entre `say` et `text` donnent à chaque mot affiché l'intervalle de temps des mots prononcés correspondants : « 225 » reçoit l'intervalle de « deux cent vingt-cinq ».
  - **Solution de secours si l'alignement échoue :** répartir la durée de la réplique sur les mots, proportionnellement à leur nombre de caractères.
  - **Matériel :** faster-whisper repose sur **CTranslate2, pas sur PyTorch**. Sur GPU, il lui faut sous Windows les DLL cuBLAS et cuDNN (pip `nvidia-cublas-cu12`, `nvidia-cudnn-cu12`), et la prise en charge des Blackwell reste *à vérifier*. Les répliques ne durent que quelques secondes : **`device="cpu", compute_type="int8"` suffit** et laisse la VRAM libre.
- Format **ASS** : un style « TikTok » avec une police OFL (par exemple Montserrat ExtraBold ou Luckiest Guy de Google Fonts), un contour épais, le mot courant en couleur, 2 à 4 mots par écran.
- Respecte la **zone sûre** 9:16 : rien d'important dans les 20–25 % du bas (légende, description), les ~15 % de droite (boutons) ni les ~10 % du haut. Place les sous-titres vers 55–65 % de la hauteur.

**Musique et SFX**
| Source | Licence | Commercial | Remarque |
|---|---|---|---|
| FreePD | CC0 | ✅ | Pas de crédit requis |
| Incompetech (Kevin MacLeod) | CC BY 4.0 | ✅ avec crédit | Très connu, donc moins original |
| Free Music Archive | Selon le titre | ✅ seulement en CC0 / CC BY | Exclure les NC et ND |
| Pixabay Music | Licence Pixabay | ✅ | **Risque de revendications Content ID** par des tiers |
| Bibliothèque audio YouTube | Conditions YouTube | ✅ sur YouTube | Hors YouTube, vérifier titre par titre |
| Kenney Audio, Sonniss GDC Bundle | CC0 / libre de redevances | ✅ | Effets sonores (whoosh, pop, clic) |
| Freesound | **Variable selon le fichier** | ✅ seulement en CC0 / CC BY | Filtrer par licence |
| Génération locale : ACE-Step | Apache 2.0 (*à vérifier*) | ✅ | Optionnel ; MusicGen exclu (poids NC) |

### 3.7 Montage et assemblage
- **FFmpeg** piloté par Python (`subprocess`) suffit pour tout le montage automatique : concaténation des plans, mixage (`amix`, `adelay`), **ducking** de la musique sous les voix (`sidechaincompress`), **normalisation à environ −14 LUFS** (`loudnorm`), incrustation des sous-titres (`ass=`) et encodage. Le **NVENC** de la RTX 5060 (`h264_nvenc`) est possible, mais `libx264 -crf 18` donne de meilleurs fichiers à débit égal pour des vidéos courtes.
- Le mixage des voix sur la timeline est plus simple en Python (`numpy` + `soundfile`) qu'avec des graphes FFmpeg.
- **Kdenlive** (gratuit) sert aux retouches manuelles ponctuelles, mais n'est pas utilisé dans le pipeline.

### 3.8 Claude dans la boucle
- **Claude Code en mode non interactif** (`claude -p "…" > script.yaml`) fonctionne avec ton abonnement, dans ses limites d'usage. Le prompt contient : le schéma (JSON Schema généré par Pydantic), le **catalogue** (identifiants autorisés), les règles de style (accroche, durée, nombre de mots) et le sujet.
- Boucle : génération → validation → si erreur, nouvel essai avec le message d'erreur (3 essais au maximum) → relecture humaine (faits !).
- Claude écrit aussi le code bpy. Indique-lui toujours « **Blender 5.2 LTS** » et teste sur de petits scripts, car l'API a beaucoup changé (voir §7.3).

---

## 4. Format du fichier de scénario

### 4.1 Principes de conception
- **YAML** : plus lisible, accepte les commentaires et demande moins de guillemets, ce qui le rend fiable à générer. Il est validé par **Pydantic**, qui produit aussi le JSON Schema à donner à Claude.
- **Aucune coordonnée, aucun timestamp absolu.** On utilise des identifiants du catalogue, des repères nommés, des cadrages prédéfinis et des ancrages relatifs (`at: start | end | line:N | 1.5`).
- **La durée d'un plan = ses répliques + ses marges.** Un plan muet a un `duration` explicite.
- Des énumérations fermées (`shot_type`, `move`, `emotion`, `transition`) : Claude ne peut pas inventer une valeur.
- `text` est le texte affiché en sous-titre, `say` le texte prononcé (facultatif).

### 4.2 Le catalogue (extrait) : `assets/catalog.yaml`
```yaml
characters:
  lea:   { file: characters/ubc_teen_female.glb, rig: ual, face: sprites_human, default_voice: voix_lea }
  venus: { file: props/planet_venus.glb, rig: none, face: sprites_object, default_voice: voix_venus }
animations:            # clips UAL (noms exacts à relever après import)
  idle: Idle_Loop
  talk: Talk_Gesture_Loop
  wave: Wave
  surprised: Surprised
  point: Point_Forward
  celebrate: Celebrate
sets:
  space_studio: { file: sets/space_studio.blend, marks: [left, center, right, front] }
voices:
  voix_lea:   { engine: chatterbox, ref: voices/ref_lea.wav, exaggeration: 0.6 }
  voix_venus: { engine: chatterbox, ref: voices/ref_grave.wav, exaggeration: 0.4, pitch_semitones: -3 }
music: { space_quirky_01: { file: music/space_quirky_01.ogg, license: CC0 } }
sfx:   { whoosh: sfx/whoosh.wav, pop: sfx/pop.wav, ding: sfx/ding.wav }
```

### 4.3 Exemple complet : une vidéo de 30 s (environ 75 mots)
```yaml
version: 1
meta:
  title: "Sur Vénus, un jour dure plus qu'un an"
  format: fact            # fact | story
  language: fr
  target_duration: 30     # indicatif ; la vraie durée vient de l'audio
  fps: 30
  resolution: [1080, 1920]
  music: { id: space_quirky_01, volume_db: -20, duck: true }
  captions: { style: tiktok_bold, words_per_screen: 3 }

cast:
  - { id: lea,   character: lea,   voice: voix_lea,   mark: left }
  - { id: venus, character: venus, voice: voix_venus, mark: right }

set: space_studio

shots:
  - id: s1                       # ACCROCHE
    camera: { shot_type: closeup, target: lea, move: push_in }
    overlay: { text: "1 JOUR > 1 AN ?!", style: hook }
    sfx: [ { id: whoosh, at: start } ]
    actions: [ { actor: lea, anim: surprised, at: start } ]
    lines:
      - { actor: lea, emotion: excited,
          text: "Sur Vénus, une journée dure plus longtemps qu'une année entière." }

  - id: s2
    camera: { shot_type: two_shot, target: [lea, venus], move: pull_out }
    actions: [ { actor: lea, anim: point, at: line:0, look_at: venus } ]
    lines:
      - { actor: lea, emotion: neutral,
          text: "Vénus fait le tour du Soleil en 225 jours terrestres.",
          say: "Vénus fait le tour du Soleil en deux cent vingt-cinq jours terrestres.",
          emphasis: ["225 jours"] }

  - id: s3
    camera: { shot_type: closeup, target: venus, move: orbit_left }
    lines:
      - { actor: venus, emotion: proud,
          text: "Mais moi, je tourne sur moi-même super lentement : 243 jours pour un seul tour !",
          say: "Mais moi, je tourne sur moi-même super lentement : deux cent quarante-trois jours pour un seul tour !",
          emphasis: ["243 jours"] }

  - id: s4
    transition: whip
    camera: { shot_type: medium, target: lea, move: static, angle: low }
    actions: [ { actor: lea, anim: surprised, at: start } ]
    lines:
      - { actor: lea, emotion: surprised, text: "Donc ton jour est plus long que ton année ?" }

  - id: s5
    camera: { shot_type: closeup, target: venus, move: push_in }
    sfx: [ { id: ding, at: line:0 } ]
    lines:
      - { actor: venus, emotion: happy,
          text: "Exactement. Et je tourne à l'envers : chez moi, le Soleil se lève à l'ouest !",
          emphasis: ["à l'envers"] }

  - id: s6                       # FIN QUI RELANCE
    camera: { shot_type: two_shot, target: [lea, venus], move: pull_out }
    actions:
      - { actor: lea, anim: celebrate, at: line:0 }
    pad_after: 0.6
    lines:
      - { actor: lea, emotion: happy, text: "Abonne-toi pour d'autres secrets de l'espace !" }
```
Valeurs par défaut (appliquées par le validateur) : `transition: cut`, `pad_before: 0.15`, `pad_after: 0.25`, `angle: eye`. Les personnages présents qui n'ont pas d'action jouent `idle` en boucle ; un personnage qui parle superpose `talk` en couche additive. Pour un format `story`, on ajoute `set` par plan, `enter`/`exit` (entrée et sortie sur un repère) et des répliques en dialogue rapide.

### 4.4 Validation (squelette Pydantic)
```python
from typing import Literal
from pydantic import BaseModel, Field

ShotType = Literal["wide", "medium", "closeup", "extreme_closeup", "two_shot"]
Move = Literal["static", "push_in", "pull_out", "orbit_left", "orbit_right", "pan_left", "pan_right", "shake"]
Emotion = Literal["neutral", "happy", "excited", "surprised", "proud", "sad", "angry"]

class Line(BaseModel):
    actor: str
    text: str = Field(max_length=140)
    say: str | None = None
    emotion: Emotion = "neutral"
    emphasis: list[str] = []

class Camera(BaseModel):
    shot_type: ShotType
    target: str | list[str]          # un acteur, ou plusieurs pour un two_shot
    move: Move = "static"
    angle: Literal["eye", "low", "high"] = "eye"
# … Action, Shot, Script ; puis un validateur qui vérifie chaque identifiant
#   (character, anim, voice, set, mark, sfx) contre catalog.yaml et `line:N` < len(lines).
# Script.model_json_schema() → JSON Schema inclus dans le prompt de Claude.
```

---

## 5. Plan de réalisation par étapes

| Étape | Objectif | Durée indicative |
|---|---|---|
| 0 | Installation, vérifications GPU, mesure du temps de rendu | ½ jour |
| 1 | **Prototype : une tête qui parle** (§6) | 1 week-end |
| 2 | Schéma + catalogue + validation + timeline calculée depuis l'audio | 2–3 soirs |
| 3 | Plusieurs plans, presets de caméra, décors avec repères, aperçus | 1 semaine |
| 4 | Animations du corps (UAL), NLA, regards (look-at) | 1 semaine |
| 5 | Plusieurs voix (Chatterbox), émotions, lip-sync robuste, objets qui parlent | 1 semaine |
| 6 | Sous-titres animés, musique avec ducking, SFX, loudnorm, textes d'accroche | 3–4 soirs |
| 7 | Intégration de Claude de bout en bout : `make_video "sujet"` | 2–3 soirs |
| 8 | Industrialisation : cache, lots la nuit, variations, contrôle qualité | continu |

### Étape 0 : installation et mesures
- **Installer :**
  - un pilote NVIDIA récent (Studio) : `nvidia-smi` est absent de ton PATH, vérifie que le pilote est installé ;
  - **Blender 5.2 LTS portable** (zip) dans `C:\tools\blender-5.2\` ;
  - un venv `uv` en **Python 3.12** (ton Python système 3.14 est trop récent pour une bonne partie de l'écosystème ML) : `uv venv --python 3.12` ;
  - **PyTorch avec CUDA 12.8 ou plus** (`--index-url https://download.pytorch.org/whl/cu128`, Torch ≥ 2.7), obligatoire pour la génération Blackwell (sm_120) ;
  - Rhubarb (binaire Windows depuis les releases GitHub).
- **Coder :** `check_env.py`, qui vérifie que `torch.cuda.is_available()` est vrai, que `torch.cuda.get_device_capability()` vaut `(12, 0)`, puis lance `ffmpeg -filters` (le filtre `ass` doit être présent) et `blender -b --version`.
- **Vérifier :** ouvre Blender en mode graphique, Préférences → Système → OptiX liste la carte RTX. Rends une scène test de 100 images en Eevee 1080×1920 depuis la ligne de commande et **note le temps par image**. Ce chiffre remplace les estimations du §3.1.

### Étape 1 : prototype (détaillé au §6)

### Étape 2 : schéma, catalogue, timeline
- **Installer :** `pydantic`, `pyyaml`, `num2words`, `soundfile`, `pytest`.
- **Coder :**
  - `schema.py` (§4.4) et `catalog.py` ;
  - `normalize.py` (nombres et sigles) ;
  - `timeline.py` : à partir des WAV, calcule pour chaque plan et chaque réplique `start_frame` et `end_frame`, et convertit les ancrages `at:` en numéros d'image.
- **Vérifier :** des tests `pytest` sur 3 scripts valides et 5 invalides (identifiant inconnu, `line:5` hors limites…). La somme des durées de `timeline.json` égale la durée du `mix.wav`, à une image près.

### Étape 3 : plusieurs plans et la caméra
- **Coder :**
  - `blender/camera_presets.py` : chaque `shot_type` correspond à une distance et une focale relatives à la taille du personnage ; chaque `move` à une interpolation de position ou de focale sur la durée du plan ;
  - un gabarit `space_studio.blend` (lumières, HDRI Poly Haven, repères en *Empties* nommés `mark_left`…) ;
  - un rendu par plan en PNG, `render.use_overwrite = False` pour pouvoir reprendre ;
  - le mode `--preview` en Workbench.
- **Vérifier :** une vidéo d'aperçu à 6 plans, avec un audio provisoire, dans laquelle les cadrages tombent juste pour 3 tailles de personnage différentes.

### Étape 4 : animations du corps
- **Installer :** télécharger l'UAL 1 et 2 (Standard, CC0), les importer une fois dans `anim_library.blend` et y relever les noms des actions.
- **Coder :**
  - l'ajout des actions via des pistes **NLA** (idle en boucle, plus des strips de gestes avec *blend in/out* de 6 à 8 images) ;
  - une couche `talk` en mode additif pendant les répliques ;
  - un look-at par contrainte *Damped Track* sur l'os de la tête (avec une influence animée) ;
  - des micro-variations aléatoires (vitesse ±10 %, décalage de départ) pour éviter l'effet robot.
- **Vérifier :** un plan de 10 s où le personnage enchaîne idle → salut → idle sans saut. Aucun pied ne glisse en idle (sinon, verrouille la *root motion*).

### Étape 5 : voix multiples, émotions, lip-sync robuste
- **Installer :** `chatterbox-tts` dans le venv. ⚠️ Vérifie qu'il n'impose pas une **ancienne version de Torch** incompatible avec sm_120 : installe d'abord Torch cu128, puis `chatterbox-tts` sans dépendances si besoin, et complète à la main. Enregistre 2 ou 3 extraits de référence.
- **Coder :**
  - `tts.py` avec plusieurs moteurs (Piper ou Chatterbox selon `voices`) ;
  - le passage de `emotion` vers `exaggeration` et `cfg_weight` ;
  - un post-traitement de hauteur, suppression des silences et normalisation par réplique ;
  - des jeux de sprites d'yeux et de sourcils par émotion ;
  - un clignement aléatoire toutes les 2 à 5 s.
- **Vérifier :** une écoute à l'aveugle (les 3 voix se reconnaissent sans image). La bouche ne bouge pas pendant les silences (forme X). Le décalage visuel reste dans ±2 images.

### Étape 6 : sous-titres et audio final
- **Installer :** `faster-whisper`, des polices OFL dans `assets/fonts/`.
- **Coder :**
  - `words.py` (whisper sur CPU en int8 → alignement sur `say` → report sur `text` par les opcodes de `difflib` → répartition au prorata des caractères en secours) ;
  - polices : passer `fontsdir` au filtre `ass`, sinon libass prend une police système sans prévenir ;
  - `subs_ass.py` (karaoké mot par mot, `emphasis` en couleur, accroche en haut pendant le plan 1) ;
  - `mix.py` (voix sur la timeline, SFX, musique avec ducking, `loudnorm` à I=−14) ;
  - `assemble.py`.
- **Vérifier :** `ffmpeg -i final.mp4 -af ebur128 -f null -` mesure environ −14 LUFS. Les sous-titres restent dans la zone sûre, contrôlés sur un vrai téléphone. Chaque mot s'affiche au plus tard à la prononciation.

### Étape 7 : Claude de bout en bout
- **Coder :**
  - `prompts/scenario.md` (rôle, règles de rétention, schéma, catalogue, 2 exemples) ;
  - `generate.py` (`claude -p`, puis validation, puis nouvel essai avec les erreurs) ;
  - `make_video.py "sujet"` qui enchaîne toutes les étapes ;
  - une demande de **sources** à Claude pour chaque fait, à vérifier toi-même.
- **Vérifier :** sur 5 sujets différents, au moins 4 vidéos sortent sans aucune correction manuelle du YAML.

### Étape 8 : industrialisation
- Cache par empreinte, file de rendus la nuit et journalisation.
- Variations automatiques : palette de lumière, presets de caméra aléatoires parmi ceux qui sont compatibles, musique.
- Génération de la miniature (une image du plan 1 avec le texte d'accroche).
- Fichier `credits.txt` produit depuis le catalogue (attributions CC BY) pour la description.
- Liste de contrôle avant publication (§7.2).

---

## 6. Prototype d'un week-end : « une tête qui parle »

**Objectif :** `python run_proto.py proto.yaml` produit un `final.mp4` de 15 à 20 s en 1080×1920. On y voit **un personnage Quaternius face caméra** dans un décor fixe, qui dit 2 ou 3 répliques avec une voix Piper, une bouche synchronisée, des clignements, une respiration et des sous-titres mot par mot.

**Le choix qui rend tout faisable :** la scène est un **gabarit `.blend` préparé à la main** (personnage, décor, lumière, caméra, plan « bouche » et plan « yeux » déjà placés et parentés à l'os de la tête). Le script **n'anime que** la bouche, les yeux et la respiration, puis lance le rendu.

### Arborescence
```
vid/
  pipeline/            # venv uv Python 3.12
    tts.py  lipsync.py  words.py  subs_ass.py  mix.py  assemble.py  run_proto.py
  blender/
    animate_talking_head.py      # exécuté par Blender
  assets/
    templates/talking_head.blend
    characters/  sets/  hdri/
    faces/mouth_atlas.png  faces/eyes_atlas.png
    fonts/
  tools/rhubarb/rhubarb.exe
  out/proto/  audio/ lipsync/ frames/ timeline.json subs.ass mix.wav final.mp4
  proto.yaml
```

### Planning
| Créneau | Tâche | Vérification |
|---|---|---|
| Sam. matin | Étape 0 (installations et mesure du rendu) | Temps par image en Eevee noté |
| Sam. après-midi | Piper + `tts.py` ; Rhubarb + `lipsync.py` ; dessin de l'atlas de 9 bouches (3×3) et de 2 yeux | Les WAV s'écoutent ; le JSON de Rhubarb contient des `mouthCues` |
| Sam. soir | Gabarit `talking_head.blend` à la main : import du personnage glTF, décor Kenney ou Poly Haven, caméra 9:16, plans bouche et yeux avec un matériau atlas | Rendu F12 correct dans l'interface |
| Dim. matin | `animate_talking_head.py` : clés de la bouche (atlas), clignements, respiration ; rendu `-b` | La séquence PNG est générée ; la bouche suit la voix |
| Dim. après-midi | `words.py` + `subs_ass.py` + `mix.py` + `assemble.py` + `run_proto.py` | `final.mp4` lisible sur téléphone, synchronisation à ±2 images |

### Extraits clés
**Voix (Piper en ligne de commande, le plus robuste quelle que soit la version de l'API Python) :**
```bash
python -m piper.download_voices fr_FR-siwis-medium
python -m piper -m fr_FR-siwis-medium -f out/proto/audio/line_00.wav -- "Salut ! Tu savais que les pieuvres ont trois cœurs ?"
```
**Lip-sync :**
```bash
tools/rhubarb/rhubarb.exe -r phonetic -f json -o out/proto/lipsync/line_00.json out/proto/audio/line_00.wav
```
**Blender : bouche en atlas 3×3, clés en interpolation constante** (`animate_talking_head.py`, extrait) :
```python
import bpy, json, sys
args = sys.argv[sys.argv.index("--") + 1:]          # arguments après "--"
tl = json.load(open(args[0], encoding="utf-8"))
scene = bpy.context.scene
fps = scene.render.fps
# NB : la préférence keyframe_new_interpolation_type est IGNORÉE par keyframe_insert() en 5.2.5 ;
# imposer CONSTANT après coup via le channelbag (voir force_interpolation() dans blender/build_scene.py).

SHAPES = "ABCDEFGHX"                                 # ordre des cases de l'atlas
mat = bpy.data.materials["Mouth"]
loc = mat.node_tree.nodes["Mapping"].inputs["Location"]   # Mapping : Scale = (1/3, 1/3, 1)
for line in tl["lines"]:
    for cue in line["mouth_cues"]:
        f = line["start_frame"] + round(cue["start"] * fps) - 1    # 1 image d'avance
        i = SHAPES.index(cue["value"])
        col, row = i % 3, i // 3
        loc.default_value = (col / 3, (2 - row) / 3, 0)
        loc.keyframe_insert("default_value", frame=max(f, 1))

scene.frame_end = tl["total_frames"]
scene.render.filepath = args[1] + "/####"            # chemin ABSOLU
scene.render.image_settings.file_format = 'PNG'
scene.render.use_overwrite = False                   # permet la reprise
bpy.ops.render.render(animation=True)
```
Commande lancée depuis `run_proto.py` :
`blender.exe -b assets/templates/talking_head.blend --python-exit-code 1 -P blender/animate_talking_head.py -- out/proto/timeline.json C:/Users/firas/Desktop/vid/out/proto/frames`

**Assemblage** (lancé avec `cwd=out/proto` pour éviter l'échappement des chemins Windows dans le filtre `ass`) :
```bash
ffmpeg -y -framerate 30 -i frames/%04d.png -i mix.wav -vf "ass=subs.ass:fontsdir=../../assets/fonts" \
  -c:v libx264 -crf 18 -preset slow -pix_fmt yuv420p -r 30 \
  -c:a aac -b:a 192k -shortest -movflags +faststart final.mp4
```

**Critère de réussite :** la vidéo se regarde jusqu'au bout sans gêne, la bouche est fermée (X) pendant les silences, les sous-titres sont lisibles et dans la zone sûre, et toute la chaîne se relance avec une seule commande.

---

## 7. Points de vigilance

### 7.1 Licences (usage commercial)
| Élément | Licence | Commercial | Obligation |
|---|---|---|---|
| Blender | GPL | ✅ | Aucune sur tes rendus |
| Quaternius, Kenney, KayKit, Poly Haven, ambientCG, FreePD | CC0 | ✅ | Aucune (créditer reste apprécié) |
| Mixamo | Conditions Adobe | ✅ | Ne pas redistribuer les fichiers bruts |
| Sketchfab / FMA / Freesound | Variable | ✅ seulement en CC0 / CC BY | **Crédit obligatoire en CC BY** ; exclure NC et ND |
| Incompetech | CC BY 4.0 | ✅ | Crédit dans la description |
| Piper (moteur) | GPL-3 | ✅ | Ne couvre pas l'audio généré |
| Piper `siwis` / `upmc` | CC BY 4.0 / CC BY-SA 4.0 (vérifié sur la [page officielle](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/COMMERCIAL_USE.md)) | ✅ | Crédit, y compris du jeu de données Hi-Fi TTS (voir `credits.txt`) |
| Kokoro-82M | Apache 2.0 | ✅ | – |
| Chatterbox | MIT | ✅ | Droits sur **l'audio de référence** (consentement écrit) |
| XTTS-v2, F5-TTS (poids), MusicGen | Non commerciales | ❌ | Exclus |
| Hunyuan3D | Licence Tencent (exclut l'UE) | ❌ en France | Exclu |
| faster-whisper, Rhubarb | MIT | ✅ | – |
| Polices Google Fonts | OFL | ✅ | – |

Garde un `credits.yaml` (source, licence, URL pour chaque asset) et produis les crédits automatiquement. **Revérifie chaque licence au moment du téléchargement** : les pages changent, et plusieurs informations ci-dessus viennent de sources secondaires.

### 7.2 Règles des plateformes et monétisation
- **TikTok :**
  - étiquette « contenu généré par l'IA » obligatoire pour les contenus réalistes ; active-la de toute façon, puisque les voix sont synthétiques ;
  - **Creator Rewards : vidéos de plus d'une minute**, contenu original, 18 ans minimum, 10 000 abonnés et 100 000 vues sur 30 jours ; la France est annoncée parmi les pays éligibles (à vérifier dans TikTok Studio).
  - ⇒ **Ton format monétisable est de 61 à 75 s**, pas de 30 s.
- **YouTube :**
  - la politique de **contenu « inauthentique »** (renommée en juillet 2025, précisée en juillet 2026) vise les contenus **produits en masse à partir de gabarits avec peu de variation**, en citant explicitement les chaînes qui reposent sur l'IA ou les images de synthèse ; c'est le **principal risque stratégique** d'un pipeline automatisé ;
  - la mention « contenu altéré ou synthétique » n'est obligatoire que pour les contenus réalistes (l'animation en est dispensée).
- **Instagram / Meta :** étiquette « Infos IA » ; Meta détecte les métadonnées C2PA.
- **AI Act européen (art. 50)** : obligations de transparence sur les contenus synthétiques ; vérifie le calendrier d'application au moment de publier.
- **Rester du côté « authentique » :**
  - choisis toi-même les sujets et **vérifie chaque fait** (Claude peut halluciner un « fait étonnant ») ;
  - crée des personnages récurrents qui ont une personnalité (une série) ;
  - varie les décors et la mise en scène, et prends le temps de relire chaque vidéo ;
  - publie à un rythme raisonnable plutôt qu'en masse ;
  - utilise éventuellement ta propre voix comme référence pour le narrateur.

### 7.3 Pièges du scripting Blender
1. **L'API change d'une version à l'autre.** Les *slotted actions* sont arrivées en 4.4, l'ancien accès `action.fcurves` a été remplacé par les *channelbags* en 5.0, et l'identifiant du moteur Eevee a changé (`BLENDER_EEVEE_NEXT` en 4.2–4.5, `BLENDER_EEVEE` en 5.x : à vérifier avec `bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items`). Le code trouvé en ligne ou écrit par une IA d'après une ancienne documentation casse. **Fige la version 5.2 LTS** et vérifie dans la doc de l'API 5.2. ⚠ Correction (testé sur 5.2.5) : la préférence `keyframe_new_interpolation_type` est ignorée par `keyframe_insert()` appelé en Python ; il faut imposer l'interpolation après coup via `bpy_extras.anim_utils.action_get_channelbag_for_slot` (voir `force_interpolation()` dans `blender/build_scene.py`).
2. **`bpy.ops` en mode `-b`** : beaucoup d'opérateurs exigent un contexte d'interface (zone, sélection). Préfère l'API de données (`bpy.data`, `obj.location = …`, `keyframe_insert`) ou `bpy.context.temp_override(...)`. Les imports (`import_scene.gltf`) et `render.render` fonctionnent en `-b`.
3. **Code de sortie :** sans `--python-exit-code 1`, Blender renvoie 0 même quand ton script plante, et ton orchestrateur croit que tout s'est bien passé.
4. **Arguments :** lis-les après `--` dans `sys.argv`. Ajoute `--factory-startup` pour des exécutions reproductibles (mais il faut alors activer les add-ons et extensions par script, et configurer le périphérique GPU de Cycles à chaque fois).
5. **Python embarqué :** n'y installe pas Torch ni whisper. Échange des fichiers avec le venv.
6. **Chemins :** utilise des chemins absolus (ou `bpy.path.abspath("//…")`). Garde-toi des antislashs Windows dans les chaînes Python et FFmpeg.
7. **Images et temps :** la timeline commence à l'image 1. Calcule `frame = round(t * fps) + start`, et l'audio et l'image restent alignés si **tout** passe par la même fonction.
8. **Imports :** préfère le glTF au FBX (le FBX de Mixamo arrive en centimètres, à l'échelle 0,01, avec des orientations d'os bizarres).
9. **Couleurs :** la vue AgX (par défaut) désature les couleurs cartoon. Utilise `view_transform = 'Standard'` pour des aplats francs.
10. **Mémoire :** lance un processus Blender par vidéo ou par plan, pas une session de 50 rendus (fuites mémoire, état résiduel).
11. **Rendu :** écris des séquences PNG (avec `use_overwrite=False` et `use_placeholder=True` pour reprendre après un plantage), jamais du MP4 directement depuis Blender.

### 7.4 Limites de ta machine
- **6 Go de VRAM :** jamais de TTS, whisper et Blender en même temps. Lance les étapes **séquentiellement**, chacune dans son processus, ce qui libère la VRAM à la sortie. Chatterbox et whisper `large-v3-turbo` en int8 tiennent chacun seuls.
- **16 Go de RAM :** ferme le navigateur pendant les lots, garde les HDRI et textures en 1–2K (pas en 8K) et des scènes légères (low-poly).
- **Disque :** 1 800 PNG en 1080×1920 pèsent **de 5 à 10 Go par vidéo**. Supprime-les après l'encodage, ou rends en JPEG qualité 95 pour le final.
- **RTX 4050 Laptop (6 Go) :** génération Ada, prise en charge par toutes les versions récentes de Torch. La limite est la mémoire : Chatterbox devrait être juste, à mesurer avant de s'engager.
- **Python 3.14 système :** trop récent pour beaucoup de bibliothèques de ML. Garde-le pour les petits scripts et utilise le venv 3.12 pour tout le reste.
- **PC portable :** branche le secteur, surveille la température pendant les lots de nuit, et vérifie que le mode GPU n'est pas sur « Eco » (sinon le rendu est 3 à 4 fois plus lent).

---

## 8. Sources
- Blender 5.2 LTS : https://www.blender.org/releases/5-2/ (sortie le 14/07/2026, supportée jusqu'en 07/2028)
- Prise en charge des RTX 50 dans Cycles (4.4) : https://developer.blender.org/docs/release_notes/4.4/cycles/
- Chatterbox Multilingual (MIT, 23 langues dont le français) : https://huggingface.co/ResembleAI/chatterbox/blob/main/README.md et https://www.resemble.ai/learn/models/chatterbox-multilingual
- Voix Piper françaises : https://huggingface.co/rhasspy/piper-voices/tree/main/fr/fr_FR (+ guide secondaire sur les licences : https://bestllmfor.com/guide/piper-tts-voix-francaises-entrainement/ ; *à vérifier sur la page officielle « commercial use » de Piper*)
- Kokoro-82M (Apache 2.0) : https://huggingface.co/hexgrad/Kokoro-82M
- Rhubarb Lip Sync (reconnaisseur phonétique) : https://github.com/DanielSWolf/rhubarb-lip-sync ; add-on Blender : https://github.com/scaredyfish/blender-rhubarb-lipsync
- Quaternius UAL / UAL 2 / Universal Base Characters (CC0) : https://quaternius.com/packs/universalanimationlibrary.html, https://quaternius.com/packs/universalanimationlibrary2.html, https://quaternius.com/packs/universalbasecharacters.html
- VRoid (conditions) : https://vroid.com/en/studio/guidelines ; add-on VRM : https://extensions.blender.org/add-ons/vrm/
- TikTok Creator Rewards (≥ 1 min) : https://ttcalculator.net/learn/creator-rewards-program/ (secondaire ; vérifier dans TikTok Studio)
- YouTube, contenu inauthentique : https://support.google.com/youtube/answer/1311392 ; https://techcrunch.com/2026/07/20/youtube-clarifies-policies-around-ai-slop-and-upsetting-videos/
