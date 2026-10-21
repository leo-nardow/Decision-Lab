# Mobility ETL — Démarrage rapide

## Outil d'aide a la decision Citiz (sans notebook)

Le dashboard comporte cinq vues : synthese, diagnostic pieton, recommandations sous
budget, analyse avancee, et **dashboard preexistant conserve a l'identique**.
Les recommandations estiment une couverture Citiz, pas une demande commerciale.
TCL 2022 reste historique; le millesime INSEE est non confirme.

Depuis la racine, dans PowerShell :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m src.lyon.ingestion
.\.venv\Scripts\python.exe -m src.lyon.walking --extract
.\.venv\Scripts\python.exe -m src.lyon.decision
.\.venv\Scripts\python.exe -m src.lyon.dashboard
Start-Process .\data\processed\visualizations\lyon_mobility_dashboard.html
```

L'ingestion reutilise les caches valides et decouvre les CSV locaux. L'extrait OSM
est deja fourni en cache : la commande `walking --extract` ne le retelecharge pas.
Apres ajout de donnees dans `data\raw\local\datasets`, relancer ingestion,
decision, puis dashboard, dans cet ordre. Un schema inconnu est signale et exige
un adaptateur : il n'est jamais interprete silencieusement.

L'audit complet peut etre regenere separement :

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; from src.lyon.inventory import audit_data; audit_data(Path.cwd())"
```

Resultats et exports Power BI Desktop : `data\processed\lyon_decision`.
Sources locales normalisees et versionnees : `data\processed\local_sources`.
La carte historique reste dans `data\processed\visualizations\lyon_mobility_existing.html`.
La nouvelle interface embarque Leaflet localement et utilise IGN, avec repli
vectoriel sans tuiles si le service externe est indisponible.

Methodes, couts, limites et validation : [guide decisionnel](docs/decision_support.md).
Le modele economique distingue depenses publiques HT par site, frais communs
et engagements operateur, avec sources et hypotheses consultables dans l'analyse.
Export statique : `.\.venv\Scripts\python.exe -m src.lyon.deploy`.
Procedure Netlify/GitHub Pages et reserves de licences :
[publication statique](docs/publication_statique.md). Aucun backend requis.
Les sections suivantes conservent le parcours historique par notebooks, facultatif.

**Prérequis : Python 3.10+**, un navigateur et Internet pour la collecte et les fonds de carte.
Conserver le dossier `data` fourni (données INSEE et contour de Lyon).
Commandes à lancer **à la racine du projet**.

## 1. Installer et lancer Jupyter

**Windows (PowerShell) :**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m ipykernel install --sys-prefix --name mobility-etl --display-name "Python (Mobility ETL)"
.\.venv\Scripts\python.exe -m jupyterlab
```

**Linux (Bash) :**

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -m ipykernel install --sys-prefix --name mobility-etl --display-name "Python (Mobility ETL)"
./.venv/bin/python -m jupyterlab
```

Sous Debian/Ubuntu, si `venv` ou Python manque : `sudo apt install python3 python3-venv python3-pip`.
Ne pas réutiliser un `.venv` Windows sous Linux : le recréer.

Installation à faire une seule fois. Ensuite, seule la dernière commande est nécessaire.
Si `python` ouvre le Microsoft Store, installer Python ou utiliser le chemin de son interpréteur.

## 2. Collecter et lancer les agrégations

Dans Jupyter, choisir le noyau **Python (Mobility ETL)** puis ouvrir les notebooks dans cet ordre.
Pour chacun, exécuter **toutes les cellules** (*Run → Run All Cells*) :

1. `notebooks\07_lyon_mobility_ingestion.ipynb` : mettre `DOWNLOAD_ENABLED = True`, laisser `REFRESH = False`, puis exécuter pour collecter et consolider les données (cache réutilisé).
2. `notebooks\05_population_heatmap.ipynb` : calculer les agrégations population/mobilité et générer la carte.
3. `notebooks\06_mobility_dashboard.ipynb` : générer et afficher le dashboard.

Pour actualiser les sources au lieu de réutiliser le cache, mettre `REFRESH = True` dans le notebook 07.

## 3. Ouvrir le dashboard

Dans un **deuxième terminal**, à la racine :

**Windows (PowerShell) :**

```powershell
Start-Process .\data\processed\visualizations\lyon_mobility_dashboard.html
```

**Linux (Bash, session graphique) :**

```bash
xdg-open ./data/processed/visualizations/lyon_mobility_dashboard.html
```

Le dashboard est un fichier HTML : **aucun serveur supplémentaire à lancer**.
Après une nouvelle collecte, réexécuter 05 puis 06 et actualiser le navigateur.

Documentation détaillée : [guide complet](docs/guide_complet.md).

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


## Sources

### Transports :
National access point for transport data: \
https://transport.data.gouv.fr/datasets

Public transit (GTFS) \
https://transport.data.gouv.fr/datasets?type=public-transit

Shared vehicles (GBFS) \
https://transport.data.gouv.fr/datasets?type=vehicles-sharing

Citiz car sharing, partner of the hackathon (GBFS feeds per regional network) \
https://transport.data.gouv.fr/datasets/offre-et-disponibilite-temps-reel-du-service-citiz-en-autopartage-metropole-de-lyon

Transport stops in France (national aggregate of GTFS stops, not deduplicated) \
https://www.data.gouv.fr/datasets/arrets-de-transport-en-france

### Population

Worldwide catalog of GBFS feeds (MobilityData) \
https://github.com/MobilityData/gbfs/blob/master/systems.csv

Population per 200 m grid square (INSEE, Filosofi) \
https://www.insee.fr/fr/statistiques/8735162

Administrative and IRIS boundaries (IGN)\
https://geoservices.ign.fr/adminexpress

Pedestrian and road network (OpenStreetMap)\
https://download.geofabrik.de/europe/france.html