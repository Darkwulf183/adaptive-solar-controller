"""0.4.9 dev4: progressive, self-learning ramp of the passive PV model (display only)."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import test_protection_flow  # noqa: F401

PKG = test_protection_flow.PKG
ramp = sys.modules.get(f"{PKG}.passive_ramp") or __import__(f"{PKG}.passive_ramp", fromlist=["x"])
storage = sys.modules[f"{PKG}.storage"]
coord_mod = sys.modules[f"{PKG}.coordinator"]

TZ = timezone(timedelta(hours=1))


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=TZ)


class Weight(unittest.TestCase):
    def test_starts_at_zero_and_is_progressive(self):
        start = 0.0
        w = [ramp.active_weight(818, 0.975, start, h * 3600, 1.0) for h in (0, 18, 36, 54, 72, 200)]
        self.assertEqual(w[0], 0.0)
        self.assertAlmostEqual(w[2], 0.70 * 0.25, places=4)  # halfway in time = a quarter of the weight
        self.assertLess(w[1] - w[0], w[4] - w[3])             # slow first, faster later
        self.assertAlmostEqual(w[4], 0.70, places=4)          # cap 70 %
        self.assertEqual(w[4], w[5])

    def test_cap_limited_by_theoretical_weight(self):
        self.assertAlmostEqual(ramp.active_weight(400, 0.4, 0.0, 72 * 3600, 1.0), 0.4, places=4)

    def test_learn_factor_scales(self):
        self.assertAlmostEqual(ramp.active_weight(818, 0.975, 0.0, 72 * 3600, 0.5), 0.35, places=4)

    def test_emergency_brake(self):
        self.assertEqual(ramp.active_weight(29, 0.975, 0.0, 72 * 3600, 1.0), 0.0)
        self.assertEqual(ramp.active_weight(818, 0.975, None, 72 * 3600, 1.0), 0.0)
        self.assertEqual(ramp.active_weight(818, None, 0.0, 72 * 3600, 1.0), 0.0)

    def test_blended(self):
        self.assertEqual(ramp.blended(1.37, 0.80, 0.0), 1.37)
        self.assertAlmostEqual(ramp.blended(1.37, 0.80, 0.5), 1.085, places=3)
        self.assertEqual(ramp.blended(1.37, None, 0.7), 1.37)


class Learning(unittest.TestCase):
    def setUp(self):
        self.s = storage.LearningState()

    def test_ramp_starts_once_and_stops_without_data(self):
        ev = ramp.update(self.s, at(11, 13), 818, 0.8, 1.37, 0.4)
        self.assertIn("PASSIVE_PV_RAMP_START", ev)
        t0 = self.s.passive_pv_ramp_start_ts
        ramp.update(self.s, at(11, 14), 818, 0.8, 1.37, 0.4)
        self.assertEqual(self.s.passive_pv_ramp_start_ts, t0)
        ev = ramp.update(self.s, at(11, 15), 10, 0.8, 1.37, 0.4)
        self.assertIsNone(self.s.passive_pv_ramp_start_ts)
        self.assertIn("PASSIVE_PV_RAMP_STOPPED_FEW_DAYS", ev)

    def test_evening_comparison_once_per_day_uses_morning_snapshot(self):
        ramp.update(self.s, at(11, 8), 818, 0.80, 1.37, 0.0)
        ramp.update(self.s, at(11, 12), 818, 0.80, 3.00, 0.3)   # later intraday change must not count
        self.assertEqual(ramp.update(self.s, at(11, 19, 59), 818, 0.80, 1.37, 0.86), [])
        ev = ramp.update(self.s, at(11, 20), 818, 0.80, 1.37, 0.86)
        self.assertTrue(any(e.startswith("PASSIVE_PV_EVAL") for e in ev))
        self.assertGreater(self.s.passive_pv_learn_factor, 0.7)  # passive (0.80) was closer to 0.86
        self.assertAlmostEqual(self.s.passive_pv_error_ema_kwh, 0.06, places=3)
        self.assertAlmostEqual(self.s.seasonal_error_ema_kwh, 0.51, places=3)
        f = self.s.passive_pv_learn_factor
        ramp.update(self.s, at(11, 22), 818, 0.80, 1.37, 0.86)
        self.assertEqual(self.s.passive_pv_learn_factor, f)

    def test_outlier_day_moves_at_most_one_step(self):
        ramp.update(self.s, at(11, 8), 818, 0.80, 1.37, 0.0)
        ramp.update(self.s, at(11, 21), 818, 0.80, 1.37, 25.0)  # absurd reading
        self.assertGreaterEqual(self.s.passive_pv_learn_factor, 0.7 - ramp.LEARN_STEP - 1e-9)
        self.assertLessEqual(self.s.passive_pv_learn_factor, 0.7 + ramp.LEARN_STEP + 1e-9)

    def test_factor_falls_when_passive_is_worse(self):
        for day in range(1, 11):
            ramp.update(self.s, at(day, 8), 818, 0.2, 1.0, 0.0)
            ramp.update(self.s, at(day, 21), 818, 0.2, 1.0, 1.0)
        self.assertLess(self.s.passive_pv_learn_factor, 0.35)
        self.assertGreaterEqual(self.s.passive_pv_learn_factor, 0.0)

    def test_storage_roundtrip(self):
        ramp.update(self.s, at(11, 8), 818, 0.8, 1.37, 0.0)
        ramp.update(self.s, at(11, 21), 818, 0.8, 1.37, 0.86)
        back = storage.LearningState.from_dict(self.s.as_dict())
        self.assertEqual(back.passive_pv_learn_factor, self.s.passive_pv_learn_factor)
        self.assertEqual(back.passive_pv_ramp_start_ts, self.s.passive_pv_ramp_start_ts)
        old = storage.LearningState.from_dict({"passive_pv_import_count": 1})
        self.assertEqual(old.passive_pv_learn_factor, 0.7)
        self.assertEqual(old.passive_pv_error_ema_kwh, -1.0)


class CoordinatorDisplayOnly(unittest.TestCase):
    def test_ramp_data_and_events(self):
        c = object.__new__(coord_mod.AdaptiveSolarCoordinator)
        st = storage.LearningState()
        st.passive_pv_daily_kwh = {f"2025-{m:02d}-{d:02d}": 1.0 for m in range(1, 13) for d in range(1, 29)}
        st.passive_pv_import_count = 1
        c.controller = SimpleNamespace(state=st)
        c._passive_cache = None
        c._passive_today_cache = None
        result = SimpleNamespace(seasonal_expected_today_kwh=1.2, seasonal_expected_tomorrow_kwh=1.3, events=("X",))
        snap = SimpleNamespace(daily_production_kwh=0.5)
        data = c._passive_ramp_data(at(11, 9), result, snap)
        self.assertEqual(data["passive_pv_active_weight"], 0.0)
        self.assertEqual(data["passive_pv_blended_tomorrow_kwh"], 1.3)
        self.assertIsNone(data["passive_pv_error_kwh"])
        self.assertIn("PASSIVE_PV_RAMP_START", result.events)
        self.assertEqual(result.events[0], "X")
        data = c._passive_ramp_data(at(14, 21), result, snap)
        self.assertGreater(data["passive_pv_active_weight"], 0.0)
        self.assertLessEqual(data["passive_pv_active_weight"], 0.70)

    def test_planner_does_not_import_ramp(self):
        import pathlib
        src = pathlib.Path(__file__).resolve().parents[1] / "custom_components/adaptive_solar_controller"
        for name in ("planner.py", "controller.py", "battery.py", "strategy.py"):
            text = (src / name).read_text()
            self.assertNotIn("passive_ramp", text, name)
            self.assertNotIn("passive_pv", text, name)


if __name__ == "__main__":
    unittest.main()
