"""Offline decision pipeline: diagnostics first, then scenarios and stable exports."""

import argparse
import hashlib
import json
import logging
from pathlib import Path

import geopandas as gpd
import pandas as pd

from src.lyon.accessibility import (
    WALKING_RULES, analysis_places, compute_accessibility, generate_candidates,
)
from src.lyon.geography import load_boundary
from src.lyon.history import archive_directory
from src.lyon.recommendations import DEFAULT_ECONOMICS, carbon_scenarios, evaluate_scenario
from src.lyon.walking import WalkingNetwork
from src.utils.downloader import file_hash
from src.utils.storage import now, write_json

LOG = logging.getLogger(__name__)
MODEL_VERSION = 2


def input_signature(root):
    root = Path(root)
    paths = [
        root / "data" / "metadata" / name for name in
        ("lyon_config.json", "lyon_ingestion\\latest.json", "local_sources_latest.json")]
    paths.append(root / "data" / "raw" / "local" / "walking" / "latest.json")
    paths.extend(root / "data" / "raw" / "economics" / source["file"]
                 for source in DEFAULT_ECONOMICS["sources"])
    hashes = {str(p.relative_to(root)): file_hash(p) for p in paths}
    local = json.loads((root / "data" / "metadata" / "local_sources_latest.json").read_text())
    for source in local["sources"]:
        hashes[source["path"]] = file_hash(root / source["path"])
    # Source-code hashes invalidate results after method changes.
    for name in ("decision.py", "walking.py", "accessibility.py", "recommendations.py",
                 "local_sources.py", "population.py", "integration.py", "geography.py", "economics.py"):
        path = Path(__file__).with_name(name)
        hashes[name] = file_hash(path)
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(), hashes


def build_decision(root, diagnostic_only=False):
    root = Path(root).resolve()
    local = root / "data" / "metadata" / "local_sources_latest.json"
    if not local.exists():
        raise FileNotFoundError("Executer d'abord python -m src.lyon.ingestion.")
    local_manifest = json.loads(local.read_text())
    for source in local_manifest["sources"]:
        if file_hash(root / source["path"]) != source["sha256"]:
            raise ValueError("Source locale modifiee : relancer python -m src.lyon.ingestion.")
    config = json.loads((root / "data" / "metadata" / "lyon_config.json").read_text())
    boundary = load_boundary(root / config["boundary_path"])
    cells = gpd.read_file(root / local_manifest["output"] / "population_cells.geojson")
    network_meta_path = root / "data" / "raw" / "local" / "walking" / "latest.json"
    if not network_meta_path.exists():
        raise FileNotFoundError("Reseau absent : executer python -m src.lyon.walking --extract.")
    network_meta = json.loads(network_meta_path.read_text())
    path = root / network_meta["path"]
    if file_hash(path) != network_meta["sha256"]:
        raise ValueError("Empreinte du reseau pieton invalide.")
    LOG.info("Construction du graphe pieton")
    network = WalkingNetwork.from_file(path)
    LOG.info("Selection de l'offre Lyon + 600 m sans vehicules")
    places, manifest = analysis_places(root, boundary)
    LOG.info("Routage des %s carreaux vers %s lieux", len(cells), len(places))
    cells, places, origins, routes, relations = compute_accessibility(cells, places, network)
    full = cells.boundary_class.eq("inclus") & cells.population.gt(0)
    usable = full & cells.routing_status.eq("ok")
    known = cells.loc[usable]
    if known.empty or known.population.sum() <= 0:
        raise ValueError("Aucune population raccordable; diagnostic et optimisation non calculables.")
    districts_result = manifest["results"].get("districts", {})
    cells["sector"] = "Non attribue"
    if districts_result.get("document_path"):
        districts = gpd.read_file(districts_result["document_path"]).to_crs(cells.crs)
        centers = gpd.GeoDataFrame(geometry=cells.geometry.centroid, crs=cells.crs)
        matches = gpd.sjoin(centers, districts[["nom", "geometry"]], how="left", predicate="intersects")
        assigned = matches.sort_values("nom").loc[lambda f: ~f.index.duplicated()]
        cells["sector"] = assigned.nom.reindex(cells.index).fillna("Non attribue")
    known = cells.loc[usable]
    by_mode = []
    for mode in sorted(places["mode"].unique()):
        cell_ids = set(relations.loc[relations["mode"].eq(mode) & ~relations.historical, "cell_id"])
        historical = places.loc[places["mode"].eq(mode), "temporal_status"].eq("historical").all()
        by_mode.append(dict(mode=mode, historical=bool(historical),
                            population=None if historical else float(
                                known.loc[known.idcar_200m.isin(cell_ids), "population"].sum()),
                            places=int(places["mode"].eq(mode).sum())))
    by_sector = []
    for sector, part in cells.loc[usable].groupby("sector"):
        by_sector.append(dict(
            sector=sector, population=float(part.population.sum()),
            citiz_uncovered_population=float(part.loc[part.citiz_covered.eq(0), "population"].sum()),
            low_service_population=float(part.loc[part.priority_zone, "population"].sum()),
            no_option_population=float(part.loc[part.options_5min.eq(0), "population"].sum()),
            definition="population des carreaux entiers attribues au secteur par centroide; pas population administrative",
        ))
    unserved = float(known.loc[known.citiz_covered.eq(0), "population"].sum())
    velov_cells = set(relations.loc[relations["mode"].eq("velov") & ~relations.historical, "cell_id"])
    historical_transit = set(relations.loc[relations.historical, "cell_id"])
    diagnostic = dict(
        territory="Lyon, commune 69123", full_cells=int(full.sum()),
        full_population=float(cells.loc[full, "population"].sum()),
        routed_cells=int(usable.sum()), routed_population=float(known.population.sum()),
        unknown_population=float(cells.loc[full & ~usable, "population"].sum()),
        boundary_cells=int(cells.boundary_class.eq("frontalier").sum()),
        boundary_population_excluded=float(cells.loc[cells.boundary_class.eq("frontalier"), "population"].sum()),
        citiz_covered_population=float(known.loc[known.citiz_covered.eq(1), "population"].sum()),
        citiz_uncovered_population=unserved,
        no_option_population=float(known.loc[known.options_5min.eq(0), "population"].sum()),
        low_service_population=float(known.loc[known.priority_zone, "population"].sum()),
        dense_citiz_gap_population=float(known.loc[
            known.citiz_covered.eq(0) & known.density_km2.gt(20000), "population"].sum()),
        citiz_gap_with_velov_population=float(known.loc[
            known.citiz_covered.eq(0) & known.idcar_200m.isin(velov_cells), "population"].sum()),
        citiz_gap_with_historical_transit_population=float(known.loc[
            known.citiz_covered.eq(0) & known.idcar_200m.isin(historical_transit), "population"].sum()),
        mean_cell_index=float(known.loc[known.population.gt(0), "accessibility_index"].mean()),
        median_cell_index=float(known.loc[known.population.gt(0), "accessibility_index"].median()),
        population_weighted_index=float(known.options_5min.sum()/known.population.sum()),
        low_population_cells=int(known.population.lt(20).sum()),
        total_places=len(places), unsnapped_places=int(places.routing_status.ne("ok").sum()),
        unsnapped_citiz=int((places.routing_status.ne("ok") & places["mode"].eq("citiz")).sum()),
        graph_nodes=len(network.xy), graph_edges=len(network.edges),
        excluded_barrier_segments=network.excluded_barriers,
        by_mode=by_mode, by_sector=by_sector,
        observed_problem=f"{unserved:,.0f} habitants des carreaux calculables ne disposent "
                         "pas d'une station Citiz referencee a cinq minutes selon le modele pieton.",
        question="Ou ajouter des stations Citiz pour maximiser les habitants nouvellement "
                 "couverts par Citiz, a budget constant, sans compter deux fois les recouvrements ?",
        interpretation="Une lacune Citiz n'est ni une absence de tous transports, "
                       "ni une prevision de demande. TCL actuel inconnu.",
    )
    output = root / "data" / "processed" / (
        "lyon_diagnostic" if diagnostic_only else "lyon_decision")
    archive_directory(output, root / "data" / "processed" / "history")
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "diagnostic.json", diagnostic)
    cells.to_crs(4326).to_file(output / "accessibility_cells.geojson", driver="GeoJSON")
    cells.drop(columns="geometry").to_csv(output / "accessibility_cells.csv", index=False)
    places.to_crs(4326).to_file(output / "analysis_places.geojson", driver="GeoJSON")
    relations.to_csv(output / "walking_access.csv", index=False)
    pd.DataFrame(by_mode).to_csv(output / "mode_coverage.csv", index=False)
    pd.DataFrame(by_sector).to_csv(output / "sector_diagnostic.csv", index=False)
    LOG.info("Diagnostic : %s habitants calculables; %s hors couverture Citiz; %s inconnus",
             diagnostic["routed_population"], unserved, diagnostic["unknown_population"])
    if diagnostic_only:
        return diagnostic
    LOG.info("Generation de sites theoriques et optimisation")
    candidates = generate_candidates(cells, network, origins, routes, boundary)
    # Socioeconomic variables are available but not treated as an inferred demand.
    population = cells.loc[usable].set_index("idcar_200m").population.to_dict()
    priority = set(cells.loc[usable & cells.priority_zone, "idcar_200m"])
    scenarios = []
    for cost in DEFAULT_ECONOMICS["cost_scenarios"]:
        for weight in (0, 1):
            for budget in range(0, 420001, 10000):
                scenario = evaluate_scenario(candidates, population, budget, priority,
                                             cost_scenario=cost, equity_weight=weight)
                scenario["key"] = f"{cost}:{weight}:{budget}"
                scenarios.append(scenario)
    default_key = "central:0:210000"
    default = next(s for s in scenarios if s["key"] == default_key)
    economics = dict(DEFAULT_ECONOMICS)
    economics["sources"] = [
        {**source, "sha256": file_hash(root / "data" / "raw" / "economics" / source["file"])}
        for source in DEFAULT_ECONOMICS["sources"]]
    indexed_candidates = {c["id"]: c for c in candidates}
    known_citiz = set(cells.loc[usable & cells.citiz_covered.eq(1), "idcar_200m"])
    for scenario in scenarios:
        for method in ("optimized", "reference"):
            selected = scenario[method]["selected"]
            improved = set().union(*(set(indexed_candidates[s["id"]]["covered_cells"])
                                     for s in selected)) & known_citiz
            scenario[method]["already_citiz_covered_improved_population"] = sum(
                population[k] for k in improved)
    carbon = carbon_scenarios(default["optimized"]["population"])
    diagnostic_views = {}
    for mode in ["all"] + sorted(places["mode"].unique()):
        view_relations = relations if mode == "all" else relations.loc[relations["mode"].eq(mode)]
        historical = mode != "all" and places.loc[
            places["mode"].eq(mode), "temporal_status"].eq("historical").all()
        selected_relations = view_relations.loc[
            view_relations.historical.eq(historical)]
        counts = selected_relations.groupby("cell_id").place_uid.nunique()
        diversities = selected_relations.groupby("cell_id")["mode"].nunique()
        options = cells.idcar_200m.map(counts).fillna(0).where(cells.routing_status.eq("ok"))
        diversity = cells.idcar_200m.map(diversities).fillna(0).where(cells.routing_status.eq("ok"))
        cells[f"options_{mode}"] = options
        cells[f"diversity_{mode}"] = diversity
        cells[f"index_{mode}"] = options.div(cells.population.where(cells.population.gt(0)))
        for sector in ["all"] + sorted(cells.sector.unique()):
            mask = usable & (True if sector == "all" else cells.sector.eq(sector))
            diagnostic_views[f"{mode}:{sector}"] = dict(
                mode=mode, sector=sector, historical=bool(historical),
                population=float(cells.loc[mask, "population"].sum()),
                covered_population=float(cells.loc[mask & options.gt(0), "population"].sum()),
                uncovered_population=float(cells.loc[mask & options.eq(0), "population"].sum()),
                median_index=float(cells.loc[mask, f"index_{mode}"].median()) if mask.any() else None,
                cells=int(mask.sum()))
    cells.to_crs(4326).to_file(output / "accessibility_cells.geojson", driver="GeoJSON")
    cells.drop(columns="geometry").to_csv(output / "accessibility_cells.csv", index=False)
    signature, hashes = input_signature(root)
    selected_ids = {s["id"] for scenario in scenarios for method in ("optimized", "reference")
                    for s in scenario[method]["selected"]}
    catchments = {}
    for identifier in sorted(selected_ids):
        candidate = indexed_candidates[identifier]
        snap = dict(edge=candidate["network_edge"], offset=candidate["network_offset"],
                    connector=0)
        lines = network.catchment(snap)
        frame = gpd.GeoDataFrame(geometry=lines, crs=2154).to_crs(4326)
        catchments[identifier] = json.loads(frame.to_json(drop_id=True))
    payload = dict(
        schema_version=MODEL_VERSION, generated_at=now(), input_signature=signature,
        inputs=hashes, diagnostic=diagnostic, walking=WALKING_RULES,
        network=network_meta, economics=economics, candidates=candidates,
        scenarios=scenarios, default_key=default_key, carbon=carbon, catchments=catchments,
        diagnostic_views=diagnostic_views,
        territory_comparison=[
            dict(territory="Lyon 69123", population="200 m, millesime non confirme",
                 mobility="consolidee, TCL 2022 seulement", walking="OSM + 800 m",
                 citiz="flux Lyon valide", completeness="offre actuelle partiellement connue",
                 decision="retenu; carreaux entiers et calculables uniquement"),
            dict(territory="Metropole de Lyon", population="source nationale disponible",
                 mobility="flux larges disponibles, referentiels non consolides a ce perimetre",
                 walking="extrait plus large disponible mais perimetre non valide",
                 citiz="presence a verifier sur tout le perimetre", completeness="non etablie",
                 decision="non retenue : aucun benefice de completude demontre"),
            dict(territory="Autres villes", population="source nationale disponible",
                 mobility="catalogue national, pas de consolidation locale comparable",
                 walking="non acquis et non audite", citiz="couverture non verifiee",
                 completeness="non etablie", decision="pas de changement sur intuition"),
        ],
        limitations=[
            "Sujet officiel non trouve dans le projet; cadrage fourni par l'equipe.",
            "Population du champ fiscal INSEE, millesime non confirme; pas population municipale actuelle.",
            "Carreaux frontaliers exclus de tous les gains et comparaisons; aucun prorata.",
            "Accessibilite de centroide, non de chaque domicile; raccords geometriques <=75 m non verifies.",
            "OSM ne garantit ni acces PMR, ni absence de cloture, ni pente ou attente aux feux.",
            "TCL 2022 est separe; aucune conclusion sur l'offre de transports en commun actuelle.",
            "Un lieu non raccorde est absent du graphe; couverture connue sous-estimee possible, "
            "gains Citiz alors surestimes possibles. Examiner les lieux non raccordes.",
            "Potentiel = couverture estimee, pas prevision d'usage; aucune donnee d'usage pour entrainement.",
            "Candidats sur axes viaires, pas disponibilite de stationnement; visite et validation operateur requises.",
            "Enveloppe publique HT : ordres de grandeur Dromolib transposes par hypothese a Lyon; "
            "pas prix du marche SPLM, ni devis Citiz Lyon, ni cout economique total.",
            "CO2 non chiffre : facteurs, report modal, km et bilan du service non valides.",
            "Greedy marginal deterministe, sans garantie d'optimum global; comparaison a une reference honnete.",
        ])
    candidate_table = pd.DataFrame(candidates)
    for c in ("covered_cells", "new_cells"):
        if c in candidate_table:
            candidate_table[c] = candidate_table[c].map(json.dumps)
    candidate_table.to_csv(output / "candidates.csv", index=False)
    exported = []
    for scenario in scenarios:
        for method in ("optimized", "reference"):
            item = scenario[method]
            exported.append(dict(
                scenario_key=scenario["key"], method=method, budget_eur=scenario["budget_eur"],
                selected_sites=len(item["selected"]), new_citiz_population=item["population"],
                tax_basis="HT", site_cost_eur=scenario["site_cost_eur"],
                project_fixed_eur=item["project_fixed_eur"],
                spent_eur=item["spent_eur"], cost_per_person_eur=item["cost_per_person"],
                equity_investment_share=item["equity_investment_share"]))
    pd.DataFrame(exported).to_csv(output / "budget_scenarios.csv", index=False)
    table = []
    by_id = {c["id"]: c for c in candidates}
    for selection in default["optimized"]["selected"]:
        table.append({**{k: v for k, v in by_id[selection["id"]].items()
                         if k not in ("new_cells", "covered_cells")}, **selection})
    pd.DataFrame(table).to_csv(output / "recommended_sites.csv", index=False)
    kpis = [
        dict(key="accessibility", value=diagnostic["median_cell_index"], unit="option / habitant",
             scope="mediane des indices de carreaux entiers calculables", status="estimation reseau"),
        dict(key="new_citiz_population", value=default["optimized"]["population"], unit="habitants",
             scope="nouvellement couverts par Citiz, pas tous modes", status="couverture potentielle"),
        dict(key="cost_per_person", value=default["optimized"]["cost_per_person"], unit="EUR / habitant",
             scope="enveloppe publique brute HT 3 ans, frais communs compris", status="scenario de cout"),
        dict(key="carbon", value=None, unit="tCO2e / an", scope="3 scenarios conditionnels",
             status="non chiffrable, facteurs et report modal absents"),
        dict(key="equity", value=default["optimized"]["equity_investment_share"], unit="part",
             scope="investissement dans carreau d'origine avec <=1 mode observe accessible",
             status="equite d'offre, pas equite sociale"),
        dict(key="baseline_gain", value=default["gain_population"], unit="habitants",
             scope="meme budget, candidats, couts et couverture; classement individuel fixe",
             status="comparaison deterministe"),
    ]
    pd.DataFrame(kpis).to_csv(output / "decision_kpis.csv", index=False)
    pd.DataFrame(carbon).to_csv(output / "carbon_assumptions.csv", index=False)
    payload["output_hashes"] = {
        path.name: file_hash(path) for path in output.iterdir()
        if path.is_file() and path.name != "decision.json"}
    write_json(output / "decision.json", payload)
    LOG.info("Candidats : %s; sites retenus : %s; nouveaux habitants Citiz : %s; reference : %s",
             len(candidates), len(default["optimized"]["selected"]), default["optimized"]["population"],
             default["reference"]["population"])
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--diagnostic-only", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    result = build_decision(args.root, args.diagnostic_only)
    diagnostic = result.get("diagnostic", result)
    print(json.dumps({k: diagnostic[k] for k in (
        "territory", "routed_population", "citiz_uncovered_population", "unknown_population")},
        ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
