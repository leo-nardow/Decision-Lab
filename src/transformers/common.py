import logging
from dataclasses import dataclass, field

from src.utils.storage import coordinates, resource_identifier, uid

LOG = logging.getLogger(__name__)


@dataclass
class Context:
    dataset: dict
    resource: dict
    retrieved_at: str
    bbox: tuple | None = None
    is_citiz: bool = False
    issues: list = field(default_factory=list)
    system_id: str | None = None

    @property
    def dataset_id(self):
        return str(self.dataset["id"])

    @property
    def resource_id(self):
        return resource_identifier(self.resource)

    @property
    def operator(self):
        publisher = self.dataset.get("publisher")
        return publisher.get("name") if isinstance(publisher, dict) else None

    def entity_uid(self, kind, identifier):
        if identifier is None or identifier == "":
            return None
        return uid(self.dataset_id, self.resource_id, self.system_id, kind, str(identifier))

    def issue(self, table, identifier, message):
        LOG.warning("%s/%s %s[%s]: %s", self.dataset_id, self.resource_id, table, identifier, message)
        self.issues.append({
            "source_dataset_id": self.dataset_id, "source_resource_id": self.resource_id,
            "table": table, "source_id": identifier, "message": message,
        })

    def location(self, row, lat="lat", lon="lon", table="", identifier=None):
        try:
            result = coordinates(row.get(lat), row.get(lon))
        except (ValueError, TypeError) as exc:
            self.issue(table, identifier, str(exc))
            return None, None
        if result == (None, None):
            self.issue(table, identifier, "Coordonnees absentes; conservation sans localisation")
        return result

    def inside(self, lat, lon):
        if self.bbox is None:
            return True
        if lat is None or lon is None:
            return False
        west, south, east, north = self.bbox
        return west <= lon <= east and south <= lat <= north

    def source(self):
        return {
            "source_dataset_id": self.dataset_id, "source_resource_id": self.resource_id,
            "source_system_id": self.system_id, "retrieved_at": self.retrieved_at,
        }
