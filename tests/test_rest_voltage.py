"""dev9: Ruhespannungs-Kennlinie (Blei) und Abgleich nur in echter Ruhe."""
import sys
import unittest
from datetime import datetime, timedelta

import test_protection_flow  # noqa: F401  (lädt die Integration mit HA-Stubs)

PKG = test_protection_flow.PKG
battery = sys.modules[f"{PKG}.battery"]
storage = sys.modules[f"{PKG}.storage"]
ocv = sys.modules[f"{PKG}.rest_voltage"]

T0 = datetime(2026, 12, 12, 15, 0, 0).astimezone()
CAP = 9.566


def make(**kw):
    base = dict(usable_capacity_estimate_kwh=CAP, capacity_samples=4, energy_anchor_seen=True,
                energy_anchor_samples=3, stored_energy_kwh=0.592 * CAP, rest_last_activity="charge")
    base.update(kw)
    st = storage.LearningState()
    for k, v in base.items():
        setattr(st, k, v)
    return st, battery.BatteryEstimator(st)


def run(est, seconds, *, start, v, a, pv=0.0, out=0.0, low=22.8, step=10, v_end=None):
    """v läuft linear nach v_end (Relaxation). Gibt (Zeit, Ereignisse) zurück."""
    now, events, n = start, [], max(1, int(seconds / step))
    for i in range(n):
        now += timedelta(seconds=step)
        vv = v if v_end is None else v + (v_end - v) * (i + 1) / n
        e = est.observe(now=now, battery_v=vv, battery_a=a, battery_w=vv * a, pv_w=pv, grid_w=0.0,
                        inverter_output_w=out, hard_low_v=low, calibration_enabled=False)
        events.extend(e.events)
    return now, events


def pct(st):
    return st.stored_energy_kwh / CAP * 100.0


class CurveTests(unittest.TestCase):
    def test_type_start_values_pzs_24v(self):
        self.assertEqual(ocv.type_points("pzs_flooded", 12), (25.5, 23.64))

    def test_manual_points_win_and_are_clamped(self):
        full, empty, sf, se = ocv.effective_points(lead_type="pzs_flooded", cells=12, learned_full_v=25.0,
                                                   learned_empty_v=0.0, manual_full_v=24.8, manual_empty_v=0)
        self.assertEqual((full, sf, se), (24.8, "manual", "type"))
        self.assertEqual(empty, 23.64)

    def test_linear_fraction(self):
        self.assertAlmostEqual(ocv.fraction_from_rest_voltage(24.20, 25.5, 23.64), 0.56 / 1.86, places=4)

    def test_first_full_sample_replaces_start_value_then_small_steps(self):
        first = ocv.learn_full_point(rest_v=24.8, counted_fraction=1.0, full_v=25.5, empty_v=23.64, cells=12, first=True)
        self.assertAlmostEqual(first, 24.8, places=3)
        later = ocv.learn_full_point(rest_v=24.3, counted_fraction=1.0, full_v=24.8, empty_v=23.64, cells=12)
        self.assertAlmostEqual(later, 24.7, places=3)


class NightTests(unittest.TestCase):
    def test_no_jump_after_charge_end_and_flat_night_then_morning_alignment(self):
        # 12./13.12.: PV-Ende 15:00, Ruhe bis 08:00, 0,12 A Entladung, Spannung 24,90 -> 24,20 V.
        st, est = make()
        before = pct(st)
        now, ev = run(est, 30 * 60, start=T0, v=24.90, v_end=24.74, a=-0.12)
        self.assertLess(abs(pct(st) - before), 0.2, "kein Sprung nach Ladeende (früher 59 -> 75 %)")
        now, ev = run(est, 16.5 * 3600, start=now, v=24.74, v_end=24.20, a=-0.12, step=30)
        self.assertNotIn("REST_ALIGNED", ev)
        self.assertLess(before - pct(st), 1.0, "nachts zählt nur der Shunt (~0,5 %)")
        # Morgens beginnt die PV-Ladung -> Abgleich mit der letzten Ruhespannung
        now, ev = run(est, 120, start=now, v=24.40, a=2.0, pv=60.0)
        self.assertIn("REST_ALIGNED", ev)
        self.assertAlmostEqual(pct(st), (24.20 - 23.64) / 1.86 * 100.0, delta=0.5)
        self.assertAlmostEqual(st.rest_align_v, 24.20, places=2)
        self.assertGreater(st.rest_align_hours, 16.0)

    def test_short_rest_after_charge_does_not_align(self):
        st, est = make()
        before = st.stored_energy_kwh
        now, _ = run(est, 3 * 3600, start=T0, v=24.6, a=-0.1)
        _, ev = run(est, 120, start=now, v=24.6, a=-3.0, out=80.0)
        self.assertNotIn("REST_ALIGNED", ev)
        self.assertAlmostEqual(st.stored_energy_kwh, before, delta=0.05)

    def test_partial_weight_between_min_and_full_rest(self):
        st, est = make(rest_last_activity="discharge", stored_energy_kwh=0.6 * CAP)
        now, _ = run(est, 1.5 * 3600, start=T0, v=24.20, a=0.0)
        run(est, 120, start=now, v=24.3, a=2.0, pv=60.0)
        target = (24.20 - 23.64) / 1.86 * 100.0
        self.assertAlmostEqual(pct(st), 60.0 + 0.5 * (target - 60.0), delta=0.5)

    def test_lifepo4_has_no_voltage_alignment(self):
        st, est = make(battery_chemistry="lifepo4")
        before = st.stored_energy_kwh
        now, _ = run(est, 10 * 3600, start=T0, v=26.2, a=0.0, step=30)
        self.assertAlmostEqual(st.stored_energy_kwh, before, places=6)
        _, ev = run(est, 120, start=now, v=26.4, a=2.0, pv=60.0)
        self.assertNotIn("REST_ALIGNED", ev)


class LearningTests(unittest.TestCase):
    def test_full_point_learned_from_rest_after_full(self):
        st, est = make(stored_energy_kwh=CAP, rest_pending_full=True, rest_pending_full_ts=T0.timestamp())
        now, _ = run(est, 10 * 3600, start=T0, v=24.8, a=-0.05, step=30)
        _, ev = run(est, 120, start=now, v=25.0, a=2.0, pv=60.0)
        self.assertIn("REST_FULL_LEARNED", ev)
        self.assertAlmostEqual(st.rest_full_v_learned, 24.8, delta=0.03)
        self.assertFalse(st.rest_pending_full)
        self.assertGreater(pct(st), 97.0)

    def test_manual_full_point_is_not_overwritten(self):
        st, est = make(stored_energy_kwh=CAP, rest_pending_full=True, rest_pending_full_ts=T0.timestamp())
        est.manual_full_v = 25.1
        now, _ = run(est, 10 * 3600, start=T0, v=24.8, a=-0.05, step=30)
        _, ev = run(est, 120, start=now, v=25.0, a=2.0, pv=60.0)
        self.assertNotIn("REST_FULL_LEARNED", ev)
        self.assertEqual(st.rest_full_v_learned, 0.0)

    def test_empty_point_learned_after_cutoff(self):
        st, est = make(stored_energy_kwh=0.3 * CAP, rest_last_activity="discharge")
        st.hard_cutoff_latched = True   # Coordinator hat abgeschaltet
        now, _ = run(est, 60, start=T0, v=22.9, a=-0.1)
        self.assertTrue(st.rest_pending_empty)
        now, _ = run(est, 4 * 3600, start=now, v=23.4, a=0.0, step=30)
        _, ev = run(est, 120, start=now, v=23.6, a=2.0, pv=60.0)
        self.assertIn("REST_EMPTY_LEARNED", ev)
        self.assertAlmostEqual(st.rest_empty_v_learned, 23.4, delta=0.03)
        self.assertLess(pct(st), 1.0)

    def test_full_rest_too_short_keeps_pending(self):
        st, est = make(stored_energy_kwh=CAP, rest_pending_full=True, rest_pending_full_ts=T0.timestamp())
        now, _ = run(est, 5 * 3600, start=T0, v=24.9, a=-0.05, step=30)
        _, ev = run(est, 120, start=now, v=25.0, a=2.0, pv=60.0)
        self.assertNotIn("REST_FULL_LEARNED", ev)
        self.assertTrue(st.rest_pending_full)


class CoordinatorDataTests(unittest.TestCase):
    def test_rest_data_uses_options(self):
        from types import SimpleNamespace
        coord_mod = sys.modules[f"{PKG}.coordinator"]
        st, est = make(rest_align_ts=T0.timestamp(), rest_align_v=24.2, rest_align_after_pct=30.1,
                       rest_align_before_pct=59.0, rest_align_hours=16.5)
        fake = SimpleNamespace(cfg={"lead_battery_type": "pzs_flooded", "battery_cells": 12,
                                    "rest_voltage_full_v": 24.8, "rest_voltage_empty_v": 0},
                               controller=SimpleNamespace(state=st, battery=est))
        fake._apply_battery_cfg = lambda b: coord_mod.AdaptiveSolarCoordinator._apply_battery_cfg(fake, b)
        data = coord_mod.AdaptiveSolarCoordinator._rest_data(fake)
        self.assertEqual((data["rest_full_v"], data["rest_empty_v"], data["rest_curve_source"]), (24.8, 23.64, "manual/type"))
        self.assertEqual(data["rest_align_pct"], 30.1)
        self.assertTrue(data["rest_align_time"].startswith("2026-12-12T15:00"))
        st.battery_chemistry = "lifepo4"
        self.assertEqual(coord_mod.AdaptiveSolarCoordinator._rest_data(fake)["rest_curve_source"], "lifepo4")


class StorageTests(unittest.TestCase):
    def test_new_fields_survive_roundtrip(self):
        st = storage.LearningState()
        st.rest_full_v_learned, st.rest_full_samples, st.rest_pending_full = 24.8, 1, True
        back = storage.LearningState.from_dict(st.as_dict())
        self.assertEqual((back.rest_full_v_learned, back.rest_full_samples, back.rest_pending_full), (24.8, 1, True))


if __name__ == "__main__":
    unittest.main()
