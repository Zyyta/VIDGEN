# Leçons apprises, vidéo par vidéo

## Avant la vidéo 1 (essais)
- Expressions : les poses Blender Studio contiennent des canaux de regard (`parents_MSTR-TGT-Eyes`) → yeux blancs. Canaux filtrés.
- Regard : yeux limités à ±11°, c'est la tête qui tourne, jamais à plus de 40° de la caméra.
- Lutin : bouche figée grande ouverte avec l'émotion « evil » → interpolation entre bouche fermée et ouverte selon le son.
- Gestes : jamais deux fois le même geste de suite ; un nouveau geste toutes les 1,1 à 1,8 s de parole.
- Plan large avec le lutin : caméra basse, grand-angle, lutin au premier plan (sinon il est minuscule).
- Cadrage : visage au tiers haut, buste libre pour les sous-titres.
- Vitesse : personnages absents vraiment désactivés (pas d'images clés sur `hide_render`), ombre du soleil seule,
  3 échantillons à 125 % puis réduction : de 19 s à environ 1,9 s par image.
- Durée : viser plus de 60 s dès l'écriture (TikTok exige plus d'une minute) ; compter 17 à 19 répliques.

## Après la vidéo 1 (« Ne touche jamais à ce champignon »)
- Plans à deux : le bras de Rex traversait Ellie → bras côté partenaire gardé près du corps ; cadre coupé à la taille (avant : en pied, visages trop petits).
- Plan moyen sur un petit personnage : la souche prenait la moitié de l'image → cadrage resserré.
- 60,3 s : juste au-dessus du minimum → viser 65 à 70 s.

## Après la vidéo 2 (« Cet escargot a des milliers de dents »)
- Répliques de plus de 3,3 s : un seul cadre fatigue → recadrage sec à mi-réplique.
- Sous-titres agrandis de 18 % (92 → 109 px).
- L'escargot ne cligne pas des yeux : la commande de paupière bloque Blender, ne pas y toucher.
- Accroche sur deux lignes : elle couvrait les yeux → 18 caractères au maximum, une seule ligne.
- Garder les images jusqu'à la validation : corriger un sous-titre ne doit pas obliger à refaire le rendu.

## Pendant la vidéo 3 (« Le champignon qui fabrique des zombies »)
- Feu de camp : les flammes pleines et trop fortes devenaient des découpes blanches → flammes douces en dégradé, intensité basse.
- Petits personnages à grosse tête : « réfléchir » et « doigt levé » faisaient passer les doigts dans la bouche → gestes à part (`G_TINY`).
- Sourire méchant du lutin : mâchoire plus mobile, sinon il semble ne pas parler.
- Regarder la bouche en gros plan avant le rendu complet : ces défauts ne se voient pas sur une petite planche.
- Un seul Blender à la fois : des images de contrôle pendant un rendu ont saturé la mémoire et arrêté la file.
- Rendre sur secteur : sur batterie, la carte NVIDIA est bridée à 30 W au lieu de 80 W.

## Nouvel univers « interrogatoire » (« Affaire n° 200 »)
- Brume volumétrique : elle ternit les couleurs et trame les zones sombres → supprimée.
- Ombres : 12 échantillons laissent du grain sur la peau claire → 24 échantillons, 2 rayons d'ombre.
- Plan à deux : les gestes du suspect se font avec la main extérieure, sinon elle cache la bouche de l'inspecteur.
- Tampon rouge : illisible sur un personnage rouge → fond papier crème.

## Style 2D (« Affaire n° 200 », version 2)
- Contours nets et trame de points plutôt qu'encre rugueuse : plus lisible sur téléphone.
- Les mains de l'inspecteur passent devant la suspecte, sans couvrir son visage.
- Un personnage effrayé serre les dents au repos, mais ouvre la bouche quand il parle.
- Montrer l'explication vaut mieux que la dire : la fleur dont le cœur gonfle et devient la fraise.

## Univers « chambre » (« Une dernière »)
- Le personnage principal est « ton cerveau » : la vidéo parle à celui qui la regarde, et sa dernière réplique relance la première (boucle).
- Un objet en insertion doit durer au moins 1,5 s et finir avant la fin du plan : l'ancrer sur un mot et ajouter `pad_after`, jamais `at: end`.

## Série « Ton cerveau la nuit » (cinq épisodes)
- Le bas de l'image appartient aux sous-titres (vers 1385 à 1475 px sur 1920) : dans un plan de coupe, l'action se passe au-dessus. Vérifier sur la vidéo finale, les images de contrôle n'ont pas les sous-titres.
- Titre d'accroche et gros texte dessiné (« AAAAAH ! ») : prévoir deux hauteurs différentes.
- « Un… quoi ? » : la transcription n'entend que « Quoi ? » → sous-titre « Quoi ?! », le texte dit reste dans `say`.
- Rendre pendant l'enregistrement des voix : limiter à 4 processus avec `VIDPIPE_2D_PROCESSUS=4`, sinon la mémoire manque.

## Style IA « cutscene » : mini-film « The Bill » (26 décembre 2026)
**État : PROVISOIRE.** Notes des HUMAN GATE 1 à 4 : pas encore données. Les choix de `choix.json` sont ceux de la machine, à revoir avec `--choisir`.
- Faisable sur ce PC : 10 plans, 17,7 s, 35 prises sans échec de calcul. Clip muet 118 s, parlé 128 s, image environ 30 s, 62 °C.
- Coût mesuré : environ 1,4 h de carte pour 10 plans à 3 prises, donc environ 5 à 6 h pour les 41 plans de `addition_complete.yaml` (limite du plan : 24 h).
- Bouches : « his mouth opens and closes on every word » dans `motion` les fait vraiment bouger ; « speaks calmly » non. Elles ne suivent pas les mots.
- Synchro labiale Wan S2V Q2_K, un seul essai avec LoRA 4 pas : bouche presque fixe, 6,5 Go libres au plus bas → écartée.
- Mains et objets : retirer une bague échoue, la toucher marche. Un personnage qui « hoche la tête » lâche son plateau → écrire que ses mains le tiennent.
- Plan à plusieurs : décrire chaque étape, séparées par « | », et ne jamais citer les absents, sinon ils sont dessinés.
- Disque : le fichier d'échange de Windows grossit pendant un clip, 19 Go libres tombent à 11,3 → garder au moins 16 Go libres, bien plus pour une vidéo longue.
- Défauts connus : s06 (personne ne regarde le papier, deux bagues), s10 (du liquide apparaît), s04 et s08 (salle en bois sombre, sans les vitres des autres plans).
