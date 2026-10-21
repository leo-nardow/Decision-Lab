import json
import logging
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from src.api.transport_api import deduplicate, discover
from src.extractors.gbfs_extractor import extract_gbfs
from src.main import main, run_pipeline
from src.utils.downloader import Downloader
from src.utils.storage import read_csv
from tests import test_transformations as fixtures


class Handler(BaseHTTPRequestHandler):
    hits = {}
    bodies = {}

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.hits[self.path] = self.hits.get(self.path, 0) + 1
        if self.path == "/retry" and self.hits[self.path] == 1:
            self.send_response(503)
            self.end_headers()
            return
        if self.path == "/missing":
            self.send_response(404)
            self.end_headers()
            return
        if self.headers.get("If-None-Match") == '"version1"':
            self.send_response(304)
            self.end_headers()
            return
        body = self.bodies.get(self.path, b"hello")
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", '"version1"')
        self.end_headers()
        self.wfile.write(body)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        Handler.hits = {}
        Handler.bodies = {}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def downloader(self, run="run"):
        return Downloader(self.root, run, timeout=2, retries=1, interval=0)

    def test_stream_cache_conditional_and_corruption(self):
        first = self.downloader().download(self.url + "/static")
        self.assertEqual(Path(first.path).read_bytes(), b"hello")
        second = self.downloader("next").download(self.url + "/static")
        self.assertEqual(second.status, "cached")
        self.assertEqual(first.retrieved_at, second.retrieved_at)
        Path(second.path).write_bytes(b"corruption")
        third = self.downloader("third").download(self.url + "/static")
        self.assertEqual(third.status, "downloaded")
        self.assertEqual(Path(third.path).read_bytes(), b"hello")

    def test_same_url_downloaded_once_concurrently(self):
        downloader = self.downloader()
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: downloader.download(self.url + "/once"), range(4)))
        self.assertEqual(Handler.hits["/once"], 1)
        self.assertEqual(len({result.sha256 for result in results}), 1)

    def test_invalid_cache_metadata_is_recovered_explicitly(self):
        first = self.downloader().download(self.url + "/static")
        Path(first.path).with_suffix(".json").write_text("{broken", encoding="utf-8")
        result = self.downloader("next").download(self.url + "/static")
        self.assertEqual(result.status, "downloaded")
        self.assertEqual(Path(result.path).read_bytes(), b"hello")

    def test_snapshot_resume_and_new_run_refresh(self):
        first = self.downloader().download(self.url + "/dynamic", snapshot=True)
        resumed = self.downloader().download(self.url + "/dynamic", snapshot=True)
        self.assertEqual(resumed.status, "cached")
        self.assertEqual(Handler.hits["/dynamic"], 1)
        other = self.downloader("other").download(self.url + "/dynamic", snapshot=True)
        self.assertNotEqual(first.path, other.path)
        self.assertEqual(Handler.hits["/dynamic"], 2)

    def test_retry_size_limit_and_http_failure(self):
        self.downloader().download(self.url + "/retry")
        self.assertEqual(Handler.hits["/retry"], 2)
        with self.assertRaises(ValueError):
            self.downloader().download(self.url + "/large", max_bytes=2)
        with self.assertRaises(OSError):
            self.downloader().download(self.url + "/missing")
        self.assertFalse(list(self.root.rglob("*.part")))

    def test_catalogue_deduplicates_ids_urls_and_community_resources(self):
        resource = {"id": 1, "datagouv_id": "r", "format": "GTFS", "url": self.url + "/feed"}
        catalogue = [
            {"id": "ds1", "resources": [resource], "community_resources": [resource]},
            {"id": "ds2", "resources": [
                {**resource, "id": 2, "datagouv_id": "r2", "url": self.url + "/feed#fragment"},
                {"id": 3, "format": "gtfs-rt", "url": self.url + "/not-static"},
            ]},
            {"id": "ds3", "resources": [{"id": 4, "format": "gbfs", "url": self.url + "/gbfs"}]},
        ]
        with patch.object(Downloader, "json", side_effect=[({}, None), (catalogue, None)]):
            discovered = discover(self.downloader(), self.root, {"gtfs", "gbfs"})
        selected, aliases = deduplicate(discovered)
        self.assertEqual(len(selected), 2)
        self.assertEqual(len(aliases), 2)
        self.assertEqual(aliases[-1]["canonical_dataset_id"], "ds1")
        # Selecting only an alias dataset must not silently remove its resource.
        selected_alias, _ = deduplicate([discovered[1]])
        self.assertEqual(selected_alias[0][0]["id"], "ds2")
        self.assertEqual(selected_alias[0][1][0]["datagouv_id"], "r2")

    def test_gbfs_discovery_missing_feed_report_and_no_duplicate_get(self):
        def body(path, data):
            Handler.bodies[path] = json.dumps({
                "version": "3.0", "last_updated": "2026-10-20T00:00:00Z", "data": data
            }).encode()

        body("/gbfs", {"feeds": [
            {"name": "gbfs", "url": self.url + "/gbfs"},
            {"name": "system_information", "url": self.url + "/info"},
            {"name": "station_information", "url": self.url + "/missing"},
        ]})
        body("/info", {"system_id": "network"})
        systems, errors = extract_gbfs(self.url + "/gbfs", self.downloader(), self.root / "raw")
        self.assertEqual(len(systems), 1)
        self.assertEqual(systems[0]["system_id"], "network")
        self.assertEqual(errors[0]["feed"], "station_information")
        self.assertEqual(Handler.hits["/gbfs"], 1)

    def test_transitive_resource_aliases_are_all_deduplicated(self):
        dataset = {"id": "ds"}
        resources = [
            {"id": 1, "format": "gtfs", "url": self.url + "/a"},
            {"id": 2, "format": "gtfs", "url": self.url + "/b"},
            {"id": 1, "format": "gtfs", "url": self.url + "/b"},
        ]
        selected, aliases = deduplicate([(dataset, resources)])
        self.assertEqual(len(selected[0][1]), 1)
        self.assertEqual(len(aliases), 2)
        self.assertEqual({row["canonical_resource_id"] for row in aliases}, {"1"})
    def test_citiz_probe_does_not_download_unrelated_station_feeds(self):
        Handler.bodies["/gbfs"] = json.dumps({"version": "2.3", "data": {"fr": {"feeds": [
            {"name": "station_information", "url": self.url + "/stations"},
            {"name": "system_information", "url": self.url + "/info"},
        ]}}}).encode()
        Handler.bodies["/info"] = json.dumps({
            "version": "2.3", "data": {"system_id": "not_citiz", "operator": "Other operator"}
        }).encode()
        systems, errors = extract_gbfs(
            self.url + "/gbfs", self.downloader(), self.root / "raw",
            include_system=lambda info: info.get("operator") == "Citiz",
        )
        self.assertEqual(errors, [])
        self.assertEqual(len(systems), 1)
        self.assertNotIn("/stations", Handler.hits)

    def test_manifest_traversal_keeps_systems_and_deduplicates_discovery(self):
        Handler.bodies["/manifest"] = json.dumps({"version": "3.0", "data": {"datasets": [
            {"system_id": "a", "versions": [{"version": "3.0", "url": self.url + "/a"}]},
            {"system_id": "a", "versions": [{"version": "3.0", "url": self.url + "/a"}]},
            {"system_id": "b", "versions": [{"version": "3.0", "url": self.url + "/b"}]},
        ]}}).encode()
        for name in ("a", "b"):
            Handler.bodies["/" + name] = json.dumps({"version": "3.0", "data": {"feeds": [
                {"name": "system_information", "url": self.url + "/info_" + name}
            ]}}).encode()
            Handler.bodies["/info_" + name] = json.dumps({
                "version": "3.0", "data": {"system_id": name}
            }).encode()
        systems, errors = extract_gbfs(self.url + "/manifest", self.downloader(), self.root / "raw")
        self.assertEqual({system["system_id"] for system in systems}, {"a", "b"})
        self.assertEqual(errors, [])
        self.assertEqual(Handler.hits["/a"], 1)

    def test_end_to_end_cli_isolates_bad_resource_and_resume(self):
        fixture = fixtures.TransformTests()
        fixture.root = self.root
        archive = fixture.archive()
        Handler.bodies["/gtfs"] = archive.read_bytes()
        dataset = {"id": "ds", "title": "Fixture", "resources": []}
        resources = [
            {"id": "ok", "format": "gtfs", "url": self.url + "/gtfs"},
            {"id": "bad", "format": "gtfs", "url": self.url + "/missing"},
        ]
        output = self.root / "output"
        args = ["--mode", "all", "--format", "gtfs", "--output", str(output),
                "--workers", "1", "--retries", "0", "--request-interval", "0"]
        with patch("src.main.discover", return_value=[(dataset, resources)]):
            self.assertEqual(main(args), 2)
        latest = json.loads((output / "metadata" / "latest_run.json").read_text(encoding="utf-8"))
        report = list(read_csv(output / "metadata" / "ingestion_report.csv"))
        self.assertEqual({row["status"] for row in report}, {"success", "failed"})
        self.assertEqual(len(list(read_csv(Path(latest["normalized_directory"]) / "mobility_stations.csv"))), 1)
        hits = Handler.hits["/gtfs"]
        with patch("src.main.discover", return_value=[(dataset, resources)]):
            self.assertEqual(main(args + ["--resume-run", latest["run_id"]]), 2)
        self.assertEqual(Handler.hits["/gtfs"], hits)

    def test_invalid_cli_fails_explicitly(self):
        for args in (
            ["--mode", "area"], ["--mode", "limit"],
            ["--limit", "0"], ["--workers", "0"], ["--bbox", "8", "48", "1", "49"],
            ["--citiz-only", "--format", "gtfs"], ["--resume-run", "..\\escape"],
        ):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                main(args)

    def test_python_api_returns_summary_ignores_kernel_args_and_preserves_logging(self):
        fixture = fixtures.TransformTests()
        fixture.root = self.root
        Handler.bodies["/gtfs"] = fixture.archive().read_bytes()
        dataset = {"id": "ds", "title": "Notebook fixture"}
        resources = [{"id": "ok", "format": "gtfs", "url": self.url + "/gtfs"}]
        root_logger = logging.getLogger()
        previous_handlers = list(root_logger.handlers)
        previous_level = root_logger.level
        sentinel = logging.NullHandler()
        root_logger.addHandler(sentinel)
        try:
            with patch("src.main.discover", return_value=[(dataset, resources)]), patch.object(
                sys, "argv", ["ipykernel_launcher", "-f", "kernel-connection.json"]
            ):
                summary = run_pipeline(
                    output=self.root / "api-output", format="gtfs", limit=1,
                    workers=1, request_interval=0, retries=0,
                )
            self.assertEqual(summary["exit_code"], 0)
            self.assertEqual(summary["statuses"]["success"], 1)
            self.assertTrue(Path(summary["normalized_directory"]).is_dir())
            self.assertEqual(root_logger.handlers, previous_handlers + [sentinel])
            self.assertEqual(root_logger.level, previous_level)
            self.assertFalse(sentinel._closed)
        finally:
            root_logger.removeHandler(sentinel)
            sentinel.close()

    def test_python_api_invalid_options_and_global_error_are_explicit(self):
        with self.assertRaises(TypeError):
            run_pipeline(unknown_option=True)
        with self.assertRaises(ValueError):
            run_pipeline(format="unknown")
        with patch("src.main.discover", side_effect=RuntimeError("fixture network failure")):
            with self.assertRaisesRegex(RuntimeError, "fixture network failure"):
                run_pipeline(output=self.root / "api-output")
            self.assertEqual(main(["--output", str(self.root / "cli-output")]), 1)
