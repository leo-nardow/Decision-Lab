import argparse
import importlib.util
import json
import logging
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from src.api.transport_api import citiz_evidence, confirmed_citiz, deduplicate, discover
from src.extractors.gbfs_extractor import extract_gbfs
from src.extractors.gtfs_extractor import extract_gtfs
from src.transformers.common import Context
from src.transformers.gbfs_transformer import transform_gbfs
from src.transformers.gtfs_transformer import transform_gtfs
from src.utils.downloader import Downloader, file_hash
from src.utils.storage import TABLES, now, read_csv, resource_identifier, uid, write_csv, write_json

LOG = logging.getLogger("mobility_etl")
REPORT_FIELDS = [
    "run_id", "source_dataset_id", "dataset_title", "source_resource_id",
    "operator_name", "format", "source_url", "download_url", "retrieved_at",
    "source_updated", "licence", "format_version", "status", "download_status",
    "source_rows", "normalized_rows", "is_citiz", "citiz_evidence", "sha256",
    "error", "warnings", "output_path",
]
ISSUE_FIELDS = ["source_dataset_id", "source_resource_id", "table", "source_id", "message"]
FEED_FIELDS = [
    "source_dataset_id", "source_resource_id", "source_system_id", "retrieved_at",
    "feed_name", "source_url", "format_version", "feed_timestamp", "ttl", "sha256",
    "download_status", "raw_path", "rows",
]


def parser():
    result = argparse.ArgumentParser(description="Ingestion locale GTFS/GBFS du PAN francais")
    result.add_argument("--mode", choices=["all", "area", "region", "limit"], default="all")
    result.add_argument("--limit", type=int, help="Nombre maximal de datasets (pas de ressources)")
    result.add_argument("--format", choices=["all", "gtfs", "gbfs"], default="all")
    result.add_argument("--citiz-only", action="store_true")
    result.add_argument("--area", help="Nom/code de territoire, priorite via covered_area; necessite --bbox")
    result.add_argument("--bbox", nargs=4, type=float, metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    result.add_argument("--dataset-id", action="append", help="Identifiant exact; option repetable")
    result.add_argument("--workers", type=int, default=2)
    result.add_argument("--timeout", type=float, default=60)
    result.add_argument("--retries", type=int, default=3)
    result.add_argument("--request-interval", type=float, default=0.3, help="Pause minimale par hote (secondes)")
    result.add_argument("--max-download-mb", type=int, default=2048)
    result.add_argument("--max-uncompressed-mb", type=int, default=10240)
    result.add_argument("--output", type=Path, default=Path("data"))
    result.add_argument("--resume-run", help="Reprendre un run avec exactement les memes filtres")
    result.add_argument("--refresh", action="store_true", help="Ignorer le cache HTTP; incompatible avec la reprise")
    result.add_argument("--parquet", action="store_true", help="Export additionnel; necessite pyarrow")
    return result


def validate_args(args, argparser):
    if args.mode not in ("all", "area", "region", "limit") or args.format not in ("all", "gtfs", "gbfs"):
        argparser.error("mode ou format inconnu")
    if args.limit is not None and args.limit < 1:
        argparser.error("--limit doit etre strictement positif")
    if args.mode == "limit" and args.limit is None:
        argparser.error("--mode limit exige --limit")
    if args.workers < 1 or args.timeout <= 0 or args.retries < 0 or args.request_interval < 0:
        argparser.error("workers/timeout > 0, retries/request-interval >= 0")
    if args.max_download_mb < 1 or args.max_uncompressed_mb < 1:
        argparser.error("Les limites de taille doivent etre positives")
    if (args.mode in ("area", "region") or args.area) and not args.bbox:
        argparser.error("Un filtre territorial exige --bbox WEST SOUTH EAST NORTH (WGS84)")
    if args.bbox:
        w, s, e, n = args.bbox
        if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
            argparser.error("--bbox invalide (west < east, south < north)")
    if args.citiz_only and args.format == "gtfs":
        argparser.error("--citiz-only concerne les ressources GBFS")
    if args.resume_run and (not re.fullmatch(r"[A-Za-z0-9_-]+", args.resume_run) or args.refresh):
        argparser.error("--resume-run invalide ou incompatible avec --refresh")
    if args.parquet and importlib.util.find_spec("pyarrow") is None:
        argparser.error("--parquet necessite pyarrow: pip install -r requirements-parquet.txt")


def selection_config(args):
    return {
        "mode": args.mode, "limit": args.limit, "format": args.format,
        "citiz_only": args.citiz_only, "bbox": args.bbox, "area": args.area,
        "dataset_ids": sorted(args.dataset_id or []),
    }


def process_resource(dataset, resource, args, downloader, run_id, run_dir):
    context = Context(dataset, resource, now(), tuple(args.bbox) if args.bbox else None)
    key = uid(context.dataset_id, context.resource_id)
    result_file = run_dir / "resources" / (key + ".json")
    if args.resume_run and result_file.exists():
        previous = json.loads(result_file.read_text(encoding="utf-8"))
        if previous["report"]["status"] in ("success", "ignored") and all(
            Path(path).is_file() and file_hash(path) == digest
            for path, digest in previous.get("output_hashes", {}).items()
        ) and previous.get("output_hashes"):
            LOG.info("Reprise de la ressource terminee: %s", context.resource_id)
            return previous
    report = {
        "run_id": run_id, "source_dataset_id": context.dataset_id,
        "dataset_title": dataset.get("title"), "source_resource_id": context.resource_id,
        "operator_name": context.operator, "format": resource["format"],
        "source_url": resource.get("original_url"), "download_url": resource.get("url"),
        "source_updated": resource.get("updated"), "licence": dataset.get("licence"),
        "status": "failed", "format_version": resource.get("schema_version"),
        "is_citiz": False,
    }
    result = {"report": report, "issues": context.issues, "feeds": [], "normalized": {}, "output_hashes": {}}
    output = (
        args.output / "processed" / resource["format"] / context.dataset_id
        / uid(context.resource_id)[:24] / run_id
    )
    normalized = output / "normalized"
    raw = args.output / "raw" / resource["format"] / context.dataset_id / uid(context.resource_id)[:24]
    try:
        raw.mkdir(parents=True, exist_ok=True)
        output.mkdir(parents=True, exist_ok=True)
        if resource.get("is_available") is False:
            LOG.warning("Ressource declaree indisponible par le catalogue: %s", context.resource_id)
            context.issue("catalogue", context.resource_id, "Indisponible selon le catalogue; tentative HTTP maintenue")
        # Prefer the official stable URL, falling back explicitly to the direct URL.
        urls = list(dict.fromkeys(url for url in (
            resource.get("url"), resource.get("original_url")
        ) if url))
        if not urls:
            raise ValueError("Aucune URL de ressource dans le catalogue")
        failures = []
        for url in urls:
            try:
                if resource["format"] == "gtfs":
                    download = downloader.download(url, refresh=args.refresh, revision=resource.get("updated"))
                    archive = raw / (download.sha256 + ".zip")
                    if not archive.exists() or file_hash(archive) != download.sha256:
                        shutil.copyfile(download.path, archive)
                    files = extract_gtfs(
                        archive, raw / download.sha256 / "extracted",
                        args.max_uncompressed_mb * 1024 * 1024,
                    )
                    context.retrieved_at = download.retrieved_at
                    counts, normalized_counts = transform_gtfs(files, output, normalized, context)
                    report.update(
                        retrieved_at=download.retrieved_at, download_status=download.status,
                        download_url=download.final_url, sha256=download.sha256,
                    )
                    break
                include_system = (
                    lambda info: confirmed_citiz(citiz_evidence(dataset, resource, info))
                ) if args.citiz_only else None
                systems, errors = extract_gbfs(
                    url, downloader, raw / run_id, include_system=include_system
                )
                counts, normalized_counts, evidence, feeds = transform_gbfs(
                    systems, output, normalized, context, args.citiz_only
                )
                result["feeds"] = feeds
                report.update(
                    retrieved_at=min((f["retrieved_at"] for f in feeds), default=None),
                    download_status=";".join(sorted({f["download_status"] for f in feeds})),
                    format_version=";".join(sorted({f["format_version"] for f in feeds})),
                    is_citiz=any(item["is_citiz"] for item in evidence),
                    citiz_evidence=evidence, download_url=url,
                )
                if errors:
                    report["error"] = errors
                if not systems:
                    raise ValueError("Aucun systeme GBFS exploitable")
                has_source_entities = any(
                    document["data"].get("stations") or document["data"].get("vehicles")
                    or document["data"].get("bikes")
                    for system in systems for document, _ in system["feeds"].values()
                )
                if not has_source_entities:
                    if not (args.citiz_only and not report["is_citiz"]):
                        context.issue("gbfs", None, "Aucune station/vehicule exploitable dans les flux recuperes")
                if args.citiz_only and any(
                    "system_information" not in system["feeds"] for system in systems
                ) and not report["is_citiz"]:
                    context.issue("gbfs", None, "Identification Citiz impossible: system_information absent")
                break
            except Exception as exc:
                # Resource boundary: every failure is persisted and logged, never hidden.
                LOG.exception("Echec pour l'URL %s", url)
                failures.append({"url": url, "error": f"{type(exc).__name__}: {exc}"})
        else:
            raise RuntimeError(json.dumps(failures, ensure_ascii=False))
        if failures:
            context.issue("download", context.resource_id, json.dumps(failures, ensure_ascii=False))
        report["status"] = "partial" if report.get("error") or context.issues else "success"
        if args.citiz_only and not report["is_citiz"] and report["status"] == "success":
            report["status"] = "ignored"
        report["source_rows"] = counts
        report["normalized_rows"] = normalized_counts
        report["output_path"] = str(output.resolve())
        result["normalized"] = {
            name: str((normalized / (name + ".csv")).resolve()) for name in normalized_counts
        }
        result["output_hashes"] = {
            str(path.resolve()): file_hash(path) for path in output.rglob("*.csv")
        }
    except Exception as exc:
        LOG.exception("Ressource en echec: %s", context.resource_id)
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
    report["warnings"] = len(context.issues)
    write_json(result_file, result)
    return result


def aggregate(results, output):
    paths = {}
    for name, fields in TABLES.items():
        def rows():
            for result in results:
                path = result["normalized"].get(name)
                if path and result["report"]["status"] not in ("failed", "ignored"):
                    yield from read_csv(path)

        path = output / (name + ".csv")
        write_csv(path, rows(), fields)
        paths[name] = path
    return paths


def export_parquet(paths):
    import pyarrow as pa
    import pyarrow.csv as pacsv
    import pyarrow.parquet as pq

    numeric = {
        "latitude": pa.float64(), "longitude": pa.float64(), "capacity": pa.int64(),
        "vehicles_available": pa.int64(), "docks_available": pa.int64(),
        "is_citiz": pa.int8(), "is_reserved": pa.int8(), "is_disabled": pa.int8(),
        "is_installed": pa.int8(), "is_renting": pa.int8(), "is_returning": pa.int8(),
    }
    for name, path in paths.items():
        schema = pa.schema([(field, numeric.get(field, pa.string())) for field in TABLES[name]])
        with pacsv.open_csv(
            path, convert_options=pacsv.ConvertOptions(
                column_types=schema, strings_can_be_null=True, null_values=[""]
            )
        ) as reader, pq.ParquetWriter(path.with_suffix(".parquet"), schema) as writer:
            for batch in reader:
                writer.write_batch(batch)


class _PythonArguments:
    @staticmethod
    def error(message):
        raise ValueError(message)


def run_pipeline(**options):
    """Run the existing ETL with CLI option names and return its persisted summary.

    Example: run_pipeline(format="gtfs", limit=1, output=Path("data")).
    Invalid options raise TypeError/ValueError; resource failures remain in the
    summary and reports (exit_code=2), while global failures raise an exception.
    """
    args = parser().parse_args([])
    unknown = set(options) - set(vars(args))
    if unknown:
        raise TypeError(f"Options inconnues: {sorted(unknown)}")
    for name, value in options.items():
        setattr(args, name, value)
    if args.bbox is not None:
        args.bbox = list(args.bbox)
    validate_args(args, _PythonArguments)
    return _run_pipeline(args, _PythonArguments)


def _run_pipeline(args, argparser):
    args.output = Path(args.output).resolve()
    run_id = args.resume_run or now().replace("-", "").replace(":", "").replace(".", "").replace("+", "_")
    run_dir = args.output / "metadata" / "runs" / run_id
    if args.resume_run and not (run_dir / "config.json").exists():
        argparser.error("Run de reprise introuvable")
    run_dir.mkdir(parents=True, exist_ok=True)
    config = selection_config(args)
    config_path = run_dir / "config.json"
    if args.resume_run and json.loads(config_path.read_text(encoding="utf-8")) != config:
        argparser.error("La reprise exige les memes filtres que le run initial")
    write_json(config_path, config)
    file_handler = logging.FileHandler(run_dir / "ingestion.log", encoding="utf-8")
    root_logger = logging.getLogger()
    previous_level = root_logger.level
    handlers = [file_handler]
    if not root_logger.handlers:
        handlers.append(logging.StreamHandler())
    for handler in handlers:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)
    LOG.info("Run %s; sorties %s", run_id, args.output)
    downloader = Downloader(
        args.output, run_id, args.timeout, args.retries, args.request_interval,
        args.max_download_mb * 1024 * 1024,
    )
    try:
        formats = {"gbfs"} if args.citiz_only else (
            {"gtfs", "gbfs"} if args.format == "all" else {args.format}
        )
        datasets = discover(downloader, run_dir, formats)
        if args.dataset_id:
            wanted = set(args.dataset_id)
            found = {str(d["id"]) for d, _ in datasets}
            if wanted - found:
                raise ValueError(f"Datasets absents ou sans format demande: {sorted(wanted - found)}")
            datasets = [(d, r) for d, r in datasets if str(d["id"]) in wanted]
        if args.area:
            # Metadata is a hint, never proof that a large/national feed has no local stops.
            hint = args.area.casefold()
            datasets.sort(key=lambda pair: hint not in json.dumps(
                pair[0].get("covered_area") or [], ensure_ascii=False
            ).casefold())
        if args.citiz_only:
            datasets.sort(key=lambda pair: not bool(citiz_evidence(pair[0])))
            LOG.info("Citiz: inspection des system_information; candidats catalogue prioritaires")
        if args.limit:
            datasets = datasets[:args.limit]
        dataset_count = len(datasets)
        datasets, aliases = deduplicate(datasets)
        selected = {(str(d["id"]), resource_identifier(r)) for d, rs in datasets for r in rs}
        write_csv(
            run_dir / "resource_aliases.csv", aliases,
            ["source_dataset_id", "source_resource_id", "canonical_dataset_id", "canonical_resource_id"],
        )
        write_json(run_dir / "selection.json", [d for d, _ in datasets])
        LOG.info("%s datasets, %s ressources uniques", dataset_count, len(selected))
        results = []
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = [
                executor.submit(process_resource, dataset, resource, args, downloader, run_id, run_dir)
                for dataset, resources in datasets for resource in resources
            ]
            for future in as_completed(futures):
                results.append(future.result())
                write_csv(run_dir / "ingestion_report.csv", [r["report"] for r in results], REPORT_FIELDS)
        results.sort(key=lambda r: (r["report"]["source_dataset_id"], r["report"]["source_resource_id"]))
        alias_reports = [{
            "run_id": run_id, "source_dataset_id": row["source_dataset_id"],
            "source_resource_id": row["source_resource_id"], "status": "duplicate",
            "error": f"Ressource canonique: {row['canonical_dataset_id']}/{row['canonical_resource_id']}",
        } for row in aliases]
        write_csv(
            run_dir / "ingestion_report.csv", [r["report"] for r in results] + alias_reports, REPORT_FIELDS
        )
        write_csv(run_dir / "data_quality.csv", [issue for r in results for issue in r["issues"]], ISSUE_FIELDS)
        write_csv(run_dir / "gbfs_feeds.csv", [feed for r in results for feed in r["feeds"]], FEED_FIELDS)
        paths = aggregate(results, args.output / "processed" / "normalized" / run_id)
        if args.parquet:
            export_parquet(paths)
        summary = {
            "run_id": run_id, "finished_at": now(), "datasets": dataset_count,
            "resources": len(results), "duplicates": len(aliases),
            "statuses": {status: sum(r["report"]["status"] == status for r in results)
                         for status in ("success", "partial", "failed", "ignored")},
            "normalized_directory": str(next(iter(paths.values())).parent),
            "report": str(run_dir / "ingestion_report.csv"),
            "gbfs_feeds": str(run_dir / "gbfs_feeds.csv"),
        }
        summary["exit_code"] = 2 if (
            not results or summary["statuses"]["failed"] or summary["statuses"]["partial"]
        ) else 0
        write_json(run_dir / "summary.json", summary)
        write_json(args.output / "metadata" / "latest_run.json", summary)
        shutil.copyfile(run_dir / "ingestion_report.csv", args.output / "metadata" / "ingestion_report.csv")
        LOG.info("Termine: %s", json.dumps(summary, ensure_ascii=False))
        if not results:
            LOG.error("Aucune ressource selectionnee")
        return summary
    except Exception:
        LOG.exception("Pipeline interrompu; consulter %s", run_dir / "ingestion.log")
        raise
    finally:
        for handler in handlers:
            root_logger.removeHandler(handler)
            handler.close()
        root_logger.setLevel(previous_level)


def main(argv=None):
    argparser = parser()
    args = argparser.parse_args(argv)
    validate_args(args, argparser)
    try:
        return _run_pipeline(args, argparser)["exit_code"]
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(main())
