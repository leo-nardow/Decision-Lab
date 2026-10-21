# Aide a la decision Citiz : donnees, methodes et regeneration

## Portee du resultat

La question retenue apres diagnostic est : **ou ajouter des stations Citiz pour
maximiser les habitants nouvellement couverts par Citiz a budget donne, sans
doubles comptes ?** Une absence de Citiz n'est pas une absence de toute mobilite.
Le sujet officiel n'a pas ete trouve dans le projet (documents, fichiers locaux,
notebooks et sources examines); le cadrage fourni par l'equipe est utilise.

Lyon, commune 69123, reste le territoire. La grille comparative dans
`data\processed\lyon_decision\decision.json` et dans l'interface confronte Lyon,
la Metropole et les autres villes sur population, granularite, fraicheur,
completude, reseau pieton et pertinence Citiz. Aucune consolidation plus complete
n'est demontree pour un autre perimetre. Le catalogue national ne suffit pas a
prouver une couverture locale.

## Inventaire et integration

L'audit recursif de tout `data` est dans `data\metadata\dataset_inventory.csv`.
Il couvre sources brutes, archives, normalisations, historiques et sorties.
Un journal de tests `.txt` n'est pas un tableau : son erreur de parsing dans
l'inventaire n'invalide aucune source metier. Les caches binaires, les images et
les gros documents sont explicitement des audits de metadonnees, pas des
analyses exhaustives de toutes leurs valeurs.

| Source | Couverture / grain | Periode et qualite | Integration et usage |
|---|---|---|---|
| `carreaux_200m_met.csv` | France metropolitaine, carreaux 200 m; INSPIRE EPSG:3035 | FiLoSoFi probable, millesime non confirme; champs potentiellement imputes | Reconstruction geometrique, population `ind`, menages, ages, logements, pauvrete et niveau de vie conserves. Aucune population municipale actuelle presumee |
| `projections_scenario_central.csv` | 101 departements, 2018-2070, `DEP`, `LIBDEP`, `POP_YYYY` | Publication primaire et unite absentes du fichier; valeurs compatibles avec des milliers mais non confirmees | **Nouvel adaptateur** : format long, 5 353 lignes, empreinte et chemin source. Contexte seulement; jamais desagrege sur Lyon |
| Contour 69123 | Commune, GeoJSON WGS84 | API Geo officielle, date de geometrie non publiee | Geometrie existante conservee, aucun rectangle de remplacement |
| Arrondissements Grand Lyon | Neuf polygones officiels | Referentiel local collecte le 20 octobre 2026 | Secteur du centroide; les sommes ne sont pas des populations administratives |
| Citiz Lyon | Stations et voitures GBFS, WGS84 | Instantanes du 20 octobre 2026 | Stations seules pour la couverture; voitures individuelles exclues |
| Velo'v | Stations GBFS, WGS84 | Instantane du 20 octobre 2026 | Points d'acces, pas nombre de velos disponibles |
| Dott | Zones virtuelles et vehicules GBFS | Instantane du 20 octobre 2026 | Une zone virtuelle est une option de stationnement; les trottinettes ne sont pas des infrastructures |
| TCL | Arrets et relations stop_times/trips/routes | **Avril-juillet 2022 uniquement**; flux actuel authentifie, non disponible publiquement sans acces | Archive consultable isolement dans le diagnostic; exclue des indicateurs principaux non historiques |
| SNCF | Gares physiques | Date de reference des objets non garantie | Gares, pas sommes de compagnies ou de lignes |
| Leo&Go, Getaround, Clem | Vehicules / stations selon flux | Snapshots, Getaround partiel (types non resolus conserves) | Observatoire preexistant preserve; vehicules exclus de l'indice d'infrastructures |
| IRVE, parkings, covoiturage | Points d'infrastructure | Dates de reference selon source | Conserves dans la consolidation historique; pas assimiles a un depart de transport disponible pour un pieton |
| OSM / extrait BBBike Lyon | Topologie viaire, WGS84 puis EPSG:2154 | Extrait publie le 17 octobre 2026; dates des objets variables | **Nouvelle source acquise**, PBF brut, graphe filtre, SHA-256, licence ODbL; Lyon + tampon 800 m |
| Cout et utilisation | Dromolib juillet 2025, livre blanc Citiz decembre 2025, Lyon 2025-3243 | Aucun devis Citiz Lyon ni historique de reservations | Enveloppe publique HT sourcee et transposee par hypothese; couverture != prevision d'usage |
| CO2 | Facteurs et report modal non disponibles / non valides | Insuffisant pour un chiffre defendable | Trois scenarios conditionnels, tonnes laissees NULL |
| Motorisation, emploi, equipements | Aucun referentiel local exploitable identifie | Non disponible dans les sources auditees | Non invente, non utilise comme zero |

Les versions CSV/Parquet, les snapshots et les tests smoke ne sont jamais
additionnes. Le pipeline d'origine selectionne les derniers jeux termines;
l'integration locale deduplique les SHA-256 identiques. Une autre version INSEE
ne remplace pas arbitrairement celle configuree dans `lyon_config.json`.
Les schemas inconnus sont signales comme disponibles mais non ingerables sans
adaptateur. Les deux sources demographiques reconnues sont normalisees sous
`data\processed\local_sources\<empreinte>` avec manifeste et schemas.

## Diagnostic effectivement mesure

Resultats de la collecte disponible du 20 octobre et du calcul du 21 octobre 2026 :

| Mesure | Resultat |
|---|---:|
| Carreaux entierement inclus dans Lyon | 866 |
| Population de ces carreaux (champ fiscal, pas recensement municipal) | 412 955 |
| Carreaux calculables / population calculable | 852 / 410 737 |
| Population d'origine non raccordee, conservee inconnue | 2 218 |
| Carreaux frontaliers / population de leurs carreaux entiers exclue | 220 / 67 754 |
| Population hors couverture Citiz a cinq minutes selon le modele | 127 126 |
| Dont carreaux denses, >20 000 hab/km2 | 36 989,5 |
| Dont population ayant neanmoins Velo'v a cinq minutes | 82 368,5 |
| Population avec au plus un mode non historique accessible | 53 385,5 |
| Lieux non raccordes / dont Citiz | 1 / 0 |

Le secteur du 8e rassemble le plus grand volume hors couverture Citiz :
36 191,5 habitants, sur 68 024 dans ses carreaux calculables attribues par
centroide. Les secteurs du 5e et du 9e ont egalement de fortes lacunes.
Ces calculs testent une lacune d'autopartage en secteur dense et une complementarite
avec le velo; ils ne prouvent ni une demande commerciale ni une carence du TCL
actuel. Aucun prorata n'est applique aux carreaux frontaliers.

## Accessibilite reseau

`src\lyon\walking.py` construit un graphe a partir des identifiants de noeuds OSM :
un croisement geometrique sans noeud commun (pont/tunnel) n'est pas une connexion.
Autoroutes, voies privees et interdictions pietonnes explicites sont exclues.
Les barrieres de noeuds explicitement infranchissables sont exclues. `oneway`
automobile n'est pas applique aux pietons; `oneway:foot` l'est. Les marches et
chemins ne sont pas un reseau PMR.

- Origine : centroide du carreau entier.
- Raccord : projection sur une **arete**, maximum 75 m, pas noeud le plus proche.
- Cout du raccord origine et destination ajoute a la longueur du chemin.
- Vitesse : 4,5 km/h (1,25 m/s); limite : 300 s, donc 375 m de parcours.
- Recherche : Dijkstra borne, gestion du trajet direct sur la meme arete.
- Voisinage : offre dans Lyon + 600 m pour eviter l'effet de bord communal;
  graphe Lyon + 800 m. Un trajet de 375 m ne doit pas etre coupe au contour.
- Origine absente : resultat NULL, population hors denominateur calculable.
- Population nulle : comptes conserves, indice par habitant NULL.
- Option : couple lieu deduplique / mode, pas ligne, pas vehicule.
  Un arret multimodal peut donc contribuer une option par mode, explicitement.
- Indice demande : `options_5min / population`. La synthese affiche sa mediane;
  moyenne et moyenne ponderee restent dans le diagnostic. 52 carreaux calculables
  ont moins de 20 habitants : prudence sur les ratios.

Les raccords centroide/reseau et lieu/reseau restent **geometriques non verifies** :
ils peuvent traverser un batiment ou une cloture absente des donnees. Pas de
domiciles individuels, pente, feux, attentes, horaires ou garantie de disponibilite.
Ce sont des estimations de cheminement sur un vrai reseau, pas des trajets
individuels observes ou des distances a vol d'oiseau presentees comme pietonnes.
Les cartes montrent des segments de reseau accessibles et des carreaux dont
l'origine est couverte, **pas des isochrones surfaciques inventees**.

## Candidats, potentiel et optimisation

362 candidats theoriques sont produits sur des voies residential/living_street/
service/unclassified/tertiary/secondary accessibles, a au plus 100 m du centroide
d'un carreau habite non couvert par Citiz. Le point doit rester dans ce carreau
entierement lyonnais. Les interdictions automobiles explicites, les ponts,
tunnels et ronds-points sont exclus des emplacements candidats.
Chaque candidat dispose de coordonnees et d'un nom de voie OSM, pas d'une
attestation de stationnement disponible. Aucune autorisation, largeur, securite
d'arret ou disponibilite fonciere n'est connue.

Pour chaque candidat, les relations de couverture sont calculees **sur le meme
reseau**. Le potentiel est la population des origines atteignant ce candidat;
la population deja couverte Citiz est separee. Aucune donnee d'usage suffisante
n'existe pour apprendre/evaluer une demande : aucun ML ni score arbitraire ne
remplace ce manque.

Selection gloutonne deterministe : maximiser a chaque etape
`population non encore couverte / cout`, puis recalculer le gain marginal.
Les identifiants de carreaux forment des ensembles, pas des sommes de disques.
Option d'equite : poids 2 pour la population dans les carreaux ayant au plus
un mode non historique accessible; poids 1 ailleurs. L'objectif pondere est
distinct de l'indice demande et des gains non ponderes affiches.

Reference : classement fixe par couverture individuelle / cout parmi les memes
candidats. Les gains reels sont mesures par union, les choix de gain nul sont
ecartes, et les memes couts/budgets/contraintes s'appliquent. C'est une reference
usuelle sans reoptimisation des recouvrements, pas une selection aleatoire
volontairement faible. Le glouton n'a pas de certificat d'optimalite globale,
et un objectif d'equite peut perdre en couverture brute.

258 scenarios sont precalcules en Python : 43 budgets de 0 a 420 000 EUR par
pas de 10 000, trois niveaux de cout et deux objectifs. Le navigateur choisit
un resultat consolide, il ne reimplemente ni routage ni optimisation.

## Cout, KPI et CO2

Le budget represente une **enveloppe publique brute previsionnelle HT**, pas le
cout de Citiz, ni le cout economique total. Trois variantes d'un meme montage :
une place existante, une station, une voiture **thermique fournie par Citiz**.
Le montage Dromolib est transpose par hypothese : il ne constitue ni un devis
Citiz Lyon ni le prix du marche SPLM. TVA et recuperation inconnues : aucun TTC
n'est calcule. Aucun achat de vehicule n'est ajoute a son amortissement.

Sources effectivement lues, conservees sous `data\raw\economics`, avec empreintes
dans `decision.json` et liens/pages dans l'interface :

- [Dromolib / INDDIGO, juillet 2025](https://dromolib.fr/wp-content/uploads/2025/10/202507-Rapport-Etude-Autopartage-Drome.pdf),
  p.85-86, 93-95; **page PDF 234 = annexe Citiz, page imprimee 3**.
  Le PDF comporte 303 pages, et non uniquement les 230 du rapport principal.
- [Citiz, livre blanc decembre 2025](https://www.citiz.coop/uploads/2026/01/Le-livre-blanc-de-l-autopartage-Citiz-12-2025.pdf),
  p.14-15 : places, engagements d'utilisation, achats eventuels et soutiens.
  Ce document ne donne pas de devis d'implantation lyonnais.
- [Metropole de Lyon, 2025-3243 du 15 decembre 2025](https://agora.grandlyon.com/portail/seances/15-12-2025?assembly=Conseil&type=apres&role=usager&format=html),
  p.10,12,46-49, application au 1er janvier 2026. L'URL directe du PDF est
  conservee dans `economics.sources[].document_url`.

**Pas de double compte** : 2900 EUR HT = totem 900 + mise en oeuvre 2000
(p.85). Boitier 2200 + parametrage 300 + identification 250 + formation 1600,
avec l'amenagement, donnent 7250. L'annexe annonce un depart **a partir de**
7250/station d'une voiture : aménagement, equipements et formation sont inclus.
L'hypothese prudente est de ne pas mutualiser cette formation entre sites.
Ce n'est ni un tarif universel ni un prix de voiture.

2640/an = 220/mois pour un thermique **fourni par la collectivite**.
3120/an = 260/mois pour un electrique fourni par la collectivite.
Si Citiz fournit le vehicule : +170/mois d'amortissement, soit **4680/an**
thermique ou 5160/an electrique (p.86 et annexe PDF 234). L'annexe inclut
assurance, entretien, reparations et energie dans le fonctionnement; le corps
du rapport presente une garantie de recettes minimales sur trois ans, pas le
cout exhaustif de l'operateur. La plage 2640-5160 ne constitue donc pas trois
variantes librement interchangeables sans changer de proprietaire/motorisation.

Les recettes usagers reviennent a l'operateur. Aucune deduction arbitraire de
ces recettes, d'une aide externe, d'economies de flotte publique ou d'une valeur
residuelle n'est faite. L'engagement public est deja un soutien, pas une charge
a additionner une seconde fois comme subvention. Bas suppose la communication
et la gestion internalisees sans depense additionnelle : apports en nature
non valorises, pas travail gratuit affirme.

| Variante | Initial / site HT | Annuel / site HT | Frais communs HT, une fois par projet actif | Formule sur 3 ans, n sites |
|---|---:|---:|---:|---|
| Bas | 7250 | 4680 | 0 | 21 290 x n |
| Central | 7750 | 5340 | 5000 initial + 6120/an | 23 770 x n + 23 360 |
| Haut | 10 750 | 6276 | 5000 initial + 6120/an | 29 578 x n + 23 360 |

Central : communication 500/site + 5000/projet (p.93), promotion 300/site/an,
gestion 360/site/an et frais communs 2520 + 3600/an (p.95), en plus du soutien
operateur, pas dans son forfait. Ce sont des ordres de grandeur territoriaux,
pas des tarifs locaux. Haut : **hypotheses** de travaux additionnels 3000/site
et marge +20 % sur les 4680/an = 936/an. Les frais communs sont engages
uniquement si au moins un site est finance; sinon depense zero. Ils sont
retires avant les deux selections. Leur affectation proportionnelle aux sites
ne change pas la part d'investissement prioritaire. Tous les couts unitaires
restent identiques entre candidats faute de devis de terrain.

**Occupation du domaine public** : les 10 000 EUR/an sont verses globalement
par la SPLM a la Metropole dans le marche en quasi-regie (p.12/49).
Ce n'est ni un cout par station ni une nouvelle depense marginale de la
collectivite a ajouter au soutien simule. Aucun partage arbitraire de ce forfait.
Le regime prive labellise, distinct, prevoit 200/place/an thermique,
100 electrique/hybride rechargeable, indexation ICC, plus 1,5 % du CA HT;
exemption de la part variable electrique les deux premieres annees civiles
completes. **Jamais de cumul de ces regimes**. L'application contractuelle
precise d'une extension lyonnaise reste a negocier, pas presume couverte.
Foncier, cout d'opportunite des places, recharge, financement et moyens
internes non valorises : pas de cout economique complet ni de rentabilite.

Au budget initial de 210 000 EUR et objectif efficacite :

| KPI | Valeur | Interpretation |
|---|---:|---|
| Indice d'accessibilite median | 0,018226 option/habitant | Carreaux calculables, modes non historiques; pas tous les habitants de Lyon |
| Nouveaux habitants couverts Citiz | 20 202 | Union de sept projets; pas nouveaux utilisateurs |
| Cout par nouvel habitant | 9,39 EUR HT | 189 750 EUR mobilises, frais communs inclus |
| CO2 potentiellement evite | Non chiffre | Facteurs et report modal non valides; NULL, pas zero |
| Investissement en zone prioritaire | 28,57 % | Zone du point candidat : au plus un mode recent; pas equite sociale |
| Gain sur la reference | +4 741 habitants / +30,66 % | Reference : 15 461, meme depense 189 750 EUR HT |

La solution efficacite couvre 4473,5 habitants prioritaires, distincts de la
localisation des sites. La reference investit 14,29 % en zones prioritaires.
L'option equite couvre 17 977,5 nouveaux habitants dont 8600 prioritaires et
investit 71,43 % en zones prioritaires pour la meme depense.

A enveloppe 210 000 HT : bas 9 sites, 24 608 habitants, 191 610 EUR HT
(7,79 EUR/hab.; reference 18 678); haut 6 sites, 17 859 habitants,
200 828 EUR HT (11,25 EUR/hab.; reference 14 404,5).
L'ancien central (42 000/site, non source) couvrait 15 376,5 habitants pour
5 sites et 210 000 EUR. Les cinq premiers choix restent exactement les memes.
Tous les couts etant uniformes entre sites d'une variante, leur classement
marginal reste identique a nombre de sites egal; l'effet est sur le nombre
financable, pas une nouvelle preuve de demande.

| Priorite | Zone de recherche sur voie | Gain marginal | Gain cumule |
|---|---|---:|---:|
| 1 | Rue Saint-Fulbert | 4 351 | 4 351 |
| 2 | Boulevard Jean XXIII | 2 998 | 7 349 |
| 3 | Rue du Dauphine | 2 794 | 10 143 |
| 4 | Rue Challemel-Lacour | 2 662 | 12 805 |
| 5 | Rue Seignemartin | 2 571,5 | 15 376,5 |
| 6 | Rue des Girondins | 2 482,5 | 17 859 |
| 7 | Rue du Repos | 2 343 | 20 202 |

Coordonnees, couts, marges et explications sont dans `recommended_sites.csv`;
le classement complet est dans `candidates.csv`.

CO2 : scenarios minimum/central/maximum d'adoption annuelle de 0,5/2/5 % et
1 000/2 500/4 000 km substitues par adoptant/an, **purement illustratifs**.
Mode remplace hypothetique : voiture particuliere. Formule conditionnelle :
`population * adoption * km * (facteur remplace - facteur service) / 1000`.
Les deux facteurs restent NULL : aucune tonne n'est annoncee. Le bilan net
doit aussi traiter fabrication, deplacements induits et exploitation.

## Regenerer, consulter et verifier

Depuis la racine, PowerShell :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m src.lyon.ingestion
.\.venv\Scripts\python.exe -m src.lyon.walking --extract
.\.venv\Scripts\python.exe -m src.lyon.decision
.\.venv\Scripts\python.exe -m src.lyon.dashboard
.\.venv\Scripts\python.exe -m src.lyon.deploy
Start-Process .\data\processed\visualizations\lyon_mobility_dashboard.html
```

La commande `walking --extract` reutilise un cache valide, sans reseau.
Sans `--extract`, la commande propose l'acquisition Overpass par petites tuiles;
les serveurs ayant echoue lors de cette mission, l'extrait public BBBike a permis
de terminer le calcul. Les tentatives en cache ne sont pas cumulees avec le PBF.
`decision --diagnostic-only` permet d'examiner le diagnostic avant recommandations
dans `data\processed\lyon_diagnostic`, sans toucher aux sorties decisionnelles
deja publiees. Relancer `decision` sans cet argument pour publier les recommandations.

Ajouter les fichiers dans `data\raw\local\datasets`, puis relancer ingestion,
decision et dashboard. `local_sources` peut etre execute seul pour normaliser
les fichiers locaux sans acquisition externe. L'ingestion conserve ses commandes
anterieures et ne retelecharge pas les sources valides sans `--refresh`.
Une nouvelle version INSEE requiert de choisir explicitement son chemin et son
millesime dans la configuration, jamais de sommer les versions.

Le dashboard refuse des recommandations dont l'empreinte d'entree/methode a
change. Une modification des sources locales exige une nouvelle ingestion.
Les sorties remplacees sont archivees par SHA-256 dans `data\processed\history`.
Les anciennes tables Lyon, GTFS, GBFS et exports Power BI ne sont pas supprimes
ni restructures. Les nouvelles tables sont dans un repertoire distinct.

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_decision -q
.\.venv\Scripts\python.exe -m tests.check_decision_outputs
.\.venv\Scripts\python.exe -m tests.check_decision_browser
.\.venv\Scripts\python.exe -m tests.check_deploy_browser
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -q
node .\tests\test_observatory.js
```

La validation navigateur utilise Playwright et Microsoft Edge headless.
Playwright est deja present ici; sur une autre machine, installer les dependances
facultatives de `requirements-ui-tests.txt`. Les nouveaux tests verifient
seuil de 300 s, detours, aretes deconnectees, sens pieton, raccords, NULL,
population nulle, marges, union, budget, reference, equite, trois scenarios CO2
non inventes et deduplication locale. La validation d'integration confronte
tous les scenarios aux donnees reelles.

Le dashboard preexistant est conserve octet pour octet dans
`lyon_mobility_existing.html`, empreinte initiale
`03e85a410800a4f9313787a36185aa68a284a37f3cf32b097cfa8eb767ab4ebd`.
Il reste utilise dans la cinquieme vue; ses points ne sont pas remplaces par
la carte d'accessibilite. Cette vue est une conservation de l'etat initial,
pas une reecriture silencieuse de ses donnees.

La nouvelle interface embarque Leaflet et sa licence, utilise les memes
services IGN que le dashboard conserve, et propose un repli vectoriel sans
tuiles. Aucun appel aux tuiles OpenStreetMap n'est ajoute. Les captures et rapports
du navigateur sont sous `data\metadata\decision_ui_validation`.

La suite Python complete a rencontre trois echecs preexistants :
`test_new_notebooks_valid_unexecuted_and_no_downloads`,
`test_all_six_notebooks_are_valid_and_cells_compile`,
`test_downloads_disabled_and_small_selection_by_default`.
Les notebooks fournis ont des sorties executees et `DOWNLOAD_ENABLED=True`,
contrairement aux attentes de ces tests. Aucun notebook ni test n'a ete supprime
ou nettoye pour masquer ces echecs.

Derniere validation : **98 tests Python, 95 reussis, ces 3 echecs, aucune erreur
de test**. Les 21 tests decisionnels passent. Le test JavaScript historique passe.
La validation des sorties controle les 258 scenarios, les 362 candidats et
10 726 relations pietonnes. Edge a effectivement verifie les cinq vues, filtres,
budget nul, couts, equite, reference, fiches, responsive 390 px, iframe conservee
et fonctionnement avec tous les services HTTPS bloques : aucune erreur JavaScript
et aucune requete de tuiles OpenStreetMap. Les services IGN indisponibles basculent
explicitement vers les couches vectorielles locales.

Le dossier `deploy` est egalement exerce sur un vrai serveur HTTP local,
a la racine et sous `/mobility-decision-lab/`, avec controle des fichiers,
empreintes, telechargements CSV et cartes sans services externes.
Les rapports et captures correspondants sont dans
`data\metadata\deploy_ui_validation\root` et `subpath`.
Instructions de publication et reserves legales :
[publication statique](publication_statique.md).

Rapports persistants : `data\metadata\decision_python_tests.json`,
`decision_python_tests.log`, `decision_output_validation.json` et
`decision_ui_validation\result.json`.
