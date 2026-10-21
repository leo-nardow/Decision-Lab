# Audit des donnees locales

Audit du 2026-10-21T13:56:09.796627+00:00 : **1577 fichiers** ; **3,120,502,202 octets**. Sources preservees.
Inventaire recursif : tout `data`, y compris caches, archives, sorties et smoke tests. L'inventaire lui-meme est exclu. Les fichiers crees apres cet audit seront inclus a sa prochaine execution. Les sous-tables JSON relationnelles sont auditees en CSV.

## Methode
CSV lus par blocs de 50 000 lignes : nombre de lignes et NULL exacts (champ vide uniquement ; NA reste du texte). Encodage et separateur detectes par fichier. Types semantiques indicatifs observes sur au plus 1 000 valeurs par colonne et par bloc ; identifiants toujours charges en texte. Le schema Parquet est natif. JSON >32 Mo, formats geographiques non-GeoJSON et caches binaires : metadonnees seulement, explicitement signales. Les membres ZIP ne sont pas decomptes comme des lignes. L'inventaire reference aussi les doublons physiques et historiques, sans les cumuler dans l'analyse. Millesime inconnu n'est pas assimile a la date du fichier.
Reconstruction INSPIRE : identifiant CRS3035, resolution, northing, easting du coin sud-ouest. Specification : https://inspire-mif.github.io/technical-guidelines/data/gg/dataspecification_gg.pdf . Le code commune/arrondissement lcog_geo liste des intersections et ne fournit pas de population repartie par commune.

## Sources ajoutees manuellement
- `raw\local\boundaries\lyon_69123.geojson` : 1.0 lignes ; limite officielle Lyon.
- `raw\local\boundaries\lyon_69123.source.json` : 1.0 lignes ; support, derive ou couverture a verifier.
- `raw\local\datasets\carreaux_200m_met.csv` : 2298582.0 lignes ; exploitable Lyon apres reconstruction INSPIRE et intersection.
- `raw\local\datasets\projections_scenario_central.csv` : 101.0 lignes ; contexte departemental uniquement, aucune desagregation a Lyon.
- `raw\local\walking\latest.json` : 1.0 lignes ; support, derive ou couverture a verifier.
- `raw\local\walking\Lyon.osm.pbf` : nan lignes ; fichier annexe, journal, notebook ou visualisation.
- `raw\local\walking\Lyon.osm.source.json` : 1.0 lignes ; support, derive ou couverture a verifier.
- `raw\local\walking\osm_walk_d5c94dc6f2bc7c22e3509246f58ec4f3487a7d9eae7372596895a5d7f765adb5.json` : 1.0 lignes ; support, derive ou couverture a verifier.
- `raw\local\walking\osm_walk_d5c94dc6f2bc7c22e3509246f58ec4f3487a7d9eae7372596895a5d7f765adb5.source.json` : 1.0 lignes ; support, derive ou couverture a verifier.
- `raw\local\walking\tile_9d1a547690ed34ac81647c77ef8f41775aa01ac620f96362a1528438342716b0.json` : 1.0 lignes ; support, derive ou couverture a verifier.

## Extension decisionnelle
La chaine `src.lyon.local_sources` integre les schemas locaux reconnus et preserve leurs versions. Les projections departementales restent du contexte, jamais une population projetee pour Lyon. Un reseau OSM public est desormais mis en cache et utilise par `src.lyon.decision` pour l'accessibilite et l'optimisation. Les limites descriptives de l'ancien observatoire restent valables pour sa vue historique, pas comme description de cette nouvelle chaine. Voir `docs/decision_support.md` et `data/processed/lyon_decision` pour les methodes, periodes, calculs, couts hypothetiques et KPI conditionnels.

## Exploitabilite pour Lyon
- `carreaux_200m_met.csv` : population `ind`, menages, ages, logements, revenus, imputation `i_est_200` et codes `lcog_geo`. Reconstruction des vrais carres depuis `CRS3035RES200mN...E...`, puis intersection avec 69123. `lcog_geo` ne suffit pas a repartir les habitants d'un carreau frontalier. Les indicateurs FiLoSoFi portent sur le champ fiscal, pas necessairement la population municipale du recensement.
- Millesime du CSV non prouve par son nom : schema compatible avec FiLoSoFi 2017 (https://www.insee.fr/fr/statistiques/6215138), mais cette correspondance seule ne prouve pas l'origine. Le dashboard affiche **non confirme** ; renseigner la configuration seulement apres verification de l'archive/source.
- Aucun contour administratif n'etait present lors de l'inspection initiale. Un seul petit contour officiel 69123 est acquis explicitement via https://geo.api.gouv.fr/communes/69123?geometry=contour&format=geojson ; cache local et provenance SHA-256. Aucun rectangle ne remplace la commune. Les neuf arrondissements officiels sont ajoutes par la collecte ciblee 07 ; comptages de mobilite par secteur possibles, sans population exacte par arrondissement.
- Tables normalisees : dernier snapshot termine par dataset/format (les anciennes executions ne sont pas additionnees). GTFS locaux : FlixBus/FlixTrain, BlaBlaCar Bus, Eurostar, Trenitalia, Renfe ; points internationaux hors Lyon exclus spatialement. Ces premieres observations restent accessibles dans les historiques. Le dashboard enrichi utilise le referentiel SNCF pour compter les gares physiques sans additionner les memes gares par compagnie.
- Le GBFS initial Citiz Developpement ne contient pas de station lyonnaise : zero observation locale ne signifie pas absence de Citiz a Lyon.
- Les repertoires `smoke_gtfs` / `smoke_gbfs` sont audites mais non integres comme une collecte de production. Parquet et CSV d'un meme run ne sont pas additionnes.

## Sources du catalogue et enrichissement
TCL : `5de42c4d8b4c417a10e62ec9` et `632a56a6a0eb7f886aeacfa5` ; Citiz Metropole de Lyon : `68017aade8f8b0f5ced063dc` ; Velo'v : `56ec0a73c751df73c4cc7169` ; Leo&Go : `657b89d24b21cb1b576b3943` ; Dott Lyon : `67a22857d00efca27a070eca`. Ces identifiants proviennent du diagnostic initial. Le second TCL `632a56a6a0eb7f886aeacfa5` est celui de Limoges : il est exclu de Lyon. L'enrichissement est trace dans `docs/lyon_mobility_sources.md`, `data/metadata/lyon_ingestion/latest.json` et les datasets consolides `data/processed/lyon_mobility`. Citiz Lyon, Velo'v et autres sources y sont integres si la collecte 07 a ete executee. TCL actuel : HTTP 401 ; archive publique 2022 uniquement, pas l'offre actuelle.

## Croisements et KPI
Cles : idcar_200m pour demographie ; dataset + systeme + identifiant station pour GBFS ; parent_station pour GTFS ; stop_times -> trips -> routes pour les modes. Jointures spatiales en CRS commun, points sur bord de carreau attribues une seule fois. Les donnees locales supplementaires non reconnues ne sont pas integrees automatiquement avec un schema devine : consulter l'inventaire et declarer un adaptateur.
Calculables : superficie communale, population/densite du carreau entier, carreaux habites, classes de densite, observations de mobilite filtrees, stations par carreau. Non calculables exactement : population municipale, densite municipale, ratios par habitant et population exacte par arrondissement. Mobilite et diversite des modes par arrondissement calculables si la geometrie WFS a ete acquise. Voir `kpi_catalog.md`.

## Limites et controles
Aucun prorata surfacique. Les carreaux frontaliers gardent leur population entiere et leur densite sur 40 000 m2, jamais sur la portion decoupee. Les sommes de carreaux ne sont pas presentees comme population communale. Les modes sont relies aux arrets, pas deduits du nom du reseau. Les disponibilites sont des snapshots, non une offre permanente. Une absence dans le carreau ne prouve pas une absence de desserte.

## Audits limites ou erreurs
- `metadata\decision_python_tests.log` : metadata_only — 
- `metadata\decision_ui_validation\offline_desktop.png` : metadata_only — 
- `metadata\decision_ui_validation\recommendations_desktop.png` : metadata_only — 
- `metadata\decision_ui_validation\summary_desktop.png` : metadata_only — 
- `metadata\decision_ui_validation\summary_mobile.png` : metadata_only — 
- `metadata\jupyter-tests.log` : metadata_only — 
- `metadata\lyon_basemap_validation\demarrage_hors_connexion.png` : metadata_only — 
- `metadata\lyon_basemap_validation\folium_basemap_check.html` : metadata_only — 
- `metadata\lyon_basemap_validation\ign_photos_aeriennes.png` : metadata_only — 
- `metadata\lyon_basemap_validation\ign_plan_clair.png` : metadata_only — 
- `metadata\lyon_basemap_validation\vue_locale.png` : metadata_only — 
- `metadata\lyon_mobility_validation\20261020T140808Z\unittest_output.txt` : error — ParserError: Error tokenizing data. C error: Expected 1 fields in line 72, saw 2

- `metadata\lyon_ui_validation\observatory_desktop.png` : metadata_only — 
- `metadata\lyon_ui_validation\observatory_mobile.png` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T100611555761_0000\01_discovery.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T100611555761_0000\02_gtfs_ingestion.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T100611555761_0000\03_gbfs_ingestion.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T100611555761_0000\04_data_exploration.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T100659448086_0000\01_discovery.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T100659448086_0000\02_gtfs_ingestion.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T100659448086_0000\03_gbfs_ingestion.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T100659448086_0000\04_data_exploration.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T125236636638_0000\05_population_heatmap.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T125236636638_0000\06_mobility_dashboard.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T125750163830_0000\01_discovery.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T125750163830_0000\02_gtfs_ingestion.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T125750163830_0000\03_gbfs_ingestion.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T125750163830_0000\04_data_exploration.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T125750163830_0000\05_population_heatmap.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T125750163830_0000\06_mobility_dashboard.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T134934117947_0000\05_population_heatmap.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T134934117947_0000\06_mobility_dashboard.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T134934117947_0000\07_lyon_mobility_ingestion.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T140820911303_0000\05_population_heatmap.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T140820911303_0000\06_mobility_dashboard.ipynb` : metadata_only — 
- `metadata\notebooks\executed\2026-10-20T140820911303_0000\07_lyon_mobility_ingestion.ipynb` : metadata_only — 
- `metadata\notebooks-live.log` : metadata_only — 
- `metadata\notebooks-offline.log` : metadata_only — 
- `metadata\runs\20261020T095045263331_0000\ingestion.log` : metadata_only — 
- `metadata\runs\20261020T100704509161_0000\ingestion.log` : metadata_only — 
- `metadata\runs\20261020T100709264091_0000\ingestion.log` : metadata_only — 
- `metadata\runs\20261020T111521242499_0000\ingestion.log` : metadata_only — 
- `metadata\runs\20261020T111753191054_0000\ingestion.log` : metadata_only — 
- `metadata\runs\20261020T112106038843_0000\ingestion.log` : metadata_only — 
- `metadata\runs\20261020T112149618874_0000\ingestion.log` : metadata_only — 
- `metadata\runs\20261020T112729281317_0000\ingestion.log` : metadata_only — 
- `metadata\unit-tests.log` : metadata_only — 
- `processed\exploration\stations_map.html` : metadata_only — 
- `processed\history\03e85a410800a4f9313787a36185aa68a284a37f3cf32b097cfa8eb767ab4ebd\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\history\03ffd3a4142d388c95b16eacc47eaf2e342af948adc4341fb2994015ad06d483\lyon_population_density.html` : metadata_only — 
- `processed\history\220821f1dd8bbedf9a358832c26ecbd9dd37f374422f6a1218b03d6eee2a7a40\lyon_population_density.html` : metadata_only — 
- `processed\history\3fa61cdea8c52df7502b00e8b078034c962a6dc415c1ca5374b0f0f1cf020673\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\history\41e2a36ea54227d897f18a3045668d1df2f465b0eb5ae78c79213ac8524676c6\lyon_population_heatmap.html` : metadata_only — 
- `processed\history\44099a838beeadd0960773c49fbf0c6806f658fb78f093a3795a3a1e143b5bcd\lyon_mobility_dashboard_analysis.html` : metadata_only — 
- `processed\history\5bcc0d6d14eacf1b77971bed110007bc962e009bb85a9dfc2d343a395592d938\lyon_population_heatmap.html` : metadata_only — 
- `processed\history\635169c56eea03da5453aec62e3108e0e1f5c220243c5fdf685d2575ff22ebe4\lyon_population_density.html` : metadata_only — 
- `processed\history\6bc79e964ef1349fdfe7f5a8a5bee1236f57fba1000329886f8e36180a6e90f8\lyon_population_heatmap.html` : metadata_only — 
- `processed\history\70354a5bd399f8b6cbef65a2b03ae650bb0c1231bdf75bd34d141812c9b1429c\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\history\7a9286fccd74aba9a99dcaf9f2841b99c604dea1e20dd6f35c65dcb879447c49\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\history\937ac82af463251dd60b82a6d70264c9a21bfe1afcb2c2b5222589d18a2e4d00\lyon_population_density.html` : metadata_only — 
- `processed\history\982c6fe0539a844e01435991e73b411eb500f59e7497fa2966a20c01bfdd4707\lyon_population_heatmap.html` : metadata_only — 
- `processed\history\9b93275dbc7c2977ecd0b48b17f42c5890d606c9ceb56206dd53149402551f90\lyon_population_density.html` : metadata_only — 
- `processed\history\a15230dd341e3c9933997014fe91d0c835db90de40f26add9830d5928d70f831\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\history\a6b32b1e01cac0ecca609d888747983657c230f121c94ad5461d84e7d5f3d4e7\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\history\be00cef2a7154bd6e2db0ea4643f34e424d4e2a6d37e998610ac6471918b009c\lyon_mobility_dashboard_analysis.html` : metadata_only — 
- `processed\history\ca0d2b44c2f3b3c3856278abb9c909ccfbcd53a6ed0d978998a0a54dc892c98d\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\history\cfe6611bf45f934e3b0c0707b2258fdc4feacb16f06b1eafe7691d7abd58ad2e\lyon_population_heatmap.html` : metadata_only — 
- `processed\history\d33255b7d4db45722b5c3e596f523266d5ff87025509f3faac8bb70701217e5e\lyon_mobility_dashboard_analysis.html` : metadata_only — 
- `processed\history\d5944b3a0b47c8b60021932c618d1f06fffb175003cbfbc7a065c5cebeac5325\lyon_mobility_dashboard_analysis.html` : metadata_only — 
- `processed\history\d68be4e8877bff072322236db9232c66e432666ce292242b633c859017ec5fae\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\history\dc27768886f8b527ce2309fa5840247b3a5dd7f54516e5a0ebabb6f572c81575\lyon_population_heatmap.html` : metadata_only — 
- `processed\history\f0ec7f6aa7c61c7c173d3be544b21e45eb3a9f552fb1aec353f14a807ff26737\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\history\fb0a8259eba93c9dcc9d8b77cff3f37d5753442d366411e75a3341d6ea05e41f\lyon_population_heatmap.html` : metadata_only — 
- `processed\history\fc3e388a4f23ead9df5ad8fa79c571f2f3dc55750827abd85e8041e6ea308fe8\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\visualizations\lyon_mobility_dashboard.html` : metadata_only — 
- `processed\visualizations\lyon_mobility_dashboard_analysis.html` : metadata_only — 
- `processed\visualizations\lyon_mobility_existing.html` : metadata_only — 
- `processed\visualizations\lyon_population_density.html` : metadata_only — 
- `processed\visualizations\lyon_population_heatmap.html` : metadata_only — 
- `raw\http\20261020T095045263331_0000\0a5da592cbd5976ff01673ae97307f77fab40589f6ddfc81e47c1279ab7696b9.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\2112536b174597f9c96a6c5ff1b8ff9694f36d512ca9637cd11a7c21b7072447.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\234fefc76e956fff92bc80543e2eb2c08505a72445ac2aabe1044fa8b8418eae.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\2bfdb6517f252881ce6989ad20bc0c8072015091054e3c3146ed336f13aea98b.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\2c2a54a649a695c4268168cb59944a9a95d11a84f1de940f1683f1d71c8fb241.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\8c7ea65e0c49535463b52e976152356ccec81aff0d6b28e8b4b7a4661108ed31.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\bae9a901e43bd24bf8a7a8a306de2dcb5ce4899f0316db465e0598e1203a17c4.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\c7c0445886c5fe29bd73fa3b152a718379faf2cc53dc3d201239a6d0de115f74.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\20261020T095045263331_0000\e529599d75fcef9a85db305077c89bacdc1d555d696fd9456a4d2268fc80d81a.bin` : metadata_only — 
- `raw\http\20261020T100704509161_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\20261020T100704509161_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\0a5da592cbd5976ff01673ae97307f77fab40589f6ddfc81e47c1279ab7696b9.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\2112536b174597f9c96a6c5ff1b8ff9694f36d512ca9637cd11a7c21b7072447.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\234fefc76e956fff92bc80543e2eb2c08505a72445ac2aabe1044fa8b8418eae.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\2bfdb6517f252881ce6989ad20bc0c8072015091054e3c3146ed336f13aea98b.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\2c2a54a649a695c4268168cb59944a9a95d11a84f1de940f1683f1d71c8fb241.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\8c7ea65e0c49535463b52e976152356ccec81aff0d6b28e8b4b7a4661108ed31.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\bae9a901e43bd24bf8a7a8a306de2dcb5ce4899f0316db465e0598e1203a17c4.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\c7c0445886c5fe29bd73fa3b152a718379faf2cc53dc3d201239a6d0de115f74.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\20261020T100709264091_0000\e529599d75fcef9a85db305077c89bacdc1d555d696fd9456a4d2268fc80d81a.bin` : metadata_only — 
- `raw\http\20261020T111521242499_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\20261020T111521242499_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\0a5da592cbd5976ff01673ae97307f77fab40589f6ddfc81e47c1279ab7696b9.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\2112536b174597f9c96a6c5ff1b8ff9694f36d512ca9637cd11a7c21b7072447.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\234fefc76e956fff92bc80543e2eb2c08505a72445ac2aabe1044fa8b8418eae.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\2bfdb6517f252881ce6989ad20bc0c8072015091054e3c3146ed336f13aea98b.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\2c2a54a649a695c4268168cb59944a9a95d11a84f1de940f1683f1d71c8fb241.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\8c7ea65e0c49535463b52e976152356ccec81aff0d6b28e8b4b7a4661108ed31.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\bae9a901e43bd24bf8a7a8a306de2dcb5ce4899f0316db465e0598e1203a17c4.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\c7c0445886c5fe29bd73fa3b152a718379faf2cc53dc3d201239a6d0de115f74.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\20261020T111753191054_0000\e529599d75fcef9a85db305077c89bacdc1d555d696fd9456a4d2268fc80d81a.bin` : metadata_only — 
- `raw\http\20261020T112106038843_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\20261020T112106038843_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\20261020T112149618874_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\20261020T112149618874_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\0a5da592cbd5976ff01673ae97307f77fab40589f6ddfc81e47c1279ab7696b9.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\2112536b174597f9c96a6c5ff1b8ff9694f36d512ca9637cd11a7c21b7072447.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\234fefc76e956fff92bc80543e2eb2c08505a72445ac2aabe1044fa8b8418eae.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\2bfdb6517f252881ce6989ad20bc0c8072015091054e3c3146ed336f13aea98b.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\2c2a54a649a695c4268168cb59944a9a95d11a84f1de940f1683f1d71c8fb241.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\8c7ea65e0c49535463b52e976152356ccec81aff0d6b28e8b4b7a4661108ed31.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\bae9a901e43bd24bf8a7a8a306de2dcb5ce4899f0316db465e0598e1203a17c4.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\c7c0445886c5fe29bd73fa3b152a718379faf2cc53dc3d201239a6d0de115f74.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\20261020T112729281317_0000\e529599d75fcef9a85db305077c89bacdc1d555d696fd9456a4d2268fc80d81a.bin` : metadata_only — 
- `raw\http\discovery_2026-10-20T100700903881_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\discovery_2026-10-20T100700903881_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\discovery_2026-10-20T111100232296_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\discovery_2026-10-20T111100232296_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\discovery_2026-10-20T111105443388_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `raw\http\discovery_2026-10-20T111105443388_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\14d8a200a8bac490b477e808827aa1ef5d49b4e180d96e0e9b3d15a2541aa993.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\23252ec6c077ef15c41a738f7424ebe3dd2765707bced7be9c9690861adc53a3.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\29b3d374c22577921e41a12d9d2f2b332be54147a6a92cb1c93c971017969f47.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\3100c057a7e35df27f9fa805185e55e2c809379b9c687c8f4c86c7abdeeb5af3.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\3a5b6efe374ddf9c7c7907f38499901ce2f749849f120ccc9f2388e6a1d075d8.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\485fa3faa2fa3661db4dbf4238b31f30c37e3cfa46ad0357eff14449e8a38166.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\4860614addeaa5c4cc18f7688ed73fd734985d4eb6d92f02a8d914b99fb0e9f1.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\4d39098ef5b43a516d60f1c06a0c49ca0db0cb6d79ce24517383803e0d94513a.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\52f62ef6217f0013b49d9462dc55c12dcd269d5755b8e029ef55b289048b01bb.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\60c210a2b459c191c9c39e4ec6813be86b55de71fd73717d8b7674909adb83d0.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\7263dc4ea98f0c780a822ebc7fb61b3a3ce825cc0bc428d200b4033dac630e0c.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\7befe53c97a29c49f6269a575ba0cfd4569d414744d7b7ef231dddf3e46e403b.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\85891f1e8064775585cb330e1192a4c082783969c106e97971415df92a87b025.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\8985c256672827613f9cebba59ccfdb2807d142517b79db1b59856e2cb7eae4d.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\8af511d3cefe948c08e523ed28bf3730fc8fe9daa9805d4eeb05e86538165617.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\8ba41157d65ee75c6a31c9515a227ed4097ee41fb60d3bbe34e9353171e8f2b1.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\8db86197659655866d02740be10582b75a90be2efcbfb54591752a1e62efbf7b.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\a0350c05e9999d3edf22d5de003fd7e75adcc5d0a0f7df3312d145bd4943e440.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\aa18b71d9f983a1be19f29399abd31f1643bf2e8349dc7cf7e442314d73a447c.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\b0569b32b73c92adc6739973cea8eed3e714842e1a8176a2cf059cb3a3497508.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\b9934cb0cb0b8c8b5748306f04a20d1408faeb97c085d2b83903be4a7e1a2956.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\b9c31cf5fd9b951f067998c0f6465ae9d03054fa33941e26dff4653d07e9b900.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\bbf54e53daa62f08c69d55ad365a8f15d175ccc94a8c2d418944cb0d492eb6c9.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\be5a97a93460264a6298724eea95e27ed7efccff18c2043e0e6369024265806e.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\c4157bff0b02a66fc3d8df596f7677b75afb138cd0801b5cc2e3ccbc483e31d6.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\cc2ff94640448fd615c89721a4b6d14b82712abe850b2012e871f441cf76a58e.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\d216ee58095f272df2fc4b1c9886c18c3f7702e261fa5e45a5189311552a9c2a.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\e659f256838f732936a6a846e0bf966fe33146334d16a30dfee9ee7d2c8acae9.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\ebd91d2452fa7c6df5c34078d87b64c2cc95d7735c4aac7935eb930888b83ce3.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\ef35bd6d85643b0c0870ff6f6d48cc320d8629acc62e95a11479f76cc0a49cc9.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T132426331007_0000\f8f911ca0ee0a6ffeb85525747783b455536ba2be8c9961c34b149368021c5fc.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\0468628b95680185c83189765649b4dce8741e707f62b63db0c7ef2b27969070.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\08ef0dc40eac0bbd6416fdb950a3096e42942c28853f5694f9bc58662574dd19.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\3fbb73fd572c0dad3ab6c3ce633bd5a9b0bf497f5dd705bbc63d9dd182adca9c.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\4845d6e2f61b5797323feb653a21e6f02a479e713380b40a63a3101ebb9f9002.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\53758e3c2e9ee5b32d666859f918fda9272551c1a8438465a79a046dfd5d33d4.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\57e8c2780615765104c3d6675cec968f9c6c7affaa18259202e571913b9a0dc6.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\a6e004ed8218b2e649eff042c4e7e4ae2281ee7f0c3dbf3f59d43d06d24eff32.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\d2f461424c373d4567d284e31d9e60682f9af1073a16bdc3c08982c25a7dcbc4.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\f30a87fcfa609df32df39453427425b0e1da6e003747e89cc70171cde94622f6.bin` : metadata_only — 
- `raw\http\lyon_2026-10-20T135521418032_0000\f8296ff1c1a56931fe0e59f0a9ad6a3116796b67306a17f82e404f95a862ee04.bin` : metadata_only — 
- `raw\http\static\15084f682961bb238222413b2912c2f6d4009bce0acf3b5ce72bed6abfe425f5.bin` : metadata_only — 
- `raw\http\static\3d0752422da12b2aa0f24e548e10feb531de1f66a9618fa578d0aa880d693bb8.bin` : metadata_only — 
- `raw\http\static\4e7fabb3c978d86beb1dd9d278338ce1c99b10c151ab3ec2f7c0505f24dcd334.bin` : metadata_only — 
- `raw\http\static\656b467ecd60397ca4f8f164e88dafde5e65e6806f07b237938cdb2b027b0b46.bin` : metadata_only — 
- `raw\http\static\68be4d4a7fa93ecc90484732416dcb1aed08c5b395ed03c80d92e4f32ff2d3c9.bin` : metadata_only — 
- `raw\http\static\690a30a6a9f60a89ad28389a55a165805498a1bea5e851d3856b0acef4056452.bin` : metadata_only — 
- `raw\http\static\826b241014bc67a3329e8efa49bb1336258e368ba169ae8dd6f63598a7b0f311.bin` : metadata_only — 
- `raw\http\static\a728d3a7c225c520acbe7eb0d08275338ca40e3edf4419b276dea3f2f29e9cdb.bin` : metadata_only — 
- `raw\http\static\adc307f774ac3b9337733fef198a8f2a4bae5b1605c45d2de9c2ad45913e82d5.bin` : metadata_only — 
- `raw\http\static\f485223c7643d2e9ad0a2c3409bd20b1d99fbf35d3213394884616d1fbffc2b7.bin` : metadata_only — 
- `raw\http\static\fbee6a931a32fc98d2b1134a483633bdf2de0cbb4227fb620a8cf13e720171fe.bin` : metadata_only — 
- `raw\local\walking\Lyon.osm.pbf` : metadata_only — 
- `smoke_gbfs\metadata\runs\20261020T094309899826_0000\ingestion.log` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\0a5da592cbd5976ff01673ae97307f77fab40589f6ddfc81e47c1279ab7696b9.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\2112536b174597f9c96a6c5ff1b8ff9694f36d512ca9637cd11a7c21b7072447.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\234fefc76e956fff92bc80543e2eb2c08505a72445ac2aabe1044fa8b8418eae.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\2bfdb6517f252881ce6989ad20bc0c8072015091054e3c3146ed336f13aea98b.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\2c2a54a649a695c4268168cb59944a9a95d11a84f1de940f1683f1d71c8fb241.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\8c7ea65e0c49535463b52e976152356ccec81aff0d6b28e8b4b7a4661108ed31.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\bae9a901e43bd24bf8a7a8a306de2dcb5ce4899f0316db465e0598e1203a17c4.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\c7c0445886c5fe29bd73fa3b152a718379faf2cc53dc3d201239a6d0de115f74.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `smoke_gbfs\raw\http\20261020T094309899826_0000\e529599d75fcef9a85db305077c89bacdc1d555d696fd9456a4d2268fc80d81a.bin` : metadata_only — 
- `smoke_gtfs\metadata\runs\20261020T094309933124_0000\ingestion.log` : metadata_only — 
- `smoke_gtfs\raw\http\20261020T094309933124_0000\bfc29f6c97ba70b88958555761a1e15c2477d88af23968c8935dbdf048ece578.bin` : metadata_only — 
- `smoke_gtfs\raw\http\20261020T094309933124_0000\d5a102f4fc43421315fc990cc3a905d7d66f9fc80af01c4798cac1c1fb50506b.bin` : metadata_only — 
- `smoke_gtfs\raw\http\static\68be4d4a7fa93ecc90484732416dcb1aed08c5b395ed03c80d92e4f32ff2d3c9.bin` : metadata_only — 
