"""v0.4.10 dev1: zwei Prognosequellen, Mischwert nach Vertrauen, Rückfall bei Ausfall."""
import sys
import unittest
from datetime import datetime, timedelta

import test_protection_flow  # noqa: F401

PKG = test_protection_flow.PKG
forecast = sys.modules[f"{PKG}.forecast"]
storage = sys.modules[f"{PKG}.storage"]
FS, OM = forecast.SOURCE_FORECAST_SOLAR, forecast.SOURCE_OPEN_METEO
R = forecast.SourceReading


def learner(fs_samples=160, fs_err=0.2, fs_bias=0.8):
    st = storage.LearningState()
    st.forecast_samples, st.forecast_abs_error_ema, st.forecast_bias_ema = fs_samples, fs_err, fs_bias
    return st, forecast.SolarForecastLearner(st)


class Blend(unittest.TestCase):
    def test_only_forecast_solar_equals_old_behaviour(self):
        st, fl = learner()
        b = fl.blend({FS: R(None, 1.0, 0.5, 2.0), OM: R()})
        trust, bias, rep = fl.trust(FS)
        self.assertAlmostEqual(b.trust, trust)
        self.assertAlmostEqual(b.tomorrow_kwh, 2.0 * bias)
        self.assertAlmostEqual(b.remaining_kwh, 0.5 * bias)
        self.assertEqual(b.sources[FS]["weight"], 1.0)
        self.assertEqual(b.sources[OM]["weight"], 0.0)

    def test_new_open_meteo_gets_small_weight(self):
        st, fl = learner()
        b = fl.blend({FS: R(None, 1.0, 0.5, 1.0), OM: R(None, 2.0, 1.0, 3.0)})
        fs_t = fl.trust(FS)[0]
        self.assertAlmostEqual(b.sources[OM]["weight"], 0.05 / (0.05 + fs_t))
        self.assertLess(b.sources[OM]["weight"], 0.15)
        fs_c, om_c = b.sources[FS]["tomorrow_kwh"], b.sources[OM]["tomorrow_kwh"]
        self.assertTrue(min(fs_c, om_c) < b.tomorrow_kwh < max(fs_c, om_c))

    def test_forecast_solar_missing_uses_open_meteo_only(self):
        st, fl = learner()
        b = fl.blend({FS: R(), OM: R(None, 2.0, 1.0, 3.0)})
        self.assertAlmostEqual(b.tomorrow_kwh, 3.0 * fl.trust(OM)[1])
        self.assertEqual(b.sources[OM]["weight"], 1.0)

    def test_both_missing_gives_none(self):
        st, fl = learner()
        b = fl.blend({FS: R(), OM: R()})
        self.assertIsNone(b.tomorrow_kwh)
        self.assertIsNone(b.remaining_kwh)

    def test_better_source_gets_more_weight(self):
        st, fl = learner(fs_err=0.6)
        st.om_forecast_samples, st.om_forecast_abs_error_ema = 160, 0.1
        b = fl.blend({FS: R(None, 1.0, 0.5, 1.0), OM: R(None, 1.0, 0.5, 1.0)})
        self.assertGreater(b.sources[OM]["weight"], b.sources[FS]["weight"])

    def test_trust_counts_only_sources_with_tomorrow_value(self):
        """Morgen kommt nur von der ungelernten Quelle: das Vertrauen der anderen darf nicht dafür gelten."""
        st, fl = learner()
        b = fl.blend({FS: R(None, 1.0, 0.5, None), OM: R(None, 2.0, 1.0, 3.0)})
        self.assertAlmostEqual(b.trust, fl.trust(OM)[0])
        b = fl.blend({FS: R(None, 1.0, 0.5, None), OM: R(None, 2.0, 1.0, None)})
        self.assertGreater(b.trust, 0.0)


class BiasLimit(unittest.TestCase):
    def test_lower_limit_is_015(self):
        st, fl = learner(fs_bias=0.05)
        self.assertAlmostEqual(fl.trust(FS)[1], 0.15)
        st.forecast_bias_ema = 0.22
        self.assertAlmostEqual(fl.trust(FS)[1], 0.22)


class Learning(unittest.TestCase):
    def test_sources_learn_separately_and_by_day(self):
        st, fl = learner(fs_samples=0, fs_bias=1.0)
        t = datetime(2026, 12, 15, 9, 0)
        for i in range(40):
            now = t + timedelta(minutes=i)
            fl.observe(now, 200.0, {FS: R(200.0, 1.0, 0.5, 1.0), OM: R(400.0, 2.0, 1.0, 2.0)})
        self.assertAlmostEqual(st.forecast_bias_ema, 1.0, places=3)
        self.assertAlmostEqual(st.om_forecast_bias_ema, 0.5, places=3)
        self.assertEqual(st.forecast_today_anchor_kwh, 1.0)
        self.assertEqual(st.om_forecast_today_anchor_kwh, 2.0)
        # Tageswechsel: beide Tagesvergleiche mit derselben echten Summe
        fl.observe(datetime(2026, 12, 16, 0, 1), 0.0, {FS: R(), OM: R()})
        self.assertEqual(st.forecast_daily_samples, 1)
        self.assertEqual(st.om_forecast_daily_samples, 1)
        self.assertIsNone(st.om_forecast_today_anchor_kwh)

    def test_old_state_without_open_meteo_loads(self):
        st = storage.LearningState.from_dict({"forecast_samples": 300, "forecast_bias_ema": 0.7})
        self.assertEqual(st.forecast_samples, 300)
        self.assertEqual(st.om_forecast_samples, 0)
        self.assertEqual(st.om_forecast_bias_ema, 1.0)



class PredictiveCycle(unittest.TestCase):
    """0.4.10 dev2: im Modus Prädiktiv überschrieb die Lastmischung die Prognosemischung (AttributeError)."""
    def test_predictive_cycle_runs_with_both_sources(self):
        ctl_mod = sys.modules[f"{PKG}.controller"]
        st = storage.LearningState()
        st.control_mode = "predictive"
        ctl = ctl_mod.AdaptiveController(st)
        ctl.learner.predict_load = lambda now, h: (500.0, 0.8, "usable")
        now = datetime.now().astimezone()
        snap = ctl_mod.PlantSnapshot(grid_w=400.0, pv_w=100.0, daily_production_kwh=0.5, battery_v=25.0, battery_a=0.0,
                                     battery_w=0.0, inverter_output_w=100.0, target_w=100.0, battery_low_v=22.8, backup_w=0.0,
                                     forecast_energy_remaining_kwh=0.5, forecast_energy_tomorrow_kwh=1.0,
                                     om_energy_remaining_kwh=0.8, om_energy_tomorrow_kwh=2.0)
        r = ctl.calculate(snap, now, 0.0, 200.0, 30.0, 100.0, 660.0)
        self.assertEqual(r.mode, "predictive")
        self.assertIn("open_meteo", r.forecast_sources)
        self.assertIsNotNone(r.corrected_forecast_tomorrow_kwh)


if __name__ == "__main__":
    unittest.main()
