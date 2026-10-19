# Schémas de données communs (parquet)

Contrat entre les rôles : tant que ces colonnes sont respectées, chacun travaille en parallèle. Toute modification passe par une PR et une mise à jour de ce fichier **et** de `src/schemas.py`.

CRS de stockage : **EPSG:2154**. Les colonnes `lon`/`lat` (WGS84) sont fournies pour l'affichage.

## `data/processed/stops.parquet` (GeoParquet)

| Colonne | Type | Description |
|---|---|---|
| `id` | str | Identifiant unique `<source>:<id_origine>` |
| `name` | str | Nom de l'arrêt/station |
| `type` | str | `bus`, `tram_metro`, `rail`, `velo`, `trottinette`, `autopartage`, `citiz`, `autre` |
| `source` | str | `gtfs` ou `gbfs` |
| `network` | str | Titre du jeu de données d'origine |
| `capacity` | float | Capacité si connue (GBFS), sinon NaN |
| `lon`, `lat` | float | WGS84 |
| `geometry` | Point | EPSG:2154 |

## `data/processed/cells.parquet` (GeoParquet)

| Colonne | Type | Description |
|---|---|---|
| `id` | str | Identifiant du carreau 200 m |
| `pop` | float | Population (individus) |
| `geometry` | Polygon | EPSG:2154 |

## `data/processed/access.parquet` (produit par l'étape B2, non généré par l'ingestion)

| Colonne | Type | Description |
|---|---|---|
| `cell_id` | str | Référence `cells.id` |
| `n_bus`, `n_tram_metro`, `n_rail`, `n_velo`, `n_trottinette`, `n_autopartage`, `n_citiz` | int | Nombre d'options à moins de 5 min à pied |
| `n_total` | int | Somme |
| `method` | str | `euclidean_400m` ou `network_walk` |

## Règles

- Dédoublonnage des arrêts : même `type` à moins de 15 m → on garde un seul point (règle à documenter si elle change).
- Les cellules sous `privacy.min_population_display` sont masquées **à l'affichage** uniquement.
