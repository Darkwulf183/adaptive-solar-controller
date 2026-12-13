"""dev9: Ruhespannungs-Kennlinie (OCV) für Blei-Akkus.

Die kWh-Zählung bleibt die Grundlage. Die Kennlinie dient nur dem Abgleich in echter
Ruhe (kaum Strom, nach Ladung >= 4 h, nach Entladung >= 1 h). Bei Blei ist die
Ruhespannung praktisch linear zur Säuredichte und damit zum Ladezustand, deshalb
reichen zwei Stützpunkte (voll / leer) mit linearer Verbindung.

Keine Home-Assistant-Abhängigkeit (testbar).
"""
from __future__ import annotations

LEAD_TYPES = ("pzs_flooded", "agm", "gel")
DEFAULT_LEAD_TYPE = "pzs_flooded"

# Volt pro Zelle in Ruhe bei ca. 25 °C: (voll, leer). Typische Datenblattwerte als Startwert;
# ASC lernt die echten Punkte (alte Zellen liegen oft deutlich niedriger).
TYPE_CURVES_V_PER_CELL: dict[str, tuple[float, float]] = {
    "pzs_flooded": (2.125, 1.970),
    "agm": (2.145, 1.965),
    "gel": (2.140, 1.975),
}

# Plausible Grenzen pro Zelle für gelernte bzw. eingetragene Punkte.
FULL_MIN_V_CELL, FULL_MAX_V_CELL = 1.98, 2.20
EMPTY_MIN_V_CELL, EMPTY_MAX_V_CELL = 1.85, 2.08
MIN_SPAN_V_CELL = 0.05

LEARN_STEP_MAX_V = 0.10          # max. Verschiebung pro Lernschritt (Gesamtspannung); erste Messung ersetzt den Startwert
LEARN_FULL_MIN_FRACTION = 0.85   # 100 %-Punkt nur lernen, wenn der gezählte Stand noch nahe voll ist
LEARN_EMPTY_MAX_FRACTION = 0.15  # 0 %-Punkt nur lernen, wenn der gezählte Stand noch nahe leer ist


def normalize_type(value: object) -> str:
    v = str(value or "").strip().lower()
    return v if v in LEAD_TYPES else DEFAULT_LEAD_TYPE


def normalize_cells(value: object) -> int:
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return 12
    return n if 1 <= n <= 48 else 12


def type_points(lead_type: str, cells: int) -> tuple[float, float]:
    full_c, empty_c = TYPE_CURVES_V_PER_CELL[normalize_type(lead_type)]
    n = normalize_cells(cells)
    return round(full_c * n, 3), round(empty_c * n, 3)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def clamp_full(v: float, cells: int) -> float:
    n = normalize_cells(cells)
    return _clamp(v, FULL_MIN_V_CELL * n, FULL_MAX_V_CELL * n)


def clamp_empty(v: float, cells: int) -> float:
    n = normalize_cells(cells)
    return _clamp(v, EMPTY_MIN_V_CELL * n, EMPTY_MAX_V_CELL * n)


def _valid_manual(v: object) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0.0 else None


def effective_points(*, lead_type: str, cells: int, learned_full_v: float, learned_empty_v: float,
                     manual_full_v: object = None, manual_empty_v: object = None) -> tuple[float, float, str, str]:
    """(voll_V, leer_V, quelle_voll, quelle_leer). Eigene Punkte > gelernt > Typ-Startwert."""
    t_full, t_empty = type_points(lead_type, cells)
    mf, me = _valid_manual(manual_full_v), _valid_manual(manual_empty_v)
    if mf is not None:
        full, src_f = clamp_full(mf, cells), "manual"
    elif learned_full_v > 0.0:
        full, src_f = clamp_full(learned_full_v, cells), "learned"
    else:
        full, src_f = t_full, "type"
    if me is not None:
        empty, src_e = clamp_empty(me, cells), "manual"
    elif learned_empty_v > 0.0:
        empty, src_e = clamp_empty(learned_empty_v, cells), "learned"
    else:
        empty, src_e = t_empty, "type"
    min_span = MIN_SPAN_V_CELL * normalize_cells(cells)
    if full - empty < min_span:
        # Widerspruch (z. B. eigener Voll-Punkt unter gelerntem Leer-Punkt): Leer-Punkt weicht.
        empty = full - min_span
    return round(full, 3), round(empty, 3), src_f, src_e


def fraction_from_rest_voltage(v: float, full_v: float, empty_v: float) -> float:
    span = max(0.05, full_v - empty_v)
    return _clamp((v - empty_v) / span, 0.0, 1.0)


def learn_full_point(*, rest_v: float, counted_fraction: float, full_v: float, empty_v: float,
                     cells: int, first: bool = False) -> float | None:
    """Neuer Voll-Punkt aus einer Ruhephase nach FULL. counted_fraction = Zählstand seit FULL."""
    if counted_fraction < LEARN_FULL_MIN_FRACTION:
        return None
    # Lineare Kennlinie: rest_v = empty + f * (full - empty)  ->  full = empty + (rest_v - empty) / f
    candidate = empty_v + (rest_v - empty_v) / max(0.5, counted_fraction)
    # Die erste echte Messung ersetzt den Typ-Startwert direkt, danach nur kleine Schritte.
    step = candidate - full_v if first else _clamp(candidate - full_v, -LEARN_STEP_MAX_V, LEARN_STEP_MAX_V)
    return round(clamp_full(full_v + step, cells), 3)


def learn_empty_point(*, rest_v: float, counted_fraction: float, full_v: float, empty_v: float,
                      cells: int, first: bool = False) -> float | None:
    """Neuer Leer-Punkt aus einer Ruhephase nach Abschaltung. counted_fraction = seitdem geladen / Kapazität."""
    if counted_fraction > LEARN_EMPTY_MAX_FRACTION:
        return None
    # rest_v = empty + f * (full - empty)  ->  empty = (rest_v - f * full) / (1 - f)
    candidate = (rest_v - counted_fraction * full_v) / max(0.5, 1.0 - counted_fraction)
    step = candidate - empty_v if first else _clamp(candidate - empty_v, -LEARN_STEP_MAX_V, LEARN_STEP_MAX_V)
    new = clamp_empty(empty_v + step, cells)
    min_span = MIN_SPAN_V_CELL * normalize_cells(cells)
    return round(min(new, full_v - min_span), 3)
