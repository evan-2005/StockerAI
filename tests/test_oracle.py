import unittest
from datetime import date, timedelta
from itertools import product

from policy.oracle import plan_oracle


def example(demand, *, initial=0, lead=1, cap=2, margin=10, holding=1, fee=4, paused=()):
    dates = [(date(2026, 12, 2) + timedelta(days=i)).isoformat() for i in range(len(demand))]
    scenario = {
        "horizon": {"start": dates[0], "end": dates[-1]},
        "skus": [{"id": "C", "lead_time_days": lead, "initial_stock": initial, "margin_per_unit": margin}],
        "seller": {"supplier_cap": {"C": cap}},
        "cost_model": {"holding_cost_per_unit_day": holding, "order_fixed_cost": fee},
    }
    world = [{"date": day, "items": [{"demand": units, "paused": i in paused}]}
             for i, (day, units) in enumerate(zip(dates, demand))]
    return scenario, world


class OracleTests(unittest.TestCase):
    def test_december_deadline_depends_on_scored_horizon(self):
        scenario, world = example([0] * 10 + [24], lead=10, cap=40)
        for point, expected in [("2026-12-02", 24), ("2026-12-04", 0)]:
            self.assertEqual(plan_oracle(scenario, world, [(point, "C")]), [
                {"date": point, "sku": "C", "orderQty": expected, "model_input": None, "cited_records": []}
            ])
        scenario["horizon"]["end"] = "2026-12-04"
        self.assertEqual([row["orderQty"] for row in plan_oracle(scenario, world[:3])], [0, 0, 0])

    def test_cost_tradeoffs_and_order_limits(self):
        cases = [
            ([0, 1, 1], {}, [2, 0, 0]),  # pay one fee and hold one unit overnight
            ([0, 0, 4], {}, [2, 2, 0]),  # cap forces an early partial delivery
            ([0, 1], {"margin": 3}, [0, 0]),  # the order would cost more than the lost sale
            ([0, 1], {"margin": 4}, [0, 0]),  # tied cost favors no order
            ([2, 5, 2], {"initial": 4, "paused": [1]}, [0, 0, 0]),  # closure preserves stock
        ]
        for demand, options, expected in cases:
            with self.subTest(demand=demand, options=options):
                scenario, world = example(demand, **options)
                self.assertEqual([row["orderQty"] for row in plan_oracle(scenario, world)], expected)

    def test_matches_exhaustive_search(self):
        # Independent forward simulator enumerates every feasible order combination.
        for demand in product((0, 1, 3), repeat=4):
            for initial, lead, paused in [(0, 1, ()), (1, 2, (1,)), (5, 1, (2,))]:
                scenario, world = example(demand, initial=initial, lead=lead, paused=paused,
                                          holding=0.25, fee=3, margin=4)
                decision_days = (0, 1, 2)
                points = [(world[i]["date"], "C") for i in decision_days]
                choices = [range(3) if i in decision_days and i not in paused else (0,) for i in range(4)]

                def replay(orders):
                    stock = initial
                    total = 0
                    for day, needed in enumerate(demand):
                        if day >= lead:
                            stock += orders[day - lead]
                        sold = 0 if day in paused else min(stock, needed)
                        stock -= sold
                        total += (needed - sold) * 400 + stock * 25 + bool(orders[day]) * 300
                    return total

                actual = tuple(row["orderQty"] for row in plan_oracle(scenario, world, points)) + (0,)
                with self.subTest(demand=demand, initial=initial, lead=lead):
                    self.assertTrue(all(q in options for q, options in zip(actual, choices)))
                    self.assertEqual(replay(actual), min(map(replay, product(*choices))))

    def test_rejects_partial_world_and_unknown_decision_points(self):
        scenario, world = example([0, 2])
        with self.assertRaisesRegex(ValueError, "horizon"):
            plan_oracle(scenario, world[1:])
        with self.assertRaisesRegex(ValueError, "Decision point"):
            plan_oracle(scenario, world, [("2026-12-02", "unknown")])
        self.assertEqual(plan_oracle(scenario, world, []), [])
