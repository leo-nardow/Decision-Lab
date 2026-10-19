# Périmètre de l'étude

> À valider en équipe avant de coder (30 min max). L'énoncé autorise de se limiter à une métropole ou une région **à condition de le justifier**.

## Zone retenue (proposition par défaut)

**Métropole de Lyon** (`config/zone.yaml`, `zone.name: lyon`).

## Critères de choix

| Critère | À vérifier | Résultat |
|---|---|---|
| Présence de Citiz | Un flux GBFS Citiz couvre la zone sur transport.data.gouv.fr | ☐ |
| Qualité GTFS | Un GTFS à jour avec `stops.txt`, `stop_times.txt`, `routes.txt` | ☐ |
| Flux GBFS partagés | Vélos en libre-service et/ou trottinettes | ☐ |
| Diversité | Centre dense + périphérie moins dense | ☐ |
| Filosofi 200 m | Carreaux disponibles sur l'emprise | ☐ |

## Justification (à rédiger)

- Pourquoi cette zone :
- Ce que le pipeline permet de faire passer à l'échelle (changer `zone.yaml`) :
- Limites assumées (zone unique, pas de DROM) :

## Si Citiz est absent de la zone

Le backtest (C10) n'est alors plus possible : l'objectif 3 devient « où et comment Citiz pourrait s'implanter ». À documenter ici.
