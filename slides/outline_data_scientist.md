# Soutenance : version data scientist (≈ 10 min + questions)

Public : data scientists, urbanistes. Montrer les choix, les mesures et les limites. Les `[…]` sont à remplir avec les résultats réels.

| # | Slide | Message | Contenu | Durée |
|---|---|---|---|---|
| 1 | Données | Sources hétérogènes, un schéma commun | GTFS, GBFS, Filosofi 200 m, OSM, auxiliaires ; volumes ; schémas parquet ; CRS EPSG:2154 | 1:00 |
| 2 | Qualité des données | Ce qu'on a nettoyé | Doublons d'arrêts (règle 15 m), arrêts sans coordonnées, typage GTFS par `route_type`, cellules vides | 1:00 |
| 3 | Métrique d'accessibilité | Choix et justification | Compte d'options à 5 min à pied par cellule vs. offre pondérée par la population ; pourquoi pas « options / habitant » brut (division par ~0) | 1:00 |
| 4 | Distance à pied | Euclidien 400 m vs. réseau | Méthode retenue, biais de surestimation de l'euclidien, écart mesuré `[X]` % si les deux sont calculés | 1:00 |
| 5 | Valeur d'un site | Gain déterministe + potentiel d'usage | Population nouvellement desservie (en déduisant l'existant) ; modèle pour l'usage | 1:00 |
| 6 | Cible proxy | Pas de vérité terrain publique : voici notre choix | Proxy retenu (`[présence Citiz / disponibilité GBFS]`), pourquoi il est défendable, ce qu'il ne mesure pas | 1:30 |
| 7 | Modèle et baseline | Du simple d'abord | Variables (densité, revenu, motorisation, aménités, distance au réseau, projection), baseline naïf, modèle `[GBM/régression]` | 1:00 |
| 8 | Évaluation | Validation croisée spatiale | Blocs géographiques (pas d'aléatoire : fuite par autocorrélation), métriques `[…]`, comparaison au baseline, importance des variables | 1:30 |
| 9 | Optimisation | Couverture maximale sous budget | Glouton avec gain marginal (pas de double comptage) et/ou ILP ; comparaison des deux si faite | 1:00 |
| 10 | Sensibilité et backtest | Robustesse | Budget, coûts min/max, rayon de marche ; la méthode retrouve `[X]` % des stations Citiz existantes | 1:00 |
| 11 | Éthique | Compromis mesuré | Courbe efficacité × équité, seuil de confidentialité, vocabulaire, fourchette carbone | 0:45 |
| 12 | Limites assumées | Ce qu'on ne sait pas | Proxy, zone unique, coûts indicatifs, projections départementales, statique (pas de saisonnalité) | 0:45 |

## Questions difficiles à préparer

- Quelle est la cible du modèle et pourquoi serait-elle corrélée à l'usage réel ?
- Comment avez-vous évité la fuite spatiale ? (blocs, taille des blocs, distance minimale entre train/test)
- Que se passe-t-il si on change le rayon de marche à 300 m / 600 m ?
- Les recommandations changent-elles beaucoup avec les hypothèses de coût ?
- Comment traitez-vous le double comptage entre arrêts proches ?
- Pourquoi un baseline ? Qu'apporte le modèle de plus ?
- Qu'est-ce qui passe à l'échelle nationale, qu'est-ce qui casse ?

## Checklist

- [ ] Toutes les métriques viennent de la validation spatiale, pas d'un split aléatoire
- [ ] Les hypothèses sont dans `SOURCES.md`
- [ ] Chaque membre sait expliquer chaque slide
