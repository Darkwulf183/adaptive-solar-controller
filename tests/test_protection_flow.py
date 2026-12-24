"""Tests der Abschalt- und Sperrlogik des Coordinators mit simuliertem Home Assistant.

Home Assistant ist nicht nötig: die homeassistant-Module werden durch einfache Stubs ersetzt.
Run:  python3 -m unittest discover -s tests -v
"""
import asyncio
import importlib.util
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "adaptive_solar_controller"
PKG = "asc_under_test"


class _Dummy:
    def __init__(self, *a, **k): pass
    def __class_getitem__(cls, item): return cls


class _StubModule(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        value = _Dummy
        setattr(self, name, value)
        return value


class _Notifications:
    def __init__(self): self.created, self.dismissed = [], []
    def async_create(self, hass, message, title=None, notification_id=None): self.created.append(notification_id)
    def async_dismiss(self, hass, notification_id): self.dismissed.append(notification_id)


def _load():
    notes = _Notifications()
    for name in ("homeassistant", "homeassistant.components", "homeassistant.components.recorder",
                 "homeassistant.components.http", "homeassistant.config_entries", "homeassistant.core",
                 "homeassistant.helpers", "homeassistant.helpers.event", "homeassistant.helpers.storage",
                 "homeassistant.helpers.update_coordinator", "homeassistant.util"):
        sys.modules.setdefault(name, _StubModule(name))
    sys.modules["homeassistant.core"].callback = lambda f: f
    sys.modules["homeassistant.components"].persistent_notification = notes
    sys.modules["homeassistant.util"].dt = _StubModule("homeassistant.util.dt")
    sys.modules["homeassistant.util.dt"] = sys.modules["homeassistant.util"].dt
    pkg = types.ModuleType(PKG)
    pkg.__path__ = [str(ROOT)]
    sys.modules[PKG] = pkg
    spec = importlib.util.spec_from_file_location(f"{PKG}.coordinator", ROOT / "coordinator.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    mod.persistent_notification = notes
    return mod, notes


coord_mod, NOTES = _load()
storage = sys.modules[f"{PKG}.storage"]
safety = sys.modules[f"{PKG}.safety"]
switch_confirm = sys.modules[f"{PKG}.switch_confirm"]

SWITCH = "switch.inverter_power"
OLD = "switch.old_name"


class _State:
    def __init__(self, state, attributes=None): self.state, self.attributes = state, attributes or {}


class FakeHass:
    def __init__(self):
        self.states = self
        self.data = {}
        self.calls = []
        self.services = self
        self.follow_command = True   # Schalter folgt dem turn_off-Befehl
        self.fail = False

    def get(self, entity_id): return self.data.get(entity_id)
    def set(self, entity_id, state): self.data[entity_id] = _State(state)

    async def async_call(self, domain, service, data, blocking=False):
        self.calls.append((domain, service, data.get("entity_id", data.get("message"))))
        if self.fail:
            raise RuntimeError("boom")
        if service == "turn_off" and self.follow_command and "entity_id" in data:
            self.data[data["entity_id"]] = _State("off")


class _Store:
    async def async_save(self, state): pass


class _Controller:
    def __init__(self):
        self.state = storage.LearningState()
        self.state.battery_chemistry = "lead_acid"
        self.enabled = True


def make(switch_state="on"):
    c = object.__new__(coord_mod.AdaptiveSolarCoordinator)
    c.hass = FakeHass()
    c.hass.set(SWITCH, switch_state)
    c.cfg = {"inverter_power_switch": SWITCH, "solar_enable": "switch.input_solar"}
    c.controller = _Controller()
    c.store = _Store()
    c._safety_lock = asyncio.Lock()
    c._guard = safety.UndervoltageGuard()
    c._cutoff_latched = False
    c._cutoff_notified = False
    c._cutoff_off = switch_confirm.SwitchOffTracker(confirm_after_s=15.0)
    c._lock_off = switch_confirm.SwitchOffTracker(confirm_after_s=15.0)
    return c


def run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


class Clock:
    """Ersetzt time.monotonic im Coordinator."""
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t
    def advance(self, s): self.t += s


class CutoffFlow(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self._orig = coord_mod.time.monotonic
        coord_mod.time.monotonic = self.clock
        NOTES.created.clear(); NOTES.dismissed.clear()

    def tearDown(self): coord_mod.time.monotonic = self._orig

    def cycle(self, c, v):
        r = run(c._async_manage_cutoff(v, -5.0, 300.0))
        self.clock.advance(10)
        return r

    def test_no_trip_at_normal_voltage(self):
        c = make()
        for _ in range(5): self.assertEqual(self.cycle(c, 25.5), "ok")
        self.assertEqual(c.hass.calls, [])

    def test_trip_debounced_and_switch_off_confirmed(self):
        c = make()
        results = [self.cycle(c, 22.5) for _ in range(4)]
        self.assertIn(("switch", "turn_off", SWITCH), c.hass.calls)
        self.assertEqual(c.hass.get(SWITCH).state, "off")
        self.assertTrue(c._cutoff_latched)
        self.assertIn("cutoff_switch_off_sent", results)
        self.assertIn("cutoff_switch_off_confirmed", results)
        self.assertEqual(self.cycle(c, 22.5), "cutoff_latched")

    def test_stuck_switch_is_retried_and_alerted(self):
        c = make()
        c.hass.follow_command = False       # Schalter bleibt 'on'
        statuses = [self.cycle(c, 22.5) for _ in range(14)]
        sends = [x for x in c.hass.calls if x[1] == "turn_off"]
        self.assertGreaterEqual(len(sends), 3)
        self.assertIn("asc_switch_off_unconfirmed", NOTES.created)
        self.assertIn("cutoff_switch_off_pending", statuses)
        self.assertIn("cutoff_switch_off_unconfirmed", statuses)

    def test_unavailable_switch_is_reported_not_switched(self):
        c = make("unavailable")
        statuses = [self.cycle(c, 22.5) for _ in range(4)]
        self.assertEqual(c.hass.calls, [])
        self.assertIn("cutoff_switch_unavailable", statuses)

    def test_switch_error_is_reported(self):
        c = make()
        c.hass.fail = True
        statuses = [self.cycle(c, 22.5) for _ in range(4)]
        self.assertIn("cutoff_switch_error", statuses)

    def test_invalid_sensor_does_not_switch_immediately(self):
        c = make()
        for _ in range(5):
            self.assertNotIn("cutoff_switch_off_sent", [self.cycle(c, None)])
        self.assertEqual(c.hass.calls, [])


class LockFlow(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self._orig = coord_mod.time.monotonic
        coord_mod.time.monotonic = self.clock
        NOTES.created.clear(); NOTES.dismissed.clear()

    def tearDown(self): coord_mod.time.monotonic = self._orig

    def cycle(self, c, chem="lead_full_emergency", mode="adaptive"):
        r = run(c._async_manage_full_lock(chem, mode))
        self.clock.advance(10)
        return r

    def test_emergency_turns_switch_off_and_confirms(self):
        c = make()
        self.assertEqual(self.cycle(c), "turn_off_sent")
        self.assertTrue(c.controller.state.inverter_full_lock_owned)
        self.assertEqual(self.cycle(c), "turn_off_confirmed")
        self.assertEqual(self.cycle(c), "locked_off")

    def test_slow_switch_is_not_mistaken_for_manual_override(self):
        c = make()
        c.hass.follow_command = False
        self.assertEqual(self.cycle(c), "turn_off_sent")
        self.assertEqual(self.cycle(c), "turn_off_pending")      # noch in der Wartezeit
        c.hass.set(SWITCH, "off")                                # Schalter zieht verspätet nach
        self.assertEqual(self.cycle(c), "turn_off_confirmed")
        self.assertTrue(c.controller.state.inverter_full_lock_owned)

    def test_stuck_switch_alerts(self):
        c = make()
        c.hass.follow_command = False
        statuses = [self.cycle(c) for _ in range(14)]
        self.assertIn("turn_off_retry", statuses)
        self.assertIn("turn_off_unconfirmed", statuses)
        self.assertIn("asc_switch_off_unconfirmed", NOTES.created)

    def test_manual_switch_on_during_lock_is_noticed_then_locked_again(self):
        c = make()
        self.cycle(c); self.cycle(c)                              # abgeschaltet und bestätigt
        c.hass.set(SWITCH, "on")                                  # Benutzer schaltet ein
        self.assertEqual(self.cycle(c), "manual_override_on")
        self.assertFalse(c.controller.state.inverter_full_lock_owned)
        self.assertEqual(self.cycle(c), "turn_off_sent")          # Notfallregel greift erneut

    def test_renamed_switch_stale_owner_released_then_locked(self):
        c = make("on")
        c.controller.state.inverter_full_lock_owned = True
        c.controller.state.inverter_full_lock_entity = OLD
        self.assertEqual(self.cycle(c), "stale_owner_released")
        self.assertEqual(self.cycle(c), "turn_off_sent")
        self.assertEqual(c.controller.state.inverter_full_lock_entity, SWITCH)

    def test_renamed_switch_already_off_is_adopted_without_commands(self):
        c = make("off")
        c.controller.state.inverter_full_lock_owned = True
        c.controller.state.inverter_full_lock_entity = OLD
        self.assertEqual(self.cycle(c), "owner_switch_adopted")
        self.assertEqual(c.hass.calls, [])
        self.assertEqual(self.cycle(c), "locked_off")

    def test_monitor_mode_never_switches(self):
        c = make()
        self.assertEqual(self.cycle(c, mode="monitor"), "monitor_no_action")
        self.assertEqual(c.hass.calls, [])

    def test_unavailable_switch_is_reported(self):
        c = make("unavailable")
        self.assertEqual(self.cycle(c), "switch_unavailable")
        self.assertEqual(c.hass.calls, [])

    def test_release_only_after_confirmed_full(self):
        c = make("off")
        c.controller.state.inverter_full_lock_owned = True
        c.controller.state.inverter_full_lock_entity = SWITCH
        self.assertEqual(self.cycle(c, chem="lead_daily_full"), "awaiting_confirmed_full")
        self.assertEqual(c.hass.calls, [])


class CutoffRecoveryFlow(unittest.TestCase):
    """After a battery cutoff the inverter only returns with a FULL anchor newer than the cutoff."""
    def setUp(self):
        self.clock = Clock()
        self._orig = coord_mod.time.monotonic
        coord_mod.time.monotonic = self.clock
        NOTES.created.clear(); NOTES.dismissed.clear()

    def tearDown(self): coord_mod.time.monotonic = self._orig

    def tripped(self):
        c = make()
        for _ in range(5):
            run(c._async_manage_cutoff(22.5, -5.0, 300.0)); self.clock.advance(10)
        self.assertTrue(c._cutoff_latched)
        self.assertEqual(c.hass.get(SWITCH).state, "off")
        self.assertIsNotNone(c.controller.state.cutoff_full_required_ts)
        return c

    def recover(self, c):
        return run(c._async_manage_cutoff(24.0, 3.0, 0.0))

    def test_recovery_keeps_inverter_off_and_takes_ownership(self):
        c = self.tripped()
        self.assertEqual(self.recover(c), "recovered_wait_for_full")
        st = c.controller.state
        self.assertTrue(st.inverter_full_lock_owned)
        self.assertEqual(st.inverter_full_lock_entity, SWITCH)

    def test_old_full_anchor_does_not_release(self):
        c = self.tripped(); self.recover(c)
        st = c.controller.state
        st.last_full_anchor_ts = st.cutoff_full_required_ts - 3 * 24 * 3600
        calls = len(c.hass.calls)
        r = run(c._async_manage_full_lock("lead_post_full", "adaptive"))
        self.assertEqual(r, "awaiting_full_after_cutoff")
        self.assertEqual(len(c.hass.calls), calls)

    def test_new_full_anchor_switches_on(self):
        c = self.tripped(); self.recover(c)
        st = c.controller.state
        st.last_full_anchor_ts = st.cutoff_full_required_ts + 2 * 3600 - 7200 - 4000
        st.last_full_anchor_ts = coord_mod.time.time() - 4000
        st.cutoff_full_required_ts = coord_mod.time.time() - 20000
        r = run(c._async_manage_full_lock("lead_post_full", "adaptive"))
        self.assertEqual(r, "turn_on_sent")
        self.assertIn(("switch", "turn_on", SWITCH), c.hass.calls)
        self.assertIsNone(st.cutoff_full_required_ts)
        self.assertFalse(st.inverter_full_lock_owned)

    def test_new_full_needs_one_hour_hold(self):
        c = self.tripped(); self.recover(c)
        st = c.controller.state
        st.cutoff_full_required_ts = coord_mod.time.time() - 20000
        st.last_full_anchor_ts = coord_mod.time.time() - 600
        r = run(c._async_manage_full_lock("lead_post_full", "adaptive"))
        self.assertEqual(r, "awaiting_confirmed_full")

    def test_manual_switch_on_is_respected_and_clears_wait(self):
        c = self.tripped(); self.recover(c)
        c.hass.set(SWITCH, "on")
        r = run(c._async_manage_full_lock("lead_daily_full", "adaptive"))
        self.assertEqual(r, "already_on_release")
        self.assertIsNone(c.controller.state.cutoff_full_required_ts)

    def test_trip_sends_phone_notification_once(self):
        c = make()
        c.cfg["notify_service"] = "notify.mobile_app_test"
        for _ in range(8):
            run(c._async_manage_cutoff(22.5, -5.0, 300.0)); self.clock.advance(10)
        pushes = [x for x in c.hass.calls if x[0] == "notify"]
        self.assertEqual(len(pushes), 1)
        self.assertEqual(pushes[0][1], "mobile_app_test")
        self.assertIn("asc_cutoff_trip", NOTES.created)

    def test_no_phone_service_configured_only_persistent_notification(self):
        c = self.tripped()
        self.assertEqual([x for x in c.hass.calls if x[0] == "notify"], [])
        self.assertIn("asc_cutoff_trip", NOTES.created)

    def test_failing_phone_service_does_not_break_the_cutoff(self):
        c = make()
        c.cfg["notify_service"] = "notify.kaputt"
        c.hass.fail = False
        orig = c.hass.async_call
        async def flaky(domain, service, data, blocking=False):
            if domain == "notify": raise RuntimeError("no such service")
            return await orig(domain, service, data, blocking)
        c.hass.async_call = flaky
        for _ in range(5):
            run(c._async_manage_cutoff(22.5, -5.0, 300.0)); self.clock.advance(10)
        self.assertTrue(c._cutoff_latched)
        self.assertEqual(c.hass.get(SWITCH).state, "off")

    def test_resume_sends_phone_notification(self):
        c = self.tripped(); c.cfg["notify_service"] = "notify.mobile_app_test"
        self.recover(c)
        st = c.controller.state
        st.cutoff_full_required_ts = coord_mod.time.time() - 20000
        st.last_full_anchor_ts = coord_mod.time.time() - 4000
        run(c._async_manage_full_lock("lead_post_full", "adaptive"))
        self.assertEqual(len([x for x in c.hass.calls if x[0] == "notify"]), 1)

    def test_recovery_with_switch_already_on_needs_no_wait(self):
        c = self.tripped()
        c.hass.set(SWITCH, "on")
        self.assertEqual(self.recover(c), "recovered_manual_reenable_if_needed")
        self.assertIsNone(c.controller.state.cutoff_full_required_ts)


class ManualOffPriorityFlow(unittest.TestCase):
    """Hand-Vorrang: vor der Notabschaltung von Hand aus -> bleibt nach FULL aus (nur mit Schalter an)."""
    def setUp(self):
        self.clock = Clock()
        self._orig = coord_mod.time.monotonic
        coord_mod.time.monotonic = self.clock
        NOTES.created.clear(); NOTES.dismissed.clear()

    def tearDown(self): coord_mod.time.monotonic = self._orig

    def make(self, switch="off", priority=True):
        c = make(switch)
        c.controller.mode = "adaptive"
        c.controller.state.manual_off_priority_enabled = priority
        c.cfg["backup_inverter_switch"] = "switch.ez1_power"
        c.hass.set("switch.ez1_power", "on")
        return c

    def cycle(self, c, v=22.5, a=-5.0):
        r = run(c._async_manage_cutoff(v, a, 300.0))
        run(c._async_manage_extra_switches())
        self.clock.advance(10)
        return r

    def trip(self, c):
        for _ in range(5): self.cycle(c)
        self.assertTrue(c._cutoff_latched)

    def full(self, c):
        st = c.controller.state
        st.cutoff_full_required_ts = coord_mod.time.time() - 20000
        st.last_full_anchor_ts = coord_mod.time.time() - 4000
        return run(c._async_manage_full_lock("lead_post_full", "adaptive"))

    def ons(self, c): return [x[2] for x in c.hass.calls if x[1] == "turn_on"]

    def test_default_is_off_and_survives_old_storage(self):
        st = storage.LearningState.from_dict({})
        self.assertFalse(st.manual_off_priority_enabled)
        self.assertFalse(st.cutoff_inverter_manual_off)

    def test_hand_off_stays_off_and_backup_waits_for_full(self):
        c = self.make(); self.trip(c)
        self.assertEqual(self.cycle(c, 24.0, 3.0), "recovered_wait_for_full")
        self.cycle(c, 24.0, 3.0)
        self.assertEqual(self.ons(c), [])                      # Backup nicht schon beim Erholen
        self.assertEqual(self.full(c), "manual_off_kept")
        self.assertIn("asc_cutoff_resume", NOTES.created)
        self.cycle(c, 26.0, 3.0)
        self.assertEqual(self.ons(c), ["switch.ez1_power"])
        st = c.controller.state
        self.assertEqual((st.inverter_full_lock_owned, st.cutoff_full_required_ts, st.cutoff_inverter_manual_off), (False, None, False))
        self.assertEqual(run(c._async_manage_full_lock("lead_post_full", "adaptive")), "no_lock")

    def test_switch_off_keeps_todays_behaviour(self):
        c = self.make(priority=False); self.trip(c); self.cycle(c, 24.0, 3.0)
        self.assertEqual(self.full(c), "turn_on_sent")
        self.assertFalse(c.controller.state.cutoff_inverter_manual_off)

    def test_position_at_full_counts(self):
        c = self.make(priority=False); self.trip(c); self.cycle(c, 24.0, 3.0)
        c.controller.state.manual_off_priority_enabled = True
        self.assertEqual(self.full(c), "manual_off_kept")

    def test_switched_off_by_asc_returns(self):
        c = self.make("on"); self.trip(c); self.cycle(c, 24.0, 3.0)
        self.assertEqual(self.full(c), "turn_on_sent")

    def test_off_by_lock_or_passthrough_is_not_by_hand(self):
        for field in ("inverter_full_lock_owned", "passthrough_switch_owned"):
            c = self.make(); setattr(c.controller.state, field, True)
            c.controller.state.inverter_full_lock_entity = SWITCH
            self.trip(c); self.cycle(c, 24.0, 3.0)
            self.assertEqual(self.full(c), "turn_on_sent", field)

    def test_second_trip_while_waiting_keeps_the_marker(self):
        c = self.make(); self.trip(c); self.cycle(c, 24.0, 3.0)
        self.trip(c); self.cycle(c, 24.0, 3.0)
        self.assertEqual(self.full(c), "manual_off_kept")

    def test_switched_on_during_cutoff_is_switched_off_by_asc_and_returns(self):
        c = self.make(); self.trip(c)
        c.hass.set(SWITCH, "on")
        self.cycle(c)
        self.assertEqual(c.hass.get(SWITCH).state, "off")
        self.cycle(c, 24.0, 3.0)
        self.assertEqual(self.full(c), "turn_on_sent")

    def test_changed_switch_that_is_on_drops_the_marker(self):
        c = self.make(); self.trip(c); self.cycle(c, 24.0, 3.0)
        c.controller.state.inverter_full_lock_entity = OLD
        c.hass.set(SWITCH, "on")
        self.assertEqual(run(c._async_manage_full_lock("lead_post_full", "adaptive")), "stale_owner_released")
        self.assertFalse(c.controller.state.cutoff_inverter_manual_off)

    def test_own_switch_off_is_not_by_hand_after_unreachable_recovery(self):
        c = self.make("on"); self.trip(c)
        c.hass.set(SWITCH, "unavailable")                      # beim Erholen nicht erreichbar: keine Besitzmarke
        self.assertEqual(self.cycle(c, 24.0, 3.0), "recovered_manual_reenable_if_needed")
        c.hass.set(SWITCH, "off")
        self.trip(c); self.cycle(c, 24.0, 3.0)
        self.assertEqual(self.full(c), "turn_on_sent")

    def test_lost_turn_on_after_full_is_not_by_hand(self):
        c = self.make("on"); self.trip(c); self.cycle(c, 24.0, 3.0)
        self.assertEqual(self.full(c), "turn_on_sent")         # FakeHass führt turn_on nicht aus: bleibt "off"
        self.trip(c); self.cycle(c, 24.0, 3.0)
        self.assertEqual(self.full(c), "turn_on_sent")

    def test_off_by_hand_after_asc_released_it_counts_as_by_hand(self):
        c = self.make("on"); self.trip(c); self.cycle(c, 24.0, 3.0); self.full(c)
        c.hass.set(SWITCH, "on"); self.cycle(c, 25.5)
        c.hass.set(SWITCH, "off"); self.trip(c); self.cycle(c, 24.0, 3.0)
        self.assertEqual(self.full(c), "manual_off_kept")

    def test_unreachable_uses_last_known_state(self):
        for last, expected in (("off", "manual_off_kept"), ("on", "turn_on_sent"), (None, "turn_on_sent")):
            c = self.make(last or "unavailable")
            self.cycle(c, 25.5)
            c.hass.set(SWITCH, "unavailable")
            self.trip(c)
            c.hass.set(SWITCH, "off")
            self.cycle(c, 24.0, 3.0)
            self.assertEqual(self.full(c), expected, last)


class TrackerUnit(unittest.TestCase):
    def test_states(self):
        t = switch_confirm.SwitchOffTracker(confirm_after_s=15, alert_after_attempts=3)
        self.assertEqual(t.observe("on", 0), "idle")
        t.sent(0)
        self.assertEqual(t.observe("on", 5), "pending")
        self.assertEqual(t.observe("on", 20), "retry")
        self.assertEqual(t.observe("unavailable", 20), "unavailable")
        self.assertEqual(t.observe("off", 21), "confirmed_off")
        self.assertEqual(t.observe("off", 22), "idle")


class EmergencyReserveFlow(unittest.TestCase):
    """Notstrom-Vorsorge: Wechselrichter bleibt aus, Handeinschalten wird respektiert."""
    def setUp(self):
        self.clock = Clock()
        self._orig = coord_mod.time.monotonic
        coord_mod.time.monotonic = self.clock
        NOTES.created.clear(); NOTES.dismissed.clear()

    def tearDown(self): coord_mod.time.monotonic = self._orig

    def cycle(self, c, chem="healthy", mode="adaptive"):
        r = run(c._async_manage_full_lock(chem, mode))
        self.clock.advance(10)
        return r

    def make(self, switch_state="on"):
        c = make(switch_state)
        c.controller.state.emergency_reserve_enabled = True
        c._emergency_manual_on = False
        return c

    def test_switches_inverter_off_without_any_full_lock_need(self):
        c = self.make()
        self.assertEqual(self.cycle(c), "turn_off_sent")
        self.assertEqual(self.cycle(c), "emergency_turn_off_confirmed")
        self.assertEqual(self.cycle(c), "emergency_off")

    def test_already_off_is_left_alone(self):
        c = self.make("off")
        self.assertEqual(self.cycle(c), "emergency_already_off")
        self.assertEqual(c.hass.calls, [])

    def test_manual_switch_on_is_respected(self):
        c = self.make()
        self.cycle(c); self.cycle(c)
        c.hass.set(SWITCH, "on")                                   # Benutzer braucht den Wechselrichter
        self.assertEqual(self.cycle(c), "emergency_manual_on")
        n = len(c.hass.calls)
        for _ in range(5):
            self.assertEqual(self.cycle(c), "emergency_manual_on")
        self.assertEqual(len(c.hass.calls), n)                     # ASC schaltet nicht wieder aus

    def test_takes_over_again_after_user_switched_off(self):
        c = self.make()
        self.cycle(c); self.cycle(c)
        c.hass.set(SWITCH, "on"); self.cycle(c)
        c.hass.set(SWITCH, "off")
        self.assertEqual(self.cycle(c), "emergency_already_off")
        c.hass.set(SWITCH, "on")
        self.assertEqual(self.cycle(c), "turn_off_sent")

    def test_monitor_mode_does_not_switch(self):
        c = self.make()
        self.assertEqual(self.cycle(c, mode="monitor"), "monitor_no_action")
        self.assertEqual(c.hass.calls, [])

    def test_unavailable_switch_waits(self):
        c = self.make("unavailable")
        self.assertEqual(self.cycle(c), "switch_unavailable")

    def test_disabled_reserve_hands_back_to_the_normal_lock(self):
        c = self.make()
        self.cycle(c); self.cycle(c)
        c.controller.state.emergency_reserve_enabled = False
        # Besitzmarke bleibt; ohne bestätigtes FULL wird nicht eingeschaltet
        self.assertEqual(self.cycle(c, chem="lead_pre_full"), "awaiting_confirmed_full")
        self.assertEqual([x for x in c.hass.calls if x[1] == "turn_on"], [])


EZ1 = "switch.ez1_power"
SHELLY = "switch.shelly_main"


class ExtraSwitchFlow(unittest.TestCase):
    """dev6: EZ1 folgt jeder Schutzabschaltung, Shelly nur bei Notabschaltung (Rückfall / WLAN instabil)."""
    def setUp(self):
        self.clock = Clock()
        self._orig = coord_mod.time.monotonic
        coord_mod.time.monotonic = self.clock
        NOTES.created.clear(); NOTES.dismissed.clear()

    def tearDown(self): coord_mod.time.monotonic = self._orig

    def make(self, main="on", ez1="on", shelly=None):
        c = make(main)
        c.controller.mode = "adaptive"
        c.cfg["backup_inverter_switch"] = EZ1
        c.hass.set(EZ1, ez1)
        if shelly is not None:
            c.cfg["main_switch"] = SHELLY
            c.hass.set(SHELLY, shelly)
        return c

    def cycle(self, c, v=22.5, a=-5.0):
        run(c._async_manage_cutoff(v, a, 300.0))
        r = run(c._async_manage_extra_switches())
        self.clock.advance(10)
        return dict(r)

    def test_cutoff_switches_both_inverters_off(self):
        c = self.make()
        out = [self.cycle(c) for _ in range(5)]
        self.assertIn(("switch", "turn_off", SWITCH), c.hass.calls)
        self.assertIn(("switch", "turn_off", EZ1), c.hass.calls)
        self.assertIn(EZ1, c.controller.state.extra_switches_owned)
        self.assertIn("ez1_off_confirmed", [o["backup_switch_status"] for o in out])

    def test_ez1_stays_off_until_main_inverter_released_after_full(self):
        c = self.make()
        for _ in range(5): self.cycle(c)
        self.cycle(c, v=24.0, a=3.0)   # erholt: Haupt-WR wartet auf FULL
        self.assertTrue(c.controller.state.inverter_full_lock_owned)
        self.assertEqual(self.cycle(c, v=24.0, a=3.0)["backup_switch_status"], "ez1_held_off")
        st = c.controller.state
        st.last_full_anchor_ts = coord_mod.time.time() - 4000
        st.cutoff_full_required_ts = coord_mod.time.time() - 20000
        self.assertEqual(run(c._async_manage_full_lock("lead_post_full", "adaptive")), "turn_on_sent")
        self.assertEqual(self.cycle(c, v=24.0, a=3.0)["backup_switch_status"], "ez1_on_sent")
        self.assertIn(("switch", "turn_on", EZ1), c.hass.calls)
        self.assertNotIn(EZ1, st.extra_switches_owned)

    def test_ez1_off_by_hand_is_never_switched_on(self):
        c = self.make(ez1="off")
        for _ in range(5): self.cycle(c)
        self.cycle(c, v=24.0, a=3.0)
        c.controller.state.inverter_full_lock_owned = False
        self.cycle(c, v=24.0, a=3.0)
        self.assertNotIn(("switch", "turn_on", EZ1), c.hass.calls)

    def test_ez1_manual_on_during_cutoff_is_respected(self):
        c = self.make()
        for _ in range(4): self.cycle(c)
        c.hass.set(EZ1, "on")
        calls = len([x for x in c.hass.calls if x[2] == EZ1])
        out = [self.cycle(c) for _ in range(4)]
        self.assertEqual(out[-1]["backup_switch_status"], "ez1_manual_on")
        self.assertEqual(len([x for x in c.hass.calls if x[2] == EZ1]), calls)

    def test_emergency_reserve_and_full_lock_switch_ez1(self):
        c = self.make()
        c.controller.state.emergency_reserve_enabled = True
        self.assertEqual(self.cycle(c, v=26.0)["backup_switch_status"], "ez1_off_sent")
        c.controller.state.emergency_reserve_enabled = False
        c.controller.state.inverter_full_lock_owned = True
        self.assertEqual(self.cycle(c, v=26.0)["backup_switch_status"], "ez1_off_confirmed")
        c.controller.state.inverter_full_lock_owned = False
        self.assertEqual(self.cycle(c, v=26.0)["backup_switch_status"], "ez1_on_sent")

    def test_monitor_mode_emergency_does_not_switch_ez1(self):
        c = self.make()
        c.controller.mode = "monitor"
        c.controller.state.emergency_reserve_enabled = True
        self.cycle(c, v=26.0)
        self.assertEqual(c.hass.calls, [])

    def test_controller_disabled_switches_nothing(self):
        c = self.make(shelly="on")
        c.controller.enabled = False
        c._cutoff_latched = True
        out = self.cycle(c)
        self.assertEqual([x for x in c.hass.calls if x[2] in (EZ1, SHELLY)], [])
        self.assertEqual(out["backup_switch_status"], "controller_disabled")

    def test_shelly_not_switched_when_inverters_confirm_off(self):
        c = self.make(shelly="on")
        out = [self.cycle(c) for _ in range(12)]
        self.assertNotIn(("switch", "turn_off", SHELLY), c.hass.calls)
        self.assertEqual(out[-1]["main_switch_reason"], "waiting")

    def test_shelly_fallback_when_inverter_switch_unreachable(self):
        c = self.make(main="unavailable", shelly="on")
        out = [self.cycle(c) for _ in range(6)]
        self.assertNotIn(("switch", "turn_off", SHELLY), c.hass.calls)   # < 60 s
        out += [self.cycle(c) for _ in range(5)]
        self.assertIn(("switch", "turn_off", SHELLY), c.hass.calls)
        self.assertIn("fallback", [o["main_switch_reason"] for o in out])
        self.assertIn(SHELLY, c.controller.state.extra_switches_owned)

    def test_shelly_immediately_when_wifi_unstable(self):
        c = self.make(shelly="on")
        now = coord_mod.time.time()
        c.controller.state.switch_outage_ts = [now - 3600] * 10
        out = [self.cycle(c) for _ in range(3)]
        self.assertIn(("switch", "turn_off", SHELLY), c.hass.calls)
        self.assertEqual(out[-1]["wlan_unstable"], 1)

    def test_shelly_back_on_after_recovery_and_inverter_held_off(self):
        c = self.make(main="unavailable", shelly="on")
        for _ in range(12): self.cycle(c)
        self.assertEqual(c.hass.get(SHELLY).state, "off")
        out = self.cycle(c, v=24.0, a=3.0)     # erholt
        self.assertEqual(out["main_switch_status"], "main_on_sent")
        self.assertIn(("switch", "turn_on", SHELLY), c.hass.calls)
        st = c.controller.state
        self.assertTrue(st.inverter_full_lock_owned)            # Haupt-WR wird weiter gehalten
        self.assertIsNotNone(st.cutoff_full_required_ts)
        # Versorgung zurück, WR startet "an": ASC schaltet ihn wieder aus statt "von Hand" anzunehmen
        c.hass.set(SHELLY, "on"); c.hass.set(SWITCH, "on")
        r = run(c._async_manage_full_lock("healthy", "adaptive"))
        self.assertEqual(r, "turn_off_sent")
        self.assertTrue(st.inverter_full_lock_owned)

    def test_shelly_manual_on_is_respected(self):
        c = self.make(main="unavailable", shelly="on")
        for _ in range(12): self.cycle(c)
        c.hass.set(SHELLY, "on")
        n = len(c.hass.calls)
        out = [self.cycle(c) for _ in range(3)]
        self.assertEqual(out[-1]["main_switch_status"], "main_manual_on")
        self.assertEqual(len([x for x in c.hass.calls[n:] if x[2] == SHELLY]), 0)

    def test_outages_counted_only_when_longer_than_15s(self):
        c = self.make(main="off", ez1="off", shelly="on")
        c.hass.set(SWITCH, "unavailable")
        self.cycle(c, v=26.0)
        c.hass.set(SWITCH, "off")
        self.cycle(c, v=26.0)
        self.assertEqual(c.controller.state.switch_outage_ts, [])
        c.hass.set(SWITCH, "unavailable")
        for _ in range(3): out = self.cycle(c, v=26.0)
        self.assertEqual(out["switch_outages_72h"], 1)

    def test_same_switch_as_inverter_is_ignored(self):
        c = self.make()
        c.cfg["main_switch"] = SWITCH
        out = self.cycle(c)
        self.assertEqual(out["main_switch_status"], "not_configured")


class _FakeEstimate:
    reserve_fraction = 0.42; stored_energy_kwh = 4.0; measurement_quality = "synced"
    energy_state_confidence = 0.8; pv_charge_state = "charging"; full_charge_voltage_v = 29.4
    events = ("FULL_ANCHOR",)


class _FakeBattery:
    def __init__(self): self.calls = []
    def observe(self, **kw):
        self.calls.append(kw); return _FakeEstimate()


class _FakeRecorder:
    path = "/tmp/x.csv"
    def __init__(self): self.rows = []
    async def async_append(self, row): self.rows.append(row)


class PausedBatteryObservation(unittest.TestCase):
    """dev7: Freigabe (Shelly) aus -> Regelung pausiert, Energiebilanz/FULL-Erkennung laufen weiter."""
    def make(self, release="off"):
        c = make("off")
        c.cfg.update({"battery_voltage_sensor": "sensor.v", "battery_current_sensor": "sensor.a",
                      "grid_sensor": "sensor.g", "inverter_output_sensor": "sensor.inv", "pv_sensor": "sensor.pv",
                      "target_helper": "input_number.t", "battery_low_helper": "input_number.low",
                      "absorption_voltage_v": 29.4, "absorption_tolerance_v": 0.4, "absorption_minutes": 120.0})
        for e, v in (("sensor.v", "27.1"), ("sensor.a", "6.5"), ("sensor.g", "300"), ("sensor.pv", "180"),
                     ("sensor.inv", "unavailable"), ("switch.input_solar", release)):
            c.hass.set(e, v)
        c.controller.battery = _FakeBattery()
        c.controller.reset_transient = lambda: None
        c.controller.mode = "adaptive"
        c.controller.state.flight_recorder_enabled = True
        c.recorder = _FakeRecorder()
        c._cycles_since_save = 0; c._solar_was_enabled = True; c._warmup_pending = False
        c._last_pause_record = -1e9; c._last_cutoff_status = "ok"
        c._last_credit_v = None; c._last_relaxed_v = None
        return c

    def test_estimator_runs_while_release_off(self):
        c = self.make()
        data = run(c._async_update_data())
        self.assertEqual(data["status"], "paused")
        self.assertEqual(len(c.controller.battery.calls), 1)
        kw = c.controller.battery.calls[0]
        self.assertEqual((kw["battery_v"], kw["battery_a"], kw["inverter_output_w"]), (27.1, 6.5, 0.0))
        self.assertEqual(data["battery_reserve_fraction"], 42.0)
        self.assertEqual(data["measurement_quality"], "synced")
        row = c.recorder.rows[-1]
        self.assertTrue(row["events"].startswith("PAUSED:solar_release_off"))
        self.assertIn("FULL_ANCHOR", row["events"])
        self.assertEqual(row["battery_reserve"], 42.0)
        # Regelung pausiert: kein Zielwert, kein Schalter
        self.assertEqual([x for x in c.hass.calls if x[0] in ("input_number", "switch")], [])

    def test_invalid_battery_sensor_skips_estimator(self):
        c = self.make()
        c.hass.set("sensor.v", "unavailable")
        run(c._async_update_data())
        self.assertEqual(c.controller.battery.calls, [])


class PassthroughSwitchFlow(unittest.TestCase):
    """PV-Durchleitung: nachts aus, morgens an, nur eigene Abschaltung, Hand hat Vorrang."""
    def setUp(self):
        self.clock = Clock()
        self._orig = coord_mod.time.monotonic
        coord_mod.time.monotonic = self.clock
        NOTES.created.clear(); NOTES.dismissed.clear()

    def tearDown(self): coord_mod.time.monotonic = self._orig

    def make(self, switch_state="on"):
        c = make(switch_state)
        c._pt_off = switch_confirm.SwitchOffTracker(confirm_after_s=15.0)
        c._pt_manual_on = False
        c._pt_last_on_cmd = None
        return c

    def cycle(self, c, mode="pv_passthrough", pv=True, lock="no_lock", advance=10):
        r = run(c._async_manage_passthrough_switch(mode, pv, lock))
        self.clock.advance(advance)
        return r

    def ons(self, c): return [x for x in c.hass.calls if x[1] == "turn_on"]

    def test_day_runs_without_switching(self):
        c = self.make()
        self.assertEqual(self.cycle(c), "pt_active")
        self.assertEqual(c.hass.calls, [])

    def test_evening_off_then_morning_on(self):
        c = self.make()
        self.assertEqual(self.cycle(c, pv=False), "pt_turn_off_sent")
        self.assertTrue(c.controller.state.passthrough_switch_owned)
        self.assertEqual(self.cycle(c, pv=False), "pt_turn_off_confirmed")
        self.assertEqual(self.cycle(c, pv=False), "pt_off_night")
        self.assertEqual(self.cycle(c, pv=True), "pt_turn_on_sent")
        self.assertEqual(len(self.ons(c)), 1)
        c.hass.set(SWITCH, "on")
        self.assertEqual(self.cycle(c, pv=True), "pt_on_confirmed")
        self.assertFalse(c.controller.state.passthrough_switch_owned)

    def test_morning_on_also_when_planner_chose_normal(self):
        c = self.make()
        self.cycle(c, pv=False); self.cycle(c, pv=False)
        self.assertEqual(self.cycle(c, mode="normal", pv=True), "pt_turn_on_sent")

    def test_turn_on_not_repeated_every_cycle(self):
        c = self.make()
        self.cycle(c, pv=False); self.cycle(c, pv=False)
        c.hass.follow_command = True
        self.cycle(c, pv=True)                                   # Schalter bleibt (noch) aus
        self.assertEqual(self.cycle(c, pv=True), "pt_turn_on_pending")
        self.assertEqual(len(self.ons(c)), 1)

    def test_manual_off_is_never_switched_on(self):
        c = self.make("off")
        self.assertEqual(self.cycle(c, pv=True), "pt_off_not_owned")
        self.assertEqual(self.cycle(c, mode="normal", pv=True), "pt_idle")
        self.assertEqual(self.ons(c), [])

    def test_manual_on_at_night_is_respected_until_morning(self):
        c = self.make()
        self.cycle(c, pv=False); self.cycle(c, pv=False)
        c.hass.set(SWITCH, "on")                                 # Benutzer schaltet nachts ein
        self.assertEqual(self.cycle(c, pv=False), "pt_manual_on")
        n = len(c.hass.calls)
        for _ in range(5):
            self.assertEqual(self.cycle(c, pv=False), "pt_manual_on")
        self.assertEqual(len(c.hass.calls), n)
        self.assertEqual(self.cycle(c, pv=True), "pt_active")
        self.assertEqual(self.cycle(c, pv=False), "pt_turn_off_sent")   # nächster Abend wieder normal

    def test_locks_and_cutoff_have_priority(self):
        for lock in ("cutoff_priority", "turn_off_sent", "emergency_off", "awaiting_confirmed_full", "monitor_no_action"):
            c = self.make()
            self.assertEqual(self.cycle(c, pv=False, lock=lock), "lock_priority")
            self.assertEqual(c.hass.calls, [])
        c = self.make()
        c.controller.state.cutoff_full_required_ts = 123.0
        self.assertEqual(self.cycle(c, pv=False), "lock_priority")

    def test_owned_off_is_not_switched_on_while_locked(self):
        c = self.make()
        self.cycle(c, pv=False); self.cycle(c, pv=False)
        self.assertEqual(self.cycle(c, pv=True, lock="already_off_not_owned"), "lock_priority")
        self.assertEqual(self.ons(c), [])
        self.assertEqual(self.cycle(c, pv=True), "pt_turn_on_sent")    # Sperre vorbei: eigene Abschaltung zurücknehmen

    def test_stuck_switch_retried_and_alerted(self):
        c = self.make()
        c.hass.follow_command = False
        self.assertEqual(self.cycle(c, pv=False, advance=5), "pt_turn_off_sent")
        self.assertEqual(self.cycle(c, pv=False, advance=20), "pt_turn_off_pending")
        self.assertEqual(self.cycle(c, pv=False, advance=20), "pt_turn_off_retry")
        self.assertEqual(self.cycle(c, pv=False, advance=20), "pt_turn_off_unconfirmed")
        self.assertIn("asc_switch_off_unconfirmed", NOTES.created)

    def test_unavailable_switch_waits(self):
        c = self.make("unavailable")
        self.assertEqual(self.cycle(c, pv=False), "switch_unavailable")
        self.assertEqual(c.hass.calls, [])


class PassthroughControllerLimit(unittest.TestCase):
    """Controller: Durchleitung begrenzt den Ausgang auf die PV, FULL-Sperre bleibt 0 W."""
    def calc(self, chem="lead_acid", pv=150.0, battery_a=0.0, emergency_days=None):
        from datetime import datetime
        ctl_mod = sys.modules[f"{PKG}.controller"]
        st = storage.LearningState()
        st.battery_chemistry = chem
        now = datetime.now().astimezone()
        st.day_mode, st.day_mode_day, st.day_mode_reason = "pv_passthrough", now.date().isoformat(), "full_and_weak_forecast"
        if emergency_days is not None:
            st.last_full_anchor_ts = now.timestamp() - emergency_days * 86400
        ctl = ctl_mod.AdaptiveController(st)
        ctl.day_mode.pv_day_active = True
        snap = ctl_mod.PlantSnapshot(grid_w=400.0, pv_w=pv, daily_production_kwh=0.5, battery_v=27.0, battery_a=battery_a,
                                     battery_w=battery_a * 27.0, inverter_output_w=pv, target_w=pv, battery_low_v=22.8, backup_w=0.0)
        return ctl.calculate(snap, now, 0.0, 200.0, 30.0, 100.0, 660.0)

    def test_output_limited_to_pv(self):
        r = self.calc()
        self.assertEqual(r.day_mode, "pv_passthrough")
        self.assertEqual(r.planner_reason, "pv_passthrough_day")
        self.assertLessEqual(r.effective_limit_w, 150)
        self.assertLessEqual(r.recommended_w, 150)

    def test_full_emergency_still_wins(self):
        r = self.calc(emergency_days=12)
        self.assertEqual(r.chemistry_strategy_state, "lead_full_emergency")
        self.assertEqual(r.effective_limit_w, 0)


if __name__ == "__main__":
    unittest.main()


class MeasurementSpread(unittest.TestCase):
    """v0.4.9: an unchanged value must not look stale (HA keeps last_updated, moves last_reported)."""
    class _S:
        def __init__(self, upd, rep=None):
            import datetime as dt
            self.last_updated = dt.datetime.fromtimestamp(upd)
            self.last_reported = dt.datetime.fromtimestamp(rep) if rep is not None else None

    def _coord(self, v, a):
        c = make()
        c.cfg.update({"battery_voltage_sensor": "sensor.v", "battery_current_sensor": "sensor.a"})
        c.hass.data = {"sensor.v": v, "sensor.a": a}
        return c

    def test_steady_current_with_fresh_report_is_synced(self):
        c = self._coord(self._S(1000.0, 1100.0), self._S(100.0, 1099.0))
        self.assertLess(c._measurement_spread_s(), 5.0)

    def test_without_last_reported_falls_back_to_last_updated(self):
        c = self._coord(self._S(1000.0), self._S(990.0))
        self.assertAlmostEqual(c._measurement_spread_s(), 10.0, places=3)

    def test_really_stale_sensor_is_still_degraded(self):
        c = self._coord(self._S(1000.0, 1100.0), self._S(100.0, 500.0))
        self.assertGreater(c._measurement_spread_s(), 5.0)


class EmergencyDaysSetting(unittest.TestCase):
    def _c(self):
        c = make()
        async def noop(*a, **k): return None
        c.async_request_refresh = noop
        return c

    def test_value_is_clamped_and_rounded(self):
        c = self._c()
        for given, expected in ((12, 12.0), (3, 9.0), (99, 21.0), (10.4, 10.0)):
            run(c.async_set_emergency_days(given))
            self.assertEqual(c.controller.state.lead_emergency_days, expected)


class BackupOutputRead(unittest.TestCase):
    def test_not_configured_is_none(self):
        self.assertIsNone(make()._backup_output_w())

    def test_reads_configured_sensor_and_ignores_unavailable(self):
        c = make()
        c.cfg["backup_power_sensor"] = "sensor.ez1_power"
        c.hass.set("sensor.ez1_power", "287.46")
        self.assertEqual(c._backup_output_w(), 287.5)
        c.hass.set("sensor.ez1_power", "unavailable")
        self.assertIsNone(c._backup_output_w())
