import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import nbformat
import pandas as pd

from src.main import REPORT_FIELDS
from src.notebook_utils import (
    exploration_tables, latest_run, load_catalogue, load_run, read_frame, source_preview,
)
from src.utils.storage import TABLES, write_csv, write_json

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOKS = sorted((ROOT / "notebooks").glob("*.ipynb"))


class NotebookFilesTests(unittest.TestCase):
    def test_all_six_notebooks_are_valid_and_cells_compile(self):
        self.assertEqual([path.name for path in NOTEBOOKS], [
            "01_discovery.ipynb", "02_gtfs_ingestion.ipynb",
            "03_gbfs_ingestion.ipynb", "04_data_exploration.ipynb",
            "05_population_heatmap.ipynb", "06_mobility_dashboard.ipynb",
            "07_lyon_mobility_ingestion.ipynb",
        ])
        for path in NOTEBOOKS:
            notebook = nbformat.read(path, as_version=4)
            nbformat.validate(notebook)
            for cell in notebook.cells:
                if cell.cell_type == "code":
                    compile(cell.source, str(path) + ":" + cell.id, "exec")
                    self.assertEqual(cell.outputs, [])
                    self.assertIsNone(cell.execution_count)

    def test_downloads_disabled_and_small_selection_by_default(self):
        for path in NOTEBOOKS[1:3]:
            notebook = nbformat.read(path, as_version=4)
            parameters = next(cell for cell in notebook.cells if cell.id == "parameters")
            values = {
                node.targets[0].id: ast.literal_eval(node.value)
                for node in ast.parse(parameters.source).body
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
            }
            self.assertIs(values["DOWNLOAD_ENABLED"], False)
            self.assertEqual(values["LIMIT"], 1)

    def test_import_bootstrap_from_root_and_notebook_directory(self):
        for cwd in (ROOT, ROOT / "notebooks"):
            for path in NOTEBOOKS:
                bootstrap = next(
                    cell for cell in nbformat.read(path, as_version=4).cells if cell.id == "bootstrap"
                )
                namespace = {}
                with patch("pathlib.Path.cwd", return_value=cwd):
                    exec(bootstrap.source, namespace)
                self.assertEqual(namespace["ROOT"], ROOT)
                self.assertIs(namespace["pd"], pd)


class NotebookUtilitiesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def create_run(self, run_id, formats):
        run_dir = self.root / "metadata" / "runs" / run_id
        normalized = self.root / "processed" / "normalized" / run_id
        reports = [
            {"format": source_format, "status": "success", "output_path": str(run_dir)}
            for source_format in formats
        ]
        write_json(run_dir / "summary.json", {
            "run_id": run_id, "normalized_directory": "obsolete-absolute-path",
            "report": "obsolete-absolute-path", "gbfs_feeds": "obsolete-absolute-path",
        })
        write_csv(run_dir / "ingestion_report.csv", reports, REPORT_FIELDS)
        stations = [{
            "station_uid": source_format, "source_station_id": "0001",
            "source_format": source_format.upper(), "latitude": -21, "longitude": 55,
        } for source_format in formats]
        for name, fields in TABLES.items():
            write_csv(normalized / (name + ".csv"), stations if name == "mobility_stations" else [], fields)
        return run_dir

    def test_reader_preserves_text_ids_literal_na_and_nullable_numbers(self):
        path = self.root / "stations.csv"
        write_csv(path, [
            {"source_station_id": "0001", "operator_name": "NA", "capacity": None, "latitude": -21},
        ])
        frame = read_frame(path, normalized=True)
        self.assertEqual(frame.loc[0, "source_station_id"], "0001")
        self.assertEqual(frame.loc[0, "operator_name"], "NA")
        self.assertTrue(pd.isna(frame.loc[0, "capacity"]))
        self.assertEqual(str(frame["latitude"].dtype), "Float64")
        write_csv(path, [{"capacity": "invalid"}])
        with self.assertRaises(ValueError):
            read_frame(path, normalized=True)

    def test_exploration_uses_one_snapshot_per_format_without_double_counting(self):
        self.create_run("001_combined", ["gtfs", "gbfs"])
        self.create_run("002_gbfs", ["gbfs"])
        self.assertEqual(latest_run(self.root, "gtfs")["run_id"], "001_combined")
        self.assertEqual(latest_run(self.root, "gbfs")["run_id"], "002_gbfs")
        frames = exploration_tables(self.root, {"gtfs": "001_combined", "gbfs": "002_gbfs"})
        self.assertEqual(len(frames["mobility_stations"]), 2)
        self.assertEqual(
            frames["mobility_stations"].set_index("source_format")["ingestion_run_id"].to_dict(),
            {"GTFS": "001_combined", "GBFS": "002_gbfs"},
        )
        self.assertEqual(len(frames["mobility_routes"]), 0)

    def test_explicit_missing_runs_and_invalid_ids_fail(self):
        self.assertIsNone(latest_run(self.root, "gtfs"))
        with self.assertRaises(FileNotFoundError):
            load_run(self.root, "missing")
        with self.assertRaises(ValueError):
            load_run(self.root, "..\\escape")
        with self.assertRaises(FileNotFoundError):
            load_catalogue(self.root)

    def test_offline_discovery_uses_notebook_cache_and_sources_are_only_previewed(self):
        path = self.root / "metadata" / "notebooks" / "discovery" / "example" / "catalogue.json"
        write_json(path, [{"id": "real-or-fixture-id"}])
        catalogue, used_path = load_catalogue(self.root)
        self.assertEqual(catalogue, [{"id": "real-or-fixture-id"}])
        self.assertEqual(used_path, path)
        run_dir = self.create_run("001_gtfs", ["gtfs"])
        write_csv(run_dir / "trips.csv", [{"trip_id": "0001"}, {"trip_id": "0002"}])
        previews = source_preview(load_run(self.root, "001_gtfs"), ["trips.csv"], "gtfs", nrows=1)
        self.assertEqual(previews["trips.csv"]["trip_id"].tolist(), ["0001"])
        self.assertEqual(len(read_frame(run_dir / "trips.csv")), 2)
