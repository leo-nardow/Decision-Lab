"""Integration assertions on every real budget scenario and exported relation."""

import json
import math
from pathlib import Path

import pandas as pd

from src.lyon.decision import input_signature
from src.utils.downloader import file_hash

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / "data" / "processed" / "lyon_decision"
    data = json.loads((output / "decision.json").read_text(encoding="utf-8"))
    assert data["input_signature"] == input_signature(ROOT)[0]
    assert all(file_hash(output / name) == digest for name, digest in data["output_hashes"].items())
    cells = pd.read_csv(output / "accessibility_cells.csv").set_index("idcar_200m")
    usable = cells.boundary_class.eq("inclus") & cells.routing_status.eq("ok") & cells.population.gt(0)
    population = cells.loc[usable].population.to_dict()
    baseline = set(cells.index[usable & cells.citiz_covered.eq(1)])
    priority = set(cells.index[usable & cells.priority_zone])
    relations = pd.read_csv(output / "walking_access.csv")
    assert not relations.duplicated(["cell_id", "place_uid"]).any()
    assert relations.distance_m.between(0, 375+1e-8).all()
    assert relations.walking_seconds.between(0, 300+1e-8).all()
    assert (relations.distance_m/1.25-relations.walking_seconds).abs().max() < 1e-8
    options = relations.loc[~relations.historical].groupby("cell_id").place_uid.nunique()
    for identifier, row in cells.loc[usable].iterrows():
        assert row.options_5min == options.get(identifier, 0)
        assert math.isclose(row.accessibility_index, row.options_5min/row.population, abs_tol=1e-12)
    unknown = cells.routing_status.ne("ok")
    assert cells.loc[unknown, "options_5min"].isna().all()
    candidates = {c["id"]: c for c in data["candidates"]}
    for candidate in candidates.values():
        assert set(candidate["covered_cells"]) <= population.keys()
        assert set(candidate["new_cells"]) == set(candidate["covered_cells"]) - baseline
        assert math.isclose(candidate["standalone_new_population"],
                            sum(population[k] for k in candidate["new_cells"]))
    for scenario in data["scenarios"]:
        assert math.isclose(scenario["optimized"]["spent_eur"],
                            scenario["total_capex_eur"] + 3*scenario["total_annual_opex_eur"])
        for method in ("optimized", "reference"):
            largest = next(s for s in data["scenarios"] if s["key"] ==
                           f"bas:{scenario['equity_weight']}:420000")[method]["selected"]
            chosen = scenario[method]["selected"]
            assert [s["id"] for s in chosen] == [s["id"] for s in largest[:len(chosen)]]
        for method in ("optimized", "reference"):
            result = scenario[method]
            assert 0 <= result["spent_eur"] <= scenario["budget_eur"]
            union, spent = set(), 0
            for selection in result["selected"]:
                candidate = candidates[selection["id"]]
                newly = set(candidate["new_cells"]) - union
                assert newly == set(selection["new_cells"])
                assert math.isclose(selection["marginal_population"], sum(population[k] for k in newly))
                union |= newly
                spent += selection["cost_eur"]
                assert math.isclose(selection["cumulative_population"], sum(population[k] for k in union))
                assert selection["cost_eur"] == (scenario["capex_per_site_eur"] +
                                                 3*scenario["annual_opex_per_site_eur"])
            assert math.isclose(result["spent_eur"], spent + result["project_fixed_eur"])
            assert set(result["covered_cells"]) == union
            assert math.isclose(result["population"], sum(population[k] for k in union))
            assert result["project_fixed_eur"] == (scenario["project_fixed_eur"] if union else 0)
            if union:
                assert math.isclose(result["cost_per_person"], result["spent_eur"]/result["population"])
            assert math.isclose(result["priority_population"], sum(population[k] for k in union & priority))
            if spent:
                equity = sum(s["cost_eur"] for s in result["selected"] if candidates[s["id"]]["priority_zone"])/spent
                assert math.isclose(result["equity_investment_share"], equity)
            else:
                assert result["equity_investment_share"] is None
        assert scenario["gain_population"] == scenario["optimized"]["population"]-scenario["reference"]["population"]
    assert all(c["avoided_tonnes_co2e"] is None for c in data["carbon"])
    default = next(s for s in data["scenarios"] if s["key"] == data["default_key"])
    assert [candidates[s["id"]]["name"] for s in default["optimized"]["selected"][:5]] == [
        "Rue Saint-Fulbert", "Boulevard Jean XXIII", "Rue du Dauphiné",
        "Rue Challemel-Lacour", "Rue Seignemartin"]
    historical = json.loads((ROOT / "data" / "metadata" / "decision_historical.json").read_text())
    assert file_hash(ROOT / historical["file"]) == historical["sha256"]
    result = dict(status="passed", scenarios=len(data["scenarios"]),
                  candidates=len(candidates), routed_cells=int(usable.sum()), walking_relations=len(relations),
                  checks=["seuil 300 secondes", "indice exact", "NULL conserves", "frontaliers exclus",
                          "couts et budgets", "gains marginaux et unions", "reference comparable",
                          "equite", "CO2 non invente", "SHA-256 historique",
                          "classement marginal invariant a nombre de sites egal",
                          "cinq premiers sites historiques preserves"])
    path = ROOT / "data" / "metadata" / "decision_output_validation.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
