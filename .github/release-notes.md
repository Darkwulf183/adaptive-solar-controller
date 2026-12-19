**Release Candidate.** Vor dem Update `.storage` sichern und die Änderungen unten lesen.

## Was ist neu
- **Open-Meteo als zweite PV-Prognose:** Neue optionale Felder (Open-Meteo Solar Forecast, Standard `sensor.home_*`). Jede Quelle lernt für sich Korrekturfaktor und Vertrauen gegen die echte PV. Der Planer rechnet mit einem nach Vertrauen gewichteten Mischwert. Fällt eine Quelle aus, zählt nur die andere, fallen beide aus, der gelernte Saisonwert. Ohne Open-Meteo rechnet ASC wie bisher.
- **Korrekturfaktor darf tiefer:** unterer Anschlag 0,35 → 0,15. Schätzen die Prognosen deutlich zu viel (typisch im Winter), plant ASC jetzt vorsichtiger.
- **Panel:** neue Karte *Prognosequellen* (Reiter Planer & Prognose) mit Rohwert, korrigiertem Wert, Faktor, Vertrauen und Gewicht je Quelle, Mischwert für den Planer und Hinweis, wenn ein Faktor am Anschlag steht.
- Ein geleertes Prognosefeld in den Optionen bleibt jetzt leer (vorher kam der Standardwert zurück).
- Flight Recorder: neue Spalten `fs_forecast_*` und `om_forecast_*`.

## Wichtig beim Update
- Nach dem Einspielen Home Assistant neu starten. Das Panel wird ohne Versionszusatz geladen: die Panel-Datei `/asc_static/asc-panel.js` einmal direkt im Browser öffnen und mit Strg+F5 neu laden.
- Open-Meteo startet mit kleinem Gewicht und holt in den ersten PV-Stunden auf.

## Installation
HACS → Benutzerdefinierte Repositories → `https://github.com/Darkwulf183/adaptive-solar-controller` (Kategorie Integration), herunterladen, Home Assistant neu starten.

Der gesamte Verlauf steht im [CHANGELOG](https://github.com/Darkwulf183/adaptive-solar-controller/blob/main/CHANGELOG.md). Entstanden in Zusammenarbeit von Darkwulf183, ChatGPT und Claude.
