"""Verified public Lyon sources. No credentials, guessed feeds or catalogue limits."""

from urllib.parse import urlencode

from src.utils.storage import now

WFS = "https://data.grandlyon.com/geoserver/metropole-de-lyon/ows"
TCL_CURRENT = "https://download.data.grandlyon.com/files/rdata/tcl_sytral.tcltheorique/GTFS_TCL.ZIP"
TCL_ARCHIVE = (
    "https://transport-data-gouv-fr-resource-history-prod.cellar-c2.services.clever-cloud.com/"
    "c6a3d03f-f8e4-44f3-9e7d-fcaf1ab30b92/"
    "c6a3d03f-f8e4-44f3-9e7d-fcaf1ab30b92.20220415.060247.709832.zip"
)


def wfs_url(layer):
    return WFS + "?" + urlencode({
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "typeNames": "metropole-de-lyon:" + layer, "outputFormat": "application/json",
        "srsName": "EPSG:4326",
    })


def source_registry():
    sources = [
        dict(key="citiz", dataset_id="68017aade8f8b0f5ced063dc", operator="Citiz LPA",
             title="Citiz Metropole de Lyon", format="gbfs", licence="lov2",
             url="https://data.grandlyon.com/files/rdata/lpa_mobilite.donnees/gbfs.json",
             modes="Autopartage en station", temporal="snapshot", status="a integrer"),
        dict(key="velov", dataset_id="56ec0a73c751df73c4cc7169", operator="JCDecaux",
             title="Velo'v", format="gbfs", licence="lov2",
             url="https://download.data.grandlyon.com/files/rdata/jcd_jcdecaux.jcdvelov/gbfs.json",
             modes="Velos en station", temporal="snapshot", status="a integrer"),
        dict(key="dott", dataset_id="67a22857d00efca27a070eca", operator="Dott",
             title="Dott Lyon", format="gbfs", licence="non precisee dans le PAN",
             url="https://gbfs.api.ridedott.com/public/v2/lyon/gbfs.json",
             modes="Emplacements virtuels et vehicules, types issus du flux",
             temporal="snapshot", status="a integrer"),
        dict(key="leo", dataset_id="657b89d24b21cb1b576b3943", operator="Leo&Go",
             title="Leo&Go", format="gbfs", licence="lov2",
             url="https://download.data.grandlyon.com/files/rdata/lag_leoandgo.disponibilite/gbfs.json",
             modes="Voitures individuelles en libre-service", temporal="snapshot", status="a integrer"),
        dict(key="getaround", dataset_id="69039fde4e4da38ff6f7caa9", operator="Getaround",
             title="Getaround Lyon", format="gbfs", licence="non precisee dans le PAN",
             url="https://fr.getaround.com/gbfs/v3/lyon/gbfs",
             reference="https://www.data.gouv.fr/api/1/datasets/r/b9a4aeb4-7689-47ea-83a8-992378985381",
             modes="Voitures individuelles, contrainte de retour du type publie ; pas des stations",
             temporal="snapshot", status="a integrer"),
        dict(key="clem", dataset_id="68ee46902d19915d3b5171ab", operator="Clem'",
             title="Autopartage Clem France", format="gbfs", licence="non precisee dans le PAN",
             url="https://gbfs.clem.mobi/gbfs.json",
             reference="https://www.data.gouv.fr/api/1/datasets/r/d21303b7-542d-4642-999a-fcd7f14047fb",
             modes="Autopartage en station, retenu uniquement si position dans Lyon",
             temporal="snapshot", status="a integrer"),
        dict(key="tcl", dataset_id="5de42c4d8b4c417a10e62ec9", operator="TCL / SYTRAL",
             title="TCL - archive officielle PAN avril 2022", format="gtfs",
             licence="mobility-licence", url=TCL_ARCHIVE,
             modes="Metro, tramway, bus, funiculaire ; trolleybus si type explicite",
             temporal="historique 2022-04-14 / 2022-07-12", status="a integrer",
             reference="https://transport.data.gouv.fr/resources/65812"),
        dict(key="rail", dataset_id="65d81858179dc96581d981db", operator="SNCF Gares & Connexions",
             title="Gares de voyageurs du reseau ferre national", format="geojson",
             licence="odc-odbl",
             url="https://ressources.data.sncf.com/api/explore/v2.1/catalog/datasets/gares-de-voyageurs/exports/geojson",
             modes="Gares physiques SNCF, TER et autres services non comptes separement",
             temporal="referentiel ; millesime non fourni par observation", status="a integrer"),
    ]
    for key, layer, title, modes in [
        ("charging", "nrj_energie.irve", "Stations de recharge electrique", "Recharge ; station et non chaque connecteur"),
        ("parking", "pvo_patrimoine_voirie.pvoparking", "Parkings de la Metropole", "Parkings existants, dont parcs relais identifies"),
        ("carpool", "pvo_patrimoine_voirie.covoiturage", "Lieux de covoiturage", "Lieux explicitement ouverts"),
        ("districts", "adr_voie_lieu.adrarrond", "Arrondissements officiels de Lyon", "Geographie administrative"),
    ]:
        sources.append(dict(
            key=key, dataset_id="grandlyon-" + key, operator="Metropole de Lyon",
            title=title, format="geojson", licence="a verifier sur la fiche producteur",
            url=wfs_url(layer), modes=modes, temporal="date_maj si fournie, sinon non precisee",
            status="a integrer", reference=WFS + "?service=WFS&version=2.0.0&request=GetCapabilities",
        ))
    return sources


def write_sources_report(path, sources):
    lines = [
        "# Sources de mobilite lyonnaises", "", f"Etat des fichiers et du rapport au {now()}.",
        "Perimetre des KPI : polygone officiel de la commune 69123. Les sources peuvent "
        "couvrir la Metropole ou la France, mais leurs objets exterieurs ne sont pas comptes.",
        "",
        "## Diagnostic initial",
        "Les runs locaux ne selectionnaient que Citiz Developpement (64 stations hors Lyon) "
        "et des GTFS internationaux. Citiz Lyon, Velo'v et TCL n'avaient pas ete ingeres. "
        "Ce n'etait pas une disparition de stations lors de l'intersection communale.",
        "Le dataset PAN `632a56a6a0eb7f886aeacfa5`, egalement nomme TCL, dessert Limoges "
        "(URL PIGMA ca_limoges_metropole) : il est exclu deliberement.",
        "",
        "## Inventaire avant ingestion et etat d'integration",
        "| Operateur | Mobilite | Dataset | URL officielle verifiee | Format | Couverture | Mise a jour / periode et collecte | Disponibilite | Acces et licence | Integration |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for source in sources:
        lines.append("| " + " | ".join(str(v).replace("|", "/").replace("\n", " ") for v in [
            source["operator"], source["modes"], source["title"],
            source["url"], source["format"], "Lyon / Metropole ou national, filtre 69123",
            source.get("source_updated", source["temporal"]) +
            " ; collecte " + str(source.get("collected_at") or "voir les rapports de feeds"),
            source.get("availability", "GET public verifie HTTP 200 avant ingestion"),
            "Sans authentification ; " + source["licence"],
            source.get("status", "a integrer") + " ; " + str(source.get("local_objects", "non encore compte"))
            + " objets lyonnais" + (" ; " + source["error"] if source.get("error") else ""),
        ]) + " |")
    lines += [
        "", "## TCL : restriction d'acces et reference historique",
        f"Le lien producteur [{TCL_CURRENT}]({TCL_CURRENT}) retourne **HTTP 401** sans "
        "authentification. Aucun compte, jeton trouve dans un catalogue, cle partagee "
        "ou autre contournement n'est utilise. La variante GTFS modifiee comportant des "
        "identifiants d'acces n'est pas utilisee.",
        "L'archive publique est explicitement liee sur https://transport.data.gouv.fr/resources/65812 . "
        "Elle couvre avril-juillet **2022**, pas 2026. Elle est integree comme **historique**, "
        "avec un filtre temporel dans le dashboard et des KPI etiquetes 2022. "
        "Le reseau TCL actuel demeure indisponible sans une nouvelle source publique ou "
        "un fichier fourni legalement par le producteur. Le trolleybus n'est pas infere "
        "du seul numero de ligne : route_type=800 s'il est present, sinon bus non distingue.",
        "",
        "## Regles d'integration",
        "Le pipeline existant extrait et normalise les GTFS/GBFS. L'adaptateur lyonnais "
        "ajoute les relations arret-trajet-ligne, les UIC SNCF et les infrastructures WFS. "
        "Quais/entrees conserves en tables sources ; KPI sur parents explicites, puis "
        "arrets de meme nom et meme mode uniquement lorsque le flux ne fournit pas de parent, "
        "avec groupe spatial borne et methode de deduplication indiquee.",
        "Les modes distincts ne sont jamais fusionnes sur une simple coincidence de position. "
        "Les stations SNCF constituent le referentiel physique ferroviaire principal ; "
        "les anciennes escales de compagnies restent dans les exports historiques, "
        "sans addition aux gares SNCF.",
        "Dott : stations virtuelles = **emplacements de stationnement**, non stations "
        "physiques de transport. Vehicules individuels exclus des KPI de stations. "
        "Leo&Go : vehicules en libre-service, jamais stations. Les voitures Citiz liees "
        "a une station sont une categorie distincte, pas des voitures en libre-service. "
        "Disponibilites Velo'v/Citiz separees et "
        "horodatees ; aucune somme de snapshots. Les zones geofencing ne sont pas des stations.",
        "Getaround : le manifeste national publie explicitement le sous-flux Lyon utilise ici ; "
        "il contient aussi des positions de communes voisines, exclues par geometrie. "
        "Le flux ne publie pas station_information : une voiture avec return_constraint="
        "roundtrip_station n'est pas convertie artificiellement en station. La contrainte "
        "de retour est conservee par vehicule. Clem' : lors de la verification initiale, "
        "406 stations nationales et aucune dans Lyon ; ce zero concerne ce fournisseur "
        "et ce snapshot, pas tous les autres autopartages.",
        "Des relations vehicle_status / vehicle_types peuvent etre momentanement absentes "
        "dans un GBFS non atomique. Les vehicules concernes restent de type non publie, "
        "avec avertissement explicite et statut partiel, plutot que d'inventer leur type "
        "ou de supprimer toutes les autres sources.",
        "IRVE : regroupement par identifiant de station, nombre de points de charge conserve "
        "sans sommer la capacite repetee. Les lieux de covoiturage fermes/projetes sont exclus "
        "du dataset operationnel et restent dans les sources brutes.",
        "",
        "## Cache, limites et conditions",
        "Chaque collecte est versionnee sous `data/metadata/lyon_ingestion/runs`. "
        "Le cache valide les empreintes SHA-256 des fichiers : aucune requete de donnees "
        "lorsque la source locale valide existe, sauf `--refresh`. Un rafraichissement "
        "cible conserve les autres sources valides. La date du rapport ne constitue "
        "pas une nouvelle verification HTTP des endpoints en mode cache. Les echecs sont consignes "
        "et peuvent etre retentes sans masquer les lacunes par un zero.",
        "Les dates de collecte ne sont pas des millesimes. En particulier, le gbfs.json "
        "Leo&Go peut etre ancien alors que le flux de vehicules est recent : les dates "
        "de chaque feed sont conservees. Le tableau signale les licences absentes : "
        "verifier les conditions du producteur avant redistribution, sans presumer une licence ouverte.",
        "L'acces public au flux Dott est verifie, mais il ne constitue pas a lui seul une "
        "preuve juridique exhaustive des autorisations municipales de tous les operateurs. "
        "Aucun operateur supplementaire ou emplacement non publie n'est invente.",
        "Le catalogue national local a aussi ete recherche pour Lime, Pony, Voi, les "
        "autopartages nationaux et les variantes regionales Dott. Aucun flux Lime Lyon "
        "exploitable n'y a ete identifie ; les ressources Lime Paris, Marseille, Nice, "
        "etc. ne sont pas une couverture lyonnaise et ne sont pas integrees. Cela ne "
        "prouve ni l'absence de l'operateur a Lyon ni son statut d'autorisation actuel. "
        "La liste exhaustive des autorisations municipales reste non verifiee ; le "
        "dashboard decrit les flux publics identifies, pas une liste juridique exhaustive.",
        "Population FiLoSoFi : millesime local non confirme ; pas de denominateur municipal "
        "compatible pour les ratios par 10 000 habitants. Pas d'accessibilite pietonne.",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
