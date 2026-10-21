import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.utils.storage import canonical_url, now, uid, write_json

LOG = logging.getLogger(__name__)


@dataclass
class Download:
    path: str
    retrieved_at: str
    final_url: str
    sha256: str
    etag: str | None = None
    last_modified: str | None = None
    status: str = "downloaded"
    catalogue_revision: str | None = None


def file_hash(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


class Downloader:
    def __init__(self, root, run_id, timeout=60, retries=3, interval=0.3, max_bytes=2_147_483_648):
        self.root = Path(root)
        self.run_id = run_id
        self.timeout = timeout
        self.interval = interval
        self.max_bytes = max_bytes
        self.retries = retries
        self._guard = threading.Lock()
        self._locks = {}
        self._hosts = {}
        self._local = threading.local()
        self._seen = {}

    def session(self):
        if not hasattr(self._local, "session"):
            session = requests.Session()
            retry = Retry(
                total=self.retries, backoff_factor=1,
                status_forcelist=[429, 500, 502, 503, 504],
                allowed_methods=["GET"], respect_retry_after_header=True,
            )
            session.mount("https://", HTTPAdapter(max_retries=retry))
            session.mount("http://", HTTPAdapter(max_retries=retry))
            session.headers["User-Agent"] = "MobilityETL/1.0 (local open-data ingestion)"
            self._local.session = session
        return self._local.session

    def download(self, url, snapshot=False, refresh=False, max_bytes=None, revision=None):
        url = canonical_url(url)
        key = uid(url)
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            if (url, snapshot) in self._seen:
                return self._seen[(url, snapshot)]
            result = self._download(url, key, snapshot, refresh, max_bytes or self.max_bytes, revision)
            self._seen[(url, snapshot)] = result
            return result

    def _download(self, url, key, snapshot, refresh, max_bytes, revision):
        folder = self.root / "raw" / "http" / (self.run_id if snapshot else "static")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (key + ".bin")
        meta = folder / (key + ".json")
        cached = None
        if meta.exists() and path.exists():
            try:
                cached = json.loads(meta.read_text(encoding="utf-8"))
                Download(**cached)
                if file_hash(path) != cached["sha256"]:
                    raise ValueError("Empreinte SHA-256 du cache incorrecte")
                cached["path"] = str(path.resolve())
            except (OSError, ValueError, TypeError, KeyError):
                LOG.warning("Cache invalide, nouveau telechargement: %s", url, exc_info=True)
                cached = None
        if snapshot and cached and not refresh:
            return Download(**{**cached, "status": "cached"})
        if (
            cached and not snapshot and not refresh and revision
            and cached.get("catalogue_revision") == revision
            and not cached.get("etag") and not cached.get("last_modified")
        ):
            return Download(**{**cached, "status": "cached"})
        headers = {}
        if cached and not refresh:
            if cached.get("etag"):
                headers["If-None-Match"] = cached["etag"]
            if cached.get("last_modified"):
                headers["If-Modified-Since"] = cached["last_modified"]
        host = urlsplit(url).netloc
        with self._guard:
            delay = max(0, self._hosts.get(host, 0) - time.monotonic())
            self._hosts[host] = time.monotonic() + delay + self.interval
        time.sleep(delay)
        LOG.info("GET %s", url)
        # Retry body interruptions as well as HTTP connection/status errors.
        for attempt in range(self.retries + 1):
            tmp = path.with_suffix(".part")
            try:
                with self.session().get(
                    url, headers=headers, stream=True, timeout=(15, self.timeout)
                ) as response:
                    response.raise_for_status()
                    if response.status_code == 304:
                        if not cached:
                            raise ValueError("304 sans cache valide")
                        return Download(**{**cached, "status": "cached"})
                    size = 0
                    digest = hashlib.sha256()
                    with tmp.open("wb") as stream:
                        for block in response.iter_content(1024 * 1024):
                            size += len(block)
                            if size > max_bytes:
                                raise ValueError(f"Telechargement depassant {max_bytes} octets: {url}")
                            stream.write(block)
                            digest.update(block)
                    if size == 0:
                        raise ValueError(f"Reponse vide: {url}")
                    expected = response.headers.get("Content-Length")
                    if expected and not response.headers.get("Content-Encoding") and size != int(expected):
                        raise requests.exceptions.ChunkedEncodingError("Content-Length incomplet")
                    os.replace(tmp, path)
                    result = Download(
                        str(path.resolve()), now(), response.url, digest.hexdigest(),
                        response.headers.get("ETag"), response.headers.get("Last-Modified"),
                        catalogue_revision=revision,
                    )
                    write_json(meta, asdict(result))
                    return result
            except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
                if attempt == self.retries:
                    raise
                LOG.warning("Transfert interrompu; nouvel essai %s: %s", attempt + 1, url)
                time.sleep(2 ** attempt)
            finally:
                tmp.unlink(missing_ok=True)
        raise RuntimeError("Telechargement non termine")

    def json(self, url, refresh=False):
        result = self.download(
            url, snapshot=True, refresh=refresh, max_bytes=min(self.max_bytes, 134_217_728)
        )
        with Path(result.path).open(encoding="utf-8-sig") as stream:
            value = json.load(stream)
        if not isinstance(value, (dict, list)):
            raise ValueError(f"Objet ou liste JSON attendu: {url}")
        return value, result
