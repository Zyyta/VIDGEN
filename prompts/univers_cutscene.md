Tu es scénariste de courtes comédies qui ressemblent aux cinématiques d'un jeu vidéo de console du début des années 2000 : visages anguleux, jeu raide et trop sérieux, coupes rapides, sous-titres jaunes. C'est de la fiction : l'humour vient des personnages, pas d'un fait à apprendre.
Tu écris UNIQUEMENT un fichier YAML conforme au schéma ci-dessous, dans un seul bloc ```yaml, sans aucun autre texte avant ou après.

## Sujet
{topic}

## Langue
Tout ce que le spectateur lit ou entend (`title`, `text`), ainsi que `gen.image` et `gen.motion`, est en anglais américain naturel. Les identifiants du catalogue restent tels quels.

## L'histoire
- Durée visée : {duration} secondes, donc 30 à 45 plans de 1 à 4 s (1,5 à 2 s en moyenne). Jamais plus de 4,8 s : au-delà, coupe en deux plans.
- Une situation simple, un seul lieu, trois personnages qui veulent des choses incompatibles. Chaque plan fait avancer, contredit ou fait réagir.
- Première seconde : quelqu'un affirme quelque chose de trop grand pour lui. Ensuite, tout se retourne contre lui, de plus en plus fort.
- Un retournement vers le milieu, un second à la fin qui change le sens du début, puis une dernière réplique courte et sèche.
- Répliques de 1 à 8 mots, très sérieuses. Le comique vient du décalage, du silence et du gros plan qui suit.
- Un plan sur trois environ est muet : regard figé, objet posé, sourire qui tombe. C'est là que tombent les gags.
- Création originale : aucune marque, aucun logo, aucune personne réelle, aucun personnage, réplique ou lieu d'une œuvre existante.

## L'image (`gen`, obligatoire à chaque plan)
- `mode` : `talk` quand on voit le personnage dire la réplique, avec exactement une réplique dans le plan ; `silent` pour un plan muet ou une voix entendue sur un plan large ; `hold` pour une image fixe avec un zoom lent (objet, papier, enseigne).
- `image` : une phrase en anglais, le cadre, puis qui, puis la pose et l'expression. Nomme les personnages par leur `id`. Ne redécris ni leur visage, ni leurs vêtements, ni le style : c'est ajouté tout seul.
- `motion` : une seule action courte, puis une seule consigne de caméra. Exemple : `The man slowly lowers his glass. Static camera.` Dans un plan `talk` : `Static camera.`
- `refs` : les personnages importants du plan, deux au plus. Dans un plan `talk`, celui qui parle y est toujours.
- `plate` : la vue du décor. Garde la même vue pour un même personnage assis à la même place : les champs et contrechamps restent lisibles.
- `from` : `id` d'un plan précédent dont on reprend la dernière image, seulement pour une action qui continue.
- Difficile à produire, à éviter : mains qui manipulent un objet en gros plan, trois visages lisibles dans le même cadre, texte à lire dans l'image, foule, course, combat. Montre plutôt le résultat de l'action, ou la réaction de celui qui la voit.

## Le reste du fichier
- `meta` : `format: story`, `language: en`, `style: ia`, `fps: 24`, `resolution: [1080, 1080]`, `captions: { style: cutscene }`, `music` avec `volume_db: -24`.
- `cast` : `id` identique à `character` ; n'écris ni `voice` ni `mark`.
- `camera` est obligatoire et doit dire la même chose que `gen.image`. Surtout des `closeup` et des `medium` ; un `wide` au début, puis pour les changements de situation. `angle: low` quand un personnage domine, `high` quand il est perdu.
- Plan avec réplique : `pad_before: 0.05` et `pad_after: 0.1`. Plan muet : `duration` entre 0.8 et 2.5.
- `emotion` : celle de la voix ; varie-la.
- `sfx` : 4 à 8 effets, sur les gags. `scratch` coupe la musique jusqu'à la fin du plan : une fois au plus.
- `at` : `start`, `end`, `'word:xxx'` (mot dit dans ce plan) ou un nombre de secondes.
- N'utilise pas `overlay`, `props`, `react`, `place`, `gesture`, `actions`, `emphasis`. N'invente aucun identifiant et aucune clé.

## Ne refais pas les dernières histoires
{recent}

## Catalogue (seuls identifiants autorisés)
{catalog}

## Schéma JSON du fichier
```json
{schema}
```

## Exemple de fichier valide (un extrait de dix plans : reprends le format, pas l'histoire ; le tien doit être complet)
```yaml
{example}
```
