"""Notebook orchestration and persistent, locally calculated presentation."""

import html
import json
from pathlib import Path

import plotly.express as px

from src.lyon.geography import load_boundary
from src.lyon.kpis import calculate_kpis, calculate_mode_kpis, density_distribution, write_kpi_catalog
from src.lyon.maps import build_map
from src.lyon.mobility import load_mobility
from src.lyon.population import assign_cells, attach_station_counts, load_population
from src.lyon.history import archive_directory, archive_file
from src.utils.storage import now, write_json


def prepare_analysis(root, config_path=None):
    root = Path(root)
    config_path = config_path or root / "data" / "metadata" / "lyon_config.json"
    config = json.loads(Path(config_path).read_text(encoding="utf-8-sig"))
    if config["commune_code"] != "69123":
        raise ValueError("Cette version est exclusivement communale Lyon 69123.")
    boundary = load_boundary(root / config["boundary_path"])
    cells = load_population(
        root / config["population_path"], boundary, vintage=config["population_vintage"],
        source=config["population_source"],
    )
    national_rows = cells.attrs["national_rows"]
    mobility = load_mobility(root / "data", boundary)
    if "points" in mobility:
        mobility["points"] = assign_cells(cells, mobility["points"])
        for key in ("stations", "vehicles"):
            ids = mobility["points"].set_index("uid").cell_id
            mobility[key]["cell_id"] = mobility[key].uid.map(ids)
    cells = attach_station_counts(cells, mobility["stations"])
    if "points" in mobility:
        grouped = mobility["stations"].groupby("cell_id")
        cells["mobility_count"] = cells.idcar_200m.map(grouped.uid.nunique()).fillna(0).astype(int)
        cells["mode_diversity"] = cells.idcar_200m.map(grouped["mode"].nunique()).fillna(0).astype(int)
    kpis = calculate_kpis(boundary, cells, mobility["stations"])
    mode_kpis = calculate_mode_kpis(boundary, mobility)
    write_kpi_catalog(root / "docs" / "kpi_catalog.md", kpis, mode_kpis)
    output = root / "data" / "processed" / "lyon"
    archive_directory(output, root / "data" / "processed" / "history")
    output.mkdir(parents=True, exist_ok=True)
    cells.to_crs("EPSG:4326").to_file(output / "population_cells.geojson", driver="GeoJSON")
    cells.drop(columns="geometry").to_csv(output / "population_cells.csv", index=False)
    if "mobility_count" in cells:
        cells.loc[cells.boundary_class.eq("inclus") & cells.density_km2.gt(20000) &
                  cells.mobility_count.le(1)].drop(columns="geometry").to_csv(
                      output / "dense_cells_few_observations.csv", index=False)
    stations = mobility["stations"]
    stations.drop(columns="geometry").to_csv(output / "mobility_stations.csv", index=False)
    kpis.to_csv(output / "kpis.csv", index=False)
    if not mode_kpis.empty:
        mode_kpis.to_csv(output / "mode_kpis.csv", index=False)
    distribution = density_distribution(cells)
    distribution.to_csv(output / "density_distribution.csv", index=False)
    mobility["reports"].to_csv(output / "selected_sources.csv", index=False)
    warnings = [
        "Population municipale totale et densite moyenne communale : non calculables "
        "exactement avec les seules donnees presentes.",
        "Les carreaux frontaliers gardent leurs habitants entiers sans affectation "
        "a Lyon ; les sommes affichees ne sont pas la population totale de Lyon.",
        "FiLoSoFi : population du champ fiscal et donnees potentiellement imputees ; "
        "ce n'est pas le recensement municipal.",
    ] + mobility["warnings"]
    if config["population_vintage"] is None:
        warnings.insert(0, "Millesime INSEE non confirme : provenance exacte a verifier avant comparaison temporelle.")
    write_json(output / "analysis_metadata.json", {
        "generated_at": now(), "config": config, "national_rows_scanned": national_rows,
        "intersecting_cells": len(cells), "exterior_cells": national_rows - len(cells),
        "warnings": warnings,
    })
    return dict(boundary=boundary, cells=cells, mobility=mobility, kpis=kpis,
                mode_kpis=mode_kpis, distribution=distribution, warnings=warnings, output=output, root=root)


def render_map(analysis, density=False):
    path = analysis["root"] / "data" / "processed" / "visualizations" / (
        "lyon_population_density.html" if density else "lyon_population_heatmap.html")
    archive_file(path, analysis["root"] / "data" / "processed" / "history")
    return build_map(analysis["boundary"], analysis["cells"], analysis["mobility"], path,
                     density=density)


def summary_html(analysis):
    if "points" in analysis["mobility"]:
        from src.lyon.observatory import presentation_summary
        return presentation_summary(analysis)
    metrics = analysis["kpis"].set_index("key")
    cards = []
    keys = ["municipal_population", "area", "municipal_density",
            "included_population", "citiz_stations", "gtfs_stations", "gbfs_stations"]
    for key in keys:
        row = metrics.loc[key]
        value = "Non disponible"
        if row.status != "non calculable":
            value = (f"{row.value:,.0f}" if float(row.value).is_integer()
                     else f"{row.value:,.2f}").replace(",", " ")
        cards.append(
            '<div class="card"><span>' + html.escape(row["name"]) + "</span>"
            "<strong>" + value + "</strong><small>" + html.escape(row.unit)
            + " | " + html.escape(row.status) + "</small></div>")
    warnings = "".join("<li>" + html.escape(w) + "</li>" for w in analysis["warnings"])
    return (
        "<style>.lyon{font:15px system-ui;color:#183249}.cards{display:flex;flex-wrap:wrap;gap:12px}"
        ".card{background:#eef4f8;border-left:4px solid #16856a;padding:16px;min-width:220px}"
        ".card strong,.card small{display:block;margin-top:8px}.card strong{font-size:25px}"
        ".warning{background:#fff4de;padding:16px;margin:16px 0}</style>"
        '<div class="lyon"><h1>Lyon | Population & mobilites observees</h1>'
        "<p>Commune 69123, neuf arrondissements. Analyse descriptive des fichiers locaux.</p>"
        '<div class="cards">' + "".join(cards) + '</div><div class="warning">'
        "<b>Perimetre, disponibilite et limites</b><ul>" + warnings + "</ul></div></div>"
    )


def figures(analysis):
    cells = analysis["cells"]
    distribution = analysis["distribution"]
    stations = analysis["mobility"]["stations"]
    figures_out = {
        "population": px.histogram(
            cells, x="population", color="boundary_class", nbins=40,
            labels={"population": "Habitants du carreau ENTIER", "boundary_class": "Relation a Lyon"},
            title="Distribution de population des carreaux intersectants (sans echantillonnage)",
        ),
        "densities": px.bar(
            distribution, x="density_band", y="cells", color="boundary_class", barmode="group",
            labels={"density_band": "Densite du carreau entier (hab/km2)", "cells": "Nombre de carreaux"},
            title="Carreaux par classe de densite",
        ),
        "cross": px.bar(
            distribution.melt(
                id_vars=["density_band", "boundary_class"], value_vars=["citiz", "gtfs", "gbfs"],
                var_name="categorie", value_name="observations"),
            x="density_band", y="observations", color="categorie", barmode="group",
            facet_col="boundary_class", title="Mobilite observee selon la densite du carreau",
            labels={"density_band": "hab/km2 du carreau entier"},
        ),
    }
    if not stations.empty:
        figures_out["types"] = px.bar(
            stations.groupby(["category", "transport_modes"], dropna=False).size().reset_index(name="observations"),
            x="category", y="observations", color="transport_modes",
            title="Stations observees par categorie et modes GTFS relies",
        )
        figures_out["operators"] = px.bar(
            stations.operator_name.fillna("non renseigne").value_counts().rename_axis("operateur").reset_index(name="observations"),
            x="operateur", y="observations", title="Operateurs des observations locales",
        )
    for figure in figures_out.values():
        figure.update_layout(template="plotly_white", font_family="Arial", height=420)
    return figures_out


def export_dashboard(analysis):
    decision = analysis["root"] / "data" / "processed" / "lyon_decision" / "decision.json"
    if decision.exists():
        from src.lyon.decision_dashboard import export_decision
        output = analysis["root"] / "data" / "processed" / "visualizations" / "lyon_mobility_dashboard.html"
        return export_decision(analysis, output), figures(analysis)
    map_object = render_map(analysis)
    render_map(analysis, density=True)
    charts = figures(analysis)
    output = analysis["root"] / "data" / "processed" / "visualizations" / "lyon_mobility_dashboard.html"
    archive_file(output, analysis["root"] / "data" / "processed" / "history")
    chart_html = "".join(figure.to_html(full_html=False, include_plotlyjs=(index == 0))
                         for index, figure in enumerate(charts.values()))
    top = analysis["cells"].nlargest(15, "population")[
        ["idcar_200m", "population", "density_km2", "boundary_class", "vintage"]]
    document = (
        '<!doctype html><html lang="fr"><meta charset="utf-8"><title>Lyon - mobilite</title>'
        '<body style="margin:24px">' + summary_html(analysis)
        + '<h2>Population et mobilite observee</h2><iframe title="Carte Lyon" style="width:100%;height:720px;border:0" srcdoc="'
        + html.escape(map_object.get_root().render(), quote=True) + '"></iframe>'
        + chart_html + "<h2>Carreaux les plus peuples (carreau entier)</h2>" + top.to_html(index=False)
        + "<h2>Indicateurs et limites</h2>" + analysis["kpis"].to_html(index=False)
        + "</body></html>")
    if "points" in analysis["mobility"]:
        from src.lyon.observatory import export_observatory
        # Keep the full original presentation as a versioned secondary export.
        legacy = output.with_name("lyon_mobility_dashboard_analysis.html")
        archive_file(legacy, analysis["root"] / "data" / "processed" / "history")
        legacy.write_text(document, encoding="utf-8")
        export_observatory(analysis, output)
    else:
        output.write_text(document, encoding="utf-8")
    return output, charts


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Generer les cartes et l'observatoire local de Lyon")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    result = prepare_analysis(args.root)
    exported, _ = export_dashboard(result)
    print(exported)
