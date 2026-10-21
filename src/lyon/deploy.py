"""Package the existing self-contained HTML and its downloads, without a backend."""

import hashlib
import html
import json
import re
import shutil
from pathlib import Path

from src.lyon.decision import input_signature
from src.utils.downloader import file_hash

ROOT = Path(__file__).resolve().parents[2]
DOWNLOADS = (
    "recommended_sites.csv", "accessibility_cells.csv", "budget_scenarios.csv",
    "decision_kpis.csv", "carbon_assumptions.csv",
)
LICENSES = ("LICENSE.leaflet.txt", "LICENSE.markercluster.txt", "LICENSE.plotly.txt")


def embedded(document, identifier):
    match = re.search(r'<script id="' + re.escape(identifier) + r'"[^>]*>(.*?)</script>',
                      document, re.S)
    if not match:
        raise ValueError(f"Donnees embarquees manquantes : {identifier}")
    return match, json.loads(match[1])


def build_deploy(root=ROOT):
    root = Path(root).resolve()
    visual = root / "data" / "processed" / "visualizations"
    decision = root / "data" / "processed" / "lyon_decision"
    document = (visual / "lyon_mobility_dashboard.html").read_text(encoding="utf-8")
    match, payload = embedded(document, "decision-data")
    persisted = json.loads((decision / "decision.json").read_text(encoding="utf-8"))
    signature = input_signature(root)[0]
    if payload["input_signature"] != signature or persisted["input_signature"] != signature:
        raise ValueError("Decision/dashboard obsoletes : regenerer decision puis dashboard.")
    if payload["scenarios"] != persisted["scenarios"]:
        raise ValueError("Scenarios du dashboard differents des sorties Python.")
    for name, digest in persisted["output_hashes"].items():
        if file_hash(decision / name) != digest:
            raise ValueError(f"Export decisionnel modifie : {name}")
    historical = visual / "lyon_mobility_existing.html"
    record = json.loads((root / "data" / "metadata" / "decision_historical.json").read_text())
    if file_hash(historical) != record["sha256"]:
        raise ValueError("Dashboard historique modifie.")
    # Publish provenance without machine paths or unrelated local input inventories.
    for key in ("inputs", "output_hashes"):
        payload.pop(key, None)
    payload["network"].pop("path", None)
    payload["local_sources"] = [
        {k: source.get(k) for k in ("topic", "status", "quality", "vintage")} |
        {"path": source["path"].replace("\\", "/").rsplit("/", 1)[-1]}
        for source in payload["local_sources"]]
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("</", "<\\/")
    document = document[:match.start(1)] + raw + document[match.end(1):]
    for name in DOWNLOADS:
        old = "..\\lyon_decision\\" + name
        if document.count(old) != 1:
            raise ValueError(f"Lien de telechargement inattendu : {name}")
        document = document.replace(old, "exports/" + name)
    document = document.replace("</head>", '<link rel="icon" href="data:,"></head>')
    document = document.replace("</footer>",
        ' <a href="publication.html">Crédits, licences et réserves de publication</a></footer>')
    for text in (document, historical.read_text(encoding="utf-8")):
        if re.search(r'(?:src|href|data-src)=["\'](?:file:|[A-Za-z]:\\|\\\\)', text):
            raise ValueError("Ressource locale absolue incompatible avec le web.")
    _, legacy = embedded(historical.read_text(encoding="utf-8"), "observatory-data")
    unresolved = [s for s in legacy["coverage"] if
                  any(word in s["licence"] for word in ("non precisee", "verifier", "mobility-licence"))]
    report = dict(
        technical_status="static_bundle", public_release_status="licence_clearance_required",
        historical_sha256=record["sha256"],
        privacy="Aucun compte utilisateur, reservation, nom de particulier ou secret applicatif "
                "identifie dans les champs exportes. Donnees INSEE agregees. Positions de flottes "
                "publiques conservees dans l'historique, dont Getaround : revue de redistribution "
                "et de minimisation requise avant ouverture publique; pas un audit juridique.",
        unresolved_sources=[dict(source=s["source"], licence=s["licence"], url=s["url"]) for s in unresolved],
        software=[
            dict(name="Leaflet 1.9.3", licence="BSD-2-Clause"),
            dict(name="Leaflet.markercluster 1.1.0", licence="MIT"),
            dict(name="Plotly.js 3.7.0", licence="MIT",
                 reference="https://raw.githubusercontent.com/plotly/plotly.js/master/LICENSE"),
        ],
        financial_sources=payload["economics"]["sources"],
    )
    rows = "".join("<tr>" + "".join("<td>" + html.escape(str(s.get(k, ""))) + "</td>"
                                  for k in ("source", "licence", "url")) + "</tr>"
                   for s in legacy["coverage"])
    notice = """<!doctype html><html lang="fr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Publication et crédits — Mobility Decision Lab</title>
<style>body{max-width:1000px;margin:30px auto;padding:20px;font:16px/1.6 system-ui;color:#172e3b}
table{border-collapse:collapse;width:100%;font-size:13px}td,th{border:1px solid #ddd;padding:10px;
overflow-wrap:anywhere}aside{background:#fff1d6;padding:20px}a{color:#087e80}</style>
<a href="index.html">Retour au dashboard</a><h1>Publication, licences et crédits</h1>
<aside><b>Assemblage statique opérationnel, autorisation de publication publique non certifiée.</b>
Les flux Dott et Getaround ne déclarent aucune licence dans leurs métadonnées ni dans le PAN
(vérification du 21 octobre 2026). Les autres mentions « à vérifier » et la licence spécifique
TCL doivent aussi être résolues auprès des producteurs. Un flux accessible n'est pas une
autorisation de redistribution. Toutes les couches ont été conservées conformément à la demande,
sans modifier l'original. Ne pas ouvrir publiquement ce dossier sans lever ces réserves.</aside>
<h2>Cartographie et logiciels</h2><p>OpenStreetMap et contributeurs : ODbL 1.0,
<a href="https://www.openstreetmap.org/copyright">attribution et conditions</a>.
Réseau OSM dérivé : tracés piétons inclus dans index.html, disponibles avec leur provenance.
IGN / Géoplateforme : Plan IGN et photographies, Licence Ouverte, crédits maintenus
sur les cartes; <a href="https://cartes.gouv.fr/cgu/">conditions du service</a>.
Les tuiles visibles sont demandées directement à IGN; pas de cache massif ni de proxy.
Repli vectoriel local si indisponibilité. Aucun suivi analytique ajouté.</p>
<p>Leaflet BSD-2-Clause, MarkerCluster MIT, Plotly MIT. Notices originales conservées dans
l'HTML historique et licences distribuées dans licences/.</p>
<h2>Données, instantanés et confidentialité</h2><p>INSEE : données agrégées à 200 m,
champ fiscal et millésime non confirmé, pas de ménages individuels.
Vérifier la provenance exacte du CSV initial avant diffusion comme donnée officielle.
Les positions de véhicules sont des instantanés de flux publics, pas des disponibilités en temps réel.
Aucun nom d'usager, trajet personnel, réservation ou clé d'API applicative identifié.
La revue ne certifie pas l'absence de toute donnée réidentifiable : Getaround peut concerner
des voitures de particuliers. Cette question fait partie des réserves avant publication.</p>
<table><thead><tr><th>Source</th><th>Licence déclarée / réserve</th><th>Producteur</th></tr></thead>
<tbody>__ROWS__</tbody></table><p>Le détail technique est dans
<a href="publication_audit.json">publication_audit.json</a>. Les PDF financiers restent chez leurs
éditeurs; liens, pages et empreintes sont consultables dans le dashboard, sans republication
intégrale des documents.</p></html>""".replace("__ROWS__", rows)
    destination = root / "deploy"
    expected = {"index.html", "lyon_mobility_existing.html", "publication.html",
                "publication_audit.json", "manifest.json", "exports", "licences"}
    if destination.exists():
        unexpected = {p.name for p in destination.iterdir()} - expected
        expected_files = (expected - {"exports", "licences"}) | {
            "exports/" + name for name in DOWNLOADS} | {"licences/" + name for name in LICENSES}
        unexpected |= {str(p.relative_to(destination)).replace("\\", "/")
                       for p in destination.rglob("*") if p.is_file()} - expected_files
        if unexpected:
            raise ValueError(f"Fichiers deploy inconnus, aucun effacement automatique : {unexpected}")
    (destination / "exports").mkdir(parents=True, exist_ok=True)
    (destination / "licences").mkdir(exist_ok=True)
    (destination / "index.html").write_text(document, encoding="utf-8")
    shutil.copy2(historical, destination / historical.name)
    for name in DOWNLOADS:
        shutil.copy2(decision / name, destination / "exports" / name)
    vendor = Path(__file__).parent / "assets" / "vendor"
    for name in LICENSES:
        shutil.copy2(vendor / name, destination / "licences" / name)
    (destination / "publication.html").write_text(notice, encoding="utf-8")
    (destination / "publication_audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        str(path.relative_to(destination)).replace("\\", "/"):
            dict(bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        for path in sorted(destination.rglob("*")) if path.is_file() and path.name != "manifest.json"}
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return destination


if __name__ == "__main__":
    print(build_deploy())
