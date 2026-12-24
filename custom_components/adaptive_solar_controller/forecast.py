from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math

from .storage import LearningState

# v0.4.10 dev1: zwei Prognosequellen. Jede lernt für sich (Korrekturfaktor + Vertrauen),
# der Planer bekommt einen nach Vertrauen gewichteten Mischwert.
SOURCE_FORECAST_SOLAR = "forecast_solar"
SOURCE_OPEN_METEO = "open_meteo"
# Präfix der Felder in LearningState. Forecast.Solar behält die alten Feldnamen (gelerntes bleibt erhalten).
_PREFIX = {SOURCE_FORECAST_SOLAR: "forecast_", SOURCE_OPEN_METEO: "om_forecast_"}
MIN_SOURCE_WEIGHT = 0.05
# 0.4.10 dev3: Grenzen des Korrekturfaktors (unten vorher 0,35; beide Quellen standen im Winter dauerhaft am Anschlag)
BIAS_MIN = 0.15
BIAS_MAX = 1.8


@dataclass
class SourceReading:
    """Rohwerte einer Prognosequelle aus HA (None = nicht konfiguriert oder nicht verfügbar)."""

    power_now_w: float | None = None
    energy_today_kwh: float | None = None
    energy_remaining_kwh: float | None = None
    energy_tomorrow_kwh: float | None = None

    @property
    def available(self) -> bool:
        return self.energy_remaining_kwh is not None or self.energy_tomorrow_kwh is not None


class _SourceLearner:
    """Lernt Korrekturfaktor und Vertrauen einer Quelle gegen die echte PV."""

    def __init__(self, state: LearningState, prefix: str) -> None:
        self.state = state
        self.p = prefix

    def _g(self, name: str):
        return getattr(self.state, self.p + name)

    def _s(self, name: str, value) -> None:
        setattr(self.state, self.p + name, value)

    def new_day(self) -> None:
        self._s("today_anchor_kwh", None)

    def observe(self, now: datetime, actual_pv_w: float, forecast_now_w: float | None, forecast_today_kwh: float | None) -> None:
        if (
            self._g("today_anchor_kwh") is None
            and forecast_today_kwh is not None
            and forecast_today_kwh > 0.05
            and now.hour <= 10
        ):
            self._s("today_anchor_kwh", forecast_today_kwh)

        if forecast_now_w is not None and forecast_now_w >= 100.0 and actual_pv_w >= 0.0:
            raw_ratio = max(0.0, min(2.5, actual_pv_w / forecast_now_w))
            bias = self._g("bias_ema")
            corrected = forecast_now_w * bias
            scale = max(actual_pv_w, corrected, 250.0)
            rel_error = min(1.5, abs(actual_pv_w - corrected) / scale)
            samples = self._g("samples")
            alpha = 0.08 if samples < 40 else 0.025
            if samples == 0:
                self._s("bias_ema", raw_ratio)
                self._s("abs_error_ema", rel_error)
            else:
                self._s("bias_ema", bias + alpha * (raw_ratio - bias))
                err = self._g("abs_error_ema")
                self._s("abs_error_ema", err + alpha * (rel_error - err))
            self._s("samples", samples + 1)

    def finish_day(self, actual: float) -> None:
        forecast = self._g("today_anchor_kwh")
        if forecast is None or forecast <= 0.1:
            return
        ratio = max(0.0, min(2.5, actual / forecast))
        bias = self._g("daily_bias_ema")
        corrected = forecast * bias
        rel_error = min(1.5, abs(actual - corrected) / max(actual, corrected, 0.5))
        n = self._g("daily_samples")
        alpha = 0.25 if n < 5 else 0.12
        if n == 0:
            self._s("daily_bias_ema", ratio)
            self._s("daily_error_ema", rel_error)
        else:
            self._s("daily_bias_ema", bias + alpha * (ratio - bias))
            err = self._g("daily_error_ema")
            self._s("daily_error_ema", err + alpha * (rel_error - err))
        self._s("daily_samples", n + 1)

    def trust(self) -> tuple[float, float, str]:
        samples = self._g("samples")
        sample_conf = min(1.0, samples / 160.0)
        current_accuracy = max(0.0, 1.0 - min(1.0, self._g("abs_error_ema")))
        current_trust = sample_conf * current_accuracy

        daily_n = self._g("daily_samples")
        if daily_n > 0:
            daily_count = min(1.0, daily_n / 7.0)
            daily_accuracy = max(0.0, 1.0 - min(1.0, self._g("daily_error_ema")))
            daily_trust = daily_count * daily_accuracy
            trust = current_trust * 0.7 + daily_trust * 0.3
            bias = self._g("bias_ema") * 0.7 + self._g("daily_bias_ema") * 0.3
        else:
            trust = current_trust
            bias = self._g("bias_ema")

        trust = max(0.0, min(1.0, trust))
        if trust >= 0.82 and samples >= 160:
            reputation = "trusted"
        elif trust >= 0.58 and samples >= 80:
            reputation = "reliable"
        elif samples >= 20:
            reputation = "learning"
        else:
            reputation = "unknown"
        return trust, max(BIAS_MIN, min(BIAS_MAX, bias)), reputation


@dataclass
class ForecastBlend:
    trust: float
    bias: float
    reputation: str
    remaining_kwh: float | None
    tomorrow_kwh: float | None
    sources: dict[str, dict]


class SolarForecastLearner:
    """Lernt Forecast.Solar und Open-Meteo gegen die echte PV und mischt beide nach Vertrauen."""

    def __init__(self, state: LearningState) -> None:
        self.state = state
        self.sources = {name: _SourceLearner(state, prefix) for name, prefix in _PREFIX.items()}

    def observe(self, now: datetime, actual_pv_w: float, readings: dict[str, SourceReading]) -> None:
        ts = now.timestamp()
        day = now.date().isoformat()

        if self.state.forecast_day is None:
            self.state.forecast_day = day
            self.state.last_pv_ts = ts

        if self.state.forecast_day != day:
            self._finish_day()
            self.state.forecast_day = day
            self.state.actual_pv_today_kwh = 0.0
            for src in self.sources.values():
                src.new_day()
            self.state.last_pv_ts = ts

        if self.state.last_pv_ts is not None and math.isfinite(actual_pv_w):
            dt = max(0.0, min(90.0, ts - self.state.last_pv_ts))
            self.state.actual_pv_today_kwh += max(0.0, actual_pv_w) * dt / 3_600_000.0
        self.state.last_pv_ts = ts

        for name, src in self.sources.items():
            r = readings.get(name)
            if r is not None:
                src.observe(now, actual_pv_w, r.power_now_w, r.energy_today_kwh)

    def _finish_day(self) -> None:
        actual = self.state.actual_pv_today_kwh
        if actual > 0.1:
            n = self.state.completed_pv_days
            self.state.average_actual_day_kwh = (
                actual if n == 0 else self.state.average_actual_day_kwh * 0.8 + actual * 0.2
            )
            self.state.completed_pv_days += 1
        for src in self.sources.values():
            src.finish_day(actual)

    def trust(self, name: str = SOURCE_FORECAST_SOLAR) -> tuple[float, float, str]:
        return self.sources[name].trust()

    def blend(self, readings: dict[str, SourceReading]) -> ForecastBlend:
        """Mischwert für den Planer. Fällt eine Quelle aus, zählt nur die andere.
        Fallen beide aus, sind Rest/Morgen None (Planer nimmt dann wie bisher den Saisonwert)."""
        detail: dict[str, dict] = {}
        for name, src in self.sources.items():
            trust, bias, rep = src.trust()
            r = readings.get(name) or SourceReading()
            detail[name] = {
                "available": r.available, "trust": trust, "bias": bias, "reputation": rep,
                "raw_remaining_kwh": r.energy_remaining_kwh, "raw_tomorrow_kwh": r.energy_tomorrow_kwh,
                "remaining_kwh": None if r.energy_remaining_kwh is None else max(0.0, r.energy_remaining_kwh * bias),
                "tomorrow_kwh": None if r.energy_tomorrow_kwh is None else max(0.0, r.energy_tomorrow_kwh * bias),
                "weight": 0.0,
            }
        active = [n for n, d in detail.items() if d["available"]]
        raw_w = {n: max(MIN_SOURCE_WEIGHT, detail[n]["trust"]) for n in active}
        total = sum(raw_w.values())
        for n in active:
            detail[n]["weight"] = raw_w[n] / total

        def mix(key: str) -> float | None:
            vals = [(raw_w[n], detail[n][key]) for n in active if detail[n][key] is not None]
            if not vals:
                return None
            return sum(w * v for w, v in vals) / sum(w for w, _ in vals)

        if active:
            # Der Planer gewichtet mit dem Vertrauen vor allem den Wert für morgen: nur Quellen zählen, die ihn liefern.
            basis = [n for n in active if detail[n]["tomorrow_kwh"] is not None] or active
            trust = sum(raw_w[n] * detail[n]["trust"] for n in basis) / sum(raw_w[n] for n in basis)
            bias = sum(detail[n]["weight"] * detail[n]["bias"] for n in active)
            reputation = detail[max(active, key=lambda n: detail[n]["weight"])]["reputation"]
        else:
            # Keine Quelle verfügbar: Kennzahlen von Forecast.Solar wie bisher, Werte None.
            fs = detail[SOURCE_FORECAST_SOLAR]
            trust, bias, reputation = fs["trust"], fs["bias"], fs["reputation"]
        return ForecastBlend(
            trust=max(0.0, min(1.0, trust)), bias=bias, reputation=reputation,
            remaining_kwh=mix("remaining_kwh"), tomorrow_kwh=mix("tomorrow_kwh"), sources=detail,
        )
