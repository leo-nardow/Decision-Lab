import logging
from urllib.parse import urljoin

from src.utils.storage import canonical_url, uid, write_json

LOG = logging.getLogger(__name__)


def feed_links(document, language="fr"):
    data = document.get("data", {})
    if not isinstance(data, dict):
        raise ValueError("GBFS data doit etre un objet")
    if "feeds" in data:
        return data["feeds"]
    languages = {key: value for key, value in data.items() if isinstance(value, dict) and "feeds" in value}
    if not languages:
        return []
    selected = language if language in languages else sorted(languages)[0]
    return languages[selected]["feeds"]


def manifest_links(document):
    datasets = document.get("data", {}).get("datasets", [])
    for dataset in datasets:
        versions = dataset.get("versions") or []
        supported = [v for v in versions if str(v.get("version", "")).split(".")[0] in ("1", "2", "3")]
        if not supported:
            raise ValueError(f"Manifeste sans version GBFS supportee: {dataset.get('system_id')}")
        version = max(supported, key=lambda v: tuple(int(p) for p in v["version"].split(".")))
        yield dataset.get("system_id"), version["url"]


def extract_gbfs(url, downloader, raw_dir, language="fr", include_system=None):
    systems = []
    errors = []
    fetched = {}
    visited = set()

    def fetch(target, name):
        target = canonical_url(target)
        if target not in fetched:
            document, download = downloader.json(target)
            if not isinstance(document, dict) or not isinstance(document.get("data"), dict):
                raise ValueError(f"Enveloppe GBFS invalide: {target}")
            major = str(document.get("version", "1.0")).split(".")[0]
            if major not in ("1", "2", "3"):
                raise ValueError(f"Version GBFS non supportee: {document.get('version')}")
            fetched[target] = (document, download)
            write_json(raw_dir / (uid(target) + ".json"), document)
        return fetched[target]

    def visit(target, system_hint=None):
        target = canonical_url(target)
        if target in visited:
            return
        visited.add(target)
        document, download = fetch(target, "gbfs")
        if "datasets" in document["data"]:
            for hint, child in manifest_links(document):
                try:
                    visit(urljoin(download.final_url, child), hint)
                except (ValueError, OSError, RuntimeError) as exc:
                    LOG.exception("Systeme du manifeste en echec: %s", child)
                    errors.append({"url": child, "error": str(exc)})
            return
        links = feed_links(document, language)
        if not links:
            raise ValueError("Ressource GBFS sans decouverte de flux (gbfs.json ou manifeste attendu)")
        feeds = {"gbfs": (document, download)}
        info_link = next((link for link in links if link.get("name") == "system_information"), None)
        if info_link and info_link.get("url"):
            child = urljoin(download.final_url, info_link["url"])
            try:
                feeds["system_information"] = fetch(child, "system_information")
            except (ValueError, OSError, RuntimeError) as exc:
                LOG.exception("Informations systeme GBFS en echec: %s", child)
                errors.append({"url": child, "feed": "system_information", "error": str(exc)})
        info = feeds.get("system_information", ({"data": {}}, None))[0]["data"]
        if include_system is not None and not include_system(info):
            systems.append({
                "system_id": info.get("system_id") or system_hint or canonical_url(download.final_url),
                "feeds": feeds, "url": target,
            })
            return
        for link in links:
            name = link.get("name")
            if name in ("gbfs", "system_information"):
                continue
            if not name or not link.get("url"):
                errors.append({"url": target, "error": f"Annonce de flux invalide: {link!r}"})
                continue
            child = urljoin(download.final_url, link["url"])
            try:
                feeds[name] = fetch(child, name)
            except (ValueError, OSError, RuntimeError) as exc:
                LOG.exception("Flux GBFS en echec: %s", child)
                errors.append({"url": child, "feed": name, "error": str(exc)})
        systems.append({
            "system_id": info.get("system_id") or system_hint or canonical_url(download.final_url),
            "feeds": feeds, "url": target,
        })

    visit(url)
    return systems, errors
