import csv
import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.extractors.gbfs_extractor import feed_links, manifest_links
from src.extractors.gtfs_extractor import extract_gtfs
from src.transformers.common import Context
from src.transformers.gbfs_transformer import relational_tables, transform_gbfs
from src.transformers.gtfs_transformer import transform_gtfs
from src.utils.downloader import Download
from src.utils.storage import canonical_url, coordinates, read_csv, timestamp, uid, write_csv

DATE = "2026-10-20T09:00:00+00:00"


def context(dataset_id="dataset", resource_id="resource", bbox=None):
    return Context(
        {"id": dataset_id, "title": "Synthetic network", "publisher": {"name": "Publisher"}},
        {"id": resource_id}, DATE, bbox,
    )


def feed(data, version="3.0"):
    return (
        {"version": version, "last_updated": 1792486800, "ttl": 300, "data": data},
        Download("fixture.json", DATE, "https://example.org/feed", "synthetic"),
    )


class TransformTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def archive(self, extras=None):
        tables = {
            "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n01,Operator,https://example.org,Europe/Paris\n",
            "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,parent_station\n001,Stop,-20.9,55.5,\n",
            "routes.txt": "route_id,agency_id,route_short_name,route_type\n001,01,R1,3\n",
            "trips.txt": "route_id,service_id,trip_id\n001,001,001\n",
            "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n001,25:00:00,25:00:00,001,1\n",
            "calendar_dates.txt": "service_id,date,exception_type\n001,20261020,1\n",
            "frequencies.txt": "trip_id,start_time,end_time,headway_secs\n001,25:00:00,26:00:00,600\n",
        }
        tables.update(extras or {})
        path = self.root / "source.zip"
        with zipfile.ZipFile(path, "w") as zipped:
            for name, text in tables.items():
                zipped.writestr("nested/" + name, text)
        return path

    def test_gtfs_zip_and_csv_preserve_ids_drom_and_25h(self):
        files = extract_gtfs(self.archive(), self.root / "extracted")
        counts, normalized = transform_gtfs(files, self.root / "csv", self.root / "norm", context())
        self.assertEqual(counts["frequencies"], 1)
        stop = next(read_csv(self.root / "norm" / "mobility_stations.csv"))
        self.assertEqual(stop["source_station_id"], "001")
        self.assertEqual(float(stop["latitude"]), -20.9)
        self.assertEqual(stop["operator_name"], "Operator")
        original = next(read_csv(self.root / "csv" / "stop_times.csv"))
        self.assertEqual(original["arrival_time"], "25:00:00")
        self.assertEqual(original["_etl_dataset_id"], "dataset")
        self.assertEqual(normalized["mobility_routes"], 1)

    def test_gtfs_namespace_separates_resources_and_datasets(self):
        self.assertNotEqual(context().entity_uid("station", "001"), context("other").entity_uid("station", "001"))
        self.assertNotEqual(
            context().entity_uid("station", "001"),
            context(resource_id="other").entity_uid("station", "001"),
        )
        self.assertEqual(context().entity_uid("station", "001"), context().entity_uid("station", "001"))
        self.assertIsNone(context().entity_uid("station", None))

    def test_zip_rejects_traversal_before_extracting(self):
        path = self.root / "evil.zip"
        with zipfile.ZipFile(path, "w") as zipped:
            zipped.writestr("stops.txt", "stop_id\n1\n")
            zipped.writestr("../escape.txt", "bad")
        with self.assertRaises(ValueError):
            extract_gtfs(path, self.root / "extract")
        self.assertFalse((self.root / "extract" / "stops.txt").exists())
        self.assertFalse((self.root / "escape.txt").exists())

    def test_zip_rejects_windows_absolute_and_size_limit(self):
        for filename in ("C:\\escape.txt", "/escape.txt", "..\\escape.txt"):
            path = self.root / "evil.zip"
            with zipfile.ZipFile(path, "w") as zipped:
                zipped.writestr(filename, "bad")
            with self.assertRaises(ValueError):
                extract_gtfs(path, self.root / "extract")
        with self.assertRaises(ValueError):
            extract_gtfs(self.archive(), self.root / "extract", max_uncompressed=2)

    def test_corrupted_zip_fails(self):
        path = self.root / "broken.zip"
        path.write_bytes(b"not a zip")
        with self.assertRaises(zipfile.BadZipFile):
            extract_gtfs(path, self.root / "extract")

    def test_corrupted_zip_crc_fails(self):
        path = self.archive()
        content = path.read_bytes()
        self.assertIn(b"001,Stop", content)
        path.write_bytes(content.replace(b"001,Stop", b"001,Xtop", 1))
        with self.assertRaises(zipfile.BadZipFile):
            extract_gtfs(path, self.root / "extract")

    def test_gtfs_missing_or_malformed_columns(self):
        for body in ("wrong_id\n001\n", "stop_id,stop_name\n001\n", "stop_id,stop_id\n001,002\n"):
            with self.subTest(body=body):
                files = extract_gtfs(self.archive({"stops.txt": body}), self.root / uid(body))
                with self.assertRaises(ValueError):
                    transform_gtfs(files, self.root / "csv", self.root / "norm", context())

    def test_invalid_coordinates_retained_in_source_and_reported(self):
        files = extract_gtfs(
            self.archive({"stops.txt": "stop_id,stop_lat,stop_lon\n001,95,55\n"}),
            self.root / "extracted",
        )
        ctx = context()
        transform_gtfs(files, self.root / "csv", self.root / "norm", ctx)
        self.assertEqual(next(read_csv(self.root / "csv" / "stops.csv"))["stop_lat"], "95")
        self.assertEqual(next(read_csv(self.root / "norm" / "mobility_stations.csv"))["latitude"], "")
        self.assertTrue(ctx.issues)

    def test_gbfs_language_wrapped_v1_v2_and_flat_v3(self):
        links = [{"name": "station_information", "url": "https://example.org/stations"}]
        for version in ("1.0", "1.1", "2.3"):
            self.assertEqual(feed_links({"version": version, "data": {"fr": {"feeds": links}}}), links)
        self.assertEqual(feed_links({"version": "3.0", "data": {"feeds": links}}), links)
        self.assertEqual(feed_links({"data": {"en": {"feeds": links}}}), links)

    def test_manifest_selects_latest_supported_version(self):
        document = {"data": {"datasets": [{
            "system_id": "a", "versions": [
                {"version": "2.3", "url": "https://example.org/v2"},
                {"version": "3.0", "url": "https://example.org/v3"},
            ],
        }]}}
        self.assertEqual(list(manifest_links(document)), [("a", "https://example.org/v3")])

    def systems(self, version="3.0", citiz=True):
        localized_name = [{"text": "Station FR", "language": "fr"}, {"text": "Station EN", "language": "en"}]
        return [{
            "system_id": "network", "url": "https://example.org/gbfs",
            "feeds": {
                "system_information": feed({
                    "system_id": "network", "name": "Network",
                    "operator": [{"text": "Citiz Operator", "language": "fr"}] if citiz else "Operator",
                }, version),
                "station_information": feed({"stations": [{
                    "station_id": "001", "name": localized_name if version == "3.0" else "Station FR",
                    "lat": 45.7, "lon": 4.8, "capacity": None,
                }]}, version),
                "station_status": feed({"stations": [{
                    "station_id": "001",
                    ("num_vehicles_available" if version == "3.0" else "num_bikes_available"): 0,
                    "num_docks_available": 3, "last_reported": 1792486800,
                }]}, version),
                ("vehicle_status" if version == "3.0" else "free_bike_status"): feed({
                    ("vehicles" if version == "3.0" else "bikes"): [{
                        ("vehicle_id" if version == "3.0" else "bike_id"): "001",
                        "lat": -21, "lon": 55.5, "is_disabled": False,
                    }],
                }, version),
            },
        }]

    def test_all_gbfs_versions_nulls_zero_and_vehicle_separation(self):
        for version in ("1.0", "2.3", "3.0"):
            with self.subTest(version=version):
                _, counts, evidence, _ = transform_gbfs(
                    self.systems(version), self.root / "csv", self.root / "norm", context()
                )
                self.assertEqual(counts["mobility_stations"], 1)
                self.assertEqual(counts["mobility_vehicles"], 1)
                stop = next(read_csv(self.root / "norm" / "mobility_stations.csv"))
                vehicle = next(read_csv(self.root / "norm" / "mobility_vehicles.csv"))
                status = next(read_csv(self.root / "norm" / "mobility_station_status.csv"))
                self.assertEqual(stop["station_name"], "Station FR")
                self.assertEqual(stop["capacity"], "")
                self.assertEqual(stop["is_citiz"], "1")
                self.assertEqual(status["vehicles_available"], "0")
                self.assertEqual(status["station_uid"], stop["station_uid"])
                self.assertNotEqual(stop["station_uid"], vehicle["vehicle_uid"])
                self.assertEqual(vehicle["station_uid"], "")
                self.assertEqual(vehicle["is_disabled"], "0")
                self.assertTrue(evidence[0]["is_citiz"])

    def test_bbox_preserves_all_source_rows_but_filters_normalized(self):
        ctx = context(bbox=(4, 45, 5, 46))
        _, counts, _, _ = transform_gbfs(
            self.systems(), self.root / "csv", self.root / "norm", ctx
        )
        self.assertEqual(counts["mobility_stations"], 1)
        self.assertEqual(counts["mobility_vehicles"], 0)
        files = list((self.root / "csv").rglob("*vehicle_status*csv"))
        self.assertTrue(files)
        self.assertTrue(any("55.5" in path.read_text(encoding="utf-8") for path in files))

    def test_citiz_title_alone_is_not_confirmation(self):
        ctx = context()
        ctx.dataset["title"] = "Citiz candidate"
        _, counts, evidence, _ = transform_gbfs(
            self.systems(citiz=False), self.root / "csv", self.root / "norm", ctx, citiz_only=True
        )
        self.assertEqual(counts["mobility_stations"], 0)
        self.assertFalse(evidence[0]["is_citiz"])

    def test_station_ids_are_namespaced_per_manifest_system(self):
        systems = self.systems()
        other = copy.deepcopy(systems[0])
        other["system_id"] = "other_network"
        other["feeds"]["system_information"][0]["data"]["system_id"] = "other_network"
        transform_gbfs(systems + [other], self.root / "csv", self.root / "norm", context())
        stations = list(read_csv(self.root / "norm" / "mobility_stations.csv"))
        self.assertEqual(len(stations), 2)
        self.assertNotEqual(stations[0]["station_uid"], stations[1]["station_uid"])
        self.assertEqual(stations[0]["source_station_id"], stations[1]["source_station_id"])

    def test_missing_optional_feeds_and_status_fields(self):
        systems = self.systems()
        systems[0]["feeds"] = {"station_status": feed({"stations": [{"station_id": "missing"}]})}
        ctx = context()
        transform_gbfs(systems, self.root / "csv", self.root / "norm", ctx)
        row = next(read_csv(self.root / "norm" / "mobility_station_status.csv"))
        self.assertEqual(row["vehicles_available"], "")
        self.assertEqual(row["status_timestamp"], "")
        self.assertTrue(ctx.issues)

    def test_relational_json_keeps_fields_and_parent_keys(self):
        document = {"data": {"stations": [{
            "station_id": "001", "names": [{"text": "Name", "language": "fr"}],
            "nested": {"other": [1, 2]},
        }]}}
        counts = relational_tables(document, self.root, "station_information", {"source_dataset_id": "ds"})
        self.assertGreater(len(counts), 3)
        all_rows = [row for path in self.root.glob("*.csv") for row in read_csv(path)]
        station = next(row for row in all_rows if row.get("station_id") == "001")
        name = next(row for row in all_rows if row.get("text") == "Name")
        self.assertEqual(name["_etl_parent_uid"], station["_etl_row_uid"])
        self.assertEqual(json.loads(station["names"])[0]["language"], "fr")

    def test_csv_escaping_utf8_and_nulls(self):
        write_csv(self.root / "a.csv", [{"id": "001", "text": "Name,\n\"quoted\"", "count": None}])
        row = next(read_csv(self.root / "a.csv"))
        self.assertEqual(row, {"id": "001", "text": "Name,\n\"quoted\"", "count": ""})

    def test_coordinate_ranges_and_timestamp(self):
        self.assertEqual(coordinates(-21, 55), (-21, 55))
        for lat, lon in ((91, 1), (1, 181), ("nan", 1), (1, "inf")):
            with self.assertRaises(ValueError):
                coordinates(lat, lon)
        self.assertTrue(timestamp("2026-01-01T12:00:00+02:00").startswith("2026-01-01T10:00:00"))
        self.assertIsNone(timestamp(None))
        self.assertEqual(
            canonical_url("HTTPS://EXAMPLE.ORG/a?token=1#fragment"), "https://example.org/a?token=1"
        )
