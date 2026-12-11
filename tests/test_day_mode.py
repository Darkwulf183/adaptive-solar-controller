"""Tagesmodus PV-Durchleitung (v0.4.9 dev5): Entscheidung, PV-Tag, Regelung auf Akkustrom ~0."""
import importlib.util
import pathlib
import sys
import unittest
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "adaptive_solar_controller"
spec = importlib.util.spec_from_file_location("asc_day_mode", ROOT / "day_mode.py")
dm = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = dm
spec.loader.exec_module(dm)


class _State:
    day_mode = "normal"
    day_mode_day = ""
    day_mode_reason = "not_decided"


def kw(**over):
    base = dict(reserve_fraction=0.95, energy_confidence=0.7, chemistry_state="lead_normal",
                today_remaining_kwh=0.4, tomorrow_kwh=0.6, expected_need_kwh=4.0, usable_capacity_kwh=9.5)
    base.update(over)
    return base


class Decide(unittest.TestCase):
    def test_full_and_weak_forecast_is_passthrough(self):
        self.assertEqual(dm.decide(**kw()), ("pv_passthrough", "full_and_weak_forecast"))

    def test_reserve_90_or_below_stays_normal(self):
        self.assertEqual(dm.decide(**kw(reserve_fraction=0.90))[1], "reserve_not_full")

    def test_good_forecast_stays_normal(self):
        self.assertEqual(dm.decide(**kw(tomorrow_kwh=6.0))[1], "forecast_sufficient")

    def test_inflated_need_is_capped_by_capacity(self):
        # Bedarf 82 kWh (Fehlschätzung) darf nicht mehr verlangen als ein ganzer Akku.
        self.assertEqual(dm.decide(**kw(expected_need_kwh=82.0, tomorrow_kwh=10.0))[0], "normal")

    def test_no_forecast_keeps_battery_full(self):
        self.assertEqual(dm.decide(**kw(today_remaining_kwh=None, tomorrow_kwh=None)),
                         ("pv_passthrough", "full_no_forecast"))

    def test_priorities(self):
        self.assertEqual(dm.decide(**kw(auto_enabled=False))[1], "auto_off")
        self.assertEqual(dm.decide(**kw(emergency_reserve=True))[1], "emergency_reserve_priority")
        self.assertEqual(dm.decide(**kw(cutoff_wait=True))[1], "cutoff_wait_for_full")
        self.assertEqual(dm.decide(**kw(chemistry_state="lead_full_hold"))[1], "full_lock_priority")
        self.assertEqual(dm.decide(**kw(chemistry_state="lead_full_emergency"))[1], "full_lock_priority")
        self.assertEqual(dm.decide(**kw(energy_confidence=0.3))[1], "estimate_uncertain")
        self.assertEqual(dm.decide(**kw(calibration=True))[1], "calibration")


class DayCycle(unittest.TestCase):
    def setUp(self):
        self.p = dm.DayModePlanner(_State())
        self.t = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)

    def step(self, pv, minutes=1, **over):
        out = None
        for _ in range(minutes):
            out = self.p.update(now=self.t, pv_w=pv, decide_kwargs=kw(**over))
            self.t += timedelta(minutes=1)
        return out

    def test_decision_only_after_ten_minutes_of_pv(self):
        self.assertEqual(self.step(60, 9).reason, "not_decided")
        s = self.step(60, 2)
        self.assertTrue(s.pv_day_active)
        self.assertEqual(s.mode, "pv_passthrough")

    def test_decision_holds_for_the_day(self):
        self.step(60, 11)
        s = self.step(60, 30, reserve_fraction=0.5, tomorrow_kwh=20.0)
        self.assertEqual(s.mode, "pv_passthrough")

    def test_pv_day_ends_below_30w_after_ten_minutes(self):
        self.step(60, 11)
        self.assertTrue(self.step(20, 9).pv_day_active)
        self.assertFalse(self.step(20, 2).pv_day_active)

    def test_short_dip_does_not_end_the_day(self):
        self.step(60, 11)
        self.step(20, 5); self.step(60, 1); self.step(20, 5)
        self.assertTrue(self.step(20, 1).pv_day_active)

    def test_next_morning_decides_again(self):
        self.step(60, 11)
        self.step(10, 11)
        self.t = self.t.replace(day=13, hour=8)
        s = self.step(60, 11, tomorrow_kwh=20.0)
        self.assertEqual((s.mode, s.reason), ("normal", "forecast_sufficient"))

    def test_auto_off_returns_to_normal_immediately(self):
        self.step(60, 11)
        self.assertEqual(self.step(60, 1, auto_enabled=False).mode, "normal")


class Limit(unittest.TestCase):
    def setUp(self):
        self.p = dm.DayModePlanner(_State())
        self.p.pv_day_active = True

    def lim(self, pv, a, out):
        return self.p.passthrough_limit(pv_w=pv, battery_a=a, battery_v=27.0, inverter_output_w=out, min_w=30, max_w=660)

    def test_starts_at_pv(self):
        self.assertEqual(self.lim(200, 0.0, 0), 200)

    def test_discharge_is_cut_back_at_once(self):
        self.lim(200, 0.0, 200)
        self.assertAlmostEqual(self.lim(200, -2.0, 200), 146.0)

    def test_charge_raises_limit_only_when_it_binds(self):
        self.lim(100, 0.0, 100)
        self.assertGreater(self.lim(100, 2.0, 100), 100)    # gedrosselte PV freigeben
        before = self.p._limit
        self.assertEqual(self.lim(100, 2.0, 40), before)    # Haus braucht weniger: kein Aufziehen

    def test_clamped_to_inverter_range(self):
        self.assertEqual(self.lim(5, 0.0, 0), 30)
        self.p._limit = 650
        self.assertEqual(self.lim(700, 3.0, 650), 660)

    def test_no_pv_day_means_minimum(self):
        self.p.pv_day_active = False
        self.assertEqual(self.lim(300, 0.0, 300), 30)


if __name__ == "__main__":
    unittest.main()
