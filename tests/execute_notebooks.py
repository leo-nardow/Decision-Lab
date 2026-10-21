"""Execute real Jupyter kernels; network ingestion is explicitly opt-in."""

import argparse
from pathlib import Path

import nbformat
from nbclient import NotebookClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-samples", action="store_true")
    parser.add_argument("--kernel", default="mobility-etl")
    parser.add_argument("--notebooks", nargs="+", help="Noms des notebooks a executer (tous par defaut)")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    available = {path.name for path in (root / "notebooks").glob("*.ipynb")}
    if args.notebooks and set(args.notebooks) - available:
        parser.error("Notebooks inconnus : " + ", ".join(sorted(set(args.notebooks) - available)))
    import sys

    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from src.utils.storage import now

    run_id = now().replace(":", "").replace(".", "").replace("+", "_")
    output = root / "data" / "metadata" / "notebooks" / "executed" / run_id
    output.mkdir(parents=True, exist_ok=True)
    samples = {
        "02_gtfs_ingestion.ipynb": "6703a201386f775e01f4269b",
        "03_gbfs_ingestion.ipynb": "678f5e10a7133882a3499576",
    }
    for path in sorted((root / "notebooks").glob("*.ipynb")):
        if args.notebooks and path.name not in args.notebooks:
            continue
        notebook = nbformat.read(path, as_version=4)
        nbformat.validate(notebook)
        parameters = next(cell for cell in notebook.cells if cell.id == "parameters")
        if path.name == "01_discovery.ipynb":
            parameters.source += f"\nONLINE = {args.download_samples!r}\n"
        if path.name in samples:
            parameters.source += (
                f"\nDOWNLOAD_ENABLED = {args.download_samples!r}\n"
                f"DATASET_IDS = {[samples[path.name]]!r}\n"
                "LIMIT = 1\nWORKERS = 1\nRESUME_RUN = None\n"
            )
        client = NotebookClient(
            notebook, kernel_name=args.kernel, timeout=600, allow_errors=False,
            resources={"metadata": {"path": str(root / "notebooks")}},
        )
        print(f"Execution: {path.name}", flush=True)
        try:
            client.execute()
        finally:
            nbformat.write(notebook, output / path.name)
        print(f"OK: {path.name}", flush=True)
    print(f"Notebooks executes: {output}", flush=True)


if __name__ == "__main__":
    main()
