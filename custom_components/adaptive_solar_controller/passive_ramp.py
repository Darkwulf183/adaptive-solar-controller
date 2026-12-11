"""Progressive, self-learning ramp for the passive PV model (0.4.9 dev4).

Display only: the weight is computed, recorded and shown, but no planner reads it yet.
No Home Assistant dependency, so it can be tested on its own.

Weight = min(CAP, theoretical_weight) * ramp(elapsed) * learn_factor
- ramp: 0 at start, 1 after 72 h, progressive (quadratic: slow first, then faster)
- learn_factor: 0..1, start 0.7; one evening comparison per day moves it by at most 0.05
- emergency brake: fewer than MIN_DAYS imported days -> weight 0 and the ramp restarts later
"""
from __future__ import annotations

from datetime import datetime

RAMP_SECONDS = 72 * 3600
CAP = 0.70
MIN_DAYS = 30
LEARN_START = 0.7
LEARN_STEP = 0.05
EVAL_HOUR = 20
ERROR_ALPHA = 0.2
MIN_SCALE_KWH = 0.3


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def ramp_fraction(elapsed_s: float) -> float:
    p = _clamp(elapsed_s / RAMP_SECONDS, 0.0, 1.0)
    return p * p


def active_weight(days: int, theoretical_weight: float | None, start_ts: float | None,
                  now_ts: float, learn_factor: float) -> float:
    if days < MIN_DAYS or start_ts is None or not theoretical_weight:
        return 0.0
    cap = _clamp(min(CAP, float(theoretical_weight)), 0.0, CAP)
    return round(cap * ramp_fraction(now_ts - start_ts) * _clamp(learn_factor, 0.0, 1.0), 4)


def blended(seasonal_kwh: float | None, passive_kwh: float | None, weight: float) -> float | None:
    if seasonal_kwh is None:
        return passive_kwh if weight > 0 else None
    if passive_kwh is None:
        return round(seasonal_kwh, 3)
    return round((1.0 - weight) * seasonal_kwh + weight * passive_kwh, 3)


def update(state, now: datetime, days: int, passive_today: float | None,
           seasonal_today: float | None, actual_today: float | None) -> list[str]:
    """Advance the ramp and run the daily evening comparison. Returns event markers."""
    events: list[str] = []
    if days < MIN_DAYS:
        if state.passive_pv_ramp_start_ts is not None:
            events.append("PASSIVE_PV_RAMP_STOPPED_FEW_DAYS")
        state.passive_pv_ramp_start_ts = None
        return events
    if state.passive_pv_ramp_start_ts is None:
        state.passive_pv_ramp_start_ts = now.timestamp()
        events.append("PASSIVE_PV_RAMP_START")

    day = now.date().isoformat()
    if state.passive_pv_snapshot_day != day and passive_today is not None and seasonal_today is not None:
        # Expectation of the day, taken at its first cycle so later intraday updates do not leak in.
        state.passive_pv_snapshot_day = day
        state.passive_pv_snapshot_passive_kwh = float(passive_today)
        state.passive_pv_snapshot_seasonal_kwh = float(seasonal_today)

    if (now.hour >= EVAL_HOUR and state.passive_pv_eval_day != day
            and state.passive_pv_snapshot_day == day and actual_today is not None):
        p = state.passive_pv_snapshot_passive_kwh
        s = state.passive_pv_snapshot_seasonal_kwh
        a = max(0.0, float(actual_today))
        err_p, err_s = abs(p - a), abs(s - a)
        scale = max(a, p, s, MIN_SCALE_KWH)
        # Relative advantage of the passive model, capped: one outlier day moves at most one step.
        step = LEARN_STEP * _clamp((err_s - err_p) / scale, -1.0, 1.0)
        state.passive_pv_learn_factor = round(_clamp(state.passive_pv_learn_factor + step, 0.0, 1.0), 4)
        if state.passive_pv_error_ema_kwh < 0:
            state.passive_pv_error_ema_kwh, state.seasonal_error_ema_kwh = err_p, err_s
        else:
            state.passive_pv_error_ema_kwh += ERROR_ALPHA * (err_p - state.passive_pv_error_ema_kwh)
            state.seasonal_error_ema_kwh += ERROR_ALPHA * (err_s - state.seasonal_error_ema_kwh)
        state.passive_pv_error_ema_kwh = round(state.passive_pv_error_ema_kwh, 3)
        state.seasonal_error_ema_kwh = round(state.seasonal_error_ema_kwh, 3)
        state.passive_pv_eval_day = day
        events.append(f"PASSIVE_PV_EVAL:p={p:.2f},s={s:.2f},a={a:.2f},f={state.passive_pv_learn_factor:.2f}")
    return events
