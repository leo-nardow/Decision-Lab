"""Transparent budgeted maximum coverage; all gains are unions of grid IDs."""

import math
from src.lyon.economics import DEFAULT_ECONOMICS, cost_totals


def validate_inputs(candidates, population, budget, costs):
    if not math.isfinite(budget) or budget < 0:
        raise ValueError("Budget negatif ou non fini.")
    ids = [c["id"] for c in candidates]
    if len(ids) != len(set(ids)):
        raise ValueError("Candidats dupliques.")
    if any(not math.isfinite(p) or p < 0 for p in population.values()):
        raise ValueError("Population invalide.")
    for candidate in candidates:
        if not set(candidate["new_cells"]) <= population.keys():
            raise ValueError("Carreau candidat absent du perimetre de population.")
        cost = costs[candidate["id"]]
        if not math.isfinite(cost) or cost <= 0:
            raise ValueError("Cout absent, nul ou invalide.")


def select_sites(candidates, population, budget, costs, priority_cells=(), equity_weight=0,
                 reference=False):
    """Greedy marginal weighted gain/cost vs fixed stand-alone gain/cost ranking."""
    validate_inputs(candidates, population, budget, costs)
    if not math.isfinite(equity_weight) or equity_weight < 0:
        raise ValueError("Poids d'equite invalide.")
    priority = set(priority_cells)
    weighted = {k: v * (1 + equity_weight * (k in priority)) for k, v in population.items()}
    candidates = sorted(candidates, key=lambda c: c["id"])
    remaining = list(candidates)
    covered, selected, spent = set(), [], 0
    if reference:
        remaining.sort(key=lambda c: (-sum(population[k] for k in set(c["new_cells"])) /
                                     costs[c["id"]], c["id"]))
    while remaining:
        affordable = [c for c in remaining if spent + costs[c["id"]] <= budget + 1e-8]
        if not affordable:
            break
        if reference:
            best = affordable[0]
        else:
            best = min(affordable, key=lambda c: (
                -sum(weighted[k] for k in set(c["new_cells"]) - covered) / costs[c["id"]],
                c["id"]))
        remaining.remove(best)
        new = set(best["new_cells"]) - covered
        gain = sum(population[k] for k in new)
        if gain <= 0:
            continue
        covered |= new
        spent += costs[best["id"]]
        selected.append(dict(
            id=best["id"], rank=len(selected)+1, cost_eur=costs[best["id"]],
            marginal_population=gain, cumulative_population=sum(population[k] for k in covered),
            new_cells=sorted(new), priority_population=sum(population[k] for k in new & priority),
            reason="gain marginal de couverture Citiz par euro" +
                   (" pondere par l'equite" if equity_weight and not reference else "")
                   if not reference else "couverture individuelle par euro, classement fixe",
        ))
    total = sum(population[k] for k in covered)
    priority_spent = sum(s["cost_eur"] for s in selected
                         if next(c for c in candidates if c["id"] == s["id"])["priority_zone"])
    return dict(selected=selected, population=total, covered_cells=sorted(covered),
                spent_eur=spent, unspent_eur=budget-spent,
                cost_per_person=spent/total if total > 0 else None,
                equity_investment_share=priority_spent/spent if spent else None,
                priority_population=sum(population[k] for k in covered & priority))


def evaluate_scenario(candidates, population, budget, priority_cells, economics=None,
                      cost_scenario="central", equity_weight=0):
    economics = economics or DEFAULT_ECONOMICS
    totals = cost_totals(economics, cost_scenario)
    capex = totals["site", "initial"]
    annual = totals["site", "annual"]
    cost = capex + annual * economics["horizon_years"]
    fixed = totals["project", "initial"] + totals["project", "annual"] * economics["horizon_years"]
    costs = {c["id"]: cost for c in candidates}
    if not math.isfinite(budget) or budget < 0:
        raise ValueError("Budget negatif ou non fini.")

    def select(reference=False):
        result = select_sites(candidates, population, max(0, budget-fixed), costs,
                              priority_cells, equity_weight, reference=reference)
        result["site_spent_eur"] = result["spent_eur"]
        result["project_fixed_eur"] = fixed if result["selected"] else 0
        result["spent_eur"] += result["project_fixed_eur"]
        result["unspent_eur"] = budget - result["spent_eur"]
        result["cost_per_person"] = (result["spent_eur"]/result["population"]
                                     if result["population"] else None)
        # Common costs allocated pro rata to sites preserve the investment share.
        return result

    optimized, baseline = select(), select(reference=True)
    gain = optimized["population"] - baseline["population"]
    count = len(optimized["selected"])
    return dict(budget_eur=budget, cost_scenario=cost_scenario, equity_weight=equity_weight,
                tax_basis="HT", site_cost_eur=cost, project_fixed_eur=fixed,
                capex_per_site_eur=capex, annual_opex_per_site_eur=annual,
                optimized=optimized, reference=baseline, gain_population=gain,
                gain_percent=100*gain/baseline["population"] if baseline["population"] else None,
                total_capex_eur=count*capex + (totals["project", "initial"] if count else 0),
                total_annual_opex_eur=count*annual + (totals["project", "annual"] if count else 0))


def carbon_scenarios(new_population):
    """No emission result without validated substitution and service factors."""
    return [dict(
        name=name, adoption_share=adoption, substituted_km_per_adopter_year=km,
        potential_adopters=new_population*adoption, horizon_years=1,
        substituted_km_year=new_population*adoption*km, avoided_tonnes_co2e=None,
        replaced_mode="voiture particuliere, hypothese non observee",
        replaced_factor_kgco2e_km=None, service_factor_kgco2e_km=None,
        status="non chiffrable : facteurs valides et report modal manquants",
        formula="population * adoption * km substitues * (facteur remplace - facteur service) / 1000",
        limitation="pas un bilan net; fabrication, deplacements induits et exploitation a valider",
    ) for name, adoption, km in (("minimum", 0.005, 1000), ("central", 0.02, 2500),
                                 ("maximum", 0.05, 4000))]
