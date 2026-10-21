"""Recursive, chunked audit of sources, metadata, archives and derived tables."""

import json
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd

from src.lyon.io import csv_chunks, csv_options, read_csv
from src.utils.storage import now, write_csv

GEOGRAPHIC = {".geojson", ".gpkg", ".shp", ".gml", ".kml", ".fgb"}
TABULAR = {".csv", ".txt", ".tsv"}


def discover_files(data_dir):
    return sorted(p for p in Path(data_dir).rglob("*") if p.is_file()
                  and p.suffix != ".part")


def _types(frame):
    result = {}
    for column in frame:
        values = frame[column].dropna().head(1000)
        numeric = pd.to_numeric(values, errors="coerce")
        result[column] = (
            "vide" if values.empty else
            "nombre (identifiant a conserver en texte)" if numeric.notna().all()
            else "texte"
        )
    return result


def _schema(row, columns):
    lowered = {str(c).lower(): c for c in columns}
    row["geographic_ids"] = [c for c in columns if any(
        key in str(c).lower() for key in ("insee", "idcar", "lcog", "commune", "iris"))]
    row["join_keys"] = [c for c in columns if any(
        key in str(c).lower() for key in ("_id", "_uid", "idcar", "lcog", "code"))]
    row["coordinates_geometry"] = [c for c in columns if any(
        key in str(c).lower() for key in ("latitude", "longitude", "stop_lat", "stop_lon", "geometry"))]
    if {"idcar_200m", "ind"} <= set(lowered):
        row.update(
            relevance="exploitable Lyon apres reconstruction INSPIRE et intersection",
            origin="INSEE FiLoSoFi probable ; archive d'origine absente",
            source_url="https://www.insee.fr/fr/statistiques/6215138",
            crs="EPSG:3035 encode dans idcar_200m ; 200 m",
            transformation="carres depuis coin sud-ouest INSPIRE ; pas de prorata frontalier",
        )
    elif {"dep", "libdep"} <= set(lowered) and any(c.startswith("pop_") for c in lowered):
        row.update(
            relevance="contexte departemental uniquement, aucune desagregation a Lyon",
            origin="projections locales ; source primaire et unite non confirmees",
            crs="sans objet, code departement", vintage="horizon 2018-2070; publication inconnue",
            transformation="adaptateur local_sources : format long et provenance SHA-256",
        )
    elif {"latitude", "longitude"} <= set(lowered) or {"stop_lat", "stop_lon"} <= set(lowered):
        row.update(relevance="mobilite : couverture a verifier spatialement",
                   crs="EPSG:4326 selon contrat GTFS/GBFS, valeurs a valider")
    elif "geometry" in lowered:
        row["relevance"] = "geometrie a inspecter"


def audit_file(path, data_dir):
    row = {
        "name": path.name, "path": str(path.relative_to(data_dir)),
        "format": path.suffix.lower(), "bytes": path.stat().st_size,
        "encoding": "", "separator": "", "row_count": None, "columns": [],
        "types": {}, "missing_values": {}, "geographic_ids": [], "join_keys": [],
        "coordinates_geometry": [], "crs": "non etabli", "vintage": "non confirme",
        "origin": "fichier local ; voir provenance et rapports ETL",
        "source_url": "", "relevance": "support, derive ou couverture a verifier",
        "transformation": "", "audit_status": "ok", "error": "", "audited_at": now(),
        "dataset_ids": [], "collected_at": [],
    }
    suffix = path.suffix.lower()
    try:
        if suffix in TABULAR:
            options = csv_options(path)
            missing, types, count = {}, {}, 0
            for chunk in csv_chunks(path):
                count += len(chunk)
                for key, value in chunk.isna().sum().items():
                    missing[key] = missing.get(key, 0) + int(value)
                for key, value in _types(chunk).items():
                    if key not in types or types[key] == "vide":
                        types[key] = value
                    elif value == "texte":
                        types[key] = value
                for column in ("source_dataset_id", "_etl_dataset_id"):
                    if column in chunk:
                        row["dataset_ids"] = sorted(set(row["dataset_ids"]) | set(chunk[column].dropna()))
                for column in ("retrieved_at", "_etl_retrieved_at"):
                    if column in chunk:
                        row["collected_at"] = sorted(set(row["collected_at"]) | set(chunk[column].dropna()))
            # Header-only files also expose their schema.
            columns = list(chunk.columns)
            row.update(encoding=options["encoding"], separator=options["sep"],
                       row_count=count, columns=columns, types=types, missing_values=missing)
            _schema(row, columns)
        elif suffix in (".json", ".geojson"):
            row["encoding"] = "utf-8-sig"
            if path.stat().st_size > 32_000_000:
                row.update(audit_status="metadata_only",
                           error="JSON volumineux : contenu non charge ; CSV derives audites")
            else:
                document = json.loads(path.read_text(encoding="utf-8-sig"))
                if isinstance(document, dict) and document.get("type") in ("Feature", "FeatureCollection"):
                    features = document.get("features", [document])
                    frame = gpd.GeoDataFrame.from_features(features, crs="EPSG:4326")
                    row.update(row_count=len(frame), columns=list(frame),
                               types={c: str(t) for c, t in frame.dtypes.items()},
                               missing_values=frame.isna().sum().astype(int).to_dict(),
                               crs=str(document.get("crs") or "EPSG:4326 (GeoJSON RFC7946)"),
                               relevance="limite officielle Lyon" if any(
                                   str(f.get("properties", {}).get("code")) == "69123"
                                   for f in features) else "geographie a verifier")
                else:
                    row.update(row_count=len(document) if isinstance(document, list) else 1,
                               columns=list(document) if isinstance(document, dict) else [],
                               types={"root": type(document).__name__})
                    if isinstance(document, dict):
                        row["source_url"] = document.get("source_url", document.get("source", ""))
                        row["vintage"] = document.get("vintage", "non confirme")
        elif suffix == ".parquet":
            import pyarrow.parquet as pq
            parquet = pq.ParquetFile(path)
            missing = {c: 0 for c in parquet.schema_arrow.names}
            for batch in parquet.iter_batches(batch_size=50000):
                for name, array in zip(batch.schema.names, batch.columns):
                    missing[name] += array.null_count
            row.update(row_count=parquet.metadata.num_rows,
                       columns=parquet.schema_arrow.names,
                       types={f.name: str(f.type) for f in parquet.schema_arrow},
                       missing_values=missing)
            _schema(row, row["columns"])
        elif suffix in GEOGRAPHIC:
            import pyogrio
            info = pyogrio.read_info(path)
            row.update(row_count=int(info["features"]), columns=info["fields"].tolist(),
                       crs=str(info["crs"]), types=dict(zip(info["fields"], info["dtypes"])),
                       audit_status="metadata_only",
                       error="Metadonnees geographiques ; valeurs manquantes non scannees")
        elif suffix == ".zip":
            with zipfile.ZipFile(path) as archive:
                row.update(columns=archive.namelist(), row_count=len(archive.infolist()),
                           types={"root": "archive, nombre de membres et non observations"},
                           relevance="archive source conservee ; tables extraites auditees")
        elif suffix == ".bin":
            with path.open("rb") as stream:
                magic = stream.read(32)
            row.update(types={"magic_hex": magic.hex()}, audit_status="metadata_only",
                       relevance="cache HTTP opaque ; voir metadata et sources extraites")
        else:
            row.update(audit_status="metadata_only",
                       relevance="fichier annexe, journal, notebook ou visualisation")
    except (ImportError, ValueError, UnicodeError, OSError, pd.errors.ParserError,
            zipfile.BadZipFile) as error:
        row.update(audit_status="error", error=f"{type(error).__name__}: {error}")
    return row


def audit_data(root):
    root = Path(root)
    data = root / "data"
    output = data / "metadata" / "dataset_inventory.csv"
    files = [p for p in discover_files(data) if p != output]
    rows = [audit_file(p, data) for p in files]
    provenance = {}
    for report in (data / "metadata" / "runs").glob("*/ingestion_report.csv"):
        for record in read_csv(report).to_dict("records"):
            provenance.setdefault(record["source_dataset_id"], []).append(record)
    for row in rows:
        records = [r for identifier in row["dataset_ids"] for r in provenance.get(identifier, [])]
        if records:
            row["origin"] = " | ".join(sorted({str(r["dataset_title"]) for r in records}))
            row["source_url"] = " | ".join(sorted({str(r["source_url"]) for r in records}))
            if "EPSG:4326" in row["crs"]:
                row["relevance"] += " ; provenance ETL retrouvee, couverture non presumee exhaustive"
    write_csv(output, rows)
    # The inventory cannot recursively audit its own contents.
    frame = pd.DataFrame(rows)
    docs = root / "docs"
    docs.mkdir(exist_ok=True)
    errors = frame.loc[frame.audit_status.ne("ok"), ["path", "audit_status", "error"]]
    local = frame.loc[frame.path.str.startswith(str(Path("raw") / "local"))]
    report = [
        "# Audit des donnees locales", "",
        f"Audit du {now()} : **{len(files)} fichiers** ; "
        f"**{sum(p.stat().st_size for p in files):,} octets**. Sources preservees.",
        "Inventaire recursif : tout `data`, y compris caches, archives, sorties et smoke tests. "
        "L'inventaire lui-meme est exclu. Les fichiers crees apres cet audit seront inclus "
        "a sa prochaine execution. Les sous-tables JSON relationnelles sont auditees en CSV.",
        "",
        "## Methode",
        "CSV lus par blocs de 50 000 lignes : nombre de lignes et NULL exacts "
        "(champ vide uniquement ; NA reste du texte). Encodage et separateur detectes par fichier. "
        "Types semantiques indicatifs observes sur au plus 1 000 valeurs par colonne et par bloc ; "
        "identifiants toujours charges en texte. Le schema Parquet est natif. "
        "JSON >32 Mo, formats geographiques non-GeoJSON et caches binaires : metadonnees "
        "seulement, explicitement signales. Les membres ZIP ne sont pas decomptes comme des lignes. "
        "L'inventaire reference aussi les doublons physiques et historiques, sans les cumuler "
        "dans l'analyse. Millesime inconnu n'est pas assimile a la date du fichier.",
        "Reconstruction INSPIRE : identifiant CRS3035, resolution, northing, easting "
        "du coin sud-ouest. Specification : "
        "https://inspire-mif.github.io/technical-guidelines/data/gg/dataspecification_gg.pdf . "
        "Le code commune/arrondissement lcog_geo liste des intersections et ne fournit pas "
        "de population repartie par commune.",
        "",
        "## Sources ajoutees manuellement",
    ]
    for row in local.to_dict("records"):
        report.append(f"- `{row['path']}` : {row['row_count']} lignes ; {row['relevance']}.")
    report += [
        "", "## Extension decisionnelle",
        "La chaine `src.lyon.local_sources` integre les schemas locaux reconnus et preserve "
        "leurs versions. Les projections departementales restent du contexte, jamais une "
        "population projetee pour Lyon. Un reseau OSM public est desormais mis en cache et "
        "utilise par `src.lyon.decision` pour l'accessibilite et l'optimisation. "
        "Les limites descriptives de l'ancien observatoire restent valables pour sa vue "
        "historique, pas comme description de cette nouvelle chaine. "
        "Voir `docs/decision_support.md` et `data/processed/lyon_decision` pour les methodes, "
        "periodes, calculs, couts hypothetiques et KPI conditionnels.",
        "", "## Exploitabilite pour Lyon",
        "- `carreaux_200m_met.csv` : population `ind`, menages, ages, logements, revenus, "
        "imputation `i_est_200` et codes `lcog_geo`. Reconstruction des vrais carres depuis "
        "`CRS3035RES200mN...E...`, puis intersection avec 69123. `lcog_geo` ne suffit pas "
        "a repartir les habitants d'un carreau frontalier. Les indicateurs FiLoSoFi portent "
        "sur le champ fiscal, pas necessairement la population municipale du recensement.",
        "- Millesime du CSV non prouve par son nom : schema compatible avec FiLoSoFi 2017 "
        "(https://www.insee.fr/fr/statistiques/6215138), mais cette correspondance seule "
        "ne prouve pas l'origine. Le dashboard affiche **non confirme** ; renseigner la "
        "configuration seulement apres verification de l'archive/source.",
        "- Aucun contour administratif n'etait present lors de l'inspection initiale. "
        "Un seul petit contour officiel 69123 est acquis explicitement via "
        "https://geo.api.gouv.fr/communes/69123?geometry=contour&format=geojson ; "
        "cache local et provenance SHA-256. Aucun rectangle ne remplace la commune. "
        "Les neuf arrondissements officiels sont ajoutes par la collecte ciblee 07 ; "
        "comptages de mobilite par secteur possibles, sans population exacte par arrondissement.",
        "- Tables normalisees : dernier snapshot termine par dataset/format "
        "(les anciennes executions ne sont pas additionnees). GTFS locaux : FlixBus/FlixTrain, "
        "BlaBlaCar Bus, Eurostar, Trenitalia, Renfe ; points internationaux hors Lyon exclus "
        "spatialement. Ces premieres observations restent accessibles dans les historiques. "
        "Le dashboard enrichi utilise le referentiel SNCF pour compter les gares physiques "
        "sans additionner les memes gares par compagnie.",
        "- Le GBFS initial Citiz Developpement ne contient pas de station lyonnaise : "
        "zero observation locale ne signifie pas absence de Citiz a Lyon.",
        "- Les repertoires `smoke_gtfs` / `smoke_gbfs` sont audites mais non integres "
        "comme une collecte de production. Parquet et CSV d'un meme run ne sont pas additionnes.",
        "",
        "## Sources du catalogue et enrichissement",
        "TCL : `5de42c4d8b4c417a10e62ec9` et `632a56a6a0eb7f886aeacfa5` ; "
        "Citiz Metropole de Lyon : `68017aade8f8b0f5ced063dc` ; "
        "Velo'v : `56ec0a73c751df73c4cc7169` ; "
        "Leo&Go : `657b89d24b21cb1b576b3943` ; Dott Lyon : `67a22857d00efca27a070eca`. "
        "Ces identifiants proviennent du diagnostic initial. Le second TCL "
        "`632a56a6a0eb7f886aeacfa5` est celui de Limoges : il est exclu de Lyon. "
        "L'enrichissement est trace dans `docs/lyon_mobility_sources.md`, "
        "`data/metadata/lyon_ingestion/latest.json` et les datasets consolides "
        "`data/processed/lyon_mobility`. Citiz Lyon, Velo'v et autres sources y sont "
        "integres si la collecte 07 a ete executee. "
        "TCL actuel : HTTP 401 ; archive publique 2022 uniquement, pas l'offre actuelle.",
        "",
        "## Croisements et KPI",
        "Cles : idcar_200m pour demographie ; dataset + systeme + identifiant station "
        "pour GBFS ; parent_station pour GTFS ; stop_times -> trips -> routes pour les modes. "
        "Jointures spatiales en CRS commun, points sur bord de carreau attribues une seule fois. "
        "Les donnees locales supplementaires non reconnues ne sont pas integrees automatiquement "
        "avec un schema devine : consulter l'inventaire et declarer un adaptateur.",
        "Calculables : superficie communale, population/densite du carreau entier, "
        "carreaux habites, classes de densite, observations de mobilite filtrees, "
        "stations par carreau. Non calculables exactement : population municipale, densite "
        "municipale, ratios par habitant et population exacte par arrondissement. "
        "Mobilite et diversite des modes par arrondissement calculables si la geometrie "
        "WFS a ete acquise. Voir `kpi_catalog.md`.",
        "",
        "## Limites et controles",
        "Aucun prorata surfacique. Les carreaux frontaliers gardent leur population entiere "
        "et leur densite sur 40 000 m2, jamais sur la portion decoupee. "
        "Les sommes de carreaux ne sont pas presentees comme population communale. "
        "Les modes sont relies aux arrets, pas deduits du nom du reseau. "
        "Les disponibilites sont des snapshots, non une offre permanente. "
        "Une absence dans le carreau ne prouve pas une absence de desserte.",
        "", "## Audits limites ou erreurs",
    ]
    for row in errors.to_dict("records"):
        report.append(f"- `{row['path']}` : {row['audit_status']} — {row['error']}")
    (docs / "data_audit.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    return frame
