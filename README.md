# Hackathon Mobility — Open data → décisions d'implantation

Outil d'aide à la décision pour choisir où implanter de nouvelles stations d'autopartage (Citiz), arrêts de bus et stations de vélos partagés.

- **Obj. 1** : carte choroplèthe de l'accès à la mobilité (options à 5 min à pied).
- **Obj. 2** : couches par type d'arrêt/station + population desservie.
- **Obj. 3 (cœur)** : modèle de potentiel d'usage + coûts + liste priorisée sous budget.

## Démarrage rapide

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Choisir/éditer la zone d'étude
$EDITOR config/zone.yaml

# 2. Ingestion (GTFS, GBFS, Filosofi, limites) -> data/processed/*.parquet
make ingest            # ou: python -m src.ingest.run_ingest --config config/zone.yaml

# 3. Tests
make test
```

Si un téléchargement échoue (réseau, URL qui a changé), les scripts disent précisément quel fichier placer à la main dans `data/raw/` : voir `docs/ingestion.md`.

## Structure

```
config/zone.yaml        zone d'étude, mots-clés de recherche des flux, seuils
data/raw|interim|processed   (non versionné, sauf .gitkeep)
src/schemas.py          schémas parquet communs (contrat entre les rôles)
src/config.py           chargement de la config
src/geo.py              CRS, grille, utilitaires
src/ingest/             gtfs.py, gbfs.py, filosofi.py, boundaries.py, run_ingest.py
notebooks/              exploration
app/                    application de démo (carte + curseur budget)
docs/                   scope.md, schemas.md, ingestion.md, ethics.md
slides/                 plans des deux soutenances
SOURCES.md              toutes les sources (URL, date, licence)
```

## Conventions

- CRS de calcul : **EPSG:2154** (Lambert-93). WGS84 (EPSG:4326) uniquement pour l'affichage.
- Échange de données entre rôles : fichiers parquet décrits dans `docs/schemas.md`.
- Une branche par rôle (`geo`, `viz`, `model`, `pitch`), merge fréquent sur `main`.
- Chaque source ajoutée → une ligne dans `SOURCES.md` le jour même.

## Répartition

| Rôle | Périmètre |
|---|---|
| Données/Géo | `src/ingest/`, accessibilité 5 min (B1–B4) |
| Visualisation | carte + app (B5–B7, D1) |
| Modèle/Optimisation | C3–C10 |
| Produit/Éthique/Pitch | `docs/`, `slides/`, coûts, carbone |
