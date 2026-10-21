import json
import tempfile
import unittest
from pathlib import Path

import geopandas as gpd
import nbformat
import pandas as pd
from shapely.geometry import Point, Polygon, box

from src.lyon.geography import area_km2, load_boundary, select_points
from src.lyon.inventory import audit_data, discover_files
from src.lyon.io import read_csv
from src.lyon.kpis import calculate_kpis
from src.lyon.maps import build_map
from src.lyon.mobility import consolidate_stations, load_snapshots, stop_modes
from src.lyon.population import attach_station_counts, load_population
from src.utils.storage import TABLES, write_csv, write_json


class LyonTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.x, self.y = 4000000, 2500000
        self.boundary = gpd.GeoDataFrame(
            {"code": ["69123"]},
            geometry=[box(self.x - 1, self.y - 1, self.x + 300, self.y + 300)],
            crs="EPSG:3035",
        ).to_crs("EPSG:4326")
        self.population_path = self.root / "population.csv"
        self.population_rows = [
            {"idcar_200m": self.grid_id(0, 0), "ind": 100, "i_est_200": 0},
            {"idcar_200m": self.grid_id(200, 0), "ind": 80, "i_est_200": 1},
            {"idcar_200m": self.grid_id(1000, 0), "ind": 999, "i_est_200": 0},
        ]
        write_csv(self.population_path, self.population_rows)

    def tearDown(self):
        self.temp.cleanup()

    def grid_id(self, dx, dy):
        return f"CRS3035RES200mN{self.y + dy}E{self.x + dx}"

    def cells(self):
        return load_population(self.population_path, self.boundary, chunksize=1)

    def stations(self, rows=None):
        records = rows or [{
            "station_uid": "a", "category": "gtfs", "retrieved_at": "2026-01-01",
            "geometry": Point(self.x + 200, self.y + 100),
        }]
        return gpd.GeoDataFrame(records, crs="EPSG:3035").to_crs("EPSG:4326")

    def test_projected_grid_origin_and_exact_resolution(self):
        cells = self.cells()
        self.assertEqual(cells.crs.to_epsg(), 3035)
        self.assertEqual(cells.iloc[0].geometry.bounds, (self.x, self.y, self.x + 200, self.y + 200))
        self.assertTrue(cells.area_m2.eq(40000).all())
        self.assertTrue(cells.density_km2.eq(cells.population * 25).all())
        self.assertEqual(cells.attrs["national_rows"], 3)
        self.assertEqual(cells.attrs["exterior_rows"], 1)

    def test_border_population_not_prorated_or_densified_on_clipped_area(self):
        cells = self.cells()
        border = cells.loc[cells.boundary_class.eq("frontalier")].iloc[0]
        self.assertEqual(border.population, 80)
        self.assertAlmostEqual(border.area_in_lyon_m2, 20000, places=2)
        self.assertEqual(border.density_km2, 2000)
        self.assertTrue(cells.vintage.eq("non confirme").all())

    def test_unknown_identifier_resolution_duplicate_and_negative_fail(self):
        for rows in (
            [{"idcar_200m": "unknown", "ind": 1}],
            [{"idcar_200m": self.grid_id(0, 0).replace("200m", "1000m"), "ind": 1}],
            [self.population_rows[0], self.population_rows[0]],
            [{"idcar_200m": self.grid_id(0, 0), "ind": -1}],
            [{"idcar_200m": self.grid_id(0, 0), "ind": ""}],
        ):
            with self.subTest(rows=rows):
                write_csv(self.population_path, rows)
                with self.assertRaises(ValueError):
                    self.cells()

    def test_polygon_not_bbox_and_boundary_points_included(self):
        polygon = Polygon([(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)])
        boundary = gpd.GeoDataFrame(geometry=[polygon], crs="EPSG:4326")
        frame = pd.DataFrame({"latitude": [0.5, 1.5, 0], "longitude": [0.5, 1.5, 0]})
        points = select_points(frame, boundary)
        self.assertEqual(points.index.tolist(), [0, 2])

    def test_projected_coordinates_never_accepted_as_lonlat(self):
        with self.assertRaises(ValueError):
            select_points(pd.DataFrame({"latitude": [2500000], "longitude": [4000000]}), self.boundary)

    def test_missing_or_wrong_municipal_boundary_explicit_failure(self):
        with self.assertRaises(FileNotFoundError):
            load_boundary(self.root / "missing.geojson")
        path = self.root / "wrong.geojson"
        frame = self.boundary.copy()
        frame["code"] = "69266"
        frame.to_file(path, driver="GeoJSON")
        with self.assertRaises(ValueError):
            load_boundary(path)

    def test_grid_edge_point_assigned_once(self):
        # Work in the exact grid CRS to avoid numerical roundtrip ambiguity.
        stations = gpd.GeoDataFrame(
            {"category": ["gtfs"]}, geometry=[Point(self.x + 200, self.y + 100)],
            crs="EPSG:3035")
        joined = attach_station_counts(self.cells(), stations)
        self.assertEqual(joined.gtfs_count.sum(), 1)
        self.assertEqual(joined.citiz_count.sum(), 0)

    def test_kpis_do_not_claim_municipal_total(self):
        stations = self.stations()
        cells = attach_station_counts(self.cells(), stations)
        metrics = calculate_kpis(self.boundary, cells, stations).set_index("key")
        self.assertEqual(metrics.loc["included_population", "value"], 100)
        self.assertEqual(metrics.loc["border_population", "value"], 80)
        self.assertEqual(metrics.loc["municipal_population", "status"], "non calculable")
        self.assertTrue(pd.isna(metrics.loc["municipal_density", "value"]))
        self.assertTrue(pd.isna(metrics.loc["citiz_stations", "value"]))
        self.assertEqual(metrics.loc["citiz_stations", "status"], "non calculable")
        self.assertIn("zero observation", metrics.loc["citiz_stations", "limits"])
        self.assertAlmostEqual(area_km2(self.boundary), 0.09, delta=0.002)

    def test_csv_encodings_separators_ids_and_missing_values(self):
        path = self.root / "windows.csv"
        path.write_bytes("code;nom;latitude\n001;Gare été;45,5\n002;;45,6\n".encode("cp1252"))
        frame = read_csv(path)
        self.assertEqual(frame.loc[0, "code"], "001")
        self.assertEqual(frame.loc[0, "nom"], "Gare été")
        self.assertTrue(pd.isna(frame.loc[1, "nom"]))
        path.write_text("id\tvalue\n001\tNA\n", encoding="utf-8-sig")
        self.assertEqual(read_csv(path).loc[0, "value"], "NA")

    def test_inventory_detects_all_files_and_counts_full_csv(self):
        data = self.root / "data"
        path = data / "raw" / "local" / "nested" / "example.csv"
        write_csv(path, [{"code": "001", "value": 1}, {"code": "002", "value": None}])
        write_json(data / "raw" / "example.json", {"hello": "world"})
        (data / "raw" / "opaque.bin").write_bytes(b"opaque")
        inventory = audit_data(self.root)
        expected = {str(p.relative_to(data)) for p in discover_files(data)
                    if p.name != "dataset_inventory.csv"}
        self.assertEqual(set(inventory.path), expected)
        record = inventory.loc[inventory.name.eq("example.csv")].iloc[0]
        self.assertEqual(record.row_count, 2)
        self.assertEqual(record.missing_values["value"], 1)
        self.assertTrue((self.root / "docs" / "data_audit.md").is_file())

    def create_run(self, run_id, stations, vehicles=None):
        report_dir = self.root / "data" / "metadata" / "runs" / run_id
        write_json(report_dir / "summary.json", {"finished_at": f"2026-01-{int(run_id):02d}T00:00:00Z"})
        write_csv(report_dir / "ingestion_report.csv", [{
            "source_dataset_id": "dataset", "source_resource_id": "resource", "format": "gbfs",
            "status": "success", "dataset_title": "source", "source_url": "https://example.org",
        }])
        folder = self.root / "data" / "processed" / "normalized" / run_id
        for name, fields in TABLES.items():
            rows = stations if name == "mobility_stations" else (vehicles or []) if name == "mobility_vehicles" else []
            write_csv(folder / f"{name}.csv", rows, fields)

    def test_latest_gbfs_snapshot_does_not_accumulate_removed_entities(self):
        station = {
            "source_dataset_id": "dataset", "source_resource_id": "resource",
            "source_format": "GBFS", "source_station_id": "001",
            "station_uid": "a", "retrieved_at": "2026-01-01",
        }
        self.create_run("01", [station])
        self.create_run("02", [])  # Explicit empty snapshot removes old observations.
        tables, reports, _ = load_snapshots(self.root / "data")
        self.assertTrue(tables["mobility_stations"].empty)
        self.assertEqual(set(reports.run_id), {"02"})

    def test_snapshots_keep_latest_vehicle_not_historical_positions(self):
        for run in ("01", "02"):
            self.create_run(run, [], [{
                "source_dataset_id": "dataset", "source_resource_id": "resource",
                "vehicle_uid": "v", "source_vehicle_id": "v",
                "retrieved_at": f"2026-01-{run}", "latitude": run, "longitude": 4,
            }])
        tables, _, _ = load_snapshots(self.root / "data")
        self.assertEqual(len(tables["mobility_vehicles"]), 1)
        self.assertEqual(tables["mobility_vehicles"].iloc[0].latitude, "02")

    def test_gtfs_parent_and_children_count_as_one(self):
        rows = []
        for uid, parent, location_type in (("parent", None, "1"), ("child1", "parent", "0"),
                                            ("child2", "parent", "0"), ("entry", "parent", "2")):
            rows.append({
                "station_uid": uid, "source_format": "GTFS", "is_citiz": "0",
                "parent_station_uid": parent, "location_type": location_type,
                "station_name": "Gare", "latitude": 45.75, "longitude": 4.85,
                "source_dataset_id": "d", "source_resource_id": "r", "network_name": "N",
                "operator_name": "O", "retrieved_at": "2026", "ingestion_run_id": "r",
                "transport_modes": "train", "geometry": Point(4.85, 45.75),
            })
        consolidated = consolidate_stations(pd.DataFrame(rows))
        self.assertEqual(len(consolidated), 1)
        self.assertEqual(consolidated.iloc[0].station_uid, "parent")
        self.assertEqual(len(json.loads(consolidated.iloc[0].member_station_uids)), 3)

    def test_only_entrances_produces_no_physical_station(self):
        frame = pd.DataFrame([dict(
            station_uid="entry", source_format="GTFS", is_citiz="0",
            parent_station_uid="p", location_type="2", transport_modes="non relie",
        )])
        self.assertTrue(consolidate_stations(frame).empty)

    def test_cross_feed_duplicates_require_exact_location_and_preserve_provenance(self):
        base = dict(
            station_uid="a", source_format="GTFS", is_citiz="0", parent_station_uid=None,
            location_type="0", station_name="Gare Lyon", latitude=45.75, longitude=4.85,
            source_dataset_id="d1", source_resource_id="r1", network_name="N1",
            operator_name="O1", retrieved_at="2026-01-01", ingestion_run_id="run",
            transport_modes="train", geometry=Point(4.85, 45.75),
        )
        other_feed = dict(base, station_uid="b", source_dataset_id="d2", source_resource_id="r2")
        nearby = dict(base, station_uid="c", longitude=4.85001)
        result = consolidate_stations(pd.DataFrame([base, other_feed, nearby]))
        self.assertEqual(len(result), 2)
        merged = result.loc[result.station_uid.eq("a")].iloc[0]
        self.assertEqual(set(json.loads(merged.member_station_uids)), {"a", "b"})
        self.assertEqual(len(json.loads(merged.provenance)), 2)

    def test_modes_join_stop_times_trips_and_routes_not_network_name(self):
        folder = self.root / "data" / "processed" / "gtfs" / "dataset" / "resource_hash" / "run"
        write_csv(folder / "stops.csv", [{"stop_id": "001", "_etl_resource_id": "resource"}])
        write_csv(folder / "stop_times.csv", [
            {"stop_id": "001", "trip_id": "t1"},
            {"stop_id": "002", "trip_id": "t2"},
        ])
        write_csv(folder / "trips.csv", [
            {"trip_id": "t1", "route_id": "r1"}, {"trip_id": "t2", "route_id": "r2"}])
        write_csv(folder / "routes.csv", [
            {"route_id": "r1", "route_type": "1"}, {"route_id": "r2", "route_type": "3"}])
        reports = pd.DataFrame([dict(
            format="gtfs", source_dataset_id="dataset", source_resource_id="resource",
            run_id="run", dataset_title="Network with buses and metro",
        )])
        stations = pd.DataFrame([dict(
            source_dataset_id="dataset", source_resource_id="resource", source_station_id="001")])
        modes, warnings = stop_modes(self.root / "data", reports, stations)
        self.assertEqual(modes[("dataset", "resource", "001")], "metro")
        self.assertEqual(warnings, [])

    def test_new_notebooks_valid_unexecuted_and_no_downloads(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("05_population_heatmap.ipynb", "06_mobility_dashboard.ipynb"):
            notebook = nbformat.read(root / "notebooks" / name, as_version=4)
            nbformat.validate(notebook)
            self.assertTrue({"bootstrap", "parameters"} <= {cell.id for cell in notebook.cells})
            for cell in notebook.cells:
                if cell.cell_type == "code":
                    compile(cell.source, name + ":" + cell.id, "exec")
                    self.assertEqual(cell.outputs, [])
                    self.assertIsNone(cell.execution_count)
                    self.assertNotIn("download_boundary(", cell.source)
                    self.assertNotIn("run_pipeline(", cell.source)

    def test_map_has_all_cells_popups_boundary_and_reset(self):
        stations = gpd.GeoDataFrame(
            columns=["category", "geometry"], geometry="geometry", crs="EPSG:4326")
        cells = attach_station_counts(self.cells(), stations)
        output = self.root / "map.html"
        result = build_map(self.boundary, cells, {"stations": stations, "vehicles": stations}, output)
        layers = [v for v in result._children.values() if hasattr(v, "data")
                  and isinstance(v.data, dict) and v.data.get("type") == "FeatureCollection"]
        self.assertEqual(len(layers[0].data["features"]), 2)
        text = output.read_text(encoding="utf-8")
        for value in ("Recentrer Lyon", "idcar_200m", "density_km2", "vintage", "frontalier",
                      "Citiz", "L.control.layers"):
            self.assertIn(value.lower(), text.lower())


if __name__ == "__main__":
    unittest.main()
