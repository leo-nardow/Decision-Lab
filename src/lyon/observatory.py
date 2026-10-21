"""Portable HTML presentation with linked client-side filters; no ETL server."""

import html
import json
from pathlib import Path

import geopandas as gpd
from plotly.offline import get_plotlyjs

from src.lyon.integration import MODE_COLORS, MODE_LABELS, SHARED_MODES, TRANSIT_MODES

ASSETS = Path(__file__).parent / "assets"


def presentation_summary(analysis):
    points = analysis["mobility"]["points"]
    places = points.loc[points.object_kind.ne("vehicle")]
    counts = places["mode"].value_counts()
    cards = []
    for mode in ("citiz", "velov", "metro", "tram", "bus", "rail"):
        key = mode if mode in ("citiz", "velov", "rail") else "tcl"
        known = any(row["source_key"] == key and row["status"] != "failed"
                    for row in analysis["mobility"]["coverage"])
        value = str(int(counts.get(mode, 0))) if known else "Indisponible"
        period = " · archive 2022" if mode in ("metro", "tram", "bus") else ""
        cards.append(f'<div style="padding:16px;border-radius:14px;background:#f0f5fa;'
                     f'border-top:3px solid {MODE_COLORS[mode]}"><span>{MODE_LABELS[mode]}{period}'
                     f'</span><strong style="display:block;font-size:28px">{value}</strong></div>')
    return (
        '<div style="font-family:system-ui;color:#10263b"><h1>Lyon — Observatoire de la mobilité</h1>'
        '<p>Population, transports et mobilités partagées · Commune 69123</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px">'
        + "".join(cards) + '</div><p style="padding:12px;background:#fff1d6;border-radius:12px">'
        '<b>TCL : référentiel historique 2022.</b> Le flux actuel nécessite une authentification. '
        'Population INSEE : millésime non confirmé. Les véhicules ne sont pas comptés comme stations.</p></div>'
    )


def build_payload(analysis):
    cells = analysis["cells"].copy()
    points = analysis["mobility"]["points"]
    manifest = analysis["mobility"]["manifest"]
    districts_result = manifest["results"].get("districts", {})
    districts = None
    if districts_result.get("document_path"):
        districts = gpd.read_file(districts_result["document_path"]).to_crs("EPSG:4326")
        districts["district"] = districts["insee"].astype(str).str[-1]
    cells["district_ids"] = [[] for _ in range(len(cells))]
    cells["district_inside"] = None
    if districts is not None:
        for row in districts.to_crs(cells.crs).itertuples():
            mask = cells.intersection(row.geometry).area.gt(0)
            for index in cells.index[mask]:
                cells.at[index, "district_ids"] = cells.at[index, "district_ids"] + [row.district]
            covered = cells.geometry.covered_by(row.geometry)
            cells.loc[covered, "district_inside"] = row.district
    fields = ["idcar_200m", "population", "density_km2", "boundary_class", "vintage",
              "source", "district_ids", "district_inside", "geometry"]
    displayed = cells[fields].copy()
    displayed.geometry = displayed.intersection(analysis["boundary"].to_crs(cells.crs).geometry.iloc[0])
    displayed = displayed.to_crs("EPSG:4326")
    point_fields = [
        "uid", "name", "mode", "mode_label", "object_kind", "operator", "network", "latitude",
        "longitude", "parent_id", "lines", "member_ids", "capacity", "availability",
        "electric_available", "docks_available", "availability_at", "collected_at", "updated_at",
        "source_url", "licence", "temporal_status", "vintage", "dedup_method", "district",
        "cell_id", "density_band", "source_key",
        "return_constraint", "propulsion_type", "is_reserved", "is_disabled",
    ]
    point_table = points[[c for c in point_fields if c in points]]
    coverage = analysis["mobility"]["coverage"]
    keys = {row["source_key"] for row in coverage if row["status"] != "failed"}
    mode_sources = {
        "citiz": "citiz", "velov": "velov", "scooter_parking": "dott", "scooter_vehicle": "dott",
        "car_vehicle": "leo", "station_car_vehicle": "citiz",
        "getaround_vehicle": "getaround", "other_carshare": "clem",
        "metro": "tcl", "bus": "tcl", "tram": "tcl", "funicular": "tcl",
        "rail": "rail", "charging": "charging", "parking": "parking", "park_ride": "parking",
        "carpool": "carpool",
    }
    available = {mode: source in keys for mode, source in mode_sources.items()}
    available["trolleybus"] = bool(points["mode"].eq("trolleybus").any())
    available["shared_bike"] = bool(points["mode"].eq("shared_bike").any())
    available["unknown_vehicle"] = bool(points["mode"].eq("unknown_vehicle").any())
    district_json = {"type": "FeatureCollection", "features": []}
    if districts is not None:
        district_json = json.loads(districts[["district", "nom", "geometry"]].to_json(drop_id=True))
    return {
        "points": json.loads(point_table.to_json(orient="records", date_format="iso")),
        "cells": json.loads(displayed.to_json(drop_id=True)),
        "boundary": json.loads(analysis["boundary"].to_json(drop_id=True)),
        "districts": district_json, "coverage": coverage, "warnings": analysis["warnings"],
        "labels": MODE_LABELS, "colors": MODE_COLORS, "available": available,
        "transitModes": sorted(TRANSIT_MODES), "sharedModes": sorted(SHARED_MODES),
        "collection": max(points.collected_at.dropna()),
        "populationVintage": ", ".join(cells.vintage.unique()),
        "areaKm2": float(analysis["kpis"].set_index("key").loc["area", "value"]),
    }


def export_observatory(analysis, output):
    payload = build_payload(analysis)
    template = (ASSETS / "observatory.html").read_text(encoding="utf-8")
    replacements = {
        "__CSS__": (ASSETS / "observatory.css").read_text(encoding="utf-8"),
        "__PLOTLY__": get_plotlyjs(),
        "__DATA__": json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("</", "<\\/"),
        "__JS__": (ASSETS / "observatory.js").read_text(encoding="utf-8"),
        "__DETAILS__": analysis["mode_kpis"].to_html(index=False, escape=True),
        "__WARNINGS__": "".join("<li>" + html.escape(w) + "</li>" for w in analysis["warnings"]),
    }
    for key, value in replacements.items():
        template = template.replace(key, value)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(template, encoding="utf-8")
    return output
