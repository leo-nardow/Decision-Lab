import json
import logging

from src.utils.storage import canonical_url, resource_identifier, write_json

CATALOGUE_URL = "https://transport.data.gouv.fr/api/datasets"
OPENAPI_URL = "https://transport.data.gouv.fr/api/openapi"
LOG = logging.getLogger(__name__)


def citiz_evidence(dataset, resource=None, system=None):
    evidence = {}
    for key in ("title", "publisher", "legal_owners", "tags"):
        value = dataset.get(key)
        if "citiz" in json.dumps(value, ensure_ascii=False).casefold():
            evidence["dataset." + key] = value
    if resource:
        for key in ("title", "original_url", "url"):
            value = resource.get(key)
            if "citiz" in str(value).casefold():
                evidence["resource." + key] = value
    if system:
        for key in ("system_id", "name", "operator", "url"):
            value = system.get(key)
            if "citiz" in json.dumps(value, ensure_ascii=False).casefold():
                evidence["system." + key] = value
    return evidence


def confirmed_citiz(evidence):
    return any(key not in ("dataset.title", "resource.title", "dataset.tags") for key in evidence)


def discover(downloader, metadata_dir, formats):
    spec, _ = downloader.json(OPENAPI_URL)
    write_json(metadata_dir / "openapi.json", spec)
    catalogue, _ = downloader.json(CATALOGUE_URL)
    if not isinstance(catalogue, list):
        raise ValueError("L'API /api/datasets ne renvoie plus la liste documentee")
    write_json(metadata_dir / "catalogue.json", catalogue)
    selected = []
    for dataset in catalogue:
        if not isinstance(dataset, dict) or not dataset.get("id"):
            LOG.warning("Dataset sans identifiant ignore: %r", dataset)
            continue
        resources = [
            dict(resource, format=str(resource.get("format", "")).lower().strip())
            for resource in (dataset.get("resources") or []) + (dataset.get("community_resources") or [])
            if isinstance(resource, dict) and str(resource.get("format", "")).lower().strip() in formats
        ]
        if resources:
            selected.append((dataset, resources))
    return selected


def deduplicate(datasets):
    """Deduplicate only after selection so an explicitly selected alias remains usable."""
    entries = [(dataset, resource) for dataset, resources in datasets for resource in resources]
    parents = list(range(len(entries)))
    owners = {}

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for index, (_, resource) in enumerate(entries):
        keys = [(field, str(resource[field])) for field in ("datagouv_id", "id")
                if resource.get(field) is not None]
        for field in ("original_url", "url"):
            if resource.get(field):
                try:
                    keys.append(("url", canonical_url(resource[field])))
                except ValueError:
                    LOG.warning("URL catalogue invalide: %r", resource[field])
        for key in keys:
            if key in owners:
                left, right = root(index), root(owners[key])
                parents[max(left, right)] = min(left, right)
            else:
                owners[key] = index
    selected = []
    aliases = []
    groups = {}
    for index, (dataset, resource) in enumerate(entries):
        canonical = root(index)
        if index != canonical:
            owner_dataset, owner_resource = entries[canonical]
            aliases.append({
                "source_dataset_id": str(dataset["id"]),
                "source_resource_id": resource_identifier(resource),
                "canonical_dataset_id": str(owner_dataset["id"]),
                "canonical_resource_id": resource_identifier(owner_resource),
            })
        else:
            dataset_id = str(dataset["id"])
            if dataset_id not in groups:
                groups[dataset_id] = []
                selected.append((dataset, groups[dataset_id]))
            groups[dataset_id].append(resource)
    return selected, aliases
