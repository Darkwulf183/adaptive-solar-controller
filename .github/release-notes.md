**Release Candidate.** Vor dem Update `.storage` sichern und die Änderungen unten lesen.

**Noch nicht an einer echten Anlage gelaufen:** Alle Änderungen sind bisher nur mit simulierten Tests geprüft. Wer zurück will, installiert 0.4.10rc1.

## Was ist neu
- **Schalter „Hand-Vorrang“ (Standard aus):** Ist er an und war der Haupt-Wechselrichter schon vor einer Notabschaltung von Hand aus, bleibt er auch nach dem nächsten FULL aus, und es kommt eine Meldung. Ist er aus, bleibt alles wie bisher: ASC schaltet nach dem nächsten FULL wieder ein. Zu finden im Panel unter *Steuerung* in der Karte *Wechselrichter von Hand schalten*.
- Als „von Hand“ zählt alles, was ASC nicht selbst ausgeschaltet hat, also auch eine Automation oder die Hersteller-App.

## Korrekturen
- Ein geleertes Prognosefeld in den Optionen bleibt jetzt wirklich leer.
- Das Vertrauen im Prognose-Mischwert zählt nur noch Quellen, die einen Wert für morgen liefern.
- Panel: Die Mischwert-Zeilen in der Karte *Prognosequellen* funktionieren auch bei Neuinstallationen.

## Wichtig beim Update
- Nach dem Einspielen Home Assistant neu starten. Das Panel wird ohne Versionszusatz geladen: die Panel-Datei `/asc_static/asc-panel.js` einmal direkt im Browser öffnen und mit Strg+F5 neu laden.

## Installation
HACS → Benutzerdefinierte Repositories → `https://github.com/Darkwulf183/adaptive-solar-controller` (Kategorie Integration), herunterladen, Home Assistant neu starten.

Der gesamte Verlauf steht im [CHANGELOG](https://github.com/Darkwulf183/adaptive-solar-controller/blob/main/CHANGELOG.md). Entstanden in Zusammenarbeit von Darkwulf183, ChatGPT und Claude.
