"""Tagesmodus "PV-Durchleitung" (v0.4.9 dev5). Reine Logik ohne Home Assistant.

Einmal am Tag, sobald die PV morgens 10 min lang >= 50 W liefert, wird entschieden:
- ``pv_passthrough``: Akku ist (fast) voll und die Prognose reicht nicht, um ihn nach
  einer normalen Entladung wieder zu füllen. Der Wechselrichter gibt dann nur so viel
  ab, wie die PV liefert (Akkustrom ~ 0), unter 30 W PV wird er abgeschaltet.
- ``normal``: der bisherige Planer arbeitet unverändert.

Die Entscheidung gilt bis zum nächsten Morgen. Notabschaltung, Notstrom-Vorsorge und
FULL-Sperre haben immer Vorrang (Coordinator/Controller).
"""
from __future__ import annotations

from dataclasses import dataclass, field

MODE_NORMAL = "normal"
MODE_PASSTHROUGH = "pv_passthrough"

PV_START_W = 50.0         # PV-Tag beginnt: >= 50 W ...
PV_STOP_W = 30.0          # ... endet: < 30 W (Mindestleistung des Wechselrichters)
PV_HOLD_S = 600.0         # jeweils 10 min lang
RESERVE_MIN = 0.90        # Reserve > 90 % (Ralf, 11.12.2026), kein frisches FULL nötig
ESTIMATE_CONF_MIN = 0.45  # Ladezustand muss halbwegs sicher sein
MIN_REFILL_KWH = 1.0

# Regelung auf Akkustrom ~ 0
CHARGE_A = 0.3            # darüber: mehr Leistung freigeben (PV-Rest wird sonst gedrosselt)
DISCHARGE_A = -0.2        # darunter: Akku wird entladen -> sofort zurücknehmen
STEP_MAX_W = 40.0
STEP_MIN_W = 5.0
BINDING_MARGIN_W = 15.0

_LOCK_STATES = ("lead_full_hold", "lead_full_emergency")


@dataclass
class DayModeStatus:
    mode: str
    reason: str
    pv_day_active: bool
    events: list[str] = field(default_factory=list)


def decide(*, reserve_fraction: float, energy_confidence: float, chemistry_state: str,
           today_remaining_kwh: float | None, tomorrow_kwh: float | None,
           expected_need_kwh: float, usable_capacity_kwh: float,
           auto_enabled: bool = True, emergency_reserve: bool = False,
           cutoff_wait: bool = False, calibration: bool = False) -> tuple[str, str]:
    """Tagesentscheidung. Gibt (mode, reason) zurück."""
    if not auto_enabled:
        return MODE_NORMAL, "auto_off"
    if calibration:
        return MODE_NORMAL, "calibration"
    if emergency_reserve:
        return MODE_NORMAL, "emergency_reserve_priority"
    if cutoff_wait:
        return MODE_NORMAL, "cutoff_wait_for_full"
    if chemistry_state in _LOCK_STATES:
        return MODE_NORMAL, "full_lock_priority"
    if energy_confidence < ESTIMATE_CONF_MIN:
        return MODE_NORMAL, "estimate_uncertain"
    if reserve_fraction <= RESERVE_MIN:
        return MODE_NORMAL, "reserve_not_full"
    pv = None
    if today_remaining_kwh is not None or tomorrow_kwh is not None:
        pv = max(0.0, today_remaining_kwh or 0.0) + max(0.0, tomorrow_kwh or 0.0)
    need = max(MIN_REFILL_KWH, min(max(0.0, expected_need_kwh), max(0.0, usable_capacity_kwh)))
    if pv is not None and pv >= need:
        return MODE_NORMAL, "forecast_sufficient"
    return MODE_PASSTHROUGH, "full_and_weak_forecast" if pv is not None else "full_no_forecast"


class DayModePlanner:
    """Hält den Tagesmodus (persistiert in LearningState) und den PV-Tag (Hysterese)."""

    def __init__(self, state) -> None:
        self.state = state
        self.pv_day_active = False
        self._above_since: float | None = None
        self._below_since: float | None = None
        self._limit: float | None = None

    @property
    def mode(self) -> str:
        return self.state.day_mode if self.state.day_mode in (MODE_NORMAL, MODE_PASSTHROUGH) else MODE_NORMAL

    def _observe_pv(self, now_ts: float, pv_w: float) -> str | None:
        """Hysterese für den PV-Tag. Gibt 'start'/'stop' beim Wechsel zurück."""
        if pv_w >= PV_START_W:
            self._below_since = None
            if self._above_since is None:
                self._above_since = now_ts
            if not self.pv_day_active and now_ts - self._above_since >= PV_HOLD_S:
                self.pv_day_active = True
                return "start"
        elif pv_w < PV_STOP_W:
            self._above_since = None
            if self._below_since is None:
                self._below_since = now_ts
            if self.pv_day_active and now_ts - self._below_since >= PV_HOLD_S:
                self.pv_day_active = False
                return "stop"
        else:
            self._above_since = None
            self._below_since = None
        return None

    def update(self, *, now, pv_w: float, decide_kwargs: dict) -> DayModeStatus:
        events: list[str] = []
        change = self._observe_pv(now.timestamp(), pv_w)
        if change == "start":
            events.append("PV_DAY_START")
        elif change == "stop":
            events.append("PV_DAY_END")
            self._limit = None
        today = now.date().isoformat()
        st = self.state
        if self.pv_day_active and st.day_mode_day != today:
            mode, reason = decide(**decide_kwargs)
            st.day_mode_day = today
            st.day_mode = mode
            st.day_mode_reason = reason
            self._limit = None
            events.append(f"DAY_MODE:{mode}:{reason}")
        if not decide_kwargs.get("auto_enabled", True) and st.day_mode != MODE_NORMAL:
            # Automatik von Hand abgeschaltet: sofort zurück zum normalen Betrieb.
            st.day_mode = MODE_NORMAL
            st.day_mode_reason = "auto_off"
            events.append("DAY_MODE:normal:auto_off")
        return DayModeStatus(self.mode, st.day_mode_reason, self.pv_day_active, events)

    def passthrough_limit(self, *, pv_w: float, battery_a: float, battery_v: float,
                          inverter_output_w: float, min_w: float, max_w: float) -> float:
        """Obergrenze der Ausgangsleistung, die den Akkustrom bei ~0 hält.

        Geregelt wird auf den Akkustrom, nicht auf pv_w: bei vollem Akku drosselt der
        Laderegler die PV, pv_w zeigt dann nur, was gerade abgenommen wird.
        """
        if not self.pv_day_active:
            self._limit = None
            return min_w
        if self._limit is None:
            self._limit = max(0.0, pv_w)
        err_w = battery_a * max(1.0, battery_v)  # + lädt, - entlädt
        if battery_a > CHARGE_A:
            # Nur erhöhen, wenn die Grenze gerade wirklich bremst (kein Aufziehen ohne Wirkung).
            if inverter_output_w >= self._limit - BINDING_MARGIN_W:
                self._limit += max(STEP_MIN_W, min(STEP_MAX_W, err_w * 0.5))
        elif battery_a < DISCHARGE_A:
            self._limit = min(self._limit, inverter_output_w) + err_w
        self._limit = max(min_w, min(max_w, self._limit))
        return self._limit
