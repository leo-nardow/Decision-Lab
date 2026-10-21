"""Real Edge checks, including file:// operation and unavailable map services."""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from src.utils.downloader import file_hash

ROOT = Path(__file__).resolve().parents[1]


def main(document_url=None, output_folder=None):
    output = output_folder or ROOT / "data" / "metadata" / "decision_ui_validation"
    output.mkdir(parents=True, exist_ok=True)
    document = ROOT / "data" / "processed" / "visualizations" / "lyon_mobility_dashboard.html"
    payload = json.loads((ROOT / "data" / "processed" / "lyon_decision" / "decision.json").read_text(encoding="utf-8"))
    scenarios = {s["key"]: s for s in payload["scenarios"]}
    record = json.loads((ROOT / "data" / "metadata" / "decision_historical.json").read_text())
    assert file_hash(ROOT / record["file"]) == record["sha256"]
    errors, osm_tiles, checks = [], [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1512, "height": 1100}, device_scale_factor=1)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: osm_tiles.append(request.url)
                if "tile.openstreetmap.org" in request.url else None)
        local_failures = []
        if document_url:
            page.on("response", lambda response: local_failures.append(
                f"{response.status} {response.url}") if response.url.startswith(
                    document_url.rsplit("/", 1)[0]) and response.status >= 400 else None)
        page.goto(document_url or document.as_uri(), wait_until="domcontentloaded", timeout=90000)
        page.wait_for_selector('html[data-ready="true"]', timeout=30000)
        assert page.locator("#fatal-error").is_hidden()
        assert page.locator("#decision-kpis .kpi").count() == 6

        def expected(value, digits=1):
            return page.evaluate(
                "([v,d])=>new Intl.NumberFormat('fr-FR',{maximumFractionDigits:d}).format(v)",
                [value, digits])

        def check_scenario(key):
            result = scenarios[key]
            shown = page.locator("#decision-kpis .kpi").nth(1).locator("strong").inner_text()
            assert shown == "+" + expected(result["optimized"]["population"]), (shown, key)
            assert page.locator("#solution-value").inner_text() == expected(
                len(result["optimized"]["selected"]), 0) + " sites"
            assert "Non chiffré" in page.locator("#decision-kpis .kpi").nth(3).inner_text()
            cost = result["optimized"]["cost_per_person"]
            assert page.locator("#decision-kpis .kpi").nth(2).locator("strong").inner_text() == (
                "Non calculable" if cost is None else expected(cost, 2) + " € HT")
            if page.locator("#plan-method").input_value() == "optimized":
                assert page.locator("#site-list [data-site]").evaluate_all(
                    "els=>els.map(el=>el.dataset.site)") == [
                        selected["id"] for selected in result["optimized"]["selected"]]

        check_scenario(payload["default_key"])
        checks.append("six KPI exacts, CO2 explicitement non chiffre")
        page.wait_for_function(
            "['online','offline'].includes(document.querySelector('#summary-map .tile-status').dataset.state)",
            timeout=20000)
        page.screenshot(path=str(output / "summary_desktop.png"), full_page=True)
        page.locator('[data-view="optimisation"]').click()
        count = len(scenarios[payload["default_key"]]["optimized"]["selected"])
        assert page.locator("#site-list .site-card").count() == count
        page.locator("#site-list .site-card").first.click()
        assert "Rue Saint-Fulbert" in page.locator("#optimization-map .leaflet-popup-content").inner_text()
        assert "theorique" in page.locator("#optimization-map .leaflet-popup-content").inner_text()
        page.locator("#optimization-map .leaflet-popup-close-button").click()
        page.locator("#budget").evaluate(
            "el=>{el.value=100000;el.dispatchEvent(new Event('input',{bubbles:true}));}")
        check_scenario("central:0:100000")
        assert page.locator("#site-list .site-card").count() == len(
            scenarios["central:0:100000"]["optimized"]["selected"])
        page.locator("#cost-scenario").select_option("haut")
        check_scenario("haut:0:100000")
        page.locator("#equity").select_option("1")
        check_scenario("haut:1:100000")
        page.locator("#plan-method").select_option("reference")
        assert page.locator("#site-list .site-card").count() == len(
            scenarios["haut:1:100000"]["reference"]["selected"])
        page.locator("#plan-method").select_option("before")
        assert page.locator("#optimization-map .site-pin").count() == 0
        page.locator("#plan-method").select_option("optimized")
        page.locator("#budget").evaluate("el=>{el.value=0;el.dispatchEvent(new Event('input',{bubbles:true}));}")
        check_scenario("haut:1:0")
        assert "Ce budget ne finance aucun site" in page.locator("#site-list").inner_text()
        for cost in ("bas", "central", "haut"):
            page.locator("#cost-scenario").select_option(cost)
            for weight in (0, 1):
                page.locator("#equity").select_option(str(weight))
                for budget in (0, 40000, 50000, 210000, 420000):
                    page.locator("#budget").evaluate(
                        "(el,v)=>{el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}));}", budget)
                    check_scenario(f"{cost}:{weight}:{budget}")
        checks.append("30 combinaisons UI : trois couts, deux objectifs, cinq budgets, rangs et cout/habitant exacts")
        checks.append("budget, couts, equite, reference et avant/apres coherents avec Python, budget nul explicite")
        page.locator("#cost-scenario").select_option("central")
        page.locator("#equity").select_option("0")
        page.locator("#budget").evaluate("el=>{el.value=210000;el.dispatchEvent(new Event('input',{bubbles:true}));}")
        page.screenshot(path=str(output / "recommendations_desktop.png"), full_page=True)
        page.locator('[data-view="diagnostic"]').click()
        page.locator("#diagnostic-mode").select_option("citiz")
        sector = "Lyon 8e Arrondissement"
        page.locator("#diagnostic-sector").select_option(sector)
        view = payload["diagnostic_views"]["citiz:" + sector]
        assert page.locator("#diagnostic-stats .stat").nth(1).locator("strong").inner_text() == expected(
            view["covered_population"])
        assert page.locator("#diagnostic-stats .stat").nth(2).locator("strong").inner_text() == expected(
            view["uncovered_population"])
        page.locator("#diagnostic-mode").select_option("bus")
        assert "ARCHIVE 2022" in page.locator("#diagnostic-legend").inner_text()
        page.locator("#diagnostic-metric").select_option("priority")
        assert "seuil fixe" in page.locator("#diagnostic-legend").inner_text()
        checks.append("filtres diagnostic par mode et secteur, TCL historique isole, priorites explicites")
        page.locator('[data-view="analyse"]').click()
        assert "HT" in page.locator("#economics-details").inner_text()
        assert "23" in page.locator("#economics-details").inner_text()
        page.locator("#economics-sources").evaluate("el=>el.parentElement.open=true")
        assert page.locator("#economics-sources a").count() == 3
        assert "10000" in page.locator("#economics-sources").inner_text()
        checks.append("detail economique source, HT, forfait global SPLM et frais communs consultables")
        assert page.locator("#budget-chart svg").count() == 1
        assert page.locator("#carbon-details tbody tr").count() == 3
        page.locator('[data-view="historique"]').click()
        iframe = page.frame_locator("#legacy-frame")
        iframe.locator("#map").wait_for(timeout=45000)
        assert iframe.locator("h1").inner_text() == "Lyon — Observatoire de la mobilité"
        iframe.locator('[data-preset="citiz"]').click()
        legacy_data = iframe.locator("#observatory-data").text_content()
        legacy = json.loads(legacy_data)
        citiz_count = sum(p["mode"] == "citiz" and p["object_kind"] != "vehicle" for p in legacy["points"])
        assert iframe.locator("#map-count").inner_text().startswith(f"{citiz_count} lieux")
        checks.append("iframe historique reel, filtre Citiz intact, empreinte SHA-256 preservee")
        page.locator('[data-view="synthese"]').click()
        page.set_viewport_size({"width": 390, "height": 844})
        for view in ("synthese", "diagnostic", "optimisation", "analyse", "historique"):
            page.locator(f'[data-view="{view}"]').click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"), view
        page.locator('[data-view="synthese"]').click()
        page.screenshot(path=str(output / "summary_mobile.png"), full_page=True)
        checks.append("cinq vues responsives a 390 px")
        assert not errors, errors
        assert not osm_tiles, osm_tiles
        offline = browser.new_page(viewport={"width": 1440, "height": 1000})
        offline.on("pageerror", lambda error: errors.append(str(error)))
        offline.route("https://**/*", lambda route: route.abort())
        offline.goto(document_url or document.as_uri(), wait_until="domcontentloaded", timeout=90000)
        offline.wait_for_selector('html[data-ready="true"]')
        offline.wait_for_function(
            "document.querySelector('#summary-map .tile-status').dataset.state==='offline'",
            timeout=20000)
        assert offline.locator("#summary-map .leaflet-interactive").count() > 0
        assert offline.locator("#decision-kpis .kpi").count() == 6
        offline.locator('[data-view="optimisation"]').click()
        assert offline.locator("#site-list .site-card").count() == count
        offline.locator('[data-view="diagnostic"]').click()
        offline.wait_for_function("""() => {
            const canvas=document.querySelector('#diagnostic-map canvas');
            return canvas && canvas.width > 0 &&
              canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data
                .some((v,i)=>i%4===3 && v>0);
        }""")
        offline.locator('[data-view="historique"]').click()
        legacy_offline = offline.frame_locator("#legacy-frame")
        legacy_offline.locator("#map").wait_for(timeout=45000)
        legacy_offline.locator('[data-preset="citiz"]').click()
        assert legacy_offline.locator("#map-count").inner_text().startswith(f"{citiz_count} lieux")
        legacy_offline.locator('[data-preset="population"]').click()
        assert legacy_offline.locator("#map-count").inner_text().startswith("0 lieux")
        legacy_offline.locator('[data-preset="transit"]').click()
        legacy_offline.locator("#historical-toggle").uncheck()
        assert "Archive 2022 désactivée" in legacy_offline.locator("#kpi-grid").inner_text()
        legacy_offline.locator('[data-preset="shared"]').click()
        legacy_offline.locator("#vehicles-toggle").check()
        legacy_offline.locator("#district").select_option("3")
        assert "Lyon 3e" in legacy_offline.locator("#map-count").inner_text()
        checks.append("historique hors services externes : population, TCL archive, vehicules et arrondissement")
        if document_url:
            offline.locator('[data-view="analyse"]').click()
            links = offline.locator(".export-panel a").evaluate_all("els=>els.map(a=>a.href)")
            for url in links:
                response = offline.request.get(url)
                assert response.status == 200, url
                assert "," in response.text().splitlines()[0], url
            checks.append("cinq exports CSV telecharges en HTTP, chemins relatifs sous prefixe")
        assert not errors, errors
        assert not local_failures, local_failures
        offline.screenshot(path=str(output / "offline_desktop.png"), full_page=True)
        checks.append("sans aucun service externe : cartes vectorielles, KPI et recommandations utilisables")
        result = dict(status="passed", browser="Microsoft Edge headless", checks=checks,
                      historical_sha256=record["sha256"], javascript_errors=errors,
                      osm_tile_requests=osm_tiles, local_http_errors=local_failures,
                      document_url=document_url or document.as_uri())
        (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=True))
        browser.close()


if __name__ == "__main__":
    main()
