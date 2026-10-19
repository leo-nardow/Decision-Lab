"""Tests hors réseau sur données synthétiques."""
import io
import zipfile

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from src.geo import CRS_COMPUTE, dedupe_close_points, points_from_lonlat
from src.ingest import filosofi, gbfs, gtfs
from src.schemas import validate_stops


def _make_gtfs(path):
    files = {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,location_type\n"
                     "A,Alpha,45.76,4.83,0\nB,Bravo,45.77,4.84,0\nC,Gare,45.75,4.85,0\nP,Parent,45.75,4.85,1\n",
        "routes.txt": "route_id,route_type\nr1,3\nr2,1\n",
        "trips.txt": "trip_id,route_id\nt1,r1\nt2,r2\n",
        "stop_times.txt": "trip_id,stop_id\nt1,A\nt1,B\nt1,C\nt2,C\n",
    }
    with zipfile.ZipFile(path, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)


def test_route_type_classes():
    assert gtfs.route_type_to_class(3) == "bus"
    assert gtfs.route_type_to_class("0") == "tram_metro"
    assert gtfs.route_type_to_class(1) == "tram_metro"
    assert gtfs.route_type_to_class(2) == "rail"
    assert gtfs.route_type_to_class(714) == "bus"
    assert gtfs.route_type_to_class("x") == "autre"


def test_gtfs_stops_typed_and_filtered(tmp_path):
    z = tmp_path / "net.zip"
    _make_gtfs(z)
    df = gtfs.stops_from_gtfs_zip(z, "Réseau Test")
    assert set(df["lon"].round(2)) == {4.83, 4.84, 4.85}
    assert len(df) == 3  # le parent (location_type=1) est exclu
    types = dict(zip(df["id"].str.split(":").str[-1], df["type"]))
    assert types["A"] == "bus" and types["B"] == "bus"
    assert types["C"] == "tram_metro"  # desservi par bus ET métro -> le plus lourd


def test_gbfs_parsing_v2_and_v3():
    v2 = {"data": {"stations": [{"station_id": "1", "name": "Place", "lat": 45.7, "lon": 4.8, "capacity": 10}]}}
    v3 = {"data": {"stations": [{"station_id": "2", "name": [{"text": "Gare", "language": "fr"}], "lat": 45.7, "lon": 4.8}]}}
    assert gbfs.parse_station_information(v2).iloc[0]["name"] == "Place"
    assert gbfs.parse_station_information(v3).iloc[0]["name"] == "Gare"


def test_gbfs_classification():
    rules = [
        {"match": ["citiz"], "type": "citiz"},
        {"match": ["vélo", "velo"], "type": "velo"},
    ]
    assert gbfs.classify_gbfs("Citiz Auvergne-Rhône-Alpes", rules) == "citiz"
    assert gbfs.classify_gbfs("Vélo'v Lyon", rules) == "velo"
    assert gbfs.classify_gbfs("Inconnu", rules) == "autre"


def test_dedupe_close_points():
    df = pd.DataFrame({"lon": [4.8300, 4.83001, 4.9], "lat": [45.76, 45.76, 45.8], "type": ["bus", "bus", "bus"]})
    g = points_from_lonlat(df)
    assert len(dedupe_close_points(g, 15.0)) == 2
    g["type"] = ["bus", "velo", "bus"]
    assert len(dedupe_close_points(g, 15.0)) == 3  # types différents : pas de fusion


def test_validate_stops_ok():
    df = pd.DataFrame({
        "id": ["a", "b"], "name": ["A", "B"], "type": ["bus", "velo"], "source": ["gtfs", "gbfs"],
        "network": ["n", "n"], "capacity": [float("nan")] * 2, "lon": [4.8, 4.81], "lat": [45.7, 45.71],
    })
    g = points_from_lonlat(df)
    assert validate_stops(g) == []


def test_filosofi_load_cells(tmp_path):
    cells = gpd.GeoDataFrame(
        {"idcar_200m": ["c1", "c2"], "ind": [120.5, 3.0]},
        geometry=[box(842000, 6519000, 842200, 6519200), box(0, 0, 200, 200)],
        crs=CRS_COMPUTE,
    )
    p = tmp_path / "grid.gpkg"
    cells.to_file(p, driver="GPKG")
    out = filosofi.load_cells(p, [4.68, 45.55, 5.10, 45.95], ["ind"], ["idcar_200m"])
    assert list(out["id"]) == ["c1"]  # c2 est hors emprise
    assert out["pop"].iloc[0] == 120.5
