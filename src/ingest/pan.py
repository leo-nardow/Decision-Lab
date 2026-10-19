"""Accès à l'API de transport.data.gouv.fr (point d'accès national)."""
from __future__ import annotations

import logging
from pathlib import Path

import requests

log = logging.getLogger(__name__)

TIMEOUT = 60
HEADERS = {"User-Agent": "hackathon-mobility/0.1 (EPITECH)"}


def _get_json(url: str):
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def list_datasets(api_base: str, dataset_type: str | None = None) -> list[dict]:
    """Liste les datasets du PAN. L'API renvoie une liste de datasets avec leurs `resources`."""
    data = _get_json(f"{api_base}/datasets")
    if isinstance(data, dict):  # robustesse si l'enveloppe change
        data = data.get("datasets", data.get("data", []))
    if dataset_type:
        data = [d for d in data if d.get("type") == dataset_type]
    return data


def get_dataset(api_base: str, slug: str) -> dict:
    return _get_json(f"{api_base}/datasets/{slug}")


def matches(title: str, keywords: list[str]) -> bool:
    t = (title or "").lower()
    return any(k.lower() in t for k in keywords)


def select_datasets(
    api_base: str, dataset_type: str, keywords: list[str], slugs: list[str]
) -> list[dict]:
    """Datasets forcés par slug + datasets du type donné dont le titre contient un mot-clé."""
    selected: dict[str, dict] = {}
    for slug in slugs:
        try:
            d = get_dataset(api_base, slug)
            selected[d.get("slug", slug)] = d
        except requests.RequestException as e:
            log.warning("Dataset %s introuvable: %s", slug, e)
    try:
        for d in list_datasets(api_base, dataset_type):
            if matches(d.get("title", ""), keywords):
                selected.setdefault(d.get("slug", d.get("id", d.get("title"))), d)
    except requests.RequestException as e:
        log.warning("Liste des datasets indisponible (%s) : seuls les slugs forcés sont utilisés.", e)
    return list(selected.values())


def download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, headers=HEADERS, timeout=TIMEOUT, stream=True) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
    return dest
