# Changelog

## 0.4.11 RC1

(Zusammenfassung der Teststände dev1 und dev2. Einzelheiten in den Abschnitten darunter.)

- **Neuer Schalter „Hand-Vorrang“ (dev2, Standard aus):** Damit bleibt ein Haupt-Wechselrichter, der schon vor einer Notabschaltung von
  Hand aus war, auch nach dem nächsten FULL aus.
- **Drei Korrekturen (dev1):** Geleertes Prognosefeld bleibt leer, Vertrauen im Mischwert zählt nur Quellen mit einem Wert für morgen,
  Panel findet die Mischwert-Sensoren auch bei Neuinstallationen.
- Geprüft mit simulierten Tests. Beide Teststände liefen vor dem Release nicht an einer echten Anlage.

## 0.4.11 dev2 (Teststand, nicht veröffentlicht)

- **Neuer Schalter „Hand-Vorrang“ (Standard aus):** Ist er an und war der Haupt-Wechselrichter schon vor der Notabschaltung aus, ohne dass
  ASC ihn ausgeschaltet hat, bleibt er auch nach dem nächsten FULL aus. Dazu kommt eine Meldung. Ist er aus, bleibt alles wie bisher.
  Es zählt die Stellung beim FULL.
- Der Backup-Wechselrichter wartet in beiden Fällen bis zum FULL. Abschaltgrenze, Notabschaltung und FULL-Sperre sind unverändert.
- Grenzen: Auch eine Automation oder die Hersteller-App zählt als Hand. Ist der Wechselrichter beim Auslösen nicht erreichbar, gilt sein
  letzter bekannter Zustand, ohne bekannten Zustand schaltet ASC wie bisher wieder ein.

## 0.4.11 dev1 (Teststand, nicht veröffentlicht)

- **Prognosefeld leeren:** Ein in den Optionen geleertes Prognosefeld bleibt jetzt wirklich leer. Bisher setzte Home Assistant beim
  Absenden den alten Sensor wieder ein.
- **Vertrauen im Mischwert:** Es zählen nur noch Quellen, die einen Wert für morgen liefern. Bisher konnte der Planer dem Wert einer
  ungelernten Quelle zu stark glauben. Liefern beide Quellen einen Wert für morgen, ändert sich nichts.
- **Panel (Prognosequellen):** Die beiden Mischwert-Zeilen finden die Sensoren auch bei Neuinstallationen (`corrected_pv_forecast_*`),
  ältere Installationen (`corrected_pv_energy_*`) laufen weiter.

## 0.4.10 RC1

(Zusammenfassung der Teststände dev1 bis dev3. Einzelheiten in den Abschnitten darunter.)

- **Open-Meteo als zweite PV-Prognose (dev1):** Optional neben Forecast.Solar. Jede Quelle lernt eigenen Korrekturfaktor und eigenes
  Vertrauen, der Planer rechnet mit einem nach Vertrauen gewichteten Mischwert. Fällt eine Quelle aus, zählt die andere, fallen beide aus,
  der Saisonwert. Panel-Karte *Prognosequellen*, neue Sensoren und Recorder-Spalten je Quelle.
- **Unterer Anschlag des Korrekturfaktors 0,35 → 0,15 (dev3):** Beide Quellen schätzten im Winter mehr als dreimal zu viel. Panel zeigt,
  wenn ein Faktor am Anschlag steht.
- Fehlerbehebung (dev2): Absturz im Modus Prädiktiv aus dev1.
- Geprüft an der eigenen Anlage 16.–19.12.2026 (dev2): keine Fehler, Open-Meteo-Vertrauen 72–81 %, Gewicht rund 46 %.
  dev3 wurde vor dem Release nicht an der Anlage getestet.

## 0.4.10 dev3 (Teststand, nicht veröffentlicht)

- **Unterer Anschlag des Korrekturfaktors 0,35 → 0,15** (beide Prognosequellen, oben bleibt 1,8). Forecast.Solar und Open-Meteo standen im
  Dezember dauerhaft am Anschlag (echt z. B. 0,37 kWh bei 0,94/1,15 kWh Prognose am 18.12.). Gelernt wurde intern schon ohne Anschlag,
  der neue Faktor gilt daher sofort. Folge: kleinere korrigierte Prognose, Planer plant im Winter vorsichtiger (mehr Reserve,
  PV-Durchleitung eher). Risiko: Ein plötzlich sonniger Tag nach trüben Tagen wird kurz unterschätzt.
- Panel (Prognosequellen): Hinweis, wenn ein Korrekturfaktor am Anschlag steht.

## 0.4.10 dev2 (Teststand, nicht veröffentlicht)

- **Fehlerbehebung dev1:** Im Modus Prädiktiv brach jeder Regelzyklus ab (`AttributeError: 'float' object has no attribute 'sources'`),
  alle ASC-Sensoren waren „nicht verfügbar“. Ursache: Die Prognosemischung und die Lastmischung der schnellen Regelung hießen beide `blend`.
  Umbenannt; neuer Test für einen prädiktiven Zyklus mit beiden Quellen. Sonst unverändert gegenüber dev1.

## 0.4.10 dev1 (Teststand, nicht veröffentlicht)

- **Open-Meteo als zweite PV-Prognose:** Neben Forecast.Solar liest ASC jetzt optional Open-Meteo Solar Forecast
  (Standard: `sensor.home_power_production_now`, `sensor.home_energy_production_today`, `..._today_remaining`, `..._tomorrow`).
  Neue optionale Felder in den Optionen. Ein geleertes Prognosefeld bleibt jetzt leer (bisher kam der Standardwert zurück), so lässt sich
  eine Quelle abschalten.
- **Jede Quelle lernt für sich** Korrekturfaktor und Vertrauen gegen die echte PV (Leistung jetzt ab 100 W Prognose und Tagessumme), genau wie
  bisher Forecast.Solar. Forecast.Solar behält alles Gelernte, Open-Meteo startet bei null.
- **Der Planer bekommt einen Mischwert** für „Rest heute“ und „morgen“: jede Quelle mit ihrem Faktor korrigiert, gewichtet nach Vertrauen
  (Gewicht mindestens 0,05). Das Forecast-Vertrauen für den Planer ist der gewichtete Mittelwert der Quellen. Fällt eine Quelle aus, zählt nur
  die andere. Fallen beide aus, nimmt der Planer wie bisher den Saisonwert. Mit nur Forecast.Solar rechnet ASC genau wie in 0.4.9.
- Panel (Planer & Prognose): neue Karte *Prognosequellen* (je Quelle Morgen roh/korrigiert, Rest heute, Faktor, Vertrauen, Gewicht, darunter der
  Mischwert). Neue Sensoren `forecast_solar_*` und `open_meteo_*` (trust, weight, correction_factor, remaining_today, tomorrow, tomorrow_raw).
  Recorder: neue Spalten `fs_forecast_*` und `om_forecast_*` (available, trust, bias, weight, raw_remaining_kwh, raw_tomorrow_kwh,
  remaining_kwh, tomorrow_kwh).
- Noch nicht dabei: Tag 2 bis 7 von Open-Meteo für den 48/72-h-Horizont (eigener Schritt).

## 0.4.9 RC1

(Zusammenfassung der Teststände dev1 bis dev9. Einzelheiten in den Abschnitten darunter.)

- **Akkustand über Ruhespannungs-Kennlinie (dev9):** Blei-Akkus werden nur noch in echter Ruhe (unter 0,3 A, nach Ladung ab 4 h, nach Entladung
  ab 1 h) einmal mit der Ruhespannung abgeglichen, meist morgens bei Beginn der PV-Ladung. Kein Sprung mehr nach PV-Ende durch Oberflächenladung.
  Neue Optionen Akkutyp (Nass/PzS, AGM, Gel), Zellenzahl, eigene Ruhespannung VOLL/LEER (0 = automatisch, ASC lernt die Punkte).
- **EZ1 und Hauptschalter in der Schutzabschaltung (dev6–dev8):** Backup-Wechselrichter und Shelly-Hauptschalter werden bei Notabschaltung,
  FULL-Sperre und Notstrom-Vorsorge mitgeschaltet. Energiebilanz und FULL-Erkennung laufen bei ausgeschalteter Solar-Freigabe weiter.
  Im Panel lassen sich alle Wechselrichter-Schalter von Hand schalten.
- **Tagesmodus PV-Durchleitung (dev5):** Bei vollem Akku und schwacher Prognose gibt der Wechselrichter nur die PV-Leistung ab, der Akku bleibt voll.
- **Planer teilt Energie bei mehreren schwachen Tagen ein (dev1),** Notfalltage einstellbar, Recorder-Rotation (dev2).
- **Messqualität und Panel:** weniger `degraded` bei kleinem Strom (dev1, dev3), Verlaufskurven repariert, passives PV-Modell als lernende Rampe
  (nur Anzeige) (dev4).
- Geprüft an der eigenen Anlage 13.–15.12.2026: Ruhe-Abgleich zweimal wie berechnet, keine Fehler oder Warnungen.

## 0.4.9 dev9 (Teststand, nicht veröffentlicht)

- **Ruhespannungs-Kennlinie statt Gerade:** Der Akkustand (Blei) wird nicht mehr 10 Minuten nach Ladeende auf die Gerade
  22,8 V = 0 % bis 25,33 V = 100 % gezogen. Diese Gerade nahm die Abschaltspannung unter Last als Nullpunkt und die Spannung kurz nach FULL
  (mit Oberflächenladung) als Vollpunkt. Folge war z. B. am 12.12. ein Sprung von 59 auf 75 % nach PV-Ende, der nachts wieder auf 51 % fiel,
  obwohl der Shunt nur 46 Wh (rund 3 W) zählte.
- **Die kWh-Zählung bleibt die Grundlage.** Abgeglichen wird nur in echter Ruhe (unter 0,3 A): nach einer Ladung ab 4 h, voll gewichtet ab 8 h,
  nach einer Entladung ab 1 h, voll ab 3 h. Der Abgleich passiert einmal am Ende der Ruhephase mit der letzten Ruhespannung (meist morgens,
  wenn die PV-Ladung beginnt), bei sehr langer Ruhe spätestens nach 24 h.
- **Neue Optionen:** Blei-Akkutyp (Nass/PzS, AGM, Gel), Zellenzahl (24 V = 12), optional eigene Ruhespannung VOLL und LEER (0 = automatisch).
  Startwerte je Typ in V/Zelle: PzS 2,125/1,970, AGM 2,145/1,965, Gel 2,140/1,975. Dazwischen linear (Säuredichte).
  LiFePO4 bleibt in der Auswahl *Battery chemistry* und hat keinen Spannungsabgleich mehr, nur Zählung und FULL-Anker.
- **ASC lernt die Kennlinie:** VOLL aus der ersten vollen Ruhephase nach einem FULL (gezählte Entladung seitdem wird herausgerechnet),
  LEER aus der vollen Ruhephase nach einer Notabschaltung oder einem bestätigten LOW-Anker (seitdem geladene Energie wird herausgerechnet).
  Die erste Messung ersetzt den Startwert, danach höchstens 0,1 V pro Schritt. Eigene Werte werden nie überschrieben.
- Unter Last (nur nahe LOW, wo die Rebound-Kurve gemessen ist) gibt es eine schwache Schätzung: Spannung + gelernter Einbruch − 0,2 V,
  höchstens 0,05 % der Kapazität pro Messung. Schutzabschaltung, Drosselung und LOW-Anker nutzen die Rebound-Kurve unverändert.
- Der Startwert der Energiebilanz (ohne Anker) kommt ebenfalls aus der Kennlinie. Die gelernte Übergangsspannung (25,33 V) bleibt nur als Info.
- Panel (Batterie & Lernen): neue Karte *Ruhespannung · Kennlinie* (Punkte, Quelle, aktuelle Ruhephase, letzter Abgleich mit Zeit, Volt,
  Ruhedauer, vorher/nachher). Neue Sensoren `rest_voltage_curve_*`, `current_rest_phase`, `last_rest_alignment*`.
  Recorder: neue Spalten `rest_full_v`, `rest_empty_v`, `rest_curve_source`, `rest_phase_h`, `rest_align_time`, `rest_align_v`,
  `rest_align_hours`, `rest_align_before_pct`, `rest_align_pct` (Tagesdatei wird beim Update als `_old` gesichert). Ereignisse
  `REST_ALIGNED`, `REST_FULL_LEARNED`, `REST_EMPTY_LEARNED`.

## 0.4.9 dev8 (Teststand, nicht veröffentlicht)

- **Wechselrichter von Hand schalten (Panel, Reiter Steuerung):** Neue Karte mit Schaltern für Haupt-Wechselrichter, Backup-Wechselrichter (EZ1)
  und Hauptschalter, jeweils mit Ist-Zustand (an/aus/nicht erreichbar) und dem, was ASC gerade mit dem Schalter macht. Die Schalter kommen aus
  der Konfiguration (Panel-Konfiguration liefert jetzt auch `inverter_power_switch`, `backup_inverter_switch`, `main_switch`); nicht
  konfigurierte werden ausgeblendet.
- **Rückfrage vor dem Einschalten,** wenn ASC die Wechselrichter gerade aus hält (Notabschaltung, FULL-Sperre, Warten auf FULL,
  Notstrom-Vorsorge, EZ1/Hauptschalter von ASC aus). Bei verriegelter Notabschaltung zusätzlich der Hinweis, dass ASC den Haupt-WR sofort
  wieder ausschaltet (unverändert). Rückfrage auch vor dem Ausschalten des Hauptschalters (Regelung pausiert, Energiebilanz läuft weiter).
- Keine Änderung an der Schutzlogik: Schalten im Panel ist für ASC dasselbe wie Schalten in HA und wird wie bisher als Handeingriff
  erkannt (Besitzmarke wird abgegeben, ASC schaltet den Schalter danach nicht von selbst wieder ein).

## 0.4.9 dev7 (Teststand, nicht veröffentlicht)

- **Energiebilanz läuft weiter, wenn die Solar-Freigabe aus ist:** Bisher ruhte bei ausgeschalteter Freigabe (z. B. Shelly-Hauptschalter, der
  auch als Freigabe eingetragen ist) alles. Der Akku lädt in der Zeit aber weiter per PV. Jetzt laufen Batterie-Schätzer, Energiebilanz,
  FULL-Erkennung (Absorptionszeit, FULL-Anker), Niedrig-Anker und Kapazität weiter, nur die Regelung pausiert (kein Zielwert, kein Schalten
  durch Planer/Sperren). Gilt für jedes Ausschalten der Freigabe, ob durch ASC (Notabschaltung) oder von Hand, denn die Batterie verhält sich
  in beiden Fällen gleich. Ein nicht erreichbarer Wechselrichter-Ausgang zählt dabei als 0 W. Ungültige Batteriesensoren: kein Schritt.
- Recorder: Die Pausenzeilen (alle 60 s) enthalten jetzt zusätzlich `battery_reserve`, `stored_energy_kwh`, `measurement_quality`,
  `absorption_status`, `absorption_elapsed_min` und Batterie-Ereignisse in `events` (Zeile beginnt weiter mit `PAUSED:`). Panel/Sensoren
  zeigen Reserve und Messqualität auch in der Pause. Keine neuen Spalten.

## 0.4.9 dev6 (Teststand, nicht veröffentlicht)

- **Backup-Wechselrichter (EZ1) wird mitgeschaltet:** Neues optionales Feld *Backup-Wechselrichter-Schalter*. Notabschaltung, FULL-Sperre und
  Notstrom-Vorsorge schalten den EZ1 zusammen mit dem Haupt-Wechselrichter aus, mit eigener Abschaltbestätigung (Rücklesen, Wiederholung nach
  15 s, Meldung nach 3 Versuchen). Wieder eingeschaltet wird er erst, wenn ASC auch den Haupt-Wechselrichter freigibt (nach einer
  Notabschaltung also erst nach neuem FULL), und nur, wenn ASC ihn selbst ausgeschaltet hat. Von Hand Ein- oder Ausschalten hat Vorrang.
  Die PV-Durchleitung schaltet weiter nur den Haupt-Wechselrichter.
- **Hauptschalter (Shelly), nur bei Notabschaltung:** Neues optionales Feld *Hauptschalter*. Rückfall: Ist ein Wechselrichter-Schalter 60 s nach
  der Notabschaltung nicht bestätigt aus (hängt oder nicht erreichbar), schaltet ASC den Hauptschalter aus. Waren die Wechselrichter-Schalter in
  den letzten 72 h mindestens 10-mal länger als 15 s nicht erreichbar (WLAN instabil), geht der Hauptschalter sofort mit aus. Er bleibt aus, bis
  sich die Batterie erholt hat (wie bisher ≥ Grenze + 0,8 V bei Ladestrom ≥ 0,5 A), dann schaltet ASC ihn wieder ein. Kommen die
  Wechselrichter dabei „an“ hoch, schaltet ASC sie in den ersten 10 Minuten wieder aus (gilt nicht als Handeingriff); sie bleiben bis zum
  neuen FULL aus. Ausfälle, die ASC selbst mit dem Hauptschalter verursacht, werden nicht gezählt.
- **Sichtbar:** Sensoren *Backup inverter switch status*, *Main switch status*, *Main switch reason*, *Inverter switch outages 72h*. Panel:
  Karte Batterieschutz. Recorder: neue Spalten `backup_switch_status`, `main_switch_status`, `main_switch_reason`, `switch_outages_72h`,
  `wlan_unstable` (die heutige Datei wird als `_old.csv` archiviert).
- Beide Felder leer = Verhalten wie dev5. Nur ohne Home Assistant getestet (178 Tests).

## 0.4.9 dev5 (Teststand, nicht veröffentlicht)

- **Neuer Tagesmodus „PV-Durchleitung“ (Akku bleibt voll):** Einmal am Tag, sobald die PV morgens 10 min lang ≥ 50 W liefert, entscheidet der
  Planer: Ist die Reserve **über 90 %** (Ladezustand sicher genug, kein frisches FULL nötig) und reicht die Prognose (Rest heute + morgen) nicht, um
  den Akku nach einer normalen Entladung wieder zu füllen, läuft der Tag im Modus PV-Durchleitung. Sonst bleibt alles wie bisher. Die Entscheidung
  gilt bis zum nächsten Morgen.
- **Wirkung:** Akku-Budget 0. Der Wechselrichter gibt höchstens so viel ab, wie die PV liefert (und nie mehr als das Haus braucht, 30–660 W).
  Geregelt wird auf Akkustrom ≈ 0, nicht auf `pv_w`, weil der Laderegler die PV bei vollem Akku drosselt. Entlädt der Akku, wird sofort
  zurückgenommen; lädt er, wird die Grenze in kleinen Schritten angehoben.
- **Nachts aus, morgens an:** Fällt die PV 10 min lang unter 30 W, schaltet ASC den Wechselrichter-Schalter aus (mit Besitzmarke und
  Abschaltbestätigung). Morgens (PV 10 min ≥ 50 W) schaltet ASC ihn wieder ein, aber **nur**, wenn ASC ihn selbst ausgeschaltet hat.
  Von Hand Ein- oder Ausschalten hat Vorrang (nachts von Hand eingeschaltet bleibt bis zum Morgen an).
- **Vorrang unverändert:** Notabschaltung > Notstrom-Vorsorge > FULL-Sperre (Halten/Notfall) > PV-Durchleitung. Nach 7/10 Tagen ohne FULL
  greift die FULL-Sperre wie bisher (die Float-Spannung ergibt kein neues FULL). Rationing ist im Modus ohne Wirkung (Budget 0).
- **Neu:** Schalter *PV passthrough automatic* (Standard an), Sensoren *Day mode*, *Day mode reason*, *PV passthrough limit*,
  *PV passthrough switch status*. Panel: Reiter Steuerung + Hinweis „☀️ PV-Durchleitung heute“. Recorder: neue Spalten `day_mode`,
  `day_mode_reason`, `pv_day_active`, `passthrough_limit_w`, `passthrough_switch_status` (die heutige Datei wird als `_old.csv` archiviert).
  Ereignisse `PV_DAY_START`, `PV_DAY_END`, `DAY_MODE:<modus>:<grund>`.
- Bekannt: Die Reserve springt abends nach PV-Ende 10–20 Punkte hoch. Weil morgens entschieden wird, wirkt das hier kaum; der Fehler selbst ist
  noch offen.

## 0.4.9 dev4 (Teststand, nicht veröffentlicht)

- **Panel-Verlaufskurven repariert:** Batteriespannung, Batteriestrom, PV und Netz zeigten „Keine Verlaufsdaten“. Ursache seit 0.4.8 (Panel liest die
  Sensoren aus der Konfiguration): Der 24-h-Verlauf wurde geladen, bevor die Konfiguration da war, also nur für den ASC-Zielwert, und danach 5 Minuten
  nicht neu geladen. Jetzt wartet der Verlauf auf die Konfiguration und lädt sofort neu, wenn sich die Sensorliste während des Ladens ändert.
  Nur Panel, keine Änderung an Regelung, Planer oder Schutz.
- **Passives PV-Modell als lernende Rampe (nur Anzeige):** Das Gewicht des passiven Modells (CSV-Import) steigt ab dem ersten Start über 72 h
  progressiv von 0 an (erst langsam, dann schneller), gedeckelt auf 70 % bzw. das theoretische Gewicht. Jeden Abend ab 20 Uhr werden die
  Tageserwartungen (passiv und Saison, Stand erster Zyklus des Tages) mit dem echten PV-Ertrag verglichen; der Lernfaktor (Start 0,7) ändert
  sich um höchstens 0,05 pro Tag, ein Ausreißertag bewirkt also wenig. Notbremse: unter 30 importierten Tagen bleibt das Gewicht 0.
  Neue Sensoren *Passive PV active weight*, *Passive PV learn factor*, *Passive PV error*, *Seasonal PV error*, *Blended PV expectation tomorrow*,
  Anzeige im Reiter Lernen (Saisonlernen). Recorder: `passive_pv_active_weight` ist jetzt belegt, neue Spalten `passive_pv_learn_factor`,
  `passive_pv_error_kwh`, `seasonal_error_kwh`, `passive_pv_blended_tomorrow_kwh` (die heutige Datei wird deshalb als `_old.csv` archiviert).
  Ereignisse `PASSIVE_PV_RAMP_START`, `PASSIVE_PV_EVAL:…`. **Der Planer nutzt das Gewicht noch nicht.**
- Hinweis: Dashboard-Fix und Rampe sind auf Wunsch zusammen in einem Teststand.

## 0.4.9 dev3 (Teststand, nicht veröffentlicht)

- **Messqualität bei kleinem Strom:** Bei |Strom| ≤ 1 A gilt ein Zeitversatz zwischen Spannungs- und Stromsensor bis 120 s als in Ordnung (sonst 5 s).
  Der Recorder vom 28.11. zeigte nachts weiter ~40 % `degraded` (Versatz 10–60 s, die Sensoren melden in verschiedenen Abfragetakten), dadurch lief die
  10-Minuten-Plausibilitätsprüfung der Reserve nachts nie und griff erst morgens (Reserve fiel 08:51 binnen 5 min von 56 % auf 40 %).

## 0.4.9 dev2

### Neu in dev2
- **`lead_emergency_days` einstellbar:** Neue Zahl *FULL emergency after days* (9–21 Tage, Standard 10). Nach so vielen Tagen ohne FULL startet die Notfall-FULL-Sperre.
- **Recorder-Rotation:** Flight-Recorder-Dateien, die älter als 120 Tage sind, werden einmal täglich gelöscht (nur Dateien mit Recorder-Namen, nie die von heute).
- **Backup-Wechselrichter (EZ1) nur lesen:** Optionales Feld *Backup-Wechselrichter Ausgangsleistung* in der Konfiguration. Der Wert erscheint als Sensor
  *Backup inverter output*, in der Recorder-Spalte `backup_output_w` und im Panel (Reiter mit den Leistungsgrenzen). ASC regelt oder schützt ihn nicht.

## 0.4.9 dev1

Aus der Notabschaltung vom 27.11.2026 (Recorder 24.–27.11.).

### Planer: Energie einteilen (neu)
- Sind mehrere schwache Tage zu erwarten (48-h- und 72-h-Horizont im Defizit), verteilt ASC das nutzbare Batteriebudget auf die Zeit bis zur nächsten
  Lademöglichkeit (bis 10:00 Uhr des nächsten Tages plus 24 h je weiterem schwachen Tag) und begrenzt die Ausgangsleistung entsprechend
  (PV-Leistung kommt oben drauf). Bisher fuhr der Planer den vollen Akku am ersten Abend mit 660 W leer (24.11.). Bei guter Prognose ändert sich nichts.
  Neue Recorder-Spalte `rationing_limit_w`.

### Lernen / Batterieschätzung
- **Messqualität:** Der Zeitabstand zwischen Spannungs- und Stromsensor wird jetzt aus `last_reported` (mit Rückfall auf `last_updated`) gebildet.
  Bisher galt ein über Stunden gleich bleibender Nachtstrom als „veraltet“, dadurch wurden ~41 % aller Messwerte als `degraded` verworfen
  (keine Energie-Integration, keine Plausibilitätskorrektur). Folge war eine zu hohe Reserveschätzung (52 % bei 22,85 V).
- **Spannungs-Untergrenze:** Nahe der Abschaltgrenze (≤ Grenze + 0,25 V) bei kleiner Last (0,3–5 A Entladung), 5 Minuten lang, wird die geschätzte
  Reserve auf höchstens 10 % der Kapazität begrenzt (Ereignis `RESERVE_CAPPED_BY_VOLTAGE`).

## 0.4.8 RC1

(Zusammenfassung der Teststände dev1 und dev2.)

### Handy-Benachrichtigung bei Notabschaltung (neu)
- Neues optionales Feld in der Konfiguration: **Handy-Benachrichtigung** (z. B. `notify.mobile_app_meinhandy`). Bei einer Batterie-Notabschaltung
  sendet ASC eine Push-Nachricht, bei Wiedereinschalten nach FULL ebenfalls. Zusätzlich immer eine Benachrichtigung in Home Assistant.
  Ein fehlender oder fehlerhafter Dienst stört die Abschaltung nicht.


### Wiedereinschalten nach Batterie-Notabschaltung (neu)
- Nach einer Notabschaltung (Unterspannung) bleibt der Wechselrichter aus, bis ein **neuer FULL-Anker** (jünger als die Abschaltung) bestätigt ist
  und 1 Stunde gehalten hat. Dann schaltet ASC den Wechselrichter-Schalter selbst wieder ein (`turn_on_sent`).
- Status: `recovered_wait_for_full` (Sperre aufgehoben, wartet auf FULL), `awaiting_full_after_cutoff` (alter FULL zählt nicht).
- Schaltest du von Hand ein, wird das respektiert und das Warten beendet. Nur wenn ASC den Schalter selbst ausgeschaltet hat (Schalter steht beim Erholen auf „aus"), übernimmt ASC ihn.

## 0.4.8 dev1

Notstrom-Vorsorge, zwei Lernfehler-Korrekturen aus dem Flight Recorder (24./25.11.2026), Recorder-Erweiterungen.
Nur im Zweig `dev` und als ZIP; `.storage` vor dem Test sichern.

### Notstrom-Vorsorge (neu)
- Neuer Schalter **Emergency power reserve**. Ist er an, schaltet ASC den konfigurierten Wechselrichter-Schalter aus und lässt ihn aus;
  der Akku wird nur noch per PV geladen und bleibt voll (z. B. vor einem Sturm oder erwarteten Stromausfall). Nur dieser Schalter wird bedient.
- Schaltest du den Wechselrichter von Hand wieder ein (Notfall), respektiert ASC das (`emergency_manual_on`) und schaltet ihn nicht wieder aus,
  bis du ihn selbst wieder ausgeschaltet hast. Kein automatisches Einschalten bei Netzausfall.
- Schaltest du die Notstrom-Vorsorge aus, übernimmt die normale FULL-Sperre: der Wechselrichter wird erst nach bestätigtem FULL wieder eingeschaltet.
- Die Batterie-Notabschaltung (Unterspannung) hat weiterhin Vorrang.
- Statuswerte im Recorder (`inverter_switch_action`): `emergency_off`, `emergency_turn_off_confirmed`, `emergency_turn_off_pending`,
  `emergency_already_off`, `emergency_manual_on`. Neue Recorder-Spalte `emergency_reserve`.

### Panel und Aufräumen
- Panel liest Netz-/Ziel-/Batterie-/PV-Entitäten aus der Konfiguration (keine festen IDs mehr).
- Notstrom-Schalter in Steuerung und Kopfzeile, Reset-Knopf für den FULL-Wert (zweistufig), Status der Wechselrichter-Sperre im Reiter Sicherheit
  (neuer Sensor *Inverter switch status*), deutsche Texte für alle Sperr-Status.
- Versionsnummer kommt überall aus `manifest.json` (neuer Diagnose-Sensor *ASC version*); Dashboard-Beispiel ohne Versionsnummern im Titel.
- Recorder-Dateien lassen sich im Panel herunterladen. Sensornamen vereinheitlicht (nur Namen, Entity-IDs unverändert).

### Lernen
- **FULL-Spitzenwert:** `full_charge_peak_v` gilt nur noch für die laufende Ladephase und darf den gelernten Wert höchstens um 0,3 V überschreiten.
  Ein einmaliger Ausreißer zieht den gelernten FULL-Wert nicht mehr bei jeder Ladung wieder hoch (dadurch wurde FULL im November nicht mehr erkannt).
- **FULL-Zyklus:** Eine kurze PV-Zwischenladung beendet den FULL-Zyklus nicht mehr. Die Entladung seit FULL wird netto gerechnet
  (Ladung zieht ab). Ein FULL-Anker gilt bis 5 Tage. Damit werden Niedrig-Anker und Kapazitätslernen nicht mehr mit
  `LOW_ANCHOR_REJECTED_NO_FULL` abgelehnt.
- **Neuer Knopf** *Reset learned full charge voltage*: setzt den gelernten FULL-Wert auf 28,8 V und lernt ihn neu (statt `.storage` zu bearbeiten).

### Versionsnummer
- Einzige Quelle ist `manifest.json`; `const.py` liest sie von dort. Das Panel zeigt die laufende Version (neuer Diagnose-Sensor *ASC version*)
  statt einer festen Angabe. Das Dashboard-Beispiel enthält keine Versionsnummern mehr. Ein Test prüft Manifest, CHANGELOG und (bei Releases) die README.

### Flight Recorder
- Neue Spalten `emergency_reserve`, `cutoff_credit_v`, `cutoff_relaxed_v` (angerechnete Erholung / geschätzte entspannte Spannung der Notabschaltung).
  Hinweis: Wegen der geänderten Spalten wird die heutige Datei beim ersten Start als `_old.csv` abgelegt und neu begonnen.
- Pausierte Zyklen (z. B. `solar_release_off`, `sensor_invalid`, `warmup_after_enable`) schreiben jetzt eine schlanke Zeile (höchstens alle 60 s), Ereignis `PAUSED:<Grund>`.
- Panel (Steuerung): Kachel *Flight Recorder · Download* zum Herunterladen der CSV-Dateien (nur Administratoren).

## 0.4.7 RC1

Fehlerbehebung an der FULL-Sperre, Abschaltbestätigung und Start-Marker im Flight Recorder.
Nicht an echter Hardware langzeitgetestet; vor dem Update `.storage` sichern.

**Hinweis zum Verhalten:** Greift die Notfallregel der Blei-Säure-Strategie (standardmäßig nach 10 Tagen ohne FULL), schaltet ASC
den Wechselrichter über den konfigurierten Schalter ab und hält ihn aus, bis eine Vollladung bestätigt ist. Mit der Korrektur
der Besitzmarke passiert das jetzt auch dann, wenn der Schalter geändert oder umbenannt wurde.

### Abschaltbestätigung
- Nach jedem `turn_off` (Batterie-Notabschaltung und FULL-Sperre) prüft ASC, ob der Schalter wirklich `off` meldet.
  Bleibt er `on`, wird nach 15 s erneut gesendet. Nach 3 erfolglosen Versuchen erscheint eine Benachrichtigung in
  Home Assistant. Neue Statuswerte: `cutoff_switch_off_pending/retry/confirmed/unconfirmed`,
  `cutoff_switch_unavailable`, `turn_off_pending/retry/confirmed/unconfirmed`.
- Ein träge nachziehender Schalter (z. B. Cloud-Integration) wird nicht mehr als Handeingriff gewertet.
- Neue Tests mit simuliertem Home Assistant (`tests/test_protection_flow.py`) für Notabschaltung und FULL-Sperre.

### FULL-Sperre
- Wird der konfigurierte Inverter-Schalter geändert oder umbenannt, gleicht ASC die gespeicherte Besitzmarke an,
  statt dauerhaft mit `config_changed_manual_recovery` zu blockieren. Ist der neue Schalter `off`, wird er als eigene
  Sperre übernommen (`owner_switch_adopted`). Ist er `on`, wird die alte Marke verworfen (`stale_owner_released`)
  und die Sperre bei Bedarf neu gesetzt. Ist er nicht verfügbar, wartet ASC (`owner_switch_pending`).
  Dabei wird nie der alte Schalter bedient.

### Flight Recorder
- Die erste geschriebene Zeile nach jedem Start enthält in der Spalte `events` den Eintrag
  `ASC_START:<Version>:<Grund>@<Uhrzeit>`. Grund `ha_start` heißt: Home Assistant wurde gestartet,
  `setup_or_reload` heißt: Integration neu geladen, aktualisiert oder neu eingerichtet.
  Damit sind Datenlücken durch Neustarts eindeutig erkennbar, und die Version steht in den Aufzeichnungen.
  Das Spaltenschema bleibt unverändert, bestehende Tagesdateien werden nicht archiviert.

## 0.4.6 RC4

Sicherheits- und Robustheits-Update. Die Regelungslogik (Controller, Planner, Batterie-Schätzer) ist unverändert.
Nicht an echter Hardware langzeitgetestet; vor dem Update `.storage` sichern und zuerst im Modus `monitor` starten.

### Batterieschutz
- Nicht verfügbare Sensoren (Spannung, Strom, Netz, Inverter-Ausgang) werden nicht mehr als 0 gelesen.
  Die Regelung pausiert mit `blocked_reason` `sensor_invalid:<name>`.
- Fehlende Batteriespannung verriegelt erst nach 120 s (vorher sofort wie 0 V).
- Unterspannung wird entprellt: mindestens 2 Messungen und 10 s unter der Grenze. Klemmenspannung
  ≤ Notabschaltung − 1,0 V verriegelt weiterhin sofort.
- Die Prüfung läuft in jedem Zyklus zuerst (auch bei Solar-Freigabe aus, Warmup, pausierter Regelung)
  und zusätzlich im Watchdog bei veraltetem Netzsensor.
- Ohne eigenen Inverter-Power-Schalter: einmalige persistente Benachrichtigung statt Log-Spam.
- Eine neue Verriegelung wird sofort gespeichert.
- Neue Statuswerte für „Battery hard cutoff status“: `undervoltage_pending`, `sensor_invalid_pending`.

### Zielwert-Helper
- Der Wert wird auf Minimum/Maximum des `input_number`-Helpers begrenzt, der Aufruf blockiert, Fehler werden geloggt.

### PV-CSV-Import
- Konfigurierter Tageserzeugungs-Sensor statt fest verdrahtetem Namen. Ein Export mit genau einem Sensor wird auch bei
  anderem Namen akzeptiert.
- Neue Option „Vorhandene Tage ersetzen“. Parsing im Executor, `csv`-Fehler werden gemeldet.
- Saisonprognose nutzt ein ±7-Tage-Fenster über alle Jahre (Fallback Monatsmittel); vorher nur das Monatsmittel.

### Panel
- Komplett neu gestaltet: fünf Tabs (Übersicht, Planer & Prognose, Batterie & Lernen, Sicherheit, Steuerung),
  Energiefluss PV → Akku → Wechselrichter → Haus, 24-h-Verläufe aus dem Recorder, Warnbanner, Spannungsleiter.
- Technische Zustandswerte auf Deutsch (Rohwert im Tooltip).
- Das Panel aktualisiert bei Wertänderungen nur noch die geänderten Elemente, statt sich komplett neu aufzubauen.
  Das behebt das Springen an den Seitenanfang auf dem Handy; Animationen, Fokus und Dateiauswahl bleiben erhalten.
- Liest zusätzlich Hauslast und erwartete Hauslast (`..._estimated_house_load`, `..._predicted_load`).
- Die CSV-Dateiauswahl bleibt beim Neuzeichnen erhalten, Entity-Werte werden HTML-escaped.
- Die `entry_id` der Entwickler-Installation ist nicht mehr als Fallback im Code hinterlegt.

### Sonstiges
- `manifest.json`: `dependencies` `http` und `recorder`, `iot_class` `calculated`, `issue_tracker`.
- Der statische Pfad wird nur einmal je Home-Assistant-Lauf registriert (Reload-sicher).
- Übersetzungen vervollständigt (`absorption_*`, `inverter_power_switch`), neue `en.json`.
- Flight Recorder liest den Header nur noch einmal je Tagesdatei.
- Repository für HACS umgebaut (`custom_components/`, `hacs.json`, GitHub-Workflows, Tests).

## Frühere Versionen

Siehe [`docs/history/`](docs/history/) (0.4.6, RC2 22-V-Notabschaltung, RC3 CSV-Upload-Fix).
