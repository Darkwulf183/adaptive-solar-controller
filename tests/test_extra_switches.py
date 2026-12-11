"""dev6: reine Logik der zusätzlichen Schalter (EZ1, Shelly-Hauptschalter)."""
import importlib.util
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "adaptive_solar_controller"
PKG = "asc_extra_under_test"
pkg = types.ModuleType(PKG); pkg.__path__ = [str(ROOT)]; sys.modules[PKG] = pkg
for name in ("switch_confirm", "extra_switches"):
    spec = importlib.util.spec_from_file_location(f"{PKG}.{name}", ROOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec); sys.modules[spec.name] = mod; spec.loader.exec_module(mod)
xs = sys.modules[f"{PKG}.extra_switches"]


class GuardedSwitchTests(unittest.TestCase):
    def test_off_then_confirmed_then_held_then_released(self):
        g = xs.GuardedSwitch("ez1")
        d = g.decide(True, "on", False, 0); self.assertEqual((d.action, d.owned), ("turn_off", True)); g.sent_off(0)
        self.assertEqual(g.decide(True, "off", True, 10).status, "ez1_off_confirmed")
        self.assertEqual(g.decide(True, "off", True, 20).status, "ez1_held_off")
        d = g.decide(False, "off", True, 30); self.assertEqual((d.action, d.owned), ("turn_on", False))

    def test_manual_on_is_respected_until_switched_off(self):
        g = xs.GuardedSwitch("ez1")
        g.decide(True, "on", False, 0); g.sent_off(0)
        g.decide(True, "off", True, 10)
        d = g.decide(True, "on", True, 20)   # kein offener Befehl: Hand
        self.assertEqual((d.action, d.status, d.owned), (None, "ez1_manual_on", False))
        self.assertIsNone(g.decide(True, "on", False, 30).action)
        d = g.decide(True, "off", False, 40)  # von Hand wieder aus: nicht unser
        self.assertEqual(d.status, "ez1_already_off")

    def test_manual_off_is_never_switched_on(self):
        g = xs.GuardedSwitch("ez1")
        self.assertEqual(g.decide(True, "off", False, 0).status, "ez1_already_off")
        self.assertIsNone(g.decide(False, "off", False, 10).action)

    def test_stuck_switch_is_retried(self):
        g = xs.GuardedSwitch("ez1")
        g.decide(True, "on", False, 0); g.sent_off(0)
        self.assertEqual(g.decide(True, "on", True, 5).status, "ez1_off_pending")
        d = g.decide(True, "on", True, 20); self.assertEqual(d.action, "turn_off"); g.sent_off(20)
        d = g.decide(True, "on", True, 40); g.sent_off(40)
        self.assertTrue(g.unconfirmed)

    def test_unavailable_keeps_ownership(self):
        g = xs.GuardedSwitch("ez1")
        d = g.decide(True, "unavailable", True, 0)
        self.assertEqual((d.action, d.owned, d.status), (None, True, "ez1_unavailable"))
        d = g.decide(False, None, True, 0)
        self.assertEqual((d.action, d.owned), (None, True))

    def test_reassert_after_supply_returns(self):
        g = xs.GuardedSwitch("ez1"); g.reassert_until = 600
        d = g.decide(True, "on", True, 100)
        self.assertEqual(d.action, "turn_off")

    def test_manual_on_while_released(self):
        g = xs.GuardedSwitch("ez1")
        d = g.decide(False, "on", True, 0)
        self.assertEqual((d.action, d.owned), (None, False))


class OutageTests(unittest.TestCase):
    def test_short_blips_do_not_count(self):
        o, lst = xs.OutageCounter(), []
        o.update(lst, "s", "unavailable", 0, True); o.update(lst, "s", "unavailable", 10, True); o.update(lst, "s", "off", 12, True)
        self.assertEqual(lst, [])

    def test_outage_counts_once(self):
        o, lst = xs.OutageCounter(), []
        for t in (0, 10, 20, 30, 40):
            o.update(lst, "s", "unavailable", t, True)
        self.assertEqual(lst, [0])

    def test_not_counted_while_supply_cut_by_us(self):
        o, lst = xs.OutageCounter(), []
        for t in (0, 20, 40):
            o.update(lst, "s", "unavailable", t, False)
        self.assertEqual(lst, [])

    def test_unstable_after_ten_in_72h(self):
        now = 400000.0
        self.assertFalse(xs.wlan_unstable([now - 60] * 9, now))
        self.assertTrue(xs.wlan_unstable([now - 60] * 10, now))
        self.assertFalse(xs.wlan_unstable([now - 73 * 3600] * 20, now))
        self.assertEqual(xs.prune([now - 73 * 3600, now - 10], now), [now - 10])


class ShellyRuleTests(unittest.TestCase):
    def test_no_cutoff_no_shelly(self):
        self.assertEqual(xs.shelly_needed(False, False, True, ["on"], 0, 100), (False, "none"))

    def test_unstable_wifi_switches_immediately(self):
        self.assertEqual(xs.shelly_needed(True, False, True, ["off"], None, 0), (True, "wlan_unstable"))

    def test_fallback_after_60s(self):
        self.assertEqual(xs.shelly_needed(True, False, False, ["unavailable"], 0, 50), (False, "waiting"))
        self.assertEqual(xs.shelly_needed(True, False, False, ["unavailable"], 0, 60), (True, "fallback"))

    def test_all_off_needs_no_shelly(self):
        self.assertEqual(xs.shelly_needed(True, False, False, ["off", "off"], None, 500), (False, "waiting"))

    def test_held_while_owned(self):
        self.assertEqual(xs.shelly_needed(True, True, False, ["off"], None, 0), (True, "hold"))

    def test_without_inverter_switch_shelly_is_the_only_way(self):
        self.assertEqual(xs.shelly_needed(True, False, False, [], None, 0), (True, "no_inverter_switch"))


if __name__ == "__main__":
    unittest.main()
