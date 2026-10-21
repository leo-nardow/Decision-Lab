"""Cached OSM pedestrian topology and bounded shortest paths (metres)."""

import argparse
import hashlib
import heapq
import json
import logging
import math
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import requests
from shapely import LineString, Point, STRtree
from shapely.ops import substring

from src.lyon.geography import load_boundary
from src.utils.storage import now, write_json

LOG = logging.getLogger(__name__)
FORBIDDEN = {"motorway", "motorway_link", "trunk", "trunk_link", "construction",
             "proposed", "raceway"}
FOOT_ACCESS = {"yes", "designated", "permissive"}


def walkable(tags):
    if not tags.get("highway") or tags["highway"] in FORBIDDEN:
        return False
    if tags.get("area") == "yes" or tags.get("foot") in {"no", "private", "use_sidepath"}:
        return False
    if tags.get("access") in {"no", "private"} and tags.get("foot") not in FOOT_ACCESS:
        return False
    return True


def acquire_extract(root):
    """Alternative complete city extract when Overpass is unavailable."""
    import osmium

    root = Path(root)
    folder = root / "data" / "raw" / "local" / "walking"
    folder.mkdir(parents=True, exist_ok=True)
    latest = folder / "latest.json"
    if latest.exists():
        meta = json.loads(latest.read_text())
        cached = root / meta["path"]
        if not cached.exists() or hashlib.sha256(cached.read_bytes()).hexdigest() != meta["sha256"]:
            raise ValueError("Cache pieton invalide; restaurer l'extrait source.")
        return cached
    source = "https://download.bbbike.org/osm/bbbike/Lyon/Lyon.osm.pbf"
    pbf = folder / "Lyon.osm.pbf"
    if not pbf.exists():
        with requests.get(source, stream=True, timeout=120) as response:
            response.raise_for_status()
            temporary = pbf.with_suffix(".pbf.part")
            with temporary.open("wb") as stream:
                for block in response.iter_content(1024*1024):
                    stream.write(block)
            temporary.replace(pbf)
            write_json(pbf.with_suffix(".source.json"), {
                "source_url": source, "collected_at": now(),
                "last_modified": response.headers.get("Last-Modified"),
                "licence": "ODbL, OpenStreetMap contributors; extract BBBike",
                "sha256": hashlib.sha256(pbf.read_bytes()).hexdigest()})
    source_meta = json.loads(pbf.with_suffix(".source.json").read_text())
    if hashlib.sha256(pbf.read_bytes()).hexdigest() != source_meta["sha256"]:
        raise ValueError("Empreinte PBF incorrecte.")
    config = json.loads((root / "data" / "metadata" / "lyon_config.json").read_text())
    boundary = load_boundary(root / config["boundary_path"])
    extent = boundary.to_crs(2154).buffer(800).to_crs(4326).iloc[0]
    west, south, east, north = extent.bounds

    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__()
            self.elements, self.used = [], set()

        def way(self, way):
            tags = dict(way.tags)
            if not walkable(tags):
                return
            locations = [(n.ref, n.lon, n.lat) for n in way.nodes if n.location.valid()]
            if len(locations) != len(way.nodes) or len(locations) < 2:
                return
            line = LineString([(lon, lat) for _, lon, lat in locations])
            if not line.intersects(extent):
                return
            self.elements.append({"type": "way", "id": way.id, "tags": tags,
                                  "nodes": [n for n, _, _ in locations]})
            for n, lon, lat in locations:
                if n not in self.used:
                    self.elements.append({"type": "node", "id": n, "lon": lon, "lat": lat})
                    self.used.add(n)

    handler = Handler()
    handler.apply_file(str(pbf), locations=True, idx="flex_mem")

    class Barriers(osmium.SimpleHandler):
        def __init__(self):
            super().__init__()
            self.tags = {}

        def node(self, node):
            if node.id in handler.used and any(k in node.tags for k in ("barrier", "access", "foot")):
                self.tags[node.id] = dict(node.tags)

    barriers = Barriers()
    barriers.apply_file(str(pbf))
    for element in handler.elements:
        if element["type"] == "node" and element["id"] in barriers.tags:
            element["tags"] = barriers.tags[element["id"]]
    raw = json.dumps({"elements": handler.elements}, ensure_ascii=False).encode()
    digest = hashlib.sha256(raw).hexdigest()
    path = folder / f"osm_walk_{digest}.json"
    if not path.exists():
        path.write_bytes(raw)
    meta = dict(path=str(path.relative_to(root)), sha256=digest, source_url=source,
                collected_at=source_meta["collected_at"], osm_base=None,
                extract_last_modified=source_meta["last_modified"],
                vintage="date des objets OSM variable; publication de l'extrait ci-dessus",
                licence=source_meta["licence"], buffer_m=800,
                bbox_wgs84=[west, south, east, north], pbf_sha256=source_meta["sha256"])
    write_json(path.with_suffix(".source.json"), meta)
    write_json(latest, meta)
    return path


def acquire_network(root, refresh=False):
    """Fetch public OSM data only; existing valid cache never needs the network."""
    root = Path(root)
    folder = root / "data" / "raw" / "local" / "walking"
    latest = folder / "latest.json"
    if latest.exists() and not refresh:
        meta = json.loads(latest.read_text(encoding="utf-8"))
        path = root / meta["path"]
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == meta["sha256"]:
            return path
        raise ValueError("Cache pieton invalide : restaurer le fichier ou utiliser --refresh.")
    config = json.loads((root / "data" / "metadata" / "lyon_config.json").read_text())
    boundary = load_boundary(root / config["boundary_path"])
    west, south, east, north = boundary.to_crs(2154).buffer(800).to_crs(4326).total_bounds
    folder.mkdir(parents=True, exist_ok=True)
    elements, timestamps, queries = {}, [], []
    # Small cached tiles avoid expensive all-Lyon Overpass requests.
    for i in range(8):
        for j in range(8):
            x0, x1 = west + (east-west)*i/8, west + (east-west)*(i+1)/8
            y0, y1 = south + (north-south)*j/8, south + (north-south)*(j+1)/8
            query = (f"[out:json][timeout:25];way[highway]"
                     f"({y0:.6f},{x0:.6f},{y1:.6f},{x1:.6f});(._;>;);out body;")
            queries.append(query)
            tile = folder / ("tile_" + hashlib.sha256(query.encode()).hexdigest() + ".json")
            if tile.exists() and not refresh:
                document = json.loads(tile.read_text(encoding="utf-8"))
            else:
                LOG.info("Acquisition de la tuile pietonne %s/64", i*8+j+1)
                document = fetch_overpass(query)
                write_json(tile, document)
                time.sleep(1)
            for element in document["elements"]:
                elements[(element["type"], element["id"])] = element
            timestamps.append(document.get("osm3s", {}).get("timestamp_osm_base"))
    document = {"elements": list(elements.values()), "osm3s": {
        "timestamp_osm_base": max(t for t in timestamps if t)}}
    raw = json.dumps(document, ensure_ascii=False).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    path = folder / f"osm_walk_{digest}.json"
    if not path.exists():
        path.write_bytes(raw)
    meta = {
        "path": str(path.relative_to(root)), "sha256": digest,
        "source_url": "https://overpass-api.de/api/interpreter",
        "queries": queries, "collected_at": now(),
        "osm_base": document["osm3s"]["timestamp_osm_base"],
        "tile_osm_bases": timestamps,
        "licence": "ODbL, OpenStreetMap contributors",
        "bbox_wgs84": [west, south, east, north], "buffer_m": 800,
    }
    write_json(path.with_suffix(".source.json"), meta)
    write_json(latest, meta)
    return path


def fetch_overpass(query):
    errors = []
    for endpoint in ("https://overpass-api.de/api/interpreter",
                     "https://overpass-api.de/api/interpreter",
                     "https://overpass.private.coffee/api/interpreter"):
        try:
            response = requests.post(endpoint, data={"data": query}, timeout=40,
                                     headers={"User-Agent": "MobilityHackathon-Lyon/1.0 "
                                              "(educational pedestrian accessibility study; "
                                              "cached single-area extraction)"})
            response.raise_for_status()
            document = response.json()
            if document.get("remark") or not document.get("elements"):
                raise ValueError(document.get("remark", "Reponse OSM vide"))
            return document
        except (requests.RequestException, ValueError) as error:
            LOG.warning("Acquisition OSM %s : %s", endpoint, error)
            errors.append(f"{endpoint}: {error}")
            time.sleep(2)
    raise RuntimeError("Reseau pieton non acquis ; aucun rayon de remplacement. " + "; ".join(errors))


class WalkingNetwork:
    """Edge snapping with paid access connectors, not nearest-node shortcuts."""

    def __init__(self, document):
        nodes = {e["id"]: e for e in document["elements"] if e["type"] == "node"}
        ways = [e for e in document["elements"]
                if e["type"] == "way" and walkable(e.get("tags", {}))]
        used = sorted({n for w in ways for n in w["nodes"] if n in nodes})
        if not used:
            raise ValueError("Aucun chemin pieton exploitable.")
        projected = gpd.GeoSeries(
            [Point(nodes[n]["lon"], nodes[n]["lat"]) for n in used], crs=4326).to_crs(2154)
        self.xy = np.array([(p.x, p.y) for p in projected])
        index = {n: i for i, n in enumerate(used)}
        self.adjacency = [[] for _ in used]
        self.edges, self.endpoints, self.lengths = [], [], []
        self.site_edges, self.site_names = [], {}
        seen = set()
        self.excluded_barriers = 0
        for way in ways:
            for a, b in zip(way["nodes"], way["nodes"][1:]):
                if a not in index or b not in index or a == b:
                    continue
                pair = tuple(sorted((a, b)))
                if pair in seen:
                    continue
                seen.add(pair)
                blocked = False
                for node in (a, b):
                    tags = nodes[node].get("tags", {})
                    if (tags.get("foot") in {"no", "private"} or
                        (tags.get("access") in {"private", "no"} and
                         tags.get("foot") not in FOOT_ACCESS) or
                        (tags.get("barrier") in {"wall", "fence", "retaining_wall"} and
                         tags.get("foot") not in FOOT_ACCESS)):
                        blocked = True
                if blocked:
                    self.excluded_barriers += 1
                    continue
                u, v = index[a], index[b]
                line = LineString([self.xy[u], self.xy[v]])
                length = line.length
                if length <= 0:
                    continue
                # OSM oneway is a motor-vehicle rule unless oneway:foot is explicit.
                foot_oneway = way.get("tags", {}).get("oneway:foot")
                if foot_oneway != "-1":
                    self.adjacency[u].append((v, length))
                if foot_oneway not in {"yes", "1", "true"}:
                    self.adjacency[v].append((u, length))
                self.edges.append(line)
                self.endpoints.append((u, v, foot_oneway))
                self.lengths.append(length)
                tags = way.get("tags", {})
                if (tags.get("highway") in {"residential", "living_street", "service",
                                           "unclassified", "tertiary", "secondary"}
                    and tags.get("motor_vehicle") not in {"no", "private"}
                    and tags.get("motorcar") not in {"no", "private"}
                    and tags.get("bridge", "no") == "no"
                    and tags.get("tunnel", "no") == "no"
                    and tags.get("junction") != "roundabout"):
                    edge_id = len(self.edges)-1
                    self.site_edges.append(edge_id)
                    self.site_names[edge_id] = tags.get("name", "Voie sans nom publie")
        if not self.edges:
            raise ValueError("Reseau pieton sans aretes.")
        self.tree = STRtree(self.edges)
        self.site_tree = STRtree([self.edges[i] for i in self.site_edges]) if self.site_edges else None

    def candidate_snap(self, point, max_distance=100):
        if self.site_tree is None:
            return None
        edge = self.site_edges[int(self.site_tree.nearest(point))]
        line = self.edges[edge]
        location = line.interpolate(line.project(point))
        if point.distance(location) > max_distance:
            return None
        return dict(edge=edge, offset=float(line.project(location)), connector=0.0,
                    x=location.x, y=location.y)

    @classmethod
    def from_file(cls, path):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def snap(self, point, max_connector=75):
        edge = int(self.tree.nearest(point))
        line = self.edges[edge]
        offset = float(line.project(point))
        projected = line.interpolate(offset)
        distance = float(point.distance(projected))
        if distance > max_connector:
            return None
        return dict(edge=edge, offset=offset, connector=distance,
                    x=projected.x, y=projected.y)

    def distances(self, snap, limit, reverse=False):
        """Bounded Dijkstra; reverse searches support directed pedestrian ways."""
        u, v, one = self.endpoints[snap["edge"]]
        offset, length = snap["offset"], self.lengths[snap["edge"]]
        start = []
        if (one not in {"yes", "1", "true"} if not reverse else one != "-1"):
            start.append((snap["connector"] + offset, u))
        if (one != "-1" if not reverse else one not in {"yes", "1", "true"}):
            start.append((snap["connector"] + length - offset, v))
        adjacency = self.adjacency
        if reverse:
            if not hasattr(self, "_reverse"):
                self._reverse = [[] for _ in adjacency]
                for a, links in enumerate(adjacency):
                    for b, distance in links:
                        self._reverse[b].append((a, distance))
            adjacency = self._reverse
        distances, queue = {}, []
        for distance, node in start:
            if distance <= limit and distance < distances.get(node, math.inf):
                distances[node] = distance
                heapq.heappush(queue, (distance, node))
        while queue:
            distance, node = heapq.heappop(queue)
            if distance != distances[node]:
                continue
            for target, weight in adjacency[node]:
                total = distance + weight
                if total <= limit and total < distances.get(target, math.inf):
                    distances[target] = total
                    heapq.heappush(queue, (total, target))
        return distances

    def distance_to(self, origin, target, distances):
        """Distances from origin to target, including a direct same-edge route."""
        u, v, one = self.endpoints[target["edge"]]
        best = math.inf
        if one != "-1":
            best = min(best, distances.get(u, math.inf) + target["offset"])
        if one not in {"yes", "1", "true"}:
            best = min(best, distances.get(v, math.inf) +
                       self.lengths[target["edge"]] - target["offset"])
        best += target["connector"]
        if origin["edge"] == target["edge"]:
            delta = target["offset"] - origin["offset"]
            if ((delta >= 0 and one != "-1") or
                (delta <= 0 and one not in {"yes", "1", "true"})):
                best = min(best, origin["connector"] + abs(delta) + target["connector"])
        return best

    def catchment(self, snap, limit=375):
        """Line fragments from which the site is reachable; not a circular buffer."""
        distances = self.distances(snap, limit, reverse=True)
        lines = []
        for i, (u, v, one) in enumerate(self.endpoints):
            length = self.lengths[i]
            intervals = []
            if one != "-1" and distances.get(v, math.inf) <= limit:
                intervals.append((max(0, length-(limit-distances[v])), length))
            if one not in {"yes", "1", "true"} and distances.get(u, math.inf) <= limit:
                intervals.append((0, min(length, limit-distances[u])))
            if i == snap["edge"]:
                if one != "-1":
                    intervals.append((max(0, snap["offset"]-limit), snap["offset"]))
                if one not in {"yes", "1", "true"}:
                    intervals.append((snap["offset"], min(length, snap["offset"]+limit)))
            merged = []
            for start, end in sorted(intervals):
                if end-start <= 1e-7:
                    continue
                if merged and start <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
                else:
                    merged.append((start, end))
            lines.extend(substring(self.edges[i], a, b) for a, b in merged)
        return lines


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    cli.add_argument("--refresh", action="store_true")
    cli.add_argument("--extract", action="store_true", help="Extrait BBBike en alternative a Overpass")
    args = cli.parse_args()
    logging.basicConfig(level=logging.INFO)
    print(acquire_extract(args.root) if args.extract else acquire_network(args.root, args.refresh))


if __name__ == "__main__":
    main()
