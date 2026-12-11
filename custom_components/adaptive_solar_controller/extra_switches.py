"""0.4.9 dev6: Zusätzliche Schalter bei Schutzabschaltungen (reine Logik ohne Home Assistant).

- Backup-Wechselrichter (EZ1): wird zusammen mit dem Haupt-Wechselrichter abgeschaltet
  (Notabschaltung, FULL-Sperre, Notstrom-Vorsorge) und erst wieder eingeschaltet, wenn
  ASC auch den Haupt-Wechselrichter freigibt. Nur was ASC selbst ausgeschaltet hat, wird
  wieder eingeschaltet (Besitzmarke). Von Hand Einschalten hat Vorrang.
- Hauptschalter (Shelly): nur bei der Notabschaltung. Als Rückfall, wenn ein
  Wechselrichter-Schalter nicht innerhalb von 60 s bestätigt aus ist; direkt mit, wenn die
  Wechselrichter-Schalter in den letzten 72 h oft nicht erreichbar waren (WLAN instabil).

Der Aufrufer schaltet, diese Datei entscheidet nur.
"""
from __future__ import annotations

from dataclasses import dataclass

from .switch_confirm import CONFIRMED, IDLE, PENDING, SwitchOffTracker

OUTAGE_MIN_S = 15.0            # kürzere Aussetzer zählen nicht
UNSTABLE_WINDOW_S = 72 * 3600.0
UNSTABLE_MIN_OUTAGES = 10      # so oft nicht erreichbar in 72 h = WLAN instabil
SHELLY_FALLBACK_S = 60.0       # so lange darf ein WR-Schalter nach der Notabschaltung nicht "aus" sein
REASSERT_S = 600.0             # nach Wiederkehr der Versorgung: "an" gilt nicht als Handeingriff
MAX_STORED_OUTAGES = 200


@dataclass
class Decision:
    action: str | None   # "turn_off", "turn_on" oder None
    status: str
    owned: bool


class GuardedSwitch:
    """Ein zusätzlicher Schalter mit Besitzmarke, Abschaltbestätigung und Handvorrang."""

    def __init__(self, prefix: str) -> None:
        self.prefix = prefix
        self.tracker = SwitchOffTracker(confirm_after_s=15.0)
        self.manual_on = False
        self.reassert_until: float | None = None

    def _s(self, status: str) -> str:
        return f"{self.prefix}_{status}"

    def decide(self, demand: bool, sw: str | None, owned: bool, now: float) -> Decision:
        if sw not in ("on", "off"):
            return Decision(None, self._s("unavailable"), owned)
        reassert = self.reassert_until is not None and now < self.reassert_until
        if demand:
            if self.manual_on:
                if sw == "on":
                    return Decision(None, self._s("manual_on"), False)
                self.manual_on = False  # wieder aus: ASC übernimmt wieder
            if owned:
                observed = self.tracker.observe(sw, now)
                if sw == "on":
                    if observed == IDLE and not reassert:
                        self.manual_on = True
                        return Decision(None, self._s("manual_on"), False)
                    if observed == PENDING:
                        return Decision(None, self._s("off_pending"), True)
                    return Decision("turn_off", self._s("off_retry" if self.tracker.attempts else "off_sent"), True)
                self.reassert_until = None
                return Decision(None, self._s("off_confirmed" if observed == CONFIRMED else "held_off"), True)
            if sw == "off":
                return Decision(None, self._s("already_off"), False)
            return Decision("turn_off", self._s("off_sent"), True)
        self.manual_on = False
        self.tracker.reset()
        if owned:
            if sw == "on":
                self.reassert_until = None
                return Decision(None, self._s("released_manual_on"), False)
            return Decision("turn_on", self._s("on_sent"), False)
        return Decision(None, self._s("idle"), False)

    def sent_off(self, now: float) -> None:
        self.tracker.sent(now)

    @property
    def unconfirmed(self) -> bool:
        return self.tracker.unconfirmed


class OutageCounter:
    """Zählt, wie oft Wechselrichter-Schalter nicht erreichbar waren (Zeitstempel in Sekunden)."""

    def __init__(self) -> None:
        self._since: dict[str, list] = {}   # entity -> [start, counted]

    def update(self, outages: list[float], entity: str, sw: str | None, now: float, counting: bool,
               wall: float | None = None) -> bool:
        """Gibt True zurück, wenn ein neuer Ausfall gezählt wurde. `now` misst die Dauer
        (monoton), `wall` ist der gespeicherte Zeitstempel (Unix-Zeit, Standard: Beginn)."""
        if sw in ("on", "off"):
            self._since.pop(entity, None)
            return False
        entry = self._since.setdefault(entity, [now, False])
        if not counting:
            entry[1] = True   # Ausfall durch unseren eigenen Hauptschalter: nicht zählen
            return False
        if not entry[1] and now - entry[0] >= OUTAGE_MIN_S:
            entry[1] = True
            outages.append(round(wall if wall is not None else entry[0], 1))
            return True
        return False


def prune(outages: list[float], now: float) -> list[float]:
    kept = [t for t in outages if now - float(t) <= UNSTABLE_WINDOW_S]
    return kept[-MAX_STORED_OUTAGES:]


def recent_outages(outages: list[float], now: float) -> int:
    return sum(1 for t in outages if now - float(t) <= UNSTABLE_WINDOW_S)


def wlan_unstable(outages: list[float], now: float) -> bool:
    return recent_outages(outages, now) >= UNSTABLE_MIN_OUTAGES


def shelly_needed(latched: bool, owned: bool, unstable: bool, wr_states: list[str | None],
                  not_off_since: float | None, now: float) -> tuple[bool, str]:
    """Soll der Hauptschalter (Shelly) aus sein? Gibt (Bedarf, Grund) zurück."""
    if not latched:
        return False, "none"
    if owned:
        return True, "hold"
    if unstable:
        return True, "wlan_unstable"
    if not wr_states:
        return True, "no_inverter_switch"
    if any(s != "off" for s in wr_states) and not_off_since is not None and now - not_off_since >= SHELLY_FALLBACK_S:
        return True, "fallback"
    return False, "waiting"
