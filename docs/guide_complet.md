# Guide complet — Mobility ETL

Pipeline Python local pour le Hackathon Mobility : catalogue officiel du Point
d'accès national (PAN), sources conservées, exports CSV traçables et tables
normalisées importables dans Microsoft Fabric. Aucun accès à Fabric, Spark, INSEE
ou OpenStreetMap n'est nécessaire.

## Installation

Python **3.10 ou plus récent**. Depuis la racine du projet, dans PowerShell :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m src.main --help
```

Si l'activation PowerShell est interdite, utiliser directement
`.\.venv\Scripts\python.exe` à la place de `python`. Si Windows ouvre le Microsoft
Store, sélectionner un véritable interpréteur Python dans PyCharm ou utiliser son
chemin complet pour créer l'environnement. Aucun package de test supplémentaire.

## JupyterLab / Jupyter Notebook en local

Le pipeline existant est conservé : les notebooks appellent `src.main.run_pipeline`,
qui utilise exactement les mêmes extracteurs, transformations, déduplication,
cache, rapports et exports que la CLI. Aucun accès à Fabric ou Spark.

Depuis la racine du projet :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m ipykernel install --sys-prefix --name mobility-etl --display-name "Python (Mobility ETL)"
.\.venv\Scripts\python.exe -m jupyterlab
```

Pour l'interface Notebook classique :

```powershell
.\.venv\Scripts\python.exe -m notebook
```

Dans Jupyter, sélectionner le kernel **Python (Mobility ETL)**. L'enregistrement
`--sys-prefix` reste dans `.venv` et ne modifie pas les kernels d'autres projets.
La première cellule affiche `sys.executable` : vérifier qu'il pointe vers
`.venv\Scripts\python.exe`. Après déplacement ou recréation de `.venv`,
réinstaller le kernel. En cas d'import manquant, installer les dépendances avec
**cet interpréteur**, puis redémarrer le kernel.

Ouvrir les fichiers dans `notebooks` et les exécuter dans cet ordre :

| Notebook | Usage |
|---|---|
| `01_discovery.ipynb` | Catalogue réel, répartition GTFS/GBFS, métadonnées et candidats Citiz avec Pandas |
| `02_gtfs_ingestion.ipynb` | Ingestion GTFS existante, aperçus des arrêts/lignes/trajets et contrôle WGS84 |
| `03_gbfs_ingestion.ipynb` | Ingestion GBFS/Citiz existante, stations, véhicules et horodatages |
| `04_data_exploration.ipynb` | Comptages descriptifs, regroupements, valeurs manquantes, doublons potentiels et carte Folium |
| `05_population_heatmap.ipynb` | Lyon 69123 : vrais carreaux INSEE 200 m, choroplèthe interactive et observations de mobilité |
| `06_mobility_dashboard.ipynb` | Dashboard communal, graphiques, KPI documentés et exports HTML |
| `07_lyon_mobility_ingestion.ipynb` | Collecte lyonnaise ciblée et cachée, validation, consolidation et rapport des sources |

### Analyse territoriale de Lyon

05 et 06 sont indépendants et **ne téléchargent rien**. Installer les dépendances
de `requirements.txt` (GeoPandas, pyproj et Plotly inclus), puis sélectionner le
kernel **Python (Mobility ETL)**. Les modules `src\lyon` ne modifient pas le
pipeline GTFS/GBFS.

Les paramètres des sources sont dans `data\metadata\lyon_config.json` :
contour officiel identifié par `code=69123`, CSV INSEE et millésime, laissé à
`null` faute de preuve. Le contour communal a été acquis ponctuellement via
l'API Geo officielle et conservé dans `data\raw\local\boundaries`, avec URL,
date et SHA-256. S'il manque après déplacement du projet, fournir un contour
officiel local ou exécuter explicitement :

```python
from pathlib import Path
from src.lyon.geography import download_boundary
download_boundary(Path("data") / "raw" / "local" / "boundaries" / "lyon_69123.geojson")
```

L'inventaire récursif de `data` est actualisé par défaut (`REFRESH_INVENTORY`) :
`data\metadata\dataset_inventory.csv` et `docs\data_audit.md`.
Le grand CSV national est parcouru par blocs ; seuls les carreaux intersectant
le vrai polygone de Lyon sont envoyés à Folium. Les identifiants INSPIRE
définissent le coin sud-ouest en **EPSG:3035**, jamais en longitude/latitude.
La population des carreaux frontaliers reste entière et explicitement signalée ;
elle n'est pas affectée à Lyon au prorata de la superficie. La population
FiLoSoFi n'est pas assimilée à la population municipale du recensement.

Les derniers snapshots terminés sont choisis **par dataset/format**, et non en
additionnant les exécutions. L'enrichissement 07 intègre Citiz Lyon, Vélo'v, Dott,
Leo&Go, Getaround, SNCF, les infrastructures et les neuf arrondissements officiels.
Le flux national Clem' est également contrôlé, sans station communale dans le relevé initial.
Les quais GTFS sont regroupés par parent déclaré et par mode, en conservant
les lignes. Sans parent, le regroupement impose même nom, même mode et diamètre
borné à 150 m, avec méthode tracée. Aucun rapprochement arbitraire entre modes.
Les comptages restent des **observations**, pas une offre exhaustive certifiée.

**TCL actuel est inaccessible sans authentification (HTTP 401).** L'archive
publique d'avril-juillet **2022** est intégrée avec un marquage explicite et un
filtre temporel ; elle ne représente pas le réseau actuel. Les trolleybus ne
sont pas distinguables du bus dans cette archive. Un jeu nommé « TCL » couvrant
Limoges est volontairement exclu. L'ancien fournisseur Citiz Développement ne
couvrait pas Lyon : le bon flux Citiz Métropole de Lyon corrige ce problème.

### Observatoire interactif : collecte et lancement

Depuis la racine, après installation des dépendances :

```powershell
.\.venv\Scripts\python.exe -m src.lyon.ingestion
.\.venv\Scripts\python.exe -m src.lyon.dashboard
Start-Process .\data\processed\visualizations\lyon_mobility_dashboard.html
```

L'ingestion réutilise les extracteurs GTFS/GBFS existants. Les sources déjà
collectées sont relues après vérification SHA-256, sans nouvelle requête de
données. Pour rafraîchir seulement Citiz et Vélo'v, en conservant les autres :

```powershell
.\.venv\Scripts\python.exe -m src.lyon.ingestion --refresh --source citiz --source velov
.\.venv\Scripts\python.exe -m src.lyon.dashboard
```

Dans JupyterLab, 07 est en lecture seule par défaut :
`DOWNLOAD_ENABLED=False`, `REFRESH=False`. Activer explicitement la collecte,
puis exécuter 05 et 06 ; les copies exécutées sont conservées séparément.
Les notebooks historiques 01–04 restent utilisables et inchangés.

L'interface fonctionne **sans serveur**. Les filtres par mode, arrondissement et
présence de l'archive TCL modifient les points, les KPI et les graphiques.
Les préréglages isolent Citiz, les transports collectifs, les vélos/trottinettes
ou la population seule. Le filtre de mode ne modifie pas la population du
territoire. Le filtre d'arrondissement ne somme que les carreaux entièrement
inclus : ce n'est pas sa population municipale exacte.

Stations, quais, véhicules et infrastructures sont distingués. Dott publie des
emplacements virtuels et des véhicules ; Leo&Go publie des voitures libres,
pas des stations ; les voitures Citiz rattachées aux stations sont séparées.
Getaround publie des véhicules avec leurs contraintes de retour, pas un référentiel
de stations. Une relation de type absente reste « type non publié » avec avertissement,
sans classification inventée. Clem' est contrôlé spatialement même lorsqu'il n'a
aucune station dans la commune.
Les disponibilités sont horodatées et ne constituent pas une capacité permanente.
Une catégorie indisponible n'est pas affichée comme zéro station.
Pas de ratio pour 10 000 habitants sans dénominateur municipal compatible.

Traçabilité et conservation :

- `docs\lyon_mobility_sources.md` : URLs vérifiées, dates, accès, licences et limites.
- `data\metadata\lyon_ingestion\latest.json` : manifeste des sources retenues.
- `data\processed\lyon_mobility\<run_id>` : objets normalisés CSV/GeoJSON, couverture et résumé.
- `data\processed\lyon\mode_kpis.csv` : objets, lieux et densités par mode.
- `data\processed\lyon\population_cells.csv` : nombre de lieux et diversité des modes par carreau.
- `data\processed\lyon\dense_cells_few_observations.csv` : carreaux entièrement inclus,
  de plus de 20 000 hab/km², avec 0 ou 1 lieu observé tous modes structurels retenus.
  Seuils descriptifs, pas une mesure de desserte ; le tableau HTML applique les filtres.
- `data\processed\visualizations\lyon_mobility_dashboard_analysis.html` : analyses antérieures conservées.
- Les anciennes sorties modifiées sont copiées dans les répertoires `history`,
  sous une empreinte de contenu ; les sauvegardes des notebooks 05/06 sont dans
  `notebooks\archives`. Les sources brutes et les runs précédents restent présents.

La population reste celle du champ fiscal FiLoSoFi, de millésime local non confirmé.
Les données et Plotly sont intégrés à l'HTML ; Leaflet, MarkerCluster et les tuiles
cartographiques nécessitent une connexion navigateur. Les licences WFS/Dott/Getaround/Clem' non
précisées sont signalées ; vérifier les conditions avant redistribution.

Exports persistants :

- `data\processed\visualizations\lyon_population_heatmap.html` : population par carreau.
- `data\processed\visualizations\lyon_population_density.html` : densité du carreau entier.
- `data\processed\visualizations\lyon_mobility_dashboard.html` : présentation complète.
- `data\processed\lyon` : carreaux GeoJSON/CSV, observations consolidées, KPI,
  classes de densité, sources retenues et limites méthodologiques.
- `docs\kpi_catalog.md` : objectif, formule, sources, périmètre, dates, limites et statut.

Les HTML s'ouvrent directement dans un navigateur. Les calculs sont locaux ;
les scripts Folium et les tuiles OpenStreetMap nécessitent une connexion dans
le navigateur. Plotly est intégré dans le dashboard exporté. Aucune accessibilité
piétonne ni recommandation d'implantation n'est calculée.

Validation ciblée et exécution réelle des deux nouveaux notebooks :

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_lyon -v
.\.venv\Scripts\python.exe -m unittest tests.test_lyon_enrichment -v
node tests\test_observatory.js
.\.venv\Scripts\python.exe tests\execute_notebooks.py --notebooks 05_population_heatmap.ipynb 06_mobility_dashboard.ipynb 07_lyon_mobility_ingestion.ipynb
```

Contrôle facultatif de l'interface dans Microsoft Edge installé :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ui-tests.txt
.\.venv\Scripts\python.exe tests\check_observatory_browser.py
```

Captures desktop/mobile et résultat : `data\metadata\lyon_ui_validation`.
Les tests historiques qui exigent des notebooks sans sorties ou le téléchargement
désactivé signalent les sources déjà exécutées/modifiées localement ; leurs
sorties ne sont pas effacées pour masquer ces écarts.

Les copies exécutées restent sous `data\metadata\notebooks\executed` ; les
notebooks sources existants sont conservés sans effacer leurs sorties.
Les dernières sorties vérifiées de 05/06 ont également été enregistrées dans
leurs notebooks pour une ouverture immédiate ; les versions précédentes complètes
restent dans `notebooks\archives`. Le notebook 07 reste en lecture seule par défaut.
Les résultats Python détaillés, contrôles des empreintes, comptages depuis les
flux bruts et vérifications des jointures sont dans
`data\metadata\lyon_mobility_validation`. La suite compte 77 tests : 74 passent ;
les trois assertions historiques sur les sorties sauvegardées et le paramètre
de téléchargement restent signalées, sans suppression de tests ni d'analyses.

Chaque notebook est indépendant : aucune variable du kernel de 01 n'est requise
pour 02 ou 03. Les imports recherchent la racine contenant `src\main.py` ;
les chemins de données sont construits depuis cette racine, et non depuis le
répertoire courant du kernel. Le lancement depuis `notebooks` fonctionne aussi.

### Paramètres et absence de téléchargement automatique

Les premières cellules exposent `DATA_DIR`, `FORMAT`, `MODE`, `AREA`, `BBOX`,
`LIMIT`, `DATASET_IDS`, `DOWNLOAD_ENABLED`, `RUN_ID` et `RESUME_RUN` selon l'usage.
Les sélections GTFS et GBFS sont indépendantes. Copier les identifiants trouvés
dans 01 vers `DATASET_IDS` dans 02 ou 03.

**02 et 03 sont livrés avec `DOWNLOAD_ENABLED=False`, `LIMIT=1` et un identifiant
d'exemple réel.** Ouvrir un notebook ne lance rien. Même « Run All » ne collecte
pas de ressources opérateur par défaut : les CSV du dernier run local du format
concerné sont simplement relus. En l'absence de run, un message explique comment
activer une collecte. Aucun faux tableau de données n'est créé.

Pour télécharger, choisir les paramètres, mettre `DOWNLOAD_ENABLED=True`, puis
exécuter les cellules dans l'ordre. Un nouveau lancement crée un nouveau snapshot
GBFS ; réexécuter cette cellule avec le téléchargement activé relance l'ingestion.
La reprise nécessite le même ensemble de filtres et ne rafraîchit pas le snapshot.
En lecture seule, `RUN_ID` choisit le run affiché ; les paramètres d'ingestion ne
refiltrent pas rétroactivement les CSV existants.

Dans 01, `ONLINE=True` interroge uniquement le Swagger et le catalogue officiel :
aucun ZIP ni flux opérateur n'est téléchargé. `ONLINE=False` relit le dernier
catalogue sauvegardé et signale explicitement son absence. `DATASET_LIMIT` y
limite seulement l'affichage. Un titre Citiz seul est présenté comme candidat ;
les preuves des systèmes GBFS sont exposées par le rapport de 03.

Les filtres territoriaux de 02/03 ont les mêmes règles que la CLI : `AREA` est une
priorité de métadonnées et exige `BBOX` ; aucun dataset n'est exclu sur une simple
absence de métadonnées. Pour explorer une partie de données déjà collectées,
utiliser `TERRITORY_BBOX` dans 04.

### Retrouver les fichiers et choisir les snapshots

Les notebooks écrivent dans les mêmes `data\raw`, `data\processed` et
`data\metadata` que la CLI. Chaque ingestion affiche son `run_id`, son rapport et
le chemin exact de ses quatre CSV normalisés :
`data\processed\normalized\<run_id>`. Les aperçus GTFS utilisent les CSV sources
du rapport et ne chargent que quelques lignes des trajets volumineux.

04 choisit **un run GTFS et un run GBFS**, chacun étant le plus récent exploitable
de son format, sans dépendre du seul pointeur `latest_run.json` écrasé après 03.
Il ne concatène pas les anciens snapshots. `RUNS` permet d'imposer les deux
identifiants, par exemple :

```python
RUNS = {"gtfs": "IDENTIFIANT_GTFS", "gbfs": "IDENTIFIANT_GBFS"}
```

Un run peut couvrir seulement un dataset : ces résultats ne constituent pas un
inventaire national cumulatif. Les tables affichées préservent les identifiants
texte, les NULL et les zéros. Les coordonnées proches ne sont pas fusionnées.
La carte est enregistrée dans `data\processed\exploration\stations_map.html` ;
`MAX_MAP_POINTS` limite uniquement son affichage. Les DROM restent inclus.
Les bibliothèques JavaScript et les tuiles cartographiques peuvent nécessiter
une connexion dans le navigateur, même lorsque les CSV sont lus hors ligne.

L'orchestration est aussi directement utilisable dans une cellule Python :

```python
from src.main import run_pipeline

summary = run_pipeline(
    output=ROOT / "data", format="gtfs", limit=1,
    dataset_id=["6703a201386f775e01f4269b"],
)
summary["normalized_directory"]
```

Les noms d'options reprennent ceux de la CLI (`dataset_id` reçoit une liste).
Cette fonction ignore les arguments internes `-f` d'IPython, renvoie le résumé
avec `exit_code`, préserve les handlers de journalisation du kernel, lève une
exception en cas d'échec global et expose les échecs partiels dans les rapports.
Cet exemple **active** une ingestion lorsqu'il est exécuté.

## Pipeline original en ligne de commande

```powershell
python -m src.main --mode all
python -m src.main --mode all --limit 5
python -m src.main --mode all --format gtfs
python -m src.main --mode all --format gbfs
python -m src.main --mode all --citiz-only
python -m src.main --mode limit --limit 5 --workers 2
```

`--limit` compte les **datasets**, et non les ressources ou les systèmes internes
d'un manifeste GBFS. Un dataset peut donc entraîner de nombreux téléchargements.
Sans limite, l'ingestion nationale peut être longue et volumineuse. Commencer
avec un petit échantillon.

### Territoire

L'API ne propose pas de filtre géographique documenté. `covered_area` peut décrire
une commune, un EPCI, une région ou simplement « France ». Pour ne pas exclure
silencieusement un réseau pertinent, la sélection territoriale exacte est un
filtrage des coordonnées **après extraction**, par rectangle WGS84 :

```powershell
python -m src.main --mode area --area Lyon --bbox 4.70 45.65 4.95 45.85 --limit 5
python -m src.main --mode region --area Annecy --bbox 6.05 45.85 6.25 45.98 --format gtfs --limit 3
```

Ordre des bornes : **ouest sud est nord**, inclusives. Ces rectangles sont des
exemples, pas des limites administratives. `--area` est une indication de
priorité : les correspondances dans les métadonnées `covered_area` passent en
premier, sans exclure les métadonnées manquantes, nationales ou ambiguës.
`--bbox` est obligatoire pour `area`, `region` ou `--area`. En conséquence, un
filtre territorial seul **ne garantit pas une réduction des téléchargements**.
Utiliser `--limit` ou des identifiants connus pour maîtriser leur volume :

```powershell
# Citiz AURA, identifiant observé dans le catalogue officiel
python -m src.main --mode area --bbox 4.70 45.65 4.95 45.85 --format gbfs --dataset-id 678e69be93b3f9e17df18b70
```

`--dataset-id` est répétable. Les données sources et les CSV de niveau 1 restent
**complets**, même hors rectangle. Le rectangle filtre les stations et véhicules
normalisés ; les états sont limités aux stations retenues. Un véhicule sans
coordonnées reste sélectionnable via sa station connue. Les lignes GTFS restent
celles du dataset entier : leur restriction spatiale nécessitera les jointures
`stop_times → trips → routes`. Les coordonnées absentes ou invalides sont
conservées en source, signalées et mises à NULL dans la projection ; sans
coordonnées valides, une entité non rattachable n'entre pas dans un rectangle.

En mode national, aucune restriction à la France métropolitaine : DROM et arrêts
transfrontaliers des réseaux du catalogue sont conservés. « France » désigne le
catalogue national, pas un découpage polygonal des frontières.

### Citiz

Le même catalogue est utilisé pour tous les GBFS et pour Citiz ; aucune deuxième
requête de recherche Citiz ni ingestion parallèle de la même ressource.
Les preuves sont conservées : éditeur, propriétaires, URLs et
`system_information` (identifiant, nom, opérateur et URL du réseau).
Un titre ou un tag seul est un **candidat**, pas une confirmation.

Avec `--citiz-only`, les candidats du catalogue sont prioritaires. Le pipeline
inspecte la découverte et les informations système des réseaux non confirmés,
mais ne télécharge pas leurs autres flux. Cela permet de découvrir un opérateur
Citiz même lorsque le titre du dataset ne le mentionne pas. Les sondes non Citiz
sont rapportées comme `ignored`. Une identification impossible ou un flux Citiz
inexploitable apparaît dans les avertissements/erreurs, sans données inventées.

### Reprise et réglages

```powershell
python -m src.main --mode all --format gtfs --limit 5 --workers 2 --timeout 60 --retries 3 --request-interval 0.3
# Reprendre avec les mêmes filtres et le même dossier de sortie :
python -m src.main --mode all --format gtfs --limit 5 --resume-run IDENTIFIANT_DU_RUN
```

Le run est affiché dans les logs et dans `data\metadata\latest_run.json`.
Les ressources terminées sont reprises si leurs CSV passent le contrôle SHA-256.
Les ressources en échec ou partielles sont retraitées. Les JSON d'un run repris
sont réutilisés : **reprendre un snapshot ne signifie pas actualiser le GBFS**.
Un nouveau lancement sans `--resume-run` crée un nouvel instantané GBFS.

Le cache GTFS utilise ETag/Last-Modified (requêtes conditionnelles). Sans
validateurs HTTP, la même révision `updated` du catalogue permet la réutilisation ;
sans ces informations, une nouvelle requête est nécessaire. `--refresh` force un
nouveau transfert GTFS et n'est pas compatible avec la reprise.
Les octets du cache sont vérifiés par SHA-256.

`--max-download-mb` (2048 par défaut), `--max-uncompressed-mb` (10240) et
`--workers` bornent les ressources utilisées. Les JSON sont plafonnés à 128 Mio.
Les ZIP sont lus sur disque, extraits en streaming, avec contrôle des chemins,
liens symboliques, doublons de chemins, nombre d'entrées, taille et CRC.
Les `.part` ne sont jamais considérés comme des fichiers terminés.
Les timeouts, retries HTTP avec backoff et `Retry-After` évitent qu'une panne
isolée arrête les autres ressources. L'intervalle de requête est géré par hôte.

Codes de sortie : **0** succès (y compris sondes ignorées), **2** résultat partiel,
ressources en échec ou sélection vide, **1** échec global, **2** également pour
les arguments invalides selon la convention `argparse`. Toujours lire le rapport.
Ne pas lancer simultanément deux processus sur le **même dossier de sortie** :
le verrouillage de cache et des reprises est interne à un processus.

## Organisation des sorties

`--output CHEMIN` remplace le dossier `data`.

```text
data\
  raw\
    http\static\                        cache binaire GTFS + métadonnées HTTP
    http\<run_id>\                      octets JSON originaux + métadonnées HTTP
    gtfs\<dataset_id>\<resource_hash>\   ZIP par SHA-256 et fichiers extraits
    gbfs\<dataset_id>\<resource_hash>\<run_id>\  copies JSON lisibles
  processed\
    gtfs\<dataset_id>\<resource_hash>\<run_id>\   CSV sources + normalized\
    gbfs\<dataset_id>\<resource_hash>\<run_id>\<system_hash>\  CSV relationnels
    gbfs\<dataset_id>\<resource_hash>\<run_id>\normalized\
    normalized\<run_id>\                quatre CSV consolidés du run
  metadata\
    latest_run.json                     pointeur vers les dernières sorties
    ingestion_report.csv                copie du dernier rapport terminé
    runs\<run_id>\
      config.json, selection.json       filtres et datasets sélectionnés
      catalogue.json, openapi.json      réponses officielles sauvegardées
      ingestion_report.csv              rapport de chaque ressource et alias
      resource_aliases.csv              correspondances de ressources identiques
      gbfs_feeds.csv                    provenance, SHA-256, version, TTL de chaque flux
      data_quality.csv                  anomalies et références non résolues
      ingestion.log, summary.json
      resources\<hash>.json             checkpoints par ressource
```

Les hashes raccourcis servent uniquement aux noms de répertoires ; les
identifiants source complets figurent dans les CSV et métadonnées.
Les exports consolidés contiennent uniquement **ce run**, et jamais les anciens
snapshots ni les fichiers laissés par une transformation en échec.
Les résultats partiels exploitables y figurent, avec leur statut dans le rapport.

### Niveau 1 : sources

GTFS : tous les `.txt` tabulaires sont exportés en CSV UTF-8. Les colonnes et
identifiants d'origine ne sont pas recodés ; les champs supplémentaires sont
conservés, notamment calendriers, tracés, fréquences, tarifs et extensions.
Les autres fichiers, dont `locations.geojson` GTFS Flex, restent dans le ZIP et
dans l'extraction. Les colonnes `_etl_dataset_id`, `_etl_resource_id`,
`_etl_retrieved_at` permettent les jointures composites sans collision.
Les horaires **au-delà de 24 h** et dates calendaires `YYYYMMDD` restent au format
GTFS : ne pas les convertir prématurément en heures SQL ou en UTC.

GBFS : découverte 1.x/2.x enveloppée par langue, 3.x directe, et manifestes
multi-systèmes. Une seule version supportée par système est choisie dans un
manifeste (la plus récente). Tous les flux annoncés de cette version sont
conservés : informations système, stations, états, véhicules, régions, tarifs,
géofencing et extensions. Les endpoints optionnels ne sont pas devinés.
Les versions majeures inconnues sont signalées comme non supportées.

Chaque objet/collection imbriqué possède une table, avec `_etl_row_uid`,
`_etl_parent_uid` et `_etl_index` (position d'origine, base 0).
Les tableaux de scalaires ont une colonne `value`. Les champs imbriqués restent
**également sérialisés en JSON** dans leur table parent : aucun attribut ni tableau
vide n'est perdu. Le fichier `*_tables.json` de chaque flux décrit le chemin JSON,
le nom du CSV, ses colonnes et son nombre de lignes. Les colonnes originales
gardent leur casse ; seules les projections normalisées ont un schéma uniforme.
La langue française est privilégiée pour la découverte et les noms normalisés,
sinon la première langue disponible est utilisée. Les traductions fournies par
les flux récupérés sont conservées en source.

Les ressources strictement identiques sont dédupliquées par identifiant PAN,
identifiant data.gouv ou URL canonique (fragment retiré, paramètres conservés).
La déduplication intervient après sélection. Les alias restent dans le rapport ;
les tables normalisées utilisent la source canonique sélectionnée.
Les stations proches, voire coïncidentes, **ne sont jamais fusionnées** sans preuve.

## Schémas normalisés et Microsoft Fabric

CSV : UTF-8 sans BOM, séparateur virgule, guillemets CSV standards, en-tête même
pour une table vide. Une cellule vide représente **NULL**, jamais un zéro inventé.
Les booléens sont `0/1/NULL`. Dates normalisées ISO 8601 avec fuseau UTC.
Les formats, dates et horaires originaux restent disponibles au niveau 1.

Les UID sont des SHA-256 hexadécimaux, stables à identifiants source inchangés,
calculés sur `[dataset_id, resource_id, system_id, type_entité, id_source]`.
Ainsi, deux ressources ou deux systèmes d'un manifeste ayant `station_id=001`
ne fusionnent pas. Une station GTFS et un véhicule GBFS ne partagent pas de clé.
Un changement d'identifiant chez le producteur entraîne un nouvel UID ; certains
identifiants de véhicules GBFS peuvent volontairement tourner pour la confidentialité.

### `mobility_stations.csv`

| Colonnes | Type SQL conseillé | Sens |
|---|---|---|
| `station_uid` | VARCHAR(64) | Clé de l'entité dans sa source |
| `source_dataset_id`, `source_resource_id`, `source_system_id`, `source_station_id` | VARCHAR | Références exactes, système NULL pour GTFS |
| `operator_name`, `network_name`, `station_name` | VARCHAR/NVARCHAR | Noms fournis, NULL si attribution inconnue |
| `mobility_type` | VARCHAR | `public_transit` pour GTFS ; `form_factor` GBFS, `mixed`, ou sous-type du catalogue si disponible |
| `station_kind` | VARCHAR | `gtfs_stop`, `gbfs_station`, `gbfs_virtual_station` |
| `location_type` | VARCHAR | Code GTFS, `0` par défaut selon le standard ; NULL pour GBFS |
| `parent_station_uid` | VARCHAR(64) | Référence GTFS parent si fournie |
| `latitude`, `longitude` | FLOAT/DOUBLE | WGS84 / EPSG:4326 ; latitude [-90,90], longitude [-180,180] |
| `capacity` | BIGINT nullable | Capacité GBFS, pas une fréquentation |
| `is_citiz` | TINYINT nullable | Identification explicite |
| `source_format` | VARCHAR | `GTFS` ou `GBFS` |
| `retrieved_at` | VARCHAR puis DATETIMEOFFSET | Date réelle du téléchargement utilisé |

En GTFS multi-agences, l'opérateur d'un arrêt reste NULL lorsque l'affectation
n'est pas certaine. Les quais, gares, entrées et nœuds de cheminement ne sont pas
des stations physiques distinctes à additionner aveuglément : utiliser
`location_type` et `parent_station_uid`. Le filtre spatial peut laisser un parent
hors rectangle ; la relation complète est disponible au niveau 1.

### `mobility_routes.csv`

| Colonnes | Type SQL conseillé | Sens |
|---|---|---|
| `route_uid` | VARCHAR(64) | Clé GTFS |
| `source_dataset_id`, `source_resource_id`, `source_route_id` | VARCHAR | Références de source |
| `operator_name`, `route_name` | VARCHAR/NVARCHAR | Opérateur de `agency_id`, nom long puis nom court |
| `route_type` | VARCHAR | Code GTFS original, y compris codes étendus |
| `retrieved_at` | VARCHAR puis DATETIMEOFFSET | Horodatage du fichier |

### `mobility_station_status.csv`

| Colonnes | Type SQL conseillé | Sens |
|---|---|---|
| `station_uid` | VARCHAR(64) | Jointure vers les stations, si leurs informations sont disponibles |
| `source_dataset_id`, `source_resource_id`, `source_system_id` | VARCHAR | Provenance |
| `vehicles_available`, `docks_available` | BIGINT nullable | Totaux publiés ; somme des types seulement en l'absence de total |
| `is_installed`, `is_renting`, `is_returning` | TINYINT nullable | Indicateurs publiés |
| `status_timestamp` | VARCHAR puis DATETIMEOFFSET | `last_reported` de la station, NULL si absent |
| `feed_timestamp` | VARCHAR puis DATETIMEOFFSET | `last_updated` de l'enveloppe |
| `retrieved_at` | VARCHAR puis DATETIMEOFFSET | Date de collecte, distincte de la date métier |

Pas d'état GTFS inventé. Un état sans fiche station reste traçable et est signalé.
Ne pas additionner les différents snapshots comme des stations supplémentaires.

### `mobility_vehicles.csv`

| Colonnes | Type SQL conseillé | Sens |
|---|---|---|
| `vehicle_uid` | VARCHAR(64) | Clé de véhicule, **pas** une station |
| `source_dataset_id`, `source_resource_id`, `source_system_id`, `source_vehicle_id` | VARCHAR | Provenance et `bike_id`/`vehicle_id` |
| `station_uid` | VARCHAR(64) nullable | Rattachement publié, NULL en free-floating sans station |
| `vehicle_type_id`, `mobility_type` | VARCHAR | Type source et forme du véhicule |
| `latitude`, `longitude` | FLOAT/DOUBLE nullable | Position, si publiée |
| `is_reserved`, `is_disabled`, `is_citiz` | TINYINT nullable | Indicateurs source / identification |
| `status_timestamp`, `retrieved_at` | VARCHAR puis DATETIMEOFFSET | Date métier et collecte |

Importer les fichiers consolidés d'**un run choisi** dans le Lakehouse. Imposer les
types des identifiants en texte pour conserver les zéros initiaux. Convertir les
chaînes ISO en dates lors de la création des tables SQL/Delta. Les CSV sources
restent la référence pour les futures modélisations et jointures spatiales.

Export supplémentaire Parquet, sans Spark :

```powershell
python -m pip install -r requirements-parquet.txt
python -m src.main --mode all --limit 2 --parquet
```

Les quatre tables normalisées reçoivent aussi un fichier `.parquet`, écrit par
lots, avec identifiants texte, nombres typés et NULL conservés. Les dates restent
des chaînes ISO portables ; conversion possible lors de l'import Fabric.

## Rapports et limites

`ingestion_report.csv` donne dataset, ressource, titre, éditeur, format, URLs,
licence du catalogue, révision source, date de collecte, version, téléchargement,
statut, preuves Citiz, compteurs par table (objets JSON), avertissements, erreurs
et dossier de sortie. Les statuts sont `success`, `partial`, `failed`, `ignored`
et `duplicate`. Les références canoniques sont dans `resource_aliases.csv`.
`gbfs_feeds.csv` complète la traçabilité au niveau flux/système avec version,
TTL, date métier, empreinte, fichier binaire original et nombre de lignes.
Les compteurs GBFS de niveau 1 incluent les lignes relationnelles imbriquées :
ce ne sont **pas** des nombres de stations ou de véhicules.

La validation porte sur les enveloppes GBFS, versions supportées, structure CSV,
colonnes GTFS principales, identifiants et plages WGS84. Ce n'est pas un
validateur exhaustif de conformité GTFS/GBFS. Un fichier invalide ne fait pas
échouer les autres ressources. Une grosse archive ou un JSON au-delà des limites
est signalé, pas tronqué. Les JSON sont parsés un par un en mémoire ; leur
projection relationnelle peut nécessiter plus de RAM que les octets téléchargés.

Les services peuvent être indisponibles, anciens, incomplets, soumis à
authentification ou publier une localisation inexacte. Les licences sont celles
publiées dans le catalogue et les informations système : vérifier leurs
conditions avant redistribution. Aucune présence de véhicule ne prouve qu'il est
réservable ou accessible à pied ; ne pas confondre disponibilité et desserte
permanente. Le pipeline ne calcule **ni population couverte, ni temps de marche,
ni fréquentation, ni coût ou recommandation d'implantation**.

## Tests et vérifications réelles

```powershell
python -m unittest discover -s tests -v
```

Fixtures synthétiques hors ligne : ZIP/CRC et chemins dangereux, champs absents,
horaires GTFS >24 h, DROM, UID, schémas GBFS 1/2/3 et manifestes, langues,
CSV relationnels, NULL/zéro, filtres spatiaux, déduplication, requêtes HTTP locales,
retries, cache corrompu, snapshots, isolation des erreurs et reprise.
Les fixtures de test ne sont pas présentées comme des observations de l'API.
Résultat de la suite exécutée sur Python 3.14 après adaptation Jupyter :
**40 tests réussis**, option Parquet incluse. Les nouveaux tests couvrent le format
des quatre notebooks, la compilation des cellules, les imports depuis la racine
et `notebooks`, les paramètres sûrs, l'API Python, la préservation des logs
du kernel, les identifiants Pandas et la sélection des snapshots par format.
Sans `pyarrow`, seul le test Parquet est ignoré explicitement.

**Vérification réseau effectuée le 20 octobre 2026 :**
le Swagger officiel charge `/api/openapi`. La description de `GET /api/datasets`
précise une réponse unique **non paginée**, sans paramètres de filtre documentés
(seul un header d'autorisation optionnel). Le catalogue réel observé comporte
486 datasets GTFS et 155 GBFS, dont 12 publiés par « Réseau Citiz ».

Deux exécutions réelles, sans Fabric, ont abouti :

| Dataset | Format | Résultat normalisé observé |
|---|---|---|
| Réseau européen AVE Renfe — `6703a201386f775e01f4269b` | GTFS | 16 arrêts, 10 lignes ; 176 trajets et 1612 horaires conservés en source |
| Autopartage Citiz Développement — `678f5e10a7133882a3499576` | GBFS 3.0 | 64 stations, 64 états, 90 véhicules ; opérateur Citiz confirmé |

Les artefacts de ces essais sont dans `data\smoke_gtfs` et `data\smoke_gbfs`,
avec les rapports, réponses API, sources et dates de collecte. Ces volumes sont
des **observations datées**, pas des constantes de l'application. L'ingestion
nationale exhaustive, les 12 réseaux Citiz et toutes les variantes de producteurs
n'ont pas été validés par ces deux échantillons.

Une exécution combinée est également disponible dans
`data\processed\normalized\20261020T095045263331_0000` : **80 stations/arrêts,
10 lignes, 64 états et 90 véhicules**. La reprise de ce run n'a déclenché aucun
nouveau transfert. L'export Parquet a été exécuté sur ces quatre tables et les
nombres de lignes relus ont été comparés aux CSV. Les tests vérifient aussi les
tables Parquet vides, les NULL, les types numériques et les identifiants texte
lorsque l'option `pyarrow` est installée.

### Exécution réelle des notebooks

Après installation du kernel, le lanceur de validation utilise `nbclient` pour
exécuter chaque notebook dans un **véritable kernel Jupyter**, avec arrêt sur la
première erreur de cellule :

```powershell
# Lecture locale, nécessite un catalogue et des CSV préexistants :
.\.venv\Scripts\python.exe -m tests.execute_notebooks
# Validation réseau explicite, un dataset connu par format :
.\.venv\Scripts\python.exe -m tests.execute_notebooks --download-samples
```

Le mode échantillon force une limite de 1 et les identifiants AVE Renfe et Citiz
Développement dans des copies en mémoire. Les notebooks livrés restent
non exécutés et gardent leurs téléchargements désactivés. Les copies exécutées,
sorties comprises, sont conservées dans
`data\metadata\notebooks\executed\<validation_id>`.

Le 20 octobre 2026, les **quatre notebooks ont été exécutés avec succès dans les
deux modes**, lecture locale puis réseau avec ingestion des deux échantillons.
Les journaux du contrôle sont `data\metadata\notebooks-offline.log` et
`data\metadata\notebooks-live.log`.

Les CSV réellement produits depuis les kernels sont :

| Format | Dossier sous `data\processed\normalized` | Résultat |
|---|---|---|
| GTFS | `20261020T100704509161_0000` | 16 arrêts/noeuds, 10 lignes |
| GBFS Citiz | `20261020T100709264091_0000` | 64 stations, 64 états, 90 véhicules |

La sélection automatique de 04 a réuni ces deux snapshots sans duplication
d'historique : 80 lignes de stations/arrêts. Les en-têtes, coordonnées, fichiers
persistés et jointures des états aux stations ont été vérifiés. `pip check`
n'a signalé aucune dépendance incohérente.

Deux avertissements d'environnement ont été observés, sans erreur de cellule :
le support `add_reader` de l'event loop Windows via un thread selector Tornado,
et l'avertissement IPKernel sur le transport TCP non chiffré du kernel local.
Ce contrôle n'a pas exposé de serveur Jupyter sur le réseau. Il a vérifié la
génération de la carte HTML ; le rendu visuel des tuiles dans un navigateur
n'a pas été vérifié. L'ingestion nationale et les autres opérateurs restent
hors de cet échantillon.
