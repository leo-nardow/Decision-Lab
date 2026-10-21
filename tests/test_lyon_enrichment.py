import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import geopandas as gpd
import pandas as pd
import nbformat
from shapely.geometry import Point, box

from src.lyon.ingestion import ingest_lyon, valid_cache
from src.lyon.integration import (
    gbfs_documents, gtfs_mode, load_enriched, normalize_gbfs, normalize_geojson,
    normalize_gtfs, point_record,
)
from src.lyon.geography import load_boundary
from src.lyon.kpis import calculate_mode_kpis
from src.lyon.population import assign_cells
from src.lyon.sources import source_registry
from src.utils.downloader import file_hash
from src.utils.storage import write_csv, write_json

ROOT = Path(__file__).resolve().parents[1]


class EnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.sources = {s["key"]: s for s in source_registry()}
        self.boundary = gpd.GeoDataFrame(
            geometry=[box(4.8, 45.7, 4.9, 45.8)], crs="EPSG:4326")

    def tearDown(self):
        self.temp.cleanup()

    def test_sources_correct_provider_no_limoges_and_no_credentials(self):
        self.assertEqual(self.sources["citiz"]["dataset_id"], "68017aade8f8b0f5ced063dc")
        self.assertNotEqual(self.sources["citiz"]["dataset_id"], "678f5e10a7133882a3499576")
        for source in self.sources.values():
            self.assertNotIn("limoges", source["url"].lower())
            self.assertNotIn("apikey", source["url"].lower())
            self.assertNotIn("secret=", source["url"].lower())
        self.assertIn("historique", self.sources["tcl"]["temporal"])
        self.assertIn("20220415", self.sources["tcl"]["url"])

    def test_extended_route_types_not_all_rail(self):
        expected = {0: "tram", 1: "metro", 2: "rail", 3: "bus", 7: "funicular",
                    11: "trolleybus", 100: "rail", 200: "bus", 400: "metro",
                    700: "bus", 800: "trolleybus", 900: "tram", 1400: "funicular",
                    1503: "rail", 1700: "other_transit"}
        for number, mode in expected.items():
            self.assertEqual(gtfs_mode(str(number)), mode)
        with self.assertRaises(ValueError):
            gtfs_mode("invalid")

    def test_source_ids_modes_and_vehicles_have_distinct_identity(self):
        source = self.sources["citiz"]
        first = point_record(source, "1", "A", 45.75, 4.85, "citiz", "shared_station", "2026")
        same = point_record(source, "1", "A", 45.75, 4.85, "citiz", "shared_station", "2026")
        vehicle = point_record(source, "1", "A", 45.75, 4.85, "car_vehicle", "vehicle", "2026")
        self.assertEqual(first["uid"], same["uid"])
        self.assertNotEqual(first["uid"], vehicle["uid"])

    def test_gbfs_zero_availability_is_not_missing_and_electric_types_preserved(self):
        documents = {
            "vehicle_types": ({"data": {"vehicle_types": [
                {"vehicle_type_id": "electric", "form_factor": "bicycle", "propulsion_type": "electric_assist"}]}}, {}),
            "station_information": ({"last_updated": 1000, "data": {"stations": [
                {"station_id": "a", "name": "Station", "lat": 45.75, "lon": 4.85, "capacity": 20}]}},
                {"retrieved_at": "2026", "source_system_id": "velov"}),
            "station_status": ({"last_updated": 1001, "data": {"stations": [
                {"station_id": "a", "num_bikes_available": 0, "num_docks_available": 20,
                 "vehicle_types_available": [{"vehicle_type_id": "electric", "count": 0}]}]}},
                {"retrieved_at": "2026"}),
        }
        with patch("src.lyon.integration.gbfs_documents", return_value=documents):
            rows = normalize_gbfs({"source": self.sources["velov"]})
        self.assertEqual(rows[0]["availability"], 0)
        self.assertEqual(rows[0]["electric_available"], 0)
        self.assertEqual(rows[0]["object_kind"], "shared_station")
        self.assertEqual(rows[0]["availability_at"], 1001)

    def test_station_cars_not_classified_as_free_floating(self):
        documents = {
            "vehicle_types": ({"data": {"vehicle_types": [
                {"vehicle_type_id": "car", "form_factor": "car", "return_constraint": "roundtrip_station"}]}}, {}),
            "vehicle_status": ({"last_updated": 1000, "data": {"vehicles": [
                {"vehicle_id": "v", "vehicle_type_id": "car", "station_id": "s",
                 "lat": 45.75, "lon": 4.85}]}}, {"retrieved_at": "2026"}),
        }
        with patch("src.lyon.integration.gbfs_documents", return_value=documents):
            rows = normalize_gbfs({"source": self.sources["citiz"]})
        self.assertEqual(rows[0]["mode"], "station_car_vehicle")
        self.assertEqual(rows[0]["parent_id"], "s")
        self.assertEqual(rows[0]["object_kind"], "vehicle")
        with patch("src.lyon.integration.gbfs_documents", return_value=documents):
            rental = normalize_gbfs({"source": self.sources["getaround"]})
        self.assertEqual(rental[0]["mode"], "getaround_vehicle")
        self.assertEqual(rental[0]["return_constraint"], "roundtrip_station")

    def test_unresolved_vehicle_type_is_explicit_partial_not_an_invented_car(self):
        documents = {"vehicle_status": ({"data": {"vehicles": [
            {"vehicle_id": "v", "vehicle_type_id": "missing", "lat": 45.75, "lon": 4.85}]}},
            {"retrieved_at": "2026"})}
        result = {"source": self.sources["getaround"], "report": {"status": "success"}}
        with patch("src.lyon.integration.gbfs_documents", return_value=documents), \
             self.assertLogs("src.lyon.integration", level="WARNING"):
            rows = normalize_gbfs(result)
        self.assertEqual(rows[0]["mode"], "unknown_vehicle")
        self.assertEqual(rows[0]["object_kind"], "vehicle")
        self.assertEqual(result["report"]["status"], "partial")
        self.assertEqual(len(result["normalization_issues"]), 1)

    def test_tcl_parent_multiple_lines_single_station_per_mode(self):
        folder = self.root / "gtfs"
        stops = [
            {"stop_id": "P", "stop_name": "Station", "stop_lat": 45.75, "stop_lon": 4.85,
             "location_type": "1", "parent_station": ""},
            {"stop_id": "M1", "stop_name": "Quai A", "stop_lat": 45.7501, "stop_lon": 4.85,
             "location_type": "0", "parent_station": "P"},
            {"stop_id": "M2", "stop_name": "Quai B", "stop_lat": 45.7502, "stop_lon": 4.85,
             "location_type": "0", "parent_station": "P"},
            {"stop_id": "B", "stop_name": "Bus", "stop_lat": 45.7503, "stop_lon": 4.85,
             "location_type": "0", "parent_station": "P"},
        ]
        write_csv(folder / "stops.csv", stops)
        write_csv(folder / "stop_times.csv", [
            {"stop_id": "M1", "trip_id": "t1"}, {"stop_id": "M2", "trip_id": "t2"},
            {"stop_id": "B", "trip_id": "t3"}])
        write_csv(folder / "trips.csv", [
            {"trip_id": "t1", "route_id": "r1"}, {"trip_id": "t2", "route_id": "r2"},
            {"trip_id": "t3", "route_id": "r3"}])
        write_csv(folder / "routes.csv", [
            {"route_id": "r1", "route_type": 1, "route_short_name": "A"},
            {"route_id": "r2", "route_type": 1, "route_short_name": "B"},
            {"route_id": "r3", "route_type": 3, "route_short_name": "C1"},
        ])
        rows = normalize_gtfs({
            "source": self.sources["tcl"], "report": {"output_path": str(folder), "retrieved_at": "2026"}},
            self.boundary)
        self.assertEqual(len(rows), 2)
        metro = next(row for row in rows if row["mode"] == "metro")
        self.assertEqual(metro["lines"], ["A", "B"])
        self.assertEqual(metro["member_ids"], ["M1", "M2"])
        self.assertEqual(metro["parent_id"], "P")
        self.assertEqual(metro["temporal_status"], "historical")
        self.assertEqual(metro["vintage"], "2022")
        self.assertEqual(len({row["uid"] for row in rows}), 2)

    def test_irve_capacity_not_summed_per_connector(self):
        path = self.root / "irve.geojson"
        write_json(path, {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [4.85, 45.75]},
             "properties": {"id_station_itinerance": "S", "id_pdc_itinerance": identifier,
                            "nom_station": "Station recharge", "nbre_pdc": 2}}
            for identifier in ("pdc1", "pdc2")]})
        rows = normalize_geojson({"source": self.sources["charging"], "document_path": str(path),
                                 "retrieved_at": "2026"})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["capacity"], 2)
        self.assertEqual(rows[0]["connector_ids"], ["pdc1", "pdc2"])

    def test_cache_validates_content_not_only_file_existence(self):
        path = self.root / "raw.json"
        path.write_text("{}")
        result = {"output_hashes": {str(path): file_hash(path)}}
        self.assertTrue(valid_cache(result))
        path.write_text("[]")
        self.assertFalse(valid_cache(result))
        self.assertFalse(valid_cache({"report": {"status": "failed"}}))

    def test_parks_relay_published_type_and_project_exclusion(self):
        path = self.root / "parking.geojson"
        write_json(path, {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [4.85, 45.75]},
             "properties": {"idparking": identifier, "nom": identifier, "typeparking": "P+R Sytral",
                            "avancement": state}}
            for identifier, state in (("open", "Existant"), ("future", "Projet"))]})
        rows = normalize_geojson({"source": self.sources["parking"], "document_path": str(path),
                                 "retrieved_at": "2026"})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["mode"], "park_ride")
        self.assertEqual(rows[0]["object_kind"], "parking")

    def test_carpool_closed_sites_not_counted(self):
        path = self.root / "carpool.geojson"
        write_json(path, {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [4.85, 45.75]},
             "properties": {"identifiant": identifier, "nom_lieu": identifier, "ouvert": opened}}
            for identifier, opened in (("open", True), ("closed", False))]})
        rows = normalize_geojson({"source": self.sources["carpool"], "document_path": str(path),
                                 "retrieved_at": "2026"})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_id"], "open")

    def test_selected_refresh_preserves_other_cached_sources(self):
        path = self.root / "cached.json"
        path.write_text("{}")
        results = {key: {"source": self.sources[key], "report": {"status": "success"},
                         "output_hashes": {str(path): file_hash(path)}} for key in ("citiz", "velov")}
        write_json(self.root / "data" / "metadata" / "lyon_ingestion" / "latest.json", {"results": results})
        refreshed = dict(results["citiz"], normalized={}, feeds=[], issues=[])
        with patch("src.lyon.ingestion.process_resource", return_value=refreshed), \
             patch("src.lyon.ingestion.aggregate"), \
             patch("src.lyon.integration.build_consolidated", return_value=self.root):
            manifest = ingest_lyon(self.root, refresh=True, keys=["citiz"])
        self.assertIn("velov", manifest["results"])
        self.assertTrue(manifest["results"]["velov"]["cache_used"])

    def test_cell_assignment_never_duplicates_grid_edge_or_invents_unpublished_cell(self):
        cells = gpd.GeoDataFrame({
            "idcar_200m": ["a", "b"], "density_band": ["0-2 500", ">20 000"]},
            geometry=[box(0, 0, 200, 200), box(200, 0, 400, 200)], crs="EPSG:3035")
        points = gpd.GeoDataFrame({"uid": ["edge", "outside"]},
                                 geometry=[Point(200, 100), Point(1000, 1000)], crs=cells.crs)
        assigned = assign_cells(cells, points)
        self.assertEqual(len(assigned), 2)
        self.assertEqual(assigned.iloc[0].cell_id, "a")
        self.assertTrue(pd.isna(assigned.iloc[1].cell_id))

    def test_valid_cached_collection_makes_no_download(self):
        path = self.root / "cached.json"
        path.write_text("{}")
        results = {"citiz": {"source": self.sources["citiz"], "report": {"status": "success"},
                             "output_hashes": {str(path): file_hash(path)}}}
        write_json(self.root / "data" / "metadata" / "lyon_ingestion" / "latest.json", {"results": results})
        with patch("src.lyon.ingestion.Downloader.download", side_effect=AssertionError("Network forbidden")), \
             patch("src.lyon.ingestion.process_resource", side_effect=AssertionError("Network forbidden")), \
             patch("src.lyon.integration.build_consolidated", return_value=self.root):
            manifest = ingest_lyon(self.root, keys=["citiz"])
        self.assertTrue(manifest["results"]["citiz"]["cache_used"])

    def test_completed_acquisition_recovered_without_redownload_after_normalization_failure(self):
        path = self.root / "cached.json"
        path.write_text("{}")
        result = {"source": self.sources["citiz"], "report": {"status": "success"},
                  "output_hashes": {str(path): file_hash(path)}}
        write_json(self.root / "data" / "metadata" / "lyon_ingestion" / "runs" /
                   "previous-attempt" / "citiz.json", result)
        with patch("src.lyon.ingestion.process_resource", side_effect=AssertionError("Network forbidden")), \
             patch("src.lyon.integration.build_consolidated", return_value=self.root):
            manifest = ingest_lyon(self.root, keys=["citiz"])
        self.assertTrue(manifest["results"]["citiz"]["cache_used"])

    def test_notebook07_valid_compiles_and_is_read_only_by_default(self):
        notebook = nbformat.read(ROOT / "notebooks" / "07_lyon_mobility_ingestion.ipynb", as_version=4)
        nbformat.validate(notebook)
        for cell in notebook.cells:
            if cell.cell_type == "code":
                compile(cell.source, "notebook07", "exec")
        params = ast.parse(next(cell.source for cell in notebook.cells if cell.id == "parameters"))
        values = {node.targets[0].id: ast.literal_eval(node.value) for node in params.body
                  if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                  and node.targets[0].id in ("DOWNLOAD_ENABLED", "REFRESH")}
        self.assertIs(values["DOWNLOAD_ENABLED"], False)
        self.assertIs(values["REFRESH"], False)


@unittest.skipUnless((ROOT / "data" / "metadata" / "lyon_ingestion" / "latest.json").is_file(),
                     "Collecte publique lyonnaise absente de cet environnement")
class RealLyonDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.boundary = load_boundary(ROOT / "data" / "raw" / "local" / "boundaries" / "lyon_69123.geojson")
        cls.mobility = load_enriched(ROOT / "data", cls.boundary)

    def test_citiz_and_velov_exact_counts_from_actual_raw_stations(self):
        polygon = self.boundary.geometry.iloc[0]
        for key, mode in (("citiz", "citiz"), ("velov", "velov")):
            result = self.mobility["manifest"]["results"][key]
            document, _ = gbfs_documents(result)["station_information"]
            expected = sum(polygon.covers(Point(row["lon"], row["lat"])) for row in document["data"]["stations"])
            actual = self.mobility["stations"].loc[self.mobility["stations"]["mode"].eq(mode)]
            self.assertEqual(len(actual), expected)
            self.assertGreater(expected, 0)
            self.assertFalse(actual.uid.duplicated().any())

    def test_real_data_typed_geographic_modes_and_objects(self):
        points = self.mobility["points"]
        self.assertFalse(points.uid.duplicated().any())
        self.assertTrue(points.geometry.covered_by(self.boundary.geometry.iloc[0]).all())
        stations = self.mobility["stations"]
        self.assertFalse(stations.object_kind.eq("vehicle").any())
        self.assertTrue(stations.loc[stations["mode"].eq("scooter_parking"), "object_kind"].eq("parking_zone").all())
        self.assertTrue(stations.loc[stations.source_key.eq("tcl"), "temporal_status"].eq("historical").all())
        self.assertTrue(self.mobility["vehicles"].loc[
            self.mobility["vehicles"].source_key.eq("citiz"), "mode"].eq("station_car_vehicle").all())

    def test_real_kpis_match_places_and_do_not_invent_trolleybus(self):
        kpis = calculate_mode_kpis(self.boundary, self.mobility).set_index("key")
        self.assertEqual(kpis.loc["citiz_places", "value"],
                         self.mobility["stations"]["mode"].eq("citiz").sum())
        self.assertTrue(pd.isna(kpis.loc["Trolleybus distincts", "value"]))
        self.assertTrue(pd.isna(kpis.loc["Stations pour 10 000 habitants", "value"]))
        self.assertNotIn("car_vehicle_places", kpis.index)
        self.assertNotIn("station_car_vehicle_places", kpis.index)


if __name__ == "__main__":
    unittest.main()
