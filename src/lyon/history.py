"""Content-addressed preservation before replacing a derived output."""

import shutil
from pathlib import Path

from src.utils.downloader import file_hash


def archive_file(path, history):
    path = Path(path)
    if path.is_file():
        destination = Path(history) / file_hash(path) / path.name
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
        return destination
    return None


def archive_directory(folder, history):
    for path in Path(folder).glob("*"):
        if path.is_file():
            archive_file(path, history)
