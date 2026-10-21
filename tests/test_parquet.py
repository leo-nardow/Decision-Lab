import importlib.util
import tempfile
import unittest
from pathlib import Path

from src.main import export_parquet
from src.utils.storage import TABLES, write_csv


@unittest.skipUnless(importlib.util.find_spec("pyarrow"), "Option pyarrow non installee")
class ParquetTests(unittest.TestCase):
    def test_empty_tables_nulls_numeric_types_and_text_identifiers(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            paths = {}
            for name, fields in TABLES.items():
                paths[name] = root / (name + ".csv")
                rows = [{
                    "station_uid": "001", "source_station_id": "0001", "latitude": -21.0,
                    "longitude": 55.5, "capacity": None, "is_citiz": False,
                }] if name == "mobility_stations" else []
                write_csv(paths[name], rows, fields)
            export_parquet(paths)
            for name, path in paths.items():
                table = pq.read_table(path.with_suffix(".parquet"))
                self.assertEqual(table.num_rows, 1 if name == "mobility_stations" else 0)
                if table.num_rows:
                    row = table.to_pylist()[0]
                    self.assertEqual(row["source_station_id"], "0001")
                    self.assertIsNone(row["capacity"])
                    self.assertEqual(row["is_citiz"], 0)
                    self.assertEqual(table.schema.field("latitude").type, pa.float64())
