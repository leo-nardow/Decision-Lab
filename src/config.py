"""Chargement de la configuration de zone."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | Path = "config/zone.yaml") -> dict:
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    with open(p, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    for key in ("raw", "interim", "processed"):
        d = ROOT / cfg["paths"][key]
        d.mkdir(parents=True, exist_ok=True)
        cfg["paths"][key + "_abs"] = d
    return cfg
