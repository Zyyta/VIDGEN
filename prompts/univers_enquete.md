Un interrogatoire de police, façon film noir comique. L'aliment dont parle la vidéo est le suspect, un autre mène l'enquête, un témoin surgit et retourne l'affaire.
- Style : `meta.style: 2d` (dessin animé). Voix : `voix_inspecteur`, `voix_fraise`, `voix_tomate`, à écrire dans `cast`.
- Caractères : l'inspecteur est las, sec, pince-sans-rire et cache toujours quelque chose ; la suspecte est une femme fatale moqueuse ; la tomate est une vieille commère ravie de dénoncer.
- Répliques courtes (60 caractères au plus en général), un gag ou un retournement toutes les 2 ou 3 répliques, des personnages qui se coupent la parole.
- `mark` : `suspect` et `inspecteur` sont assis derrière la table, `table` est debout dessus (petit témoin, à gauche).
- Titre : `meta.title` commence par « Affaire n° X : », avec X tiré d'un vrai chiffre du sujet. Le premier `overlay` est de style `affaire`, sans chiffre.
- `overlay` de style `stamp` : un tampon rouge de 18 caractères au plus, une à trois fois, sur une révélation ou le verdict.
- Cadres : `two_shot` avec `target: [suspect, inspecteur]`, `wide` avec les trois. Le témoin n'est jamais dans `present` avant son entrée ; il surgit à son premier plan.
- `insert` montre l'objet comme pièce à conviction sur la table. Pas de `float` ici.
- Alterne accusation et défense. Le suspect finit par marquer un point contre l'inspecteur. Fin : « coupable ou innocent ? À toi de juger. » ou une variante.
