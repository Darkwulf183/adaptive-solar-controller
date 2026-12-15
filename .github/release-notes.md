**Release Candidate.** Vor dem Update `.storage` sichern und die Änderungen unten lesen.

## Was ist neu
- **Akkustand über Ruhespannungs-Kennlinie (Blei):** Abgleich nur noch in echter Ruhe (unter 0,3 A, nach Ladung ab 4 h, nach Entladung ab 1 h), einmal am Ende der Ruhephase, meist morgens bei Beginn der PV-Ladung. Kein Sprung mehr nach PV-Ende durch Oberflächenladung. Die kWh-Zählung bleibt die Grundlage.
- **Neue Optionen:** Akkutyp (Nass/PzS, AGM, Gel), Zellenzahl, eigene Ruhespannung VOLL und LEER (0 = automatisch). ASC lernt beide Punkte selbst (VOLL nach einem FULL, LEER nach Notabschaltung oder LOW-Anker). Eigene Werte werden nie überschrieben.
- **Backup-Wechselrichter (EZ1) und Hauptschalter:** Neue optionale Felder. Notabschaltung, FULL-Sperre und Notstrom-Vorsorge schalten den EZ1 mit aus, der Hauptschalter (z. B. Shelly) trennt bei Notabschaltung als Rückfallebene. Handschalten hat Vorrang.
- **Panel:** Wechselrichter-Schalter von Hand schalten (Reiter Steuerung), neue Karte *Ruhespannung · Kennlinie*, Verlaufskurven repariert.
- **Tagesmodus PV-Durchleitung:** Bei vollem Akku und schwacher Prognose gibt der Wechselrichter nur die PV-Leistung ab, der Akku bleibt voll (Schalter *PV passthrough automatic*).
- **Planer:** Bei mehreren schwachen Tagen wird das Batteriebudget bis zur nächsten Lademöglichkeit eingeteilt. Notfalltage ohne FULL einstellbar (9–21).
- **Energiebilanz läuft weiter,** wenn die Solar-Freigabe aus ist (nur die Regelung pausiert).
- **Flight Recorder:** neue Spalten für Kennlinie, Abgleich, Schalter und Tagesmodus; Dateien älter als 120 Tage werden gelöscht.

## Wichtig beim Update
- Nach dem Einspielen Home Assistant neu starten. Das Panel wird ohne Versionszusatz geladen: die Panel-Datei `/asc_static/asc-panel.js` einmal direkt im Browser öffnen und mit Strg+F5 neu laden.
- Nach dem Update fällt der angezeigte Akkustand beim ersten Ruhe-Abgleich unter Umständen deutlich (an der Testanlage 68,7 → 31,2 %). Das ist gewollt: die alte Schätzung lag zu hoch.
- Die Kennlinie startet mit Datenblattwerten (PzS 2,125/1,970 V je Zelle). Alte Zellen liegen oft tiefer; dann VOLL in den Optionen eintragen oder auf den ersten FULL warten.

## Installation
HACS → Benutzerdefinierte Repositories → `https://github.com/Darkwulf183/adaptive-solar-controller` (Kategorie Integration), herunterladen, Home Assistant neu starten.

Der gesamte Verlauf steht im [CHANGELOG](https://github.com/Darkwulf183/adaptive-solar-controller/blob/main/CHANGELOG.md). Entstanden in Zusammenarbeit von Darkwulf183, ChatGPT und Claude.
