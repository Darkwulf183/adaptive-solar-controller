# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Projekt

Home-Assistant-Integration (HACS Custom Repository, Domain `adaptive_solar_controller`, HA ≥ 2026.9.0). Sie regelt die Ausgangsleistung eines batteriegestützten Wechselrichters auf einen Netzbezug-Wunschwert, plant die Akkuenergie bis zur nächsten PV-Ladung und schaltet den Wechselrichter bei Unterspannung ab. Der Code steuert echte Hardware: Akkuschutz geht vor Eigenverbrauch.

Antworten, Commit-Texte, CHANGELOG, Release-Notizen und Panel-Texte auf Deutsch, Code-Bezeichner englisch. Das Repository ist öffentlich: keine Details der realen Anlage einchecken.

## Befehle

Aus dem Wurzelverzeichnis, ohne installiertes Home Assistant und ohne Abhängigkeiten:

```bash
python3 -m unittest discover -s tests                          # alle Tests
python3 -m unittest discover -s tests -p test_rationing.py     # eine Datei
python3 -m unittest discover -s tests -k test_empty_budget     # einzelner Test (Teil des Namens)
python3 -m compileall -q custom_components                     # Syntax Python
node --check custom_components/adaptive_solar_controller/frontend/asc-panel.js   # Syntax Panel
```

`python3 -m unittest tests.test_rationing` funktioniert nicht, weil Tests sich gegenseitig direkt importieren (`import test_protection_flow`). Immer `discover -s tests` verwenden. Es gibt keinen Build-Schritt und keinen Linter. Die CI führt zusätzlich hassfest und die HACS-Prüfung aus (`validate.yml`), beides läuft lokal nicht mit.

## Architektur

Alles liegt in `custom_components/adaptive_solar_controller/`.

**Takt:** `coordinator.py` hat kein `update_interval`. Ein Zyklus startet, wenn sich der Netzleistungssensor ändert. Bleibt er stehen, läuft über einen Watchdog nur noch die Schutzprüfung (`_async_safety_only`).

**Ablauf eines Zyklus** (`AdaptiveSolarCoordinator._async_update_data`), die Reihenfolge ist Absicht:

1. Notabschaltung (`_async_manage_cutoff`) und Zusatzschalter (`_async_manage_extra_switches`), immer zuerst, auch bei pausierter Regelung.
2. Solar-Freigabe, ungültige Sensoren und Aufwärmphase führen zu einem Pausenzyklus. Bei ausgeschalteter Solar-Freigabe läuft der Batterie-Schätzer trotzdem weiter.
3. `AdaptiveController.calculate` (`controller.py`): Last- und Reaktionslernen (`learning.py`) → Prognosemischung (`forecast.py`) und Saisonmodell (`seasonal.py`) → `BatteryEstimator` (`battery.py`) → `strategy.py` → `EnergyPlanner` (`planner.py`) → Tagesmodus (`day_mode.py`) → schnelle Netzregelung. Der Planer setzt nur die Obergrenze `effective_limit`, den Zielwert bestimmt die Netzregelung. Zwei Stellen im Coordinator ersetzen diesen Zielwert vor dem Schreiben: die LOW-Recovery im Modus „Gezielt“ (`_low_recovery_update`, bis zur Hauslast und Maximalleistung, **ohne** `effective_limit` zu beachten) und die verriegelte Notabschaltung (30 W). Neue Schutzgrenzen deshalb auch dort prüfen.
4. FULL-Sperre und Notstrom-Vorsorge (`_async_manage_full_lock`), danach der Schalter der PV-Durchleitung.
5. Zielwert in den `input_number`-Helper schreiben, `data`-Dict für die Entitäten bauen, Zeile für den Flight Recorder schreiben.

**Zustand:** Alles Gelernte und alle Besitzmarken stehen in der Dataclass `LearningState` (`storage.py`), gespeichert in `.storage` alle 20 Zyklen und bei wichtigen Ereignissen. Neue Felder brauchen einen Standardwert; `from_dict` übernimmt ältere Stände und migriert sie. Bestehende Feldnamen nicht umbenennen, sonst geht Gelerntes verloren.

**Konfiguration:** `cfg = {**DEFAULTS, **entry.data, **entry.options}`. Die Entity-IDs in `DEFAULTS` stammen aus der Entwickler-Anlage.

**Panel:** `frontend/asc-panel.js` ist eine einzelne Datei ohne Build. Fremde Entity-IDs holt es per WebSocket (`panel_config.py`, `__init__.py`).

**Reine Logik** gehört in Module ohne Home-Assistant-Import (z. B. `safety.py`, `switch_confirm.py`, `extra_switches.py`, `day_mode.py`, `rest_voltage.py`, `passive_ramp.py`). Coordinator-Tests nutzen die HA-Stubs und Helfer (`make()`, `run()`, `Clock`, `FakeHass`) aus `tests/test_protection_flow.py`.

## Regeln für den Schutz

- ASC schaltet nur ein, wofür es eine Besitzmarke hat. FULL-Sperre, Notstrom-Vorsorge, PV-Durchleitung, Backup-Wechselrichter und Hauptschalter speichern sie vor dem Ausschalten. Ausnahme Notabschaltung: Den Haupt-Wechselrichter übernimmt ASC erst beim Erholen, wenn sein Schalter dann aus ist, also auch, wenn er schon vorher von Hand aus war. Mit dem Schalter „Hand-Vorrang“ (`manual_off_priority_enabled`, Standard aus) gibt ASC ihn in diesem Fall beim FULL frei, ohne einzuschalten. Gehalten wird bis dahin trotzdem, weil sonst der Backup-Wechselrichter zu früh anginge.
- Einschalten von Hand hat Vorrang, aber nicht beim Haupt-Wechselrichter, solange die Notabschaltung verriegelt ist: Dann schaltet ASC ihn sofort wieder aus. Das nicht aufweichen. Auch die FULL-Sperre greift im nächsten Zyklus wieder, solange sie nötig ist.
- Nach einer Notabschaltung schaltet ASC den Haupt-Wechselrichter erst wieder ein, wenn ein FULL-Anker bestätigt ist, der neuer als die Abschaltung ist. Der Backup-Wechselrichter wartet mit, solange ASC den Haupt-Wechselrichter hält. Der Hauptschalter geht schon beim Erholen wieder an (≥ Grenze + 0,8 V bei ≥ 0,5 A Ladestrom), kommt ein Wechselrichter dabei „an“ hoch, schaltet ASC ihn wieder aus.
- Ein ungültiger Sensor ist `None`, nie 0 V.
- Ob ein Sensor noch lebt, zeigt `last_reported`, nicht `last_updated` (ändert sich nur bei neuem Wert).
- `turn_off` gilt erst nach Rücklesen als erledigt, sonst folgt eine Wiederholung und eine Meldung.
- `passive_ramp.py` ist nur Anzeige, der Planer liest das Gewicht nicht.

## Änderungen an mehreren Stellen

- **Konfigurationsfeld:** `const.py` (`CONF_*` und `DEFAULTS`), `config_flow.py`, `strings.json`, `translations/de.json`, `translations/en.json`. Optionale Prognosefelder zusätzlich in `FORECAST_FIELDS`, damit ein geleertes Feld leer bleibt.
- **Messwert:** `data`-Dict in `_async_update_data`, bei Bedarf `_paused_data`, `SENSORS` in `sensor.py`; für den Recorder die Zeile in `async_append` und `FIELDS` in `flight_recorder.py`. Schlüssel, die in `FIELDS` fehlen, werden stillschweigend verworfen. Eine neue Spalte archiviert die heutige CSV als `_old.csv`, das ist gewollt.
- **Status aus `_async_manage_full_lock`:** deutscher Text in `T` im Panel, sonst schlägt `test_panel_static.py` fehl.
- **Version:** steht nur in `manifest.json`. Der oberste CHANGELOG-Eintrag muss dazu passen, bei Nicht-dev-Versionen auch die Statuszeile im README (`test_version_consistency.py`).

Der Recorder-Dateiname enthält absichtlich fest `v0.4.6`.

## Branches und Release

- Bis auf Weiteres (seit 24.12.2026, solange niemand sonst das Repository nutzt) wird nur auf `main` gepusht, auch Teststände (`0.4.xdevN`, Commit `0.4.x devN: <Kurzbeschreibung>`). `dev` bleibt unangetastet und kann hinter `main` liegen. Keine weiteren Branches anlegen.
- Push auf `main`, Tags und Releases nur auf ausdrückliche Ansage. Teststände nie als GitHub-Release.
- Vor jedem Push auf `main` und jedem Release, in dieser Reihenfolge: `/security-review`, dann `/code-review high --fix`. Hat das Review etwas geändert, diese Änderungen erneut auf Sicherheit prüfen und die Tests laufen lassen. Bei einem Sicherheitsfund nicht pushen, sondern nachfragen.
- Pro Teststand eine Änderung, damit sich die Wirkung in den Recorder-Daten trennen lässt. Verhaltensänderungen an Planer, Prognose oder Schutz vorher als Plan zeigen.
- Ein Release baut der Workflow `release.yml` von Hand (`workflow_dispatch`), Text aus `.github/release-notes.md`. Versionen mit `rc` oder `dev` werden Vorabversionen, außer mit `normal_release=true`.

## README teils veraltet

Der Abschnitt „Bekannte Einschränkungen“ und die Batterieschutz-Kurzfassung hinken dem Code hinterher: Das Panel hat keine festen Fremd-IDs mehr, Planer und Batterie-Schätzer haben Tests, und nach einer Notabschaltung schaltet ASC mit neuem FULL selbst wieder ein. Im Zweifel gilt der Code.
