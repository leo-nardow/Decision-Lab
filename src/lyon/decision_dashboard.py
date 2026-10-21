"""Presentation only: embed pipeline outputs, never recompute recommendations."""

import html
import json
import shutil
from pathlib import Path

import geopandas as gpd
import pandas as pd

from src.lyon.decision import input_signature
from src.lyon.history import archive_file
from src.lyon.integration import MODE_COLORS, MODE_LABELS
from src.utils.downloader import file_hash
from src.utils.storage import write_json

ASSETS = Path(__file__).parent / "assets"


def export_decision(analysis, output):
    root = analysis["root"]
    folder = root / "data" / "processed" / "lyon_decision"
    payload = json.loads((folder / "decision.json").read_text(encoding="utf-8"))
    if payload["input_signature"] != input_signature(root)[0]:
        raise ValueError("Analyse decisionnelle obsolete : executer python -m src.lyon.decision.")
    if any(not (folder / name).exists() or file_hash(folder / name) != digest
           for name, digest in payload["output_hashes"].items()):
        raise ValueError("Sortie decisionnelle modifiee ou incomplete : relancer src.lyon.decision.")
    existing = output.with_name("lyon_mobility_existing.html")
    if not existing.exists():
        if output.exists():
            if 'id="decision-data"' in output.read_text(encoding="utf-8"):
                raise FileNotFoundError("Dashboard historique manquant; restaurer sa version archivee.")
            archive_file(output, root / "data" / "processed" / "history")
            shutil.copy2(output, existing)
        else:
            # First deployment in a fresh checkout still retains the old presentation.
            from src.lyon.observatory import export_observatory
            export_observatory(analysis, existing)
    cells = gpd.read_file(folder / "accessibility_cells.geojson")
    fields = [c for c in cells if c.startswith(("options_", "diversity_", "index_"))] + [
        "idcar_200m", "population", "boundary_class", "routing_status", "connector_m",
        "accessibility_index", "modes_5min", "priority_zone", "citiz_covered", "sector", "geometry"]
    displayed = cells[list(dict.fromkeys(fields))].copy()
    displayed.geometry = displayed.intersection(
        analysis["boundary"].to_crs(displayed.crs).geometry.iloc[0])
    payload["cells"] = json.loads(displayed.to_json(drop_id=True))
    payload["boundary"] = json.loads(analysis["boundary"].to_json(drop_id=True))
    places = gpd.read_file(folder / "analysis_places.geojson")
    point_fields = ["uid", "name", "mode", "latitude", "longitude", "temporal_status", "routing_status"]
    payload["places"] = json.loads(places[point_fields].to_json(orient="records"))
    payload["labels"], payload["colors"] = MODE_LABELS, MODE_COLORS
    payload["coverage"] = analysis["mobility"]["coverage"]
    local = json.loads((root / "data" / "metadata" / "local_sources_latest.json").read_text())
    payload["local_sources"] = local["sources"]
    payload["historical_sha256"] = file_hash(existing)
    # A separate record lets validation prove that the historical artifact was not edited.
    historical_record = root / "data" / "metadata" / "decision_historical.json"
    if historical_record.exists():
        expected = json.loads(historical_record.read_text())
        if file_hash(existing) != expected["sha256"]:
            raise ValueError("La copie historique a change; restaurer sa version archivee.")
    else:
        write_json(historical_record, {
            "file": str(existing.relative_to(root)), "sha256": file_hash(existing)})
    template = (ASSETS / "decision.html").read_text(encoding="utf-8")
    replacements = {
        "__CSS__": (ASSETS / "decision.css").read_text(encoding="utf-8"),
        "__LEAFLET_CSS__": (ASSETS / "vendor" / "leaflet.css").read_text(encoding="utf-8"),
        "__LEAFLET_JS__": (ASSETS / "vendor" / "leaflet.js").read_text(encoding="utf-8"),
        "__LICENSE__": (ASSETS / "vendor" / "LICENSE.leaflet.txt").read_text(encoding="utf-8"),
        "__JS__": (ASSETS / "decision.js").read_text(encoding="utf-8"),
        "__DATA__": json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("</", "<\\/"),
        "__LIMITS__": "".join("<li>" + html.escape(s) + "</li>" for s in payload["limitations"]),
        "__KPI_TABLE__": pd.read_csv(folder / "decision_kpis.csv").to_html(index=False, escape=True, na_rep="Non chiffre"),
    }
    for key, value in replacements.items():
        template = template.replace(key, value)
    archive_file(output, root / "data" / "processed" / "history")
    output.write_text(template, encoding="utf-8")
    return output
