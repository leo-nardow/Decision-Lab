"""Optional real Edge browser validation, independent of the ETL dependencies."""

import json
from collections import Counter
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / "data" / "metadata" / "lyon_ui_validation"
    output.mkdir(parents=True, exist_ok=True)
    page_errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.goto((ROOT / "data" / "processed" / "visualizations" /
                   "lyon_mobility_dashboard.html").as_uri(), wait_until="networkidle", timeout=90000)
        page.wait_for_selector(".leaflet-tile-loaded", timeout=30000)
        page.wait_for_selector("#modes-chart .plotly", timeout=30000)
        assert page.locator("h1").inner_text() == "Lyon — Observatoire de la mobilité"
        data = page.evaluate("JSON.parse(document.getElementById('observatory-data').textContent)")
        places = [p for p in data["points"] if p["object_kind"] != "vehicle"]
        cell_counts = Counter(p["cell_id"] for p in places if p.get("cell_id"))
        dense_expected = sorted(
            (f["properties"] for f in data["cells"]["features"] if
             f["properties"]["boundary_class"] == "inclus" and f["properties"]["density_km2"] > 20000
             and cell_counts[f["properties"]["idcar_200m"]] <= 1),
            key=lambda p: -p["density_km2"])
        shown_ids = page.locator("#dense-cells tbody tr td:first-child").all_inner_texts()
        assert shown_ids == [p["idcar_200m"] for p in dense_expected[:12]]
        citiz = sum(p["mode"] == "citiz" for p in places)
        page.locator('[data-preset="citiz"]').click()
        page.wait_for_timeout(500)
        assert page.locator("#map-count").inner_text().startswith(f"{citiz} lieux")
        assert page.evaluate("document.getElementById('modes-chart').data[0].x.reduce((a,b)=>a+b,0)") == citiz
        page.locator(".pin").first.click()
        assert "Source officielle" in page.locator(".leaflet-popup-content").inner_text()
        assert "Capacité" in page.locator(".leaflet-popup-content").inner_text()
        page.locator(".leaflet-popup-close-button").click()
        page.locator('[data-preset="population"]').click()
        assert page.locator("#map-count").inner_text().startswith("0 lieux")
        assert "population seule" in page.locator("#modes-chart").inner_text()
        assert "Activez un mode" in page.locator("#dense-cells").inner_text()
        page.locator('[data-preset="transit"]').click()
        page.locator("#historical-toggle").uncheck()
        page.wait_for_timeout(500)
        assert "Archive 2022 désactivée" in page.locator("#kpi-grid").inner_text()
        rail = sum(p["mode"] == "rail" for p in places)
        assert page.locator("#map-count").inner_text().startswith(f"{rail} lieux")
        page.locator('[data-preset="shared"]').click()
        page.locator("#vehicles-toggle").check()
        page.wait_for_timeout(500)
        page.locator("#district").select_option("3")
        page.wait_for_timeout(500)
        assert "Lyon 3e" in page.locator("#map-count").inner_text()
        page.locator('[data-preset="all"]').click()
        page.locator("#district").select_option("")
        page.locator("#vehicles-toggle").uncheck()
        page.locator("#historical-toggle").check()
        page.wait_for_timeout(1000)
        page.screenshot(path=str(output / "observatory_desktop.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(800)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        page.screenshot(path=str(output / "observatory_mobile.png"), full_page=True)
        assert not page_errors, page_errors
        result = {"status": "passed", "checks": [
            "Leaflet et tuiles charges", "KPI et graphique filtres Citiz",
            "population seule sans graphique trompeur", "TCL historique desactive sans faux zero",
            "vehicules distincts", "filtre arrondissement", "responsive 390 px", "aucune erreur JavaScript",
            "fiche station cliquable", "carreaux denses a faible presence avec seuils exacts",
        ], "citiz_stations": citiz, "browser": "Microsoft Edge headless"}
        (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=True))
        browser.close()


if __name__ == "__main__":
    main()
