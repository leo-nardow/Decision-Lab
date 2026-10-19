# Soutenance : version non technique (≈ 10 min + démo)

Public : élus, opérateur (Citiz), jury non spécialiste. Une idée par slide, un chiffre par idée. Les `[…]` sont à remplir avec les résultats réels.

| # | Slide | Message | Contenu | Durée |
|---|---|---|---|---|
| 1 | Titre | — | Nom du projet, équipe, zone étudiée | 0:20 |
| 2 | Le problème | Les options de mobilité se multiplient, mais pas partout | Un cas concret : deux quartiers voisins, `[X]` options contre `[Y]` à 5 min à pied | 1:00 |
| 3 | La question | Où ajouter une station pour toucher le plus d'habitants au moindre coût ? | La question de Citiz en une phrase | 0:30 |
| 4 | La carte (Obj. 1) | Voici l'accès à la mobilité, du plus faible au plus fort | Carte choroplèthe, légende lisible, 2 zones commentées | 1:30 |
| 5 | Qui est concerné (Obj. 2) | Chaque arrêt dessert `[N]` personnes | Couches par type d'arrêt, infobulle population desservie | 1:00 |
| 6 | **Démo live** | L'outil répond en direct | Curseur de budget → liste priorisée qui se met à jour | 2:30 |
| 7 | La recommandation | Voici les `[N]` sites à ouvrir en priorité | Top 5 : site, type, coût, nouveaux habitants desservis, coût par personne | 1:00 |
| 8 | Impact chiffré | `[N]` habitants gagnent une option à 5 min ; `[fourchette]` tCO₂/an évitées | Hypothèses visibles, fourchette basse/haute, jamais un chiffre unique | 1:00 |
| 9 | Ce que ça apporte à Citiz | Priorisation reproductible, coût par habitant, comparaison avec le réseau actuel | Backtest : `[X]` % des stations existantes seraient retrouvées | 1:00 |
| 10 | Équité et responsabilité | On ne sert pas que les zones déjà bien dotées | Arbitrage efficacité × équité, vocabulaire « potentiel d'amélioration », seuil de confidentialité | 1:00 |
| 11 | Suite possible | Passer à l'échelle, affiner avec les données d'usage de Citiz | 3 prochaines étapes | 0:30 |
| 12 | Merci / questions | — | Contacts, lien du dépôt | — |

## Questions probables

- Pourquoi cette zone ? → `docs/scope.md`.
- D'où viennent les coûts ? → table de coûts + sensibilité (`SOURCES.md`).
- Et si on se trompe sur l'usage ? → limites du modèle, valeur déterministe (population gagnée) indépendante du modèle.

## Checklist avant de répéter

- [ ] Chaque chiffre a une source ou une hypothèse affichée
- [ ] Aucun libellé « mal desservi » sur les cartes
- [ ] Démo testée sur le cache local (plan B)
