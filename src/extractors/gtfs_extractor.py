import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath


def extract_gtfs(archive, destination, max_uncompressed=10_737_418_240):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zipped:
        entries = zipped.infolist()
        if len(entries) > 10000:
            raise ValueError("Archive avec plus de 10000 entrees")
        if sum(entry.file_size for entry in entries) > max_uncompressed:
            raise ValueError("Archive trop volumineuse apres decompression")
        seen = set()
        for entry in entries:
            name = entry.filename.replace("\\", "/")
            parts = PurePosixPath(name)
            if (
                parts.is_absolute() or ".." in parts.parts
                or any(":" in part for part in parts.parts)
                or stat.S_ISLNK(entry.external_attr >> 16)
            ):
                raise ValueError(f"Chemin ZIP dangereux: {name}")
            target = destination.joinpath(*parts.parts)
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError(f"Chemin ZIP hors repertoire: {name}")
            if str(target).casefold() in seen:
                raise ValueError(f"Entree ZIP dupliquee: {name}")
            seen.add(str(target).casefold())
        for entry in entries:
            target = destination.joinpath(*PurePosixPath(entry.filename.replace("\\", "/")).parts)
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zipped.open(entry) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
    files = {}
    for path in destination.rglob("*.txt"):
        name = path.stem.lower()
        if name in files:
            raise ValueError(f"Plusieurs tables GTFS nommees {name}")
        files[name] = path
    if not files:
        raise ValueError("Archive sans table GTFS .txt")
    return files
