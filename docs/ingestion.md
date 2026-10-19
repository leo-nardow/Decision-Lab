# Ingestion : mode d'emploi et dépannage

```bash
python -m src.ingest.run_ingest --config config/zone.yaml            # tout
python -m src.ingest.run_ingest --config config/zone.yaml --only gtfs gbfs
python -m src.ingest.run_ingest --config config/zone.yaml --offline   # n'utilise que data/raw/
```

Sorties : `data/processed/stops.parquet`, `cells.parquet`, plus `data/interim/ingest_report.json` (comptages et avertissements).

## GTFS / GBFS (transport.data.gouv.fr)

Le script interroge l'API `https://transport.data.gouv.fr/api/datasets`, retient les jeux dont le titre contient un mot-clé de `config/zone.yaml`, puis télécharge les ressources GTFS ou les flux GBFS.

Si la découverte automatique rate un flux ou en prend un en trop :
1. Ouvrir la page du dataset sur transport.data.gouv.fr, copier son slug (fin de l'URL).
2. Le coller dans `gtfs_dataset_slugs` / `gbfs_dataset_slugs` dans `zone.yaml`.

Ou déposer à la main les fichiers : GTFS en `.zip` dans `data/raw/gtfs/`, et `gbfs_*.json` dans `data/raw/gbfs/`.

## Filosofi 200 m (INSEE)

Les fichiers sont volumineux et leur URL varie selon le millésime. Deux options :
- coller le lien direct dans `filosofi.url` ;
- télécharger l'archive depuis la page INSEE et la dépose dans `data/raw/filosofi/` (GeoPackage, Shapefile zippé ou CSV avec coordonnées).

Le script lit en priorité un GeoPackage/Shapefile, filtre sur l'emprise, repère la colonne de population (`ind` par défaut) et reprojette en EPSG:2154. **Vérifier les noms de colonnes au premier lancement** : le rapport d'ingestion liste celles trouvées.

## Limites connues

- La classification GBFS par mots-clés du titre est heuristique : contrôler `stops.type` sur un échantillon.
- Le GTFS type un arrêt d'après les lignes qui le desservent (`route_type`) ; un arrêt multimodal reçoit le type le plus « lourd » (tram/métro > rail > bus).
