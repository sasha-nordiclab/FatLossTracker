"""Checks the formulas against numeric examples from the book and the cycle logic on synthetic data.

Run:  python3 -m unittest discover -s tests
"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flt import core  # noqa: E402


class BookExamples(unittest.TestCase):
    def test_harris_benedict(self):  # ch. 6
        self.assertAlmostEqual(core.bmr_harris_benedict("m", 100, 182, 25), 2159.555, places=2)
        self.assertAlmostEqual(core.bmr_harris_benedict("f", 60, 152.4, 25), 1366.29, places=1)

    def test_muller(self):  # ch. 6: 100 kg / 15% and 60 kg / 15%
        self.assertAlmostEqual(core.bmr_muller("m", 100, 15, 25), 2087.315, places=2)
        self.assertAlmostEqual(core.bmr_muller("f", 60, 15, 25), 1369.679, places=2)

    def test_deficit_factor_matches_table2(self):
        for frac, book in ((0.5, 645), (0.6, 740), (0.7, 834), (0.8, 930), (0.9, 1024)):
            self.assertAlmostEqual(core.deficit_factor(frac), book, delta=1.0)

    def test_deficit_examples(self):
        # man, 100 kg, 0.6%/week, 80/20 → 558 kcal/day
        self.assertAlmostEqual(0.6 * core.deficit_factor(0.8), 558, delta=1)
        # woman, 90 kg, 1%/week, 90/10 → 922 kcal/day
        self.assertAlmostEqual(0.9 * core.deficit_factor(0.9), 922, delta=1)

    def test_maintenance_trial_and_error(self):
        # 2400 kcal, −1 kg of pure fat in 4 weeks → ≈ 2680
        self.assertAlmostEqual(core.maintenance_from_data(2400, -1 / 4, core.deficit_factor(1.0)), 2680, delta=1)
        # 3600 kcal, +2.5 kg in 4 weeks (75% fat) → ≈ 3049
        self.assertAlmostEqual(core.maintenance_from_data(3600, 2.5 / 4, core.deficit_factor(0.75)), 3049, delta=1)
        # ch. 11: −0.6 kg/week on 1770 kcal, deficit factor 834 → 2270
        self.assertAlmostEqual(core.maintenance_from_data(1770, -0.6, 834), 2270, delta=1)

    def test_weight_to_lose(self):
        self.assertAlmostEqual(core.weight_to_lose(100, 20, 10, 0.8), 12.5)
        self.assertAlmostEqual(core.weight_to_lose(90, 36, 20, 0.9), 16.0)

    def test_fat_fraction_table(self):
        self.assertEqual(core.book_fat_fraction("m", 17.5), 0.8)   # normal category, protein + resistance training → 930
        self.assertEqual(core.book_fat_fraction("m", 17.5, True, False), 0.7)  # → 834
        self.assertEqual(core.book_fat_fraction("m", 8), 0.7)
        self.assertEqual(core.book_fat_fraction("f", 36), 0.9)

    def test_protein_and_macros(self):
        self.assertEqual(core.protein_range(30, True), (2.2, 2.4))
        self.assertEqual(core.protein_range(37, True), (2.4, 2.8))
        self.assertEqual(core.protein_range(45, False), (2.3, 2.6))
        m = core.macros(2019, 190, 0.6)  # ch. 9: 190 P / ~190 C / ~55 F
        self.assertAlmostEqual(m["carbs"], 189, delta=1)
        self.assertAlmostEqual(m["fat"], 56, delta=1)

    def test_plateau_adjust(self):
        # 175 P / 100 C / 35 F = 1415 kcal; −5% of C+F
        self.assertAlmostEqual(core.plateau_adjust(1415, 175, 5), 700 + 715 * 0.95)


def make_log(start, days, w0, per_week, kcal=2000, protein=150, bf=18.0, noise=(0.3, -0.2, 0.1, -0.3, 0.2, 0.0, -0.1)):
    log = {}
    for i in range(days):
        d = start + timedelta(days=i)
        log[d.isoformat()] = {"weight": round(w0 - per_week * i / 7 + noise[i % 7], 2), "bf": bf,
                              "kcal": kcal, "protein": protein}
    return log


class CycleLogic(unittest.TestCase):
    start = date(2026, 1, 5)  # Monday
    profile = {"sex": "m", "birth_year": 1990, "height": 180, "activity": 1.55, "goal_weight": 70}

    def cycle(self, **kw):
        c = {"id": "t", "start": self.start.isoformat(), "weeks": ["cut"] * 4, "rate_pct": 0.7,
             "maintenance": 2600, "coef": 840, "protein_per_lbm": 2.4}
        c.update(kw)
        return c

    def test_on_plan(self):
        # 75 kg, target 0.7% = 0.525 kg/week; actually losing 0.5 kg/week on 2180 kcal
        log = make_log(self.start - timedelta(days=7), 35, 75.25, 0.5, kcal=2180, protein=150)
        a = core.analyze_cycle(self.cycle(), log, self.profile, today=self.start + timedelta(days=28))
        p = a["params"]
        self.assertEqual(p["start_weight_source"], "auto")
        self.assertAlmostEqual(p["start_weight"], 75.0, delta=0.05)
        self.assertAlmostEqual(p["kg_week"], 0.525, delta=0.005)
        self.assertAlmostEqual(p["target_cut"], 2600 - 0.525 * 840, delta=3)
        for w in a["weeks"]:
            self.assertAlmostEqual(w["delta"], -0.5, delta=0.02)
            self.assertEqual(w["verdict"]["level"], "good")
            self.assertEqual(w["earned"], 5, w["achievements"])
        self.assertAlmostEqual(a["trend"]["kg_week"], -0.5, delta=0.03)
        # maintenance = 2180 + 0.5 × 840 = 2600
        self.assertAlmostEqual(a["tdee"]["by_trend"], 2600, delta=30)
        self.assertAlmostEqual(a["tdee"]["by_avg"], 2600, delta=10)
        self.assertEqual(a["summary"]["earned"], 25)
        # to the 70 kg goal: ~3 kg at an actual 0.5 kg/week ≈ 6 weeks
        self.assertAlmostEqual(a["forecast"]["fact"]["weeks"], 6, delta=0.6)

    def test_plan_line_hits_weekly_targets(self):
        log = make_log(self.start - timedelta(days=7), 7, 75.25, 0.5)
        a = core.analyze_cycle(self.cycle(weeks=["cut", "cut", "cut", "maint"]), log, self.profile, today=self.start)
        kg = a["params"]["kg_week"]
        s = a["params"]["start_weight"]
        plan = [d["plan"] for d in a["days"]]
        self.assertAlmostEqual(plan[3], s - kg, delta=0.011)       # middle of W1
        self.assertAlmostEqual(plan[10], s - 2 * kg, delta=0.011)  # middle of W2
        self.assertAlmostEqual(plan[17], s - 3 * kg, delta=0.011)
        self.assertAlmostEqual(plan[24], s - 3 * kg, delta=0.011)  # maintenance week — no change
        self.assertAlmostEqual(plan[27], plan[24], places=2)
        self.assertEqual(a["weeks"][3]["target_kcal"], 2600)
        self.assertTrue(all(w["verdict"]["level"] == "pending" for w in a["weeks"]))

    def test_plateau_and_adherence(self):
        # weight flat for two weeks with calories on target → plateau
        log = make_log(self.start - timedelta(days=7), 35, 75.0, 0.0, kcal=2150)
        a = core.analyze_cycle(self.cycle(), log, self.profile, today=self.start + timedelta(days=28))
        self.assertEqual(a["weeks"][0]["verdict"]["level"], "hold")
        self.assertEqual(a["weeks"][1]["verdict"]["level"], "plateau")
        self.assertFalse(a["weeks"][1]["achievements"][4]["ok"])
        # same, but calories above the range → adherence, not a plateau
        log = make_log(self.start - timedelta(days=7), 35, 75.0, 0.0, kcal=2500)
        a = core.analyze_cycle(self.cycle(), log, self.profile, today=self.start + timedelta(days=28))
        self.assertEqual(a["weeks"][1]["verdict"]["level"], "warn")
        self.assertIn("adherence", a["weeks"][1]["verdict"]["text"])
        self.assertFalse(a["weeks"][1]["achievements"][2]["ok"])

    def test_water_week_and_missing_data(self):
        log = make_log(self.start - timedelta(days=7), 14, 76.0, 1.2, kcal=2100)
        a = core.analyze_cycle(self.cycle(), log, self.profile, today=self.start + timedelta(days=8))
        self.assertEqual(a["weeks"][0]["verdict"]["level"], "good")
        self.assertIn("water", a["weeks"][0]["verdict"]["text"])
        self.assertIsNone(a["weeks"][2]["avg_weight"])
        self.assertIsNotNone(a["weeks"][1]["budget"])

    def test_manual_start_when_no_history(self):
        log = make_log(self.start, 10, 80.0, 0.5)
        a = core.analyze_cycle(self.cycle(start_weight=80.4, start_bf=20), log, self.profile, today=self.start + timedelta(days=10))
        self.assertEqual(a["params"]["start_weight_source"], "manual")
        self.assertAlmostEqual(a["params"]["protein"], 2.4 * 80.4 * 0.8, delta=1)
        self.assertIsNotNone(a["weeks"][0]["delta"])

    def test_baseline_week_without_history(self):
        log = make_log(self.start, 21, 80.0, 0.5, kcal=2100)
        a = core.analyze_cycle(self.cycle(), log, self.profile, today=self.start + timedelta(days=21))
        self.assertEqual(a["params"]["start_weight_source"], "first_days")
        self.assertIsNotNone(a["params"]["protein"])
        self.assertIsNone(a["weeks"][0]["delta"])
        self.assertIsNone(a["weeks"][0]["achievements"][4]["ok"])   # "Pace" is neither earned nor failed
        self.assertIn("Baseline week", a["weeks"][0]["verdict"]["text"])
        self.assertAlmostEqual(a["weeks"][1]["delta"], -0.5, delta=0.02)

    def test_suggest_and_calculator(self):
        log = make_log(self.start - timedelta(days=7), 35, 75.25, 0.5, kcal=2180)
        s = core.suggest_cycle(log, [self.cycle()], self.profile, today=self.start + timedelta(days=27))
        self.assertEqual(s["start"], (self.start + timedelta(days=28)).isoformat())
        self.assertEqual(s["maintenance_options"][0]["id"], "fact")
        c = core.calculator({"sex": "m", "weight": 100, "height": 182, "age": 25, "bf": 20, "activity": 1.55,
                             "rate_pct": 0.6, "maintenance": 2800, "protein_per_lbm": 2.4, "goal_bf": 10})
        self.assertAlmostEqual(c["deficit"], 558, delta=1)
        self.assertAlmostEqual(c["target"], 2242, delta=1)
        self.assertEqual(c["macros_cut"]["protein"], 192)
        self.assertEqual(c["goal"]["kg"], 12.5)
        self.assertAlmostEqual(c["goal"]["weeks"], 20.8, delta=0.1)
        self.assertAlmostEqual(c["refeed_low"], 2019, delta=2)

    def test_week_after_a_gap_is_not_judged(self):
        # steady 0.5 kg/week, but week 3 has no weigh-ins: week 4 must not be compared with week 2
        log = make_log(self.start - timedelta(days=7), 35, 75.25, 0.5, kcal=2180)
        for i in range(14, 21):
            del log[(self.start + timedelta(days=i)).isoformat()]["weight"]
        a = core.analyze_cycle(self.cycle(), log, self.profile, today=self.start + timedelta(days=28))
        w3, w4 = a["weeks"][2], a["weeks"][3]
        self.assertIsNone(w3["avg_weight"])
        self.assertIsNone(w4["delta"])
        self.assertFalse(w4["baseline"])
        self.assertEqual(w4["verdict"]["level"], "nodata")
        self.assertAlmostEqual(a["weeks"][1]["delta"], -0.5, delta=0.02)

    def test_plateau_needs_two_adherent_weeks(self):
        # flat weight; target is 2600 − 0.525 × 840 ≈ 2159 kcal, the +5% limit ≈ 2267
        def run(first_week_kcal):
            log = make_log(self.start - timedelta(days=7), 35, 75.0, 0.0, kcal=2150)
            for i in range(7):
                log[(self.start + timedelta(days=i)).isoformat()]["kcal"] = first_week_kcal
            a = core.analyze_cycle(self.cycle(), log, self.profile, today=self.start + timedelta(days=28))
            return [w["verdict"]["level"] for w in a["weeks"]]
        # week 1 overeaten: it is an adherence problem, so week 2 is only the first slow adherent week
        self.assertEqual(run(2600), ["warn", "hold", "plateau", "plateau"])
        # both weeks on target: plateau at the second check-in
        self.assertEqual(run(2150), ["hold", "plateau", "plateau", "plateau"])


if __name__ == "__main__":
    unittest.main()
