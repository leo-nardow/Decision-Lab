"""Descriptive indicators with scope and availability attached to each value."""

import pandas as pd

from src.lyon.geography import area_km2


def calculate_kpis(boundary, cells, stations):
    inside = cells.loc[cells.boundary_class.eq("inclus")]
    border = cells.loc[cells.boundary_class.eq("frontalier")]
    inhabited = cells.population.gt(0)
    vintage = ", ".join(sorted(cells.vintage.unique()))
    collection = " | ".join(sorted(stations.retrieved_at.dropna().unique()))
    area = area_km2(boundary)
    rows = []

    def add(key, name, value, unit, scope, status, year, formula, limits):
        sources = "Contour officiel API Geo 69123"
        if key != "area":
            sources = "INSEE local carreaux_200m_met.csv"
        if "station" in key or key.startswith(("citiz_", "gtfs_", "gbfs_")):
            sources += " ; snapshots mobility_stations et rapports ETL"
        if key.endswith("_per_km2"):
            sources += " ; contour officiel 69123"
        rows.append(dict(key=key, name=name, value=value, unit=unit, scope=scope,
                         status=status, vintage=year, formula=formula, limits=limits,
                         sources=sources, objective=name))

    add("area", "Superficie communale", area, "km2", "Lyon 69123", "calculable",
        "contour actuel ; date de reference non fournie", "aire EPSG:2154 / 1e6",
        "Contour API Geo ; superficie geometrique, pas une superficie cadastrale.")
    for key, name in (("municipal_population", "Population municipale totale"),
                      ("municipal_density", "Densite moyenne communale"),
                      ("stations_per_10000", "Stations pour 10 000 habitants"),
                      ("arrondissements", "Population exacte par arrondissement")):
        add(key, name, None, "", "Lyon 69123", "non calculable", vintage,
            "indisponible", "Population municipale ou par arrondissement de millesime "
            "compatible indisponible ; aucun prorata des carreaux frontaliers.")
    for key, name, value, unit, scope, formula in [
        ("included_population", "Population des carreaux entierement inclus",
         inside.population.sum(), "habitants (champ fiscal)", "carreaux inclus dans Lyon",
         "somme ind, boundary_class=inclus"),
        ("border_population", "Population entiere des carreaux frontaliers",
         border.population.sum(), "habitants (champ fiscal)", "carreaux chevauchant Lyon et voisins",
         "somme ind, boundary_class=frontalier ; NON attribuee a Lyon"),
        ("inhabited_cells", "Carreaux habites intersectant Lyon", inhabited.sum(),
         "carreaux", "carreaux intersectants", "nombre ind>0"),
        ("included_cells", "Carreaux entierement inclus", len(inside),
         "carreaux", "carreaux inclus dans Lyon", "nombre boundary_class=inclus"),
        ("border_cells", "Carreaux frontaliers", len(border),
         "carreaux", "carreaux intersectants", "nombre boundary_class=frontalier"),
        ("max_density", "Densite maximale du carreau entier",
         cells.density_km2.max(), "hab/km2", "carreaux intersectants", "max(ind / 0.04)"),
    ]:
        add(key, name, float(value), unit, scope, "partiellement calculable", vintage,
            formula, "Millesime non confirme si non renseigne ; champ FiLoSoFi fiscal ; "
            "indicateurs imputes possibles (i_est_200). Les frontaliers ne sont pas des totaux communaux.")
    for category, label in (("citiz", "Citiz"), ("gtfs", "Transports publics regroupes"),
                            ("gbfs", "Lieux partages GBFS, stations et emplacements")):
        known = category in stations.attrs.get("available_categories", set(stations.category))
        count = int(stations.category.eq(category).sum()) if known else None
        add(f"{category}_stations", f"Stations {label} observees", count, "observations",
            "points dans Lyon 69123", "partiellement calculable" if known else "non calculable", collection or "aucune observation locale",
            "snapshot source le plus recent ; parent GTFS ; filtrage polygonal",
            "Couverture incomplete ; zero observation ne signifie pas aucune station reelle. "
            "GTFS : pas de garantie d'identite physique inter-reseaux.")
        add(f"{category}_per_km2", f"Stations {label} observees par km2", count / area if known else None,
            "observations/km2", "Lyon 69123", "partiellement calculable" if known else "non calculable", collection or "aucune observation",
            "observations / superficie communale", "Densite de l'echantillon local, pas de l'offre exhaustive.")
        column = f"{category}_count"
        present = cells[column].gt(0)
        for suffix, name, value, unit, formula in [
            ("inhabited_with_station", "Carreaux habites contenant une observation",
             (inhabited & present).sum(), "carreaux", "nombre ind>0 et stations>0"),
            ("inhabited_without_station", "Carreaux habites sans observation dans le carreau",
             (inhabited & ~present).sum(), "carreaux", "nombre ind>0 et stations=0"),
            ("included_population_with_station", "Population des carreaux inclus contenant une observation",
             cells.loc[present & cells.boundary_class.eq("inclus"), "population"].sum(),
             "habitants (champ fiscal)", "somme ind des carreaux inclus contenant une station"),
        ]:
            add(f"{category}_{suffix}", f"{name} {label}", float(value) if known else None, unit,
                "carreaux intersectants ; population sur inclus uniquement",
                "partiellement calculable" if known else "non calculable", f"{vintage} / collecte {collection or 'absente'}",
                formula, "Ne mesure pas la desserte ni une accessibilite pietonne ; "
                "station voisine possible ; donnees de mobilite incompletes et dates differentes.")
    return pd.DataFrame(rows)


def calculate_mode_kpis(boundary, mobility):
    from src.lyon.integration import MODE_LABELS
    points = mobility.get("points")
    if points is None:
        return pd.DataFrame()
    rows = []
    for mode, label in MODE_LABELS.items():
        selected = points.loc[points["mode"].eq(mode)]
        if selected.empty:
            continue
        structures = selected.loc[selected.object_kind.ne("vehicle")]
        for key, count, unit in [
            ("objects", len(selected), "objets de ce mode"),
            ("places", len(structures), "lieux, hors vehicules"),
            ("per_km2", len(structures) / area_km2(boundary), "lieux/km2"),
        ]:
            if key != "objects" and structures.empty:
                continue
            rows.append(dict(
                key=mode + "_" + key, name=label, value=count, unit=unit,
                scope="Commune Lyon 69123 ; points couverts par le polygone officiel",
                source=" | ".join(selected.source_url.unique()),
                vintage=" | ".join(selected.vintage.astype(str).unique()),
                collected_at=" | ".join(selected.collected_at.unique()),
                formula="comptage uid distincts apres parent GTFS / UIC / id source" +
                (" / superficie communale EPSG:2154" if key == "per_km2" else ""),
                status="historique 2022" if selected.temporal_status.eq("historical").all() else "observations disponibles",
                limits="Pas une mesure de desserte ni une garantie d'exhaustivite ; vehicules separes. "
                "TCL historique ne decrit pas l'offre actuelle.",
            ))
    for name, reason in [
        ("Trolleybus distincts", "Non distingues du bus dans le GTFS disponible"),
        ("Stations d'autres autopartages", "Leo&Go et Getaround publient des vehicules, "
         "pas des stations ; Clem' est verifie separement. Couverture globale non exhaustive"),
        ("Stations pour 10 000 habitants", "Population municipale compatible indisponible"),
    ]:
        rows.append(dict(key=name, name=name, value=None, unit="", scope="Lyon 69123",
                         source="", vintage="", collected_at="", formula="", status="non calculable", limits=reason))
    return pd.DataFrame(rows)


def density_distribution(cells):
    return cells.groupby(["density_band", "boundary_class"], observed=True).agg(
        cells=("idcar_200m", "size"), population_whole_cells=("population", "sum"),
        citiz=("citiz_count", "sum"), gtfs=("gtfs_count", "sum"), gbfs=("gbfs_count", "sum"),
    ).reset_index()


def write_kpi_catalog(path, kpis, mode_kpis=None):
    lines = [
        "# Catalogue des KPI — Lyon 69123", "",
        "Ce catalogue conserve les indicateurs descriptifs de l'observatoire initial. "
        "Les six KPI decisionnels, l'accessibilite sur reseau et les scenarios budgetaires "
        "sont documentes dans `docs/decision_support.md` et exportes separement sous "
        "`data/processed/lyon_decision`; ils ne remplacent pas les tables historiques.",
        "",
        "Catalogue produit avec l'analyse locale. **Calculable** : geometrie et source "
        "exploitables. **Partiellement calculable** : calcul descriptif possible mais "
        "millesime INSEE non prouve ou couverture de mobilite incomplete. "
        "**Non calculable** : aucune valeur n'est publiee.",
        "",
        "Les carreaux INSEE mesurent 200 x 200 m en EPSG:3035 (40 000 m2). "
        "`ind` represente la population FiLoSoFi du champ fiscal. "
        "`i_est_200=1` signale une imputation. Le millesime n'est pas deduit du nom du fichier. "
        "Les densites sont calculees sur le carreau entier ; la geometrie d'affichage "
        "peut etre decoupee sans modifier les valeurs. Aucune ventilation surfacique de population.",
        "",
        "| Nom | Objectif | Formule | Sources | Perimetre | Millesime / collecte | Limites | Statut |",
        "|---|---|---|---|---|---|---|---|",
    ]
    columns = ["name", "objective", "formula", "sources", "scope", "vintage", "limits", "status"]
    for row in kpis.to_dict("records"):
        lines.append("| " + " | ".join(str(row[c]).replace("|", "/").replace("\n", " ")
                                      for c in columns) + " |")
    lines += [
        "", "## Indicateurs cartographiques et distributions",
        "",
        "| Nom | Objectif | Formule | Sources | Perimetre | Millesime | Limites | Statut |",
        "|---|---|---|---|---|---|---|---|",
        "| Population par carreau | Repartition reelle | ind | CSV INSEE local | Carreau entier intersectant Lyon | Non confirme, sauf configuration prouvee | Champ fiscal, imputation possible | Partiellement calculable |",
        "| Densite par carreau | Concentration residentielle | ind / 0.04 km2 | CSV INSEE local | Carreau entier, pas portion lyonnaise | Idem | Jamais ind / superficie decoupee | Partiellement calculable |",
        "| Repartition des classes de densite | Decrire les contrastes | nombre de carreaux par classe [0;2500], ]2500;10000], ]10000;20000], >20000 | Carreaux INSEE | Inclus et frontaliers separes | Idem | Classes descriptives fixes, non seuils de desserte | Partiellement calculable |",
        "| Zones les plus peuplees | Reperer les concentrations | tri decroissant ind / densite, 15 ou 20 premiers a l'affichage | Carreaux INSEE | Carreaux intersectants | Idem | Le tri n'echantillonne pas les KPI ; aucune recommandation | Partiellement calculable |",
        "| Stations par carreau et par classe de densite | Croisement descriptif | jointure spatiale puis nombre par categorie | mobility_stations + carreaux | Stations dans Lyon, carreaux intersectants | Collectes ETL / INSEE non confirme | Bord de grille attribue une seule fois au plus petit idcar ; pas de desserte inferee | Partiellement calculable |",
        "| Repartition par operateur / type | Decrire les observations | nombre par operateur / categorie / modes relies | mobility_stations ; stop_times -> trips -> routes | Points dans Lyon | Collectes ETL | Operateurs multiples conserves ; GTFS sans lien : non relie | Partiellement calculable |",
        "| Nombre physique exhaustif d'arrets | Inventaire complet | Referentiel physique commun inter-operateurs requis | Absent | Commune Lyon | Inconnu | Parent GTFS seul ne resout pas tous les doublons inter-reseaux | Non calculable |",
        "| Disponibilite instantanee | Decrire un snapshot | dernier etat par source, jamais somme historique | mobility_station_status / mobility_vehicles | Objets lyonnais des flux integres | Horodatages de chaque flux | Pas une offre permanente ; vehicules distincts des stations | Partiellement calculable selon les flux |",
        "| Accessibilite a cinq minutes a pied | Mesurer une couverture potentielle | Dijkstra 375 m a 4.5 km/h, raccords inclus; options/population du carreau | Chaine src.lyon.decision, reseau OSM local requis | Lyon et voisinage, carreaux entiers calculables | Dates et empreintes dans decision.json | Centroide, raccords geometriques et millesime INSEE non confirme; pas trajet observe | Estimation publiee separement si le pipeline decisionnel est execute |",
        "| Nombre de lieux et diversite par carreau | Compter tous les modes structurels | uid distincts / modes distincts, vehicules exclus ; affectation spatiale unique | Consolidation lyonnaise + INSEE | Carreaux publies dans Lyon | Sources de dates differentes, TCL 2022 | Un lieu hors carreau publie reste dans le total communal | Partiellement calculable |",
        "| Forte densite et peu de lieux observes | Croisement descriptif, sans recommandation | densite > 20 000 hab/km2 et 0 ou 1 lieu retenu ; tri par densite | Consolidation lyonnaise + INSEE | Carreaux entierement inclus dans Lyon ou le secteur | INSEE non confirme ; TCL 2022 | Seuils descriptifs explicites ; pas une mesure de desserte ; frontaliers exclus ; 12 premieres lignes seulement a l'ecran, export complet | Partiellement calculable |",
        "",
        "## Provenance et contraintes temporelles",
        "Sources exactes et dates de collecte : `data/processed/lyon/selected_sources.csv`. "
        "Contenu brut preserve dans `data/raw`. FiLoSoFi probable : "
        "https://www.insee.fr/fr/statistiques/6215138 ; cette page ne prouve pas le millesime du CSV local. "
        "Contour officiel : https://geo.api.gouv.fr/communes/69123?geometry=contour&format=geojson "
        "(date de reference geometrique non fournie ; date d'acquisition et empreinte en fichier .source.json). "
        "Les sources de mobilite ont des dates de collecte differentes ; comparaison descriptive "
        "et non photographie simultanee exhaustive. Aucun ratio communal par habitant tant "
        "que la population municipale compatible n'est pas disponible. Les indices par carreau "
        "de la chaine decisionnelle utilisent en revanche la population du carreau entier, "
        "sans pretendre mesurer une population municipale actuelle.",
    ]
    if mode_kpis is not None and not mode_kpis.empty:
        lines += ["", "## Mobilites enrichies : indicateurs par mode", "",
                  "**TCL est historique (2022), pas actuel.** Donnees de mobilite de dates "
                  "differentes ; les vehicules, emplacements virtuels et infrastructures sont "
                  "distingues. Les sources et observations de chaque ligne sont tracables.", "",
                  "| Nom | Objectif | Valeur | Unite | Formule | Source | Perimetre | Millesime / collecte | Limites | Statut |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for row in mode_kpis.to_dict("records"):
            value = "Non calculable" if pd.isna(row["value"]) else row["value"]
            values = [row["name"], "Decrire les objets disponibles par mode", value, row["unit"],
                      row["formula"], row["source"], row["scope"],
                      str(row["vintage"]) + " / " + str(row["collected_at"]), row["limits"], row["status"]]
            lines.append("| " + " | ".join(str(v).replace("|", "/") for v in values) + " |")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
