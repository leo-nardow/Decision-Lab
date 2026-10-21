import json
import math
import tempfile
import unittest
from pathlib import Path

import geopandas as gpd
from pyproj import Transformer
from shapely import Point, box

from src.lyon.accessibility import compute_accessibility
from src.lyon.local_sources import integrate_local
from src.lyon.recommendations import carbon_scenarios, evaluate_scenario, select_sites
from src.lyon.economics import DEFAULT_ECONOMICS
from src.lyon.walking import WalkingNetwork, walkable


def graph(coordinates, edges):
    convert = Transformer.from_crs(2154, 4326, always_xy=True)
    elements = []
    for i, (x, y) in coordinates.items():
        lon, lat = convert.transform(845000+x, 6520000+y)
        elements.append(dict(type="node", id=i, lon=lon, lat=lat))
    for i, (nodes, tags) in enumerate(edges):
        elements.append(dict(type="way", id=i+100, nodes=nodes,
                             tags={"highway": "residential", **tags}))
    return WalkingNetwork({"elements": elements})


class WalkingTests(unittest.TestCase):
    def test_no_private_motorway_or_foot_forbidden(self):
        for tags in ({"highway": "motorway"}, {"highway": "path", "foot": "no"},
                     {"highway": "residential", "access": "private"}):
            self.assertFalse(walkable(tags))
        self.assertTrue(walkable({"highway": "path", "access": "private", "foot": "yes"}))

    def test_same_edge_exact_five_minute_threshold(self):
        net = graph({1: (0, 0), 2: (1000, 0)}, [([1, 2], {})])
        origin = dict(edge=0, offset=0, connector=0)
        distances = net.distances(origin, 375)
        target = dict(edge=0, offset=375, connector=0)
        self.assertAlmostEqual(net.distance_to(origin, target, distances), 375)
        target["offset"] = 375.01
        self.assertGreater(net.distance_to(origin, target, distances), 375)

    def test_candidates_do_not_use_bridges_tunnels_or_roundabouts(self):
        net = graph({1: (0, 0), 2: (100, 0), 3: (0, 10), 4: (100, 10),
                     5: (0, 20), 6: (100, 20), 7: (0, 30), 8: (100, 30)},
                    [([1, 2], {"bridge": "yes"}), ([3, 4], {"tunnel": "yes"}),
                     ([5, 6], {"junction": "roundabout"}), ([7, 8], {})])
        self.assertEqual(net.site_edges, [3])
        self.assertEqual(net.candidate_snap(Point(845050, 6520000))["edge"], 3)

    def test_connectors_are_paid_and_far_origins_are_unknown(self):
        net = graph({1: (0, 0), 2: (500, 0)}, [([1, 2], {})])
        origin = dict(edge=0, offset=10, connector=20)
        target = dict(edge=0, offset=345, connector=20)
        self.assertEqual(net.distance_to(origin, target, net.distances(origin, 375)), 375)
        self.assertIsNone(net.snap(Point(845250, 6520100), 75))

    def test_disconnected_bank_is_not_a_radius(self):
        net = graph({1: (0, 0), 2: (100, 0), 3: (0, 30), 4: (100, 30)},
                    [([1, 2], {}), ([3, 4], {})])
        origin = dict(edge=0, offset=50, connector=0)
        target = dict(edge=1, offset=50, connector=0)
        self.assertGreater(net.distance_to(origin, target, net.distances(origin, 375)), 375)

    def test_detour_counts_real_topology(self):
        net = graph({1: (0, 0), 2: (0, 200), 3: (100, 200), 4: (100, 0)},
                    [([1, 2, 3, 4], {})])
        origin = dict(edge=0, offset=0, connector=0)
        target = dict(edge=2, offset=200, connector=0)
        self.assertGreater(net.distance_to(origin, target, net.distances(origin, 375)), 375)

    def test_oneway_foot_is_respected_but_car_oneway_is_not(self):
        for tags, reverse_allowed in (({"oneway": "yes"}, True),
                                      ({"oneway:foot": "yes"}, False)):
            net = graph({1: (0, 0), 2: (100, 0)}, [([1, 2], tags)])
            origin = dict(edge=0, offset=80, connector=0)
            target = dict(edge=0, offset=20, connector=0)
            value = net.distance_to(origin, target, net.distances(origin, 375))
            self.assertEqual(math.isfinite(value), reverse_allowed)
            reverse = net.distances(target, 375, reverse=True)
            # Node 2 cannot reach an upstream target on a forward-only way.
            self.assertEqual(1 in reverse, reverse_allowed)

    def test_catchment_does_not_join_disconnected_edges(self):
        net = graph({1: (0, 0), 2: (1000, 0), 3: (0, 30), 4: (100, 30)},
                    [([1, 2], {}), ([3, 4], {})])
        lines = net.catchment(dict(edge=0, offset=500, connector=0), 375)
        self.assertAlmostEqual(sum(g.length for g in lines), 750, places=5)

    def test_zero_population_and_missing_origin_remain_null(self):
        net = graph({1: (0, 0), 2: (500, 0)}, [([1, 2], {})])
        cells = gpd.GeoDataFrame(
            {"idcar_200m": ["a", "b"], "population": [0., 100.]},
            geometry=[box(845000, 6519990, 845100, 6520010),
                      box(845000, 6520200, 845100, 6520220)], crs=2154)
        points = gpd.GeoDataFrame(
            {"uid": ["s", "old"], "mode": ["citiz", "bus"],
             "temporal_status": ["observed", "historical"]},
            geometry=[Point(845050, 6520000)]*2, crs=2154)
        result, _, _, _, relations = compute_accessibility(cells, points, net)
        self.assertEqual(result.loc[0, "options_5min"], 1)
        self.assertEqual(result.loc[0, "historical_options_2022"], 1)
        self.assertTrue(math.isnan(result.loc[0, "accessibility_index"]))
        self.assertTrue(math.isnan(result.loc[1, "options_5min"]))
        self.assertEqual(len(relations), 2)


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.pop = {"a": 100., "b": 90., "c": 80.5, "d": 10.}
        self.sites = [
            dict(id="A", new_cells=["a", "b"], priority_zone=False),
            dict(id="B", new_cells=["a", "d"], priority_zone=False),
            dict(id="C", new_cells=["c"], priority_zone=True),
        ]
        self.costs = dict(A=10., B=10., C=10.)

    def test_union_marginals_and_no_double_count(self):
        result = select_sites(self.sites, self.pop, 20, self.costs)
        self.assertEqual([s["id"] for s in result["selected"]], ["A", "C"])
        self.assertEqual(result["population"], 270.5)
        self.assertEqual(sum(s["marginal_population"] for s in result["selected"]), result["population"])
        self.assertEqual(result["selected"][-1]["cumulative_population"], result["population"])

    def test_reference_same_candidates_budget_and_costs(self):
        result = select_sites(self.sites, self.pop, 20, self.costs, reference=True)
        self.assertEqual([s["id"] for s in result["selected"]], ["A", "B"])
        self.assertEqual(result["population"], 200.)
        self.assertLessEqual(result["spent_eur"], 20)

    def test_empty_or_too_small_budget_is_not_divided_by_zero(self):
        for budget in (0, 9):
            result = select_sites(self.sites, self.pop, budget, self.costs)
            self.assertEqual(result["population"], 0)
            self.assertIsNone(result["cost_per_person"])
            self.assertIsNone(result["equity_investment_share"])

    def test_invalid_inputs_raise(self):
        for budget in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                select_sites(self.sites, self.pop, budget, self.costs)
        for cost in (0, -1, float("nan")):
            with self.assertRaises(ValueError):
                select_sites(self.sites, self.pop, 20, {**self.costs, "A": cost})

    def test_deterministic_under_permutation(self):
        a = select_sites(self.sites, self.pop, 20, self.costs)
        b = select_sites(list(reversed(self.sites)), self.pop, 20, self.costs)
        self.assertEqual(a, b)

    def test_equity_share_uses_site_zone_not_all_covered_people(self):
        result = select_sites(self.sites, self.pop, 20, self.costs, {"c"}, equity_weight=2)
        self.assertEqual(result["equity_investment_share"], .5)
        self.assertEqual(result["priority_population"], 80.5)

    def test_three_year_cost_and_reference_comparison(self):
        result = evaluate_scenario(self.sites, self.pop, 70900, {"c"})
        self.assertEqual(result["optimized"]["spent_eur"], 70900)
        self.assertEqual(result["total_capex_eur"], 20500)
        self.assertEqual(result["total_annual_opex_eur"], 16800)
        self.assertEqual(result["gain_population"], 70.5)

    def test_fixed_cost_activation_and_exact_affordability(self):
        for budget, count in ((0, 0), (23360, 0), (47129, 0), (47130, 1), (70900, 2)):
            for method in ("optimized", "reference"):
                result = evaluate_scenario(self.sites, self.pop, budget, {"c"})[method]
                self.assertEqual(len(result["selected"]), count)
                self.assertEqual(result["project_fixed_eur"], 23360 if count else 0)
                self.assertEqual(result["spent_eur"], count*23770 + (23360 if count else 0))
                self.assertEqual(result["unspent_eur"], budget-result["spent_eur"])
                if count:
                    self.assertEqual(result["cost_per_person"], result["spent_eur"]/result["population"])

    def test_sourced_scenarios_do_not_double_count_vehicle_or_station(self):
        for name, cost, fixed in (("bas", 21290, 0), ("central", 23770, 23360), ("haut", 29578, 23360)):
            result = evaluate_scenario(self.sites, self.pop, 210000, {"c"}, cost_scenario=name)
            self.assertEqual(result["site_cost_eur"], cost)
            self.assertEqual(result["project_fixed_eur"], fixed)
            self.assertEqual(result["tax_basis"], "HT")
            components = DEFAULT_ECONOMICS["cost_scenarios"][name]["components"]
            self.assertTrue(all(c["evidence"] for c in components))
            self.assertEqual(sum(c["amount_eur"] == 7250 for c in components), 1)
            self.assertEqual(result["optimized"]["spent_eur"],
                             result["total_capex_eur"]+3*result["total_annual_opex_eur"])

    def test_carbon_does_not_invent_factors_or_emission_savings(self):
        scenarios = carbon_scenarios(1000)
        self.assertEqual(len(scenarios), 3)
        self.assertTrue(all(s["avoided_tonnes_co2e"] is None for s in scenarios))


class LocalSourceTests(unittest.TestCase):
    def test_projections_are_versioned_context_not_allocated_to_cells(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "data" / "raw" / "local" / "datasets"
            folder.mkdir(parents=True)
            text = "DEP;LIBDEP;POP_2018;POP_2030\n69;Rhone;1800;1900\n"
            (folder / "projection.csv").write_text(text)
            (folder / "duplicate.csv").write_text(text)
            result = integrate_local(root)
            states = [s["status"] for s in result["sources"]]
            self.assertEqual(states.count("integre_contexte"), 1)
            self.assertEqual(states.count("doublon_exact_exclu"), 1)
            output = root / result["output"] / "department_projections.csv"
            self.assertEqual(len(output.read_text().splitlines()), 3)
            self.assertIn("aucune desagregation", output.read_text())
            self.assertEqual(integrate_local(root)["fingerprint"], result["fingerprint"])

    def test_missing_projection_value_is_an_error_not_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "data" / "raw" / "local"
            folder.mkdir(parents=True)
            (folder / "projection.csv").write_text("DEP;LIBDEP;POP_2030\n69;Rhone;\n")
            with self.assertRaises(ValueError):
                integrate_local(root)


if __name__ == "__main__":
    unittest.main()
