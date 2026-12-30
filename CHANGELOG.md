# Changelog – Unwetter4Lox

Alle relevanten Änderungen werden hier dokumentiert.
Format angelehnt an [Keep a Changelog](https://keepachangelog.com/de/1.0.0/).

---

## [0.9.85] – 2026-12-14

### Geändert – deutlich weniger Meldungen bei wechselhaftem Wind
- Live-Meldungen 13./14.12.: innerhalb von drei Stunden 7 Lagewechsel (Böen 30–60 ↔ 60–90 km/h, zweimal Entwarnung und Neu-Alarm), in Loxone je doppelt.
- **Nur noch Verschärfungen:** Während einer laufenden Wetterlage melden `alarm/zusammenfassung` und `notification/alle` nur, wenn etwas zunimmt (höhere Stufe, höheres Windband, neue Gefahr, neue amtliche Warnung). Abschwächungen und Schwankungen bleiben still; aktuelle Werte stehen weiter in `alarm/*` und `alarm/details`.
- **Entwarnung erst nach 2 Stunden Ruhe** (vorher 30 Minuten), einstellbar in der Konfigurationsdatei über `[NOTIFICATIONS] ENTWARNUNG_NACH_MIN` (0–720).

---

## [0.9.84] – 2026-12-11

### Behoben – Schnee wurde als Hagel gemeldet
- Live-Meldungen 2026-12-11 („Hagelgefahr (Warnstufe 1/3) … Hagelkörner laut Wetterradar möglich") bei reinem Schneefall, ohne ZAMG-Warnung. Ursache: der INCA-Niederschlagsart-Code `pt` war falsch zugeordnet (`5=Hagel`, `4=Graupel`). Die Nowcast-API liefert aber Code 5 bei −10 °C (= **Schnee**) und Code 7 bei +2 °C (= Schneeregen); einen Hagel-Code gibt es nicht. Neue Zuordnung: 1 Regen, 3 gefrierender Regen, 5 Schnee, 6 nasser Schnee, 7 Schneeregen, 8 Eiskörner.
- `inca/bald_hagel` bleibt dadurch immer `0`; INCA löst keinen Hagel-Alarm mehr aus (Hagel nur noch über amtliche ZAMG-Warnung). `inca/bald_graupel` = Eiskörner (Code 8), nur Information.
- Schnee-/Glatteis-Alarm aus INCA jetzt nur für Glatteis-Typen (gefrierender Regen, Eiskörner); normaler Schnee/Schneeregen löst bewusst keinen Alarm aus (die frühere Zuordnung `pt in (2,3)` hat in der Praxis nie gegriffen). `inca/pt` liefert nun die neuen Codes.

## [0.9.83] – 2026-11-19

### Geändert – Gültigkeitszeiten nicht mehr im Push-Text
- Live-Meldung 2026-11-19: 16:30 (`Warnung gültig ab heute 17:00`) und 17:00 (`Warnung gültig bis morgen 16:00`) waren bis auf den Zeitstempel identisch → doppelte Push-Nachricht, nur weil die ZAMG-Warnung vom Status „bald" auf „aktiv" wechselte. Alle `Warnung gültig ab/bis …`-Angaben (Wind, Regen, Gewitter, Hagel, Schnee/Glatteis) stehen jetzt ausschließlich in `alarm/details` (z. B. `Wind-Warnung gültig bis morgen 16:00`). Der Push-Text ändert sich dadurch nur noch bei echter Änderung der Lage.

## [0.9.82] – 2026-11-18

### Geändert – Haltefrist bei Alarm-Aufhebung (Flackern um die Schwelle)
- Live-Log 2026-11-18: Wind schwankte um die Alarmschwelle → 17:22 `Alarm aufgehoben (Level 1→0)` + Entwarnung, 17:42 `Level 0→1` mit neuer Meldung. Die Aufhebung (Level ≥1 → 0) wird jetzt erst nach 30 Min ununterbrochen Level 0 gemeldet (`_CLEAR_HOLD_S`); kehrt der Alarm vorher zurück, gibt es weder Entwarnung noch neue Meldung. Gilt für `alarm/zusammenfassung` und `notification/alle`. Die Rohwerte `alarm/gesamt`, `alarm/wind` … bleiben unverändert und reagieren sofort.
- Hinweis: Im Log wurden Publishes von `notification/alle` bei Textänderung fälschlich als „Heartbeat" bezeichnet – gemeint war die Textänderung durch den Quellen-Wechsel (in 0.9.81 behoben).

## [0.9.81] – 2026-11-18

### Geändert – Quellenangabe im Push-Text stabilisiert
- Live-Beobachtung nach 0.9.80: Wind-Band identisch (`Böen 30–60 km/h`), aber der Text wechselte zwischen `Wetterradar-Prognose` und `Wetterstationen in der Umgebung bestätigt`, weil die Quelle zwischen INCA/TAWES hin und her springt → neue Meldung. Push-Text nennt jetzt nur noch `Amtliche Warnung …` (ZAMG) oder `Wetterradar / Wetterstationen`; die genaue Quelle steht in `alarm/details`.

## [0.9.80] – 2026-11-18

### Geändert – Stabile Alarm-Texte, deutlich weniger Meldungen
- **Ursache:** `alarm/zusammenfassung` enthielt exakte Werte (Böen in 10-km/h-Schritten, Windrichtung, ETA in 5-Min-Schritten, Zuverlässigkeits-Wort). Bei einer einzigen Windwarnung wechselte der Text dadurch alle 10–30 Min (live: ~20 Meldungen an einem Tag, nur weil die Prognose zwischen 30 und 70 km/h schwankte). Zusätzlich wurde derselbe Text alle 30 Min als Heartbeat erneut gesendet.
- **Push-Text jetzt grob:** Wind als Band (`Böen 30–60 km/h`, `60–90 km/h`, …) mit Hysterese (nach oben sofort, nach unten erst 10 km/h unter der Bandgrenze); Regen-Ankunft als Fenster (`in den nächsten 15 Minuten`, `in 15–30 Minuten`, `in 30–60 Minuten`, `in über einer Stunde`). Windrichtung, Regenmenge, Trend und Zuverlässigkeit sind nicht mehr im Push-Text.
- **Neues Topic `alarm/details`:** enthält die exakten Werte (Böen km/h + Richtung, mm/h, ETA in Minuten, Trend, Zuverlässigkeit). Nicht für Push gedacht, sondern für Visualisierung.
- `notification/alle` meldet jetzt auch bei Textänderung innerhalb desselben Levels (Text ist nun stabil, jede Änderung ist echt, z. B. Band 30–60 → 60–90).
- Heartbeat für `alarm/zusammenfassung`, `notification/alle`, `notification/geosphere`, `notification/tageswarnung` von 30 Min auf 4 h (`_HEARTBEAT_S`). Verlorene Publishes werden weiterhin im nächsten Zyklus nachgeholt.

## [0.9.79] – 2026-10-27

### Geändert – Aussagekräftigere Verbindungsfehler im Log
- `fetch_json()` loggt bei Verbindungsfehlern (kein HTTP-Statuscode) jetzt zusätzlich den
  Exception-Typ (z. B. `URLError: <urlopen error ...>`, `TimeoutError`, `SSLError`). Vorher
  erschien bei manchen Fehlern nur ein leerer Text (`nach 3 Versuchen aufgegeben ()`), sodass
  die Ursache (DNS, SSL, Timeout, Verbindung abgewiesen) nicht erkennbar war.

## [0.9.78] – 2026-09-17

### Geändert – Hagel- und Schnee-Alarme erreichen jetzt Stufe 3
- Auf Bestätigung des Users: der in v0.9.77 gefundene `min(2, ...)`-Deckel in
  `build_alarm()` wurde entfernt. Eine offizielle ZAMG Rot/Lila-Warnung für Hagel oder
  Schnee/Glatteis löst jetzt wie Wind, Regen und Gewitter auch Alarm-Stufe 3 ("Extrem")
  aus, statt hart auf Stufe 2 ("Warnung") gedeckelt zu bleiben.
- `alarm/hagel` und `alarm/schnee` haben dadurch jetzt den Wertebereich `0`–`3` (vorher
  `0`–`2`) – Doku (README, app_help.php, help.php) entsprechend angepasst. Falls eigene
  Loxone-Automatisierungen bisher auf `alarm/hagel >= 2` oder `alarm/schnee >= 2` als
  "höchste Stufe" geprüft haben, sollte das ggf. auf `>= 3` erweitert werden, um die neue
  Extremstufe mitzunehmen.
- 3 neue Tests (Hagel/Schnee/Glatteis direkt auf Stufe 3), 139 Tests grün.

---

## [0.9.77] – 2026-09-17

### Behoben – Einstellung "Mindest-Alarmstufe für Notification" war wirkungslos
- Auf Wunsch des Users wurde der gesamte Daemon-Code auf Logikfehler und nicht
  ausgewertete Schwellwerte durchsucht. Dabei aufgefallen: `[NOTIFICATIONS] MIN_STUFE`
  (Einstellungen-UI: "Mindest-Alarmstufe für Notification", Auswahl Stufe 1/2/3) wurde
  beim Start geladen, aber im gesamten Code nie ausgewertet. Egal welche Stufe der User
  wählte – `notification/alle` bekam schon ab Stufe 1 ("Vorsicht") vollen Inhalt.
- **Jetzt:** `notification/alle` (das "Push-Empfehlungs"-Topic) zeigt erst ab der
  eingestellten Mindeststufe Inhalt; darunter bleibt es leer. `alarm/*`,
  `alarm/zusammenfassung` und die Detail-Notifications (`notification/tawes`,
  `notification/inca`) sind davon bewusst **nicht** betroffen – das sind Statustexte für
  Loxone-Automatisierungen, keine Push-Präferenz des Users. Eine "Entwarnung"-Meldung
  erscheint nur, wenn zuvor tatsächlich eine Stufe ≥ der Mindeststufe gemeldet wurde.
- 7 neue Tests (`TestMinStufePushGate`), 136 Tests grün insgesamt.

### Geprüft, kein akuter Fix
- Hagel- und Schnee/Glatteis-Alarme werden aus einer offiziellen ZAMG-Warnung aktuell auf
  maximal Stufe 2 begrenzt (`min(2, ...)` in `build_alarm()`), während Wind/Regen/Gewitter
  bei Rot/Lila-Warnungen Stufe 3 erreichen können. Das steht im Widerspruch zum
  dokumentierten Alarm-Schema ("ZAMG: Gelb→1, Orange→2, Rot/Lila→3") und existiert
  unverändert seit den frühesten Versionen. Nicht automatisch geändert, da unklar ist ob
  das eine bewusste Entscheidung war – Rückmeldung des Users ausständig.

---

## [0.9.76] – 2026-09-17

### Behoben – unrealistische Regen-Ankunftszeit ("Ankunft in ca. 675 Minuten")
- Die TAWES-Physik-ETA (Entfernung der nächsten Upstream-Regenstation ÷ Windgeschwindigkeit)
  hatte kein Sanity-Limit. Bei einer weit entfernten Station (Upstream-Radius bis 120 km) und
  schwachem Wind (Formel greift schon ab 5 km/h) lieferte die lineare Extrapolation live
  beobachtete 585–675 Minuten (rund 10 Stunden) – unverändert als "Ankunft in ca. X Minuten"
  in der aktiven Alarm-Zusammenfassung angezeigt, obwohl eine Nowcast-Vorhersage über einen
  so langen Zeitraum keine sinnvolle Aussage ist.
- **Jetzt:** neues Limit `[TAWES] REGEN_ETA_MAX_MIN` (Standard 180 Minuten). Werte darüber
  gelten als unzuverlässig und werden verworfen – die Anzeige fällt dann auf die INCA-eigene
  (kurzfristigere) Schätzung zurück oder zeigt gar keine Ankunftszeit.
- Zusätzlich behoben: Bei sehr leichtem Regen erschien der widersprüchliche Text "0 mm/h
  bereits vor Ort" (Rundung auf 10-mm/h-Schritte ließ eine kleine, aber echte Regenmenge als
  "0" erscheinen). Die Mengenangabe wird jetzt nur noch gezeigt, wenn nach der Rundung ein
  sichtbarer Wert übrig bleibt.

---

## [0.9.75] – 2026-09-16

### Behoben – Notification-Flut bei lang aktiver Warnung
- `notification/geosphere` und `notification/tageswarnung` wurden bisher **bei jedem
  ZAMG-Zyklus** (Standard alle 5 Minuten) bedingungslos neu publiziert – unabhängig davon,
  ob sich der Text überhaupt geändert hatte. Bei einer über Stunden aktiven GELB-Warnung
  führte das zu einer Flut nahezu identischer, retained MQTT-Nachrichten auf diesen beiden
  Topics.
- Beide Topics haben jetzt dasselbe Inhalts-Gate + 30-Minuten-Heartbeat wie bereits
  `alarm/zusammenfassung`: Publish nur bei echter Textänderung, beim Daemon-Start oder
  spätestens alle 30 Minuten (Selbstheilung gegen verlorene Publishes). Gate-State wird nur
  bei erfolgreichem `publish()` fortgeschrieben.

---

## [0.9.74] – 2026-09-09

### Behoben – INCA-API-Timeouts (Live-Log-Audit)
- Trotz v0.9.72 (15 s / 2 Retries pro Parameter) zeigte das echte LoxBerry-Log weiter im
  Minutentakt `HTTP INCA …: The read operation timed out` und zusätzlich
  `HTTP 503 – failure to get a peer from the ring-balancer` (GeoSphere-Loadbalancer unter
  Last). Ursache: vier gleichzeitige Requests derselben IP = 4× Last auf eine ohnehin
  überlastete API. Mehr Timeout/Retries lösen das nicht.
- **Jetzt: ein einziger kombinierter Abruf** `parameters=ff,fx,rr,pt` (Timeout 25 s,
  2 Retries) – dieselbe robuste Logik wie beim TAWES-Abruf. Der `_inca_last_good`-Cache
  aus v0.9.72 bleibt: fehlt ein Parameter in der Antwort, behält das betroffene Feld
  seinen letzten guten Wert.
- INCA-Fehler-Streak von 3 auf 4 Zyklen erhöht (`_FAIL_STREAK_LIMIT`) – eine kurze Lücke
  in einer 60-Minuten-Vorhersage ist kein meldenswerter Ausfall.

### Behoben – zu wenige TAWES-Stationen im Windkegel
- Der `current`-Endpoint von `tawes-v1-10min` liefert die **letzten zwei** 10-Minuten-Slots.
  Die Stationen melden zeitversetzt: etwa die Hälfte hat nur im ersten Slot Messwerte, der
  Rest nur im zweiten. Der Daemon nahm starr den neueren Slot (`p[-1]`) → rund die Hälfte
  der Stationen erschien als „keine Daten", der Windkegel war chronisch unterbesetzt und
  „Max. Böen upstream" stand auf 0,0 km/h (live bestätigt gegen die API).
- Jetzt: die beiden Slots werden je Station und Parameter zum jüngsten vorhandenen Messwert
  zusammengeführt. Die 30-Minuten-Altersgrenze für Datenpunkte bleibt.

### Tests
- `TestIncaTimeoutResilienz` auf den Kombi-Abruf umgestellt (ein Call, 25 s/2 Retries;
  fehlender Parameter → `_inca_last_good`). Neu: `TestTawesMehrslotMerge`. Suite grün.

---

## [0.9.73] – 2026-09-08

### Behoben – Release-ZIP wurde nie gebaut (Issue #3)
- **KRITISCH: `.github/workflows/release.yml` scheiterte bei jedem Tag-Push, bevor die ZIP-Datei
  überhaupt erstellt wurde.** Der Workflow rief `chmod +x create-plugin-zip.sh` auf – diese Datei
  ist aber laut `.gitignore` bewusst eine lokale, nicht versionierte Entwickler-Hilfsdatei und lag
  im CI-Checkout nie vor. `chmod` auf eine nicht existierende Datei brach den Schritt (und damit
  den gesamten Job) ab, sodass nie ein GitHub-Release mit ZIP-Anhang entstand. Fix: der Aufruf und
  die Referenz auf `create-plugin-zip.sh` im Kopier-Schritt wurden entfernt – der Workflow enthält
  die komplette Staging-/ZIP-Logik bereits selbst und braucht das Skript nicht.
- Lokal mit derselben Kopier-/ZIP-Logik nachvollzogen: der Build läuft jetzt fehlerfrei durch.

---

## [0.9.72] – 2026-09-07

### Behoben – wiederkehrende INCA-Timeouts (Issue #3)
- **`fetch_json()` für INCA:** Timeout 12s → 15s, Retries 1 → 2 pro Parameter (Gesamt-Deadline
  35s → 60s). Die GeoSphere-Nowcast-API antwortet im Praxisbetrieb einzelne Parameter gelegentlich
  erst nach mehr als 12 Sekunden – mit mehr Zeit und einem zusätzlichen Wiederholungsversuch
  gelingt der Abruf in den meisten Fällen, ohne dass ein Fehler geloggt werden muss.
- **KRITISCH: ein einzelner timeoutender Parameter riss die anderen 3 mit runter.** `fetch_inca()`
  initialisierte bei jedem Aufruf alle Felder hart auf `0.0`/`255` und überschrieb sie nur bei
  Erfolg. Scheiterte z. B. nur `ff` (Wind aktuell), wurde `ff_jetzt` auf `0.0` zurückgesetzt –
  obwohl `fx`/`rr`/`pt` im selben Zyklus erfolgreich neue Daten geliefert hatten. Das konnte
  Alarme unbemerkt verschwinden lassen oder Fehlwerte an Loxone senden, ohne dass der
  Fehler-Streak-Zähler (der `status`/`status/inca_ok` erst nach 3 kompletten Fehlzyklen umschaltet)
  das bemerkt hätte. Fix: pro Parameter wird der zuletzt erfolgreich abgerufene Wert
  zwischengespeichert (`_inca_last_good`) und bei einem Fehlschlag als Fallback verwendet, statt
  auf einen Defaultwert zurückzufallen. Werte, die sich aus einer *erfolgreichen* Aktualisierung
  ergeben (z. B. „keine Regen-ETA mehr“), werden weiterhin korrekt übernommen – nur ein
  *Fehlschlag* verändert die entsprechenden Felder nicht mehr.
- Selbstheilend: sobald ein Parameter wieder rechtzeitig antwortet, wird der Cache automatisch
  aktualisiert; kein manuelles Eingreifen nötig. Bereits vorhandene Mechanismen (Fehler-Streak,
  Teildaten-Nutzung ab 1/4 statt 4/4 Fehlern) bleiben unverändert.

---

## [0.9.71] – 2026-09-04

### Verifiziert – `alarm/zusammenfassung` bei Alarm-Ende (Issue #2)
- Der in v0.9.70 eingeführte Fix (Inhalts-Gate + 30-Min-Heartbeat + bedingungsloser
  Publish bei Daemon-Start) publiziert `alarm/zusammenfassung` bereits korrekt als
  Leerstring, sobald kein Alarm mehr aktiv ist – die alte retained MQTT-Message wird
  damit gelöscht und in Loxone nicht mehr dauerhaft der letzte Alarmtext angezeigt.
- Neue Regressionstests (`TestZusammenfassungGate` in `tests/test_daemon.py`) sichern
  dieses Verhalten explizit ab: Leerstring-Publish beim Daemon-Start, beim Übergang
  von Alarm auf "kein Alarm", per 30-Min-Heartbeat, sowie dass der Gate-State bei
  fehlgeschlagenem Publish nicht fortgeschrieben wird (Retry im nächsten Zyklus).

---

## [0.9.70] – 2026-08-29

Ergebnis eines Multi-Agenten-Audits (Gate-Logik, Alarm-Logik, Plugin-Infrastruktur).

### Behoben – `alarm/zusammenfassung` / `notification/alle` hingen dauerhaft auf altem Text
- **KRITISCH: verlorener Publish beim Alarm-Abfall wedgte das Level-Gate für immer.** `alarm/zusammenfassung` wurde nur bei Level-Wechsel publiziert. Ging genau dieser eine Publish verloren (MQTT im Moment des Wechsels kurz getrennt – im Plugin bekanntlich häufig), blieb die alte retained Message stehen und das Gate feuerte nie wieder (`0 == 0`), während `alarm/gesamt` korrekt 0 zeigte. `publish()` gibt bei getrenntem Broker still `False` zurück – der Rückgabewert wurde ignoriert und `_prev_alarm_gesamt` trotzdem fortgeschrieben. Fix:
  - Gate-State (`_prev_alarm_gesamt`, `_prev_zusammenfassung`, `_prev_notif_*`) wird **nur bei erfolgreichem `publish()`** fortgeschrieben – sonst Retry im nächsten Zyklus.
  - `alarm/zusammenfassung` hat jetzt neben dem Level-Gate ein **Inhalts-Gate** (Textänderung → Publish) und einen **30-Min-Heartbeat** als Selbstheilung.
  - Beim Daemon-Start wird `alarm/zusammenfassung` + `notification/alle` **einmal bedingungslos** publiziert (Resync der Broker-Retained-Message – heilt einen bestehenden Hänger nach jedem Neustart/Watchdog/03:00).
  - Bei `alarm == 0` wird ein leerer String gesendet (löscht die retained Message) statt `'–'`.
- **`status/mqtt_fehler` blieb nach dem ersten MQTT-Blip dauerhaft gesetzt.** Der Fehlertext wurde nur bei einem *sauberen* Disconnect geleert (praktisch nur beim Herunterfahren). Fix: `_on_connect()` leert den Text bei jedem erfolgreichen (Re-)Connect.
- **`save_state()` starb komplett bei einem einzigen `NaN`/`Inf` im State** (nur `log.warning`) → veralteter `alarm.gesamt` wurde bei jedem Neustart restauriert. Fix: NaN/Inf werden rekursiv zu `null` bereinigt, Fehler wird als `<ERR>` geloggt.

### Behoben – Falsch-Positive Wind-/Böen-Alarme ("Böen die nie eintreten")
- **KRITISCH: das v0.9.69-Konsistenz-Gate war praktisch wirkungslos.** `_kaskade_konsistenz` zählte in *jedem* Loop-Zyklus (300 s) hoch, obwohl TAWES nur alle 480 s frisch abgerufen wird – auf den Zwischenzyklen wurde dasselbe gecachte `tawes`-Dict erneut gezählt. Ein Kaskaden-Alarm feuerte damit nach **einer einzigen** echten Erkennung; bei TAWES-Ausfall zählte der Zähler unbegrenzt weiter. Fix: `_kaskade_konsistenz` wird nur bei **frisch abgerufenen** TAWES-Daten verändert (`tawes_fresh`).
- **Veraltete TAWES-Daten (API-Ausfall) hielten `wind_kaskade`/`sturm_upstream` unbegrenzt aktiv.** Fix: sind die TAWES-Daten älter als 2 Abruf-Intervalle (oder aus `state.json` restauriert und noch nie frisch geladen), werden alle TAWES-Signale in `build_alarm()` ignoriert (`tawes/stale`-Topic + UI-Anzeige).
- **`_dv()` servierte bis zu 30–40 Min alte Böenwerte als "aktuell"** – auch für die Alarm-Berechnung. Fix: Puffer-Fallback für RR/FF/FFX auf max. 15 Min Alter begrenzt.
- **`fetch_tawes_data()` übernahm verspätet gemeldete Stationswerte** (20–60 Min alt) als aktuelle Messung. Fix: Datenpunkte älter als 30 Min werden verworfen.
- **Wind-Kaskade "+15 %-Anstieg" durch Messlücken trivial erfüllbar** (`None → 0` machte die Baseline künstlich klein). Fix: `None`-Werte werden herausgefiltert, mind. 2 gültige Vergleichspunkte nötig.
- **INCA-only Wind-Alarm aus einem einzelnen Prognose-Spike.** Fix: INCA-only Stufe 1 nur noch wenn ≥ 2 aufeinanderfolgende 15-Min-Schritte die Schwelle reißen (`fx_alarm_persist`).
- **Kaskade-Neustart re-armte den Alarm sofort** (`_kaskade_konsistenz` auf 2 gesetzt). Fix: auf 1 – eine frische Bestätigung nötig.
- **Kaskade mit unbekannter ETA (`-1`) umging das Gate zu leicht.** Fix: strengeres Konsistenz-Gate (3 statt 2 Zyklen) wenn keine ETA berechenbar.
- **Alpine Stationen flossen entgegen der Doku in den Regen-Upstream-Konsens.** Fix: Alpin-Filter auch im Regen-Konsens (Nenner = Tal-Stationen).

### Behoben – sporadische API-Fehlermeldungen
- **Ein einzelner Timeout/5xx → sofort `status = "API Fehler"`.** Fix: `fetch_json()` macht 1–2 Retries mit Backoff bei Timeout/5xx/429; `status` (und `status/*_ok`, `status/api_fehler`) meldet "Fehler" erst nach **3 aufeinanderfolgenden** Fehlversuchen pro Quelle. Timeout gesplittet (ZAMG/TAWES 22 s + 2 Retries, INCA 12 s + 1 Retry bei 35 s Gesamt-Deadline).
- **`status`, `status/api_fehler` und `status/*_ok` widersprachen sich** (Ist-Zyklus vs. Altdaten-Flag). Fix: alle drei aus derselben Fehler-Streak-Quelle; deaktivierte Quellen melden keinen Fehler mehr.
- **`correlate_tawes()` verstummte lautlos** (`{}` statt `{'_api_ok': False}`) wenn die Stationsliste nicht ladbar war. Fix: meldet jetzt sauber einen API-Fehler.
- **ZAMG-Warnung mit unparsebarer Startzeit wurde als "sofort aktiv" gewertet** → Fehlalarm. Fix: solche Warnungen werden übersprungen.
- **Trend-Engine zählte Zwischenzyklen doppelt** (gecachte Werte) → Slope/Konfidenz-Bonus verzerrt. Fix: `_add_trend()` nur bei mindestens einer frisch abgerufenen Quelle.
- **`eta_korrigiert` extrapolierte auf 0 ("Regen jetzt")** obwohl INCA noch 40 Min sagte. Fix: nicht unter die Hälfte des INCA-Rohwerts.
- `_neta()`: arithmetische Rundung statt Banker's Rounding (konsistent zu `_nkm`/`_nmm`).

### Behoben – Restart-Zuverlässigkeit / Plugin-Infrastruktur
- **KRITISCH: `sys.exit(2)` (RC=7-Self-Healing) löschte die PID-Datei → der Watchdog startete NICHT neu** (Guard war `[ -f PIDFILE ]`). Downtime bis zu 24 h statt der behaupteten ~20 Min. Fix: PID-Datei wird bei `sys.exit(2)` **nicht** mehr gelöscht (stale PID → `kill -0` schlägt fehl → Watchdog greift). Watchdog prüft ohnehin zusätzlich `pgrep`.
- **KRITISCH: fehlgeschlagener Erst-Connect zu MQTT hatte keinen Retry-Pfad** (Broker beim Systemstart noch nicht da → `ConnectionRefusedError`, `loop_start()` lief nie, kein Auto-Reconnect). Fix: aktiver Verbindungs-Retry im Main-Loop mit 60-s-Cooldown solange noch nie verbunden.
- **Kein Enable/Disable-Zustand: ein per UI gestopptes Plugin kam bei Reboot und um 03:00 ungefragt zurück.** Fix: Enable-Marker `data/plugins/unwetter4lox/daemon.enabled`. `start` legt ihn an, `stop` entfernt ihn (`restart`/`_stop_all` fassen ihn nicht an). `@reboot`, `03:00` und beide Watchdogs prüfen ihn zuerst → ein gestopptes Plugin bleibt nach Reboot/Watchdog gestoppt. `preupgrade.sh` nutzt kein `daemon stop` mehr (das würde den Marker löschen). Ein Plugin-**Update** startet den Daemon weiterhin (bewusste Aktion).
- **Watchdog vom fragilen PID-File entkoppelt.** Liveness-Check jetzt über `pgrep -f unwetter4lox_daemon.py` (nicht `[ -f PIDFILE ] && kill -0`). Fängt jetzt auch einen fehlgeschlagenen geplanten Restart auf.
- **Neuer Hänge-Watchdog:** läuft der Prozess, hat aber `state.json` seit > 20 Min nicht aktualisiert (Deadlock / hängender Loop), wird der Daemon neu gestartet.
- **03:00-Cron** verwendet `restart` statt `stop; start` – der Enable-Marker und ein evtl. fehlschlagender Start können den Daemon nicht mehr dauerhaft ausschalten.
- **RC=7-Serie wird erst als beendet markiert wenn seit dem Disconnect wieder ein Publish erfolgreich war** (vorher reichte reine Verbindungszeit → bei flatterndem Broker unnötiges `sys.exit(2)`).
- **`/etc/cron.d/unwetter4lox` bleibt nach Deinstallation nicht mehr als Waise zurück** (`uninstall/uninstall` räumt Cron + `/tmp`-Backups + laufende Prozesse auf).
- **`python3-paho-mqtt` in `apt/apt.txt`** – MQTT-Bibliothek jetzt auch ohne pip garantiert vorhanden.
- **`build_zip.ps1`**: `-Version` ist Pflichtparameter; interne Dateien (`AGENTS.md`, `gemini.md`, `CLAUDE.md`, `.github/`, `tests/`, `*.code-workspace`) werden nicht mehr ins Release-ZIP gepackt.
- **`plugin.cfg`**: `AUTOMATIC_UPDATES=false` (es gab keine `release.cfg` → Auto-Update lief ins Leere; Releases werden bewusst manuell eingespielt).

- **UI zeigte dauerhaft „v?" statt der Plugin-Version.** `common.php` las `$lbpplugindir . '/plugin.cfg'` – `$lbpplugindir` ist aber nur der Ordnername, kein Pfad. Fix: primär `LBSystem::pluginversion()` (LoxBerry-API), Fallback auf mehrere bekannte Installationspfade.

### Neu
- MQTT-Topic `tawes/stale` (0/1) – TAWES-Daten veraltet (API-Ausfall).
- UI-Hinweis wenn das Plugin deaktiviert (manuell gestoppt) ist.

---

## [0.9.69] – 2026-07-06

### Behoben
- **Falsch-Positive Wind-Kaskade-Alarme bei sehr weit entfernten Fronten**: Die Kaskaden-Erkennung feuerte bisher unabhängig von der ETA – Alarme mit ETAs von 180–285 Minuten wurden genauso behandelt wie eine in 30 Minuten ankommende Front. In diesem Zeitrahmen ändern sich Wettersysteme grundlegend und ETAs sind meteorologisch bedeutungslos. Fix: **ETA-Gate** – ein Kaskaden-Alarm wird nur ausgelöst wenn die geschätzte Ankunft ≤ 90 Minuten liegt (konfigurierbar via `[TAWES] WIND_KASKADE_MAX_ETA_MIN`, Default 90). ETAs von -1 (unbekannt) werden weiterhin alarmiert (fail-safe). Zusätzlich: **Konsistenz-Gate** – der Alarm erfordert jetzt mindestens 2 aufeinanderfolgende TAWES-Zyklen mit Kaskaden-Erkennung (~20 Minuten), bevor ein Alarm gesetzt wird. Einzel-Detektionen (Messartefakte, kurzfristige Böen einer Passage) werden damit unterdrückt. Die Notification-Ausgabe der Kaskade folgt ebenfalls dem ETA- und Konsistenz-Gate (kein "Sturmfront"-Text bevor der Alarm bestätigt ist).
- **False-Entwarnung nach Daemon-Neustart bei aktivem Kaskade-Alarm**: Wenn die Wind-Kaskade der einzige aktive Alarm-Grund war und der Daemon neu startete (RC=7 Self-Healing, Watchdog, Tages-Neustart), setzte `_kaskade_konsistenz` auf 0 zurück. Der erste Alarm-Berechnungszyklus ergab dann `alarm/wind=0` obwohl `_prev_alarm_gesamt=1` (aus state.json) – was eine falsche Entwarnung `alarm/entwarnung=1` + `alarm/zusammenfassung="Entwarnung"` auslöste. Fix: `_kaskade_konsistenz` wird beim Start aus state.json abgeleitet – bei `wind_quelle=TAWES_KASKADE` und `alarm.gesamt≥1` sofort auf 2 gesetzt (analog zur `_prev_alarm_gesamt`-Wiederherstellung seit v0.9.49).
- **Range-Inkonsistenz zwischen PHP-UI und Python-Daemon**: PHP-Slider erlaubte Max. 240 Min, Python akzeptierte bis 360 Min aus manuell bearbeiteter Config. Beim nächsten Speichern via UI wäre ein Wert >240 still auf 240 gestutzt worden. Fix: Python-Clamp auf 240 aligniert.

---

## [0.9.68] – 2026-07-06

### Behoben
- **Falscher km/h-Wert in Notifications durch Banker's Rounding**: Python's `round(4.5)` ergibt 4 (nicht 5) wegen IEEE-754-konformem "Banker's Rounding" (rundet zur nächsten geraden Zahl). Dadurch zeigte `_nkm(45)` = 40 statt 50, `_nkm(65)` = 60 statt 70 usw. – Messwerte an der Kaskaden-Auslöseschwelle (z.B. 45 km/h bei 90% × 50 km/h) wurden also eine Stufe zu niedrig angezeigt. Nutzer sahen "40 km/h" und dachten, die Schwelle sei nicht erreicht. Fix: `_nkm()` und `_nmm()` verwenden jetzt arithmetische Rundung `int(v/10 + 0.5) * 10` statt `round()`. Betrifft auch `_nmm()`: `_nmm(25)` war 20, ist jetzt korrekt 30.

---

## [0.9.67] – 2026-07-06

### Behoben
- **KRITISCH: `notification/alle` feuerte bei jeder Textänderung – auch bei ETA-Drift und Windrichtungswechsel (W→WNW) innerhalb desselben Alarm-Levels**: Ursache: der Inhalts-Gate-Trigger `notif_alle != _prev_notif_alle` löste immer aus, egal ob sich der Alarm-Level geändert hatte. Dadurch kamen bei instabilen Kaskaden-ETAs (z.B. Sprung 30→285 Min) oder kleinen Richtungsänderungen sofort neue Notifications. Fix: `notification/alle` feuert jetzt nur noch bei **Level-Wechsel** (0→1, 1→2, 1→0 Entwarnung usw.) ODER **30-Min-Heartbeat** (aktueller Status für "Alarm noch aktiv"). Textänderungen ohne Level-Wechsel werden vollständig unterdrückt. Der Heartbeat liefert alle 30 Min den jeweils aktuellen Stand inkl. ETA.

---

## [0.9.66] – 2026-07-06

### Behoben
- **Notification-Spam bei ETA-Drift / Stationswechsel-Artefakten**: `notification/tawes` und `notification/inca` feuerten bei jedem Zyklus wenn sich die ETA durch Stationswechsel sprunghaft änderte (z.B. Regen-ETA 75 Min → 140 Min innerhalb eines Zyklus). Fix: 30-Minuten-Mindestabstand für Detail-Notifications bei gleichem Alarm-Level. Ausnahmen: sofortiger Publish bei Level-Wechsel oder leerem Text (Entwarnung). Unterdrückte Notifications erscheinen als `[Notification/TAWES] Throttled`-Debugmeldung im Log.
- **`_neta()`: ETA-Rundung verfeinert**: ETAs unter 60 Minuten bleiben auf 5-Minuten-Schritte (präzise wenn Gefahr nahe), ETAs ab 60 Minuten werden auf 15-Minuten-Schritte gerundet (dämpft Rauschen bei weit entfernten Fronten). Beispiel: 140 Min → 135 Min, 210 Min → 210 Min; bei 75 Min: bleibt 75 Min.

---

## [0.9.65] – 2026-07-02

### Behoben
- **Prozessname in ss/ps/top**: Der Daemon erscheint jetzt als `Unwetter4Lox` statt `python3`. Setzt `/proc/self/comm` direkt beim Start (kein externes Paket nötig, Linux-Limit 15 Zeichen passt).

---

## [0.9.64] – 2026-07-02

### Geändert
- **Saubere MQTT Client-ID**: `Unwetter4Lox-{hostname}` statt `u4l-hostname-PID`. Lesbar im Broker (MQTT Explorer, Broker-Logs). Stabil über Neustarts hinweg – Mosquitto sieht Reconnect als selben Client. RC=7-Schutz übernimmt der `fcntl.flock` Exklusiv-Lock (nie zwei Instanzen gleichzeitig) – PID-Suffix nicht mehr nötig.

---

## [0.9.63] – 2026-07-02

### Behoben
- **MQTT Reconnect-Sturm bei Broker-Ausfall**: `reconnect_delay_set(5, 60)` → `(30, 300)` – Exponential-Backoff startet bei 30s statt 5s. Mehrere Plugins konnten Mosquitto bei gleichzeitigem Reconnect überlasten.
- **keepalive reduziert**: 60s → 120s. PINGREQ/PINGRESP nur alle 2 Minuten statt 1 Minute – weniger Traffic. Zombie-TCP wird trotzdem in max. 180s erkannt (1.5× keepalive) und paho reconnectet automatisch.
- **Hard-Reset zu aggressiv**: Schwelle von 300s auf 600s erhöht, Cooldown von 300s auf 900s. paho hat mit Backoff 30→300s genug Zeit selbst zu reconnecten bevor ein Hard-Reset eingreift.
- **Zombie-TCP-Watchdog feuerte auch bei gesunder Verbindung**: Watchdog-Schwelle von 1800s auf 3600s erhöht. Hauptschutz ist jetzt keepalive=120s – der Watchdog bleibt nur als letzter Ausweg für defekte TCP-Stacks.

---

## [0.9.62] – 2026-07-02

### Behoben
- **SIGKILL-Fehler "anderer User" beim Daemon-Start**: Root Cause war die Web-UI (`ajax.php` ruft `sudo daemon start` ohne `-u loxberry`). Python startete als root. Cron/Watchdog (loxberry) konnte ihn nicht SIGKILLen → `except: pass` schluckte den `PermissionError` still, danach blockierte `fcntl.flock(LOCK_EX)` ewig (Lock-Holder war noch am Leben). Fix: `daemon/daemon` start-Case verwendet jetzt `runuser -u loxberry` wenn als root ausgeführt.
- **Lock-Timeout: SIGTERM-Fallback fehlte**: Im Lock-Timeout-Block wurde `PermissionError` bei SIGKILL still geschluckt (kein Log, kein SIGTERM-Fallback). Fix: expliziter `PermissionError`-Handler mit Log-Meldung und SIGTERM-Fallback (analog zum post-lock pgrep-Block).
- **Blockierendes flock konnte ewig hängen**: `fcntl.flock(LOCK_EX)` (blockierend) nach fehlgeschlagenem SIGKILL hing ewig wenn der Lock-Holder nicht starb. Fix: 15s-Timeout-Loop mit nicht-blockierendem `LOCK_NB` + Warn-Log wenn Lock nach 15s immer noch nicht frei.

---

## [0.9.61] – 2026-07-02

### Behoben
- **KRITISCH: RC=7-Loop nach LoxBerry-Restart – definitiv behoben**: Drei zusammenwirkende Ursachen wurden beseitigt: (1) `os.kill(PID, SIGTERM)` konnte mit `PermissionError` fehlschlagen wenn LoxBerry den Daemon unter einem anderen User startete – `killed=[]` blieb leer, kein SIGKILL wurde je ausgeführt, die alte Instanz lief weiter. (2) `mqtt_connect()` Hard-Reset-Pfad hatte denselben `loop_stop-vor-disconnect`-Bug wie der bereits in v0.9.60 behobene `_on_signal()`-Pfad – möglich weiterer Ghost-Reconnect. (3) `except OSError` im SIGKILL-Check maskierte `PermissionError` (Prozess existiert, Signal verweigert).
- **PID-basierte MQTT Client-ID**: `_MQTT_CLIENT_ID` enthält nun die PID des laufenden Prozesses (`u4l-hostname-PID`). Damit sind zwei Daemon-Instanzen bei MQTT niemals mit gleicher Client-ID verbunden – selbst wenn eine alte Instanz den Shutdown verpasst hat, kann sie die neue nicht mehr kicken. Dies beseitigt RC=7 strukturell, nicht nur als Workaround.
- **Exklusiver Instanz-Lock (`fcntl.flock`)**: Beim Start wird `daemon.lock` exklusiv gesperrt. Zweite Instanz (z.B. Cron + LoxBerry-Restart gleichzeitig) wartet max. 12s, dann SIGKILL + Neuversuch. Lock wird in `_on_signal()` freigegeben. Verhindert Race-Condition bei parallelem Doppelstart.
- **PID-Datei früh schreiben**: PID-Datei wird jetzt am Anfang von `run()` geschrieben (vor dem pgrep-Kill-Block), statt erst nach dem Log-Output. Schließt Watchdog-Race-Window: Cron-Watchdog sah fehlende PID-Datei und startete zweite Instanz, bevor die erste ihre PID-Datei anlegen konnte.
- **SIGKILL statt SIGTERM im Startup-Kill-Block**: Ersetzte die fehleranfällige SIGTERM-dann-SIGKILL-Logik durch direktes SIGKILL. `PermissionError` (anderer User) wird explizit abgefangen und auf SIGTERM-Fallback umgeleitet – beide Pfade werden in `killed[]` getrackt. `ProcessLookupError` (bereits beendet) wird korrekt ignoriert.
- **`mqtt_connect()` Hard-Reset: `disconnect()` vor `loop_stop()`**: Identischer Ghost-Reconnect-Bug wie v0.9.60-Fix in `_on_signal()` – nun auch im Hard-Reset-Pfad behoben.
- **`_mqtt_reconnect_count` zählte saubere Disconnects**: `_on_disconnect()` inkrementierte den Zähler auch bei `rc=0` (sauber getrennt via `disconnect()`). Fix: Increment nur noch bei `rc != 0`.

---

## [0.9.60] – 2026-07-02

### Behoben
- **KRITISCH: RC=7-Loop nach 03:00-Tagesrestart – Root Cause behoben**: `_on_signal()` rief `loop_stop()` VOR `disconnect()` auf. paho's Background-Thread wachte aus dem Reconnect-Sleep auf, machte einen Reconnect-Versuch (Ghost-Connect) und DANN erst prüfte er den Stop-Flag. Dieser Ghost-Connect kickte die neue Instanz (RC=7). Fix: `disconnect()` zuerst – setzt paho-internen State auf `cs_disconnecting`, Thread versucht keinen Reconnect mehr. Danach `loop_stop()` blockiert sauber bis Thread beendet.
- **Cron-Race zwischen 03:00-Restart und `*/5`-Watchdog**: Beide Cron-Einträge feuerten exakt um 03:00 gleichzeitig. Wenn der Watchdog bei laufendem Restart eine tote PID sah, konnte er eine zweite Instanz starten. Fix: Watchdog auf `1-59/5` (feuert bei Minute 1, 6, 11…56, NIE bei Minute 0). 03:00-Cron nun `stop; sleep 10; start` statt `restart` für garantierten Abstand > paho-Reconnect-Minimum.
- **Stop-Wartezeit zu kurz**: `_stop_all()` im daemon-Script wartete nur 1 Sekunde nach SIGTERM bevor SIGKILL. Python-Handler mit `disconnect()+loop_stop()` brauchte länger. Fix: `sleep 5` nach SIGTERM, `sleep 2` nach pkill.
- **Startup-Wait zu kurz**: Python-Daemon wartete nur 2 Sekunden wenn kein alter Prozess gefunden wurde. Paho-Reconnect-Minimum ist 5 Sekunden – ein Ghost-Connect konnte in dieser Zeit noch aktiv sein. Fix: `sleep 8` (> paho min_delay=5s).
- **Startup-Wait zu kurz (pgrep-Pfad)**: Wartezeit nach SIGKILL von 3s auf 7s erhöht.

### Neu
- **`status/mqtt_fehler` MQTT-Topic**: Publiziert den Grund des letzten MQTT-Disconnects als Klartext (z.B. `RC=7: Verbindung unterbrochen – andere Instanz mit gleicher Client-ID?`). Leer wenn verbunden. Loxone kann diesen Topic für Diagnose-Notifications nutzen.

---

## [0.9.59] – 2026-07-01

### Behoben
- **KRITISCH: `notification/alle` bei aktivem Alarm leer oder falsch**: Wenn `alarm/gesamt >= 1` und `zusammenfassung` nicht leer war, feuerte der `else`-Zweig und überschrieb `notif_alle` mit dem Tageswarnungstext oder einem leeren String. Damit wurde `notification/alle` während aktiver Alarme entweder leer oder zeigte die Tagesvorschau statt des Alarmtexts. Fix: if/elif/else-Kette korrigiert – `elif` und `else` greifen nur noch wenn `a_ges == 0`.
- **ETA-Physik (TAWES Regenfront): FFX statt FF für Reisezeitberechnung**: `eta_physik` verwendete `w_up_kmh` (max FFX aus Upstream-Stationen) zur Berechnung der Frontankunftszeit – identisches Problem wie die in v0.9.57 korrigierte Kaskade-ETA. Fix: `FF_kmh` der nächsten Upstream-Station mit Regen als Frontgeschwindigkeit; Fallback 65% der Böe.
- **`front_speed_kmh`: FFX statt FF publiziert**: Das MQTT-Topic `tawes/front_speed_kmh` publizierte `w_up_kmh` (FFX) als Frontgeschwindigkeit, obwohl die Kaskade seit v0.9.57 korrekt FF verwendet. Fix: `wk_front_kmh` (FF aus Kaskaden-Berechnung) wird nun publiziert.
- **INCA `fx`-Serie: NaN-Werte nicht gefiltert**: Analog zum in v0.9.57 behobenen `rr`-Bug fehlte der `math.isnan`-Check in der `fx`-Listencomprehension. `float(NaN) * 3.6 = NaN` konnte in die Böen-Serie gelangen. Fix: NaN-Filter ergänzt.
- **INCA `pt`-Serie: `int(NaN)` → `ValueError`**: `int(float('nan'))` wirft in Python einen `ValueError`. Fix: NaN-Guard vor `int()` ergänzt, Fallback = 255 (kein Niederschlagstyp).
- **User-Agent: Version fest auf `0.9.4` codiert**: Alle API-Anfragen identifizierten sich als `Unwetter4Lox/0.9.4`. Fix: `DAEMON_VERSION`-Konstante am Dateianfang eingeführt, User-Agent und Start-Log nutzen diese dynamisch.

---

## [0.9.58] – 2026-07-01

### Behoben
- **KRITISCH: Alpine Stationen wurden NIE erkannt** – Die GeoSphere TAWES Metadata-API liefert die Stationshöhe als `altitude`, der Code las aber `alt` und dann `elevation` (beide Felder existieren nicht). Dadurch hatten **alle** Stationen intern `alt = 0.0`, und der Seehöhen-Filter (`TAWES_MAX_UPSTREAM_HOEHE`) hatte null Wirkung: Kolomansberg (1113 m), Feuerkogel (1618 m) und alle anderen Bergstationen wurden nie als alpin markiert – nicht in der UI, nicht in Wind-Konsens, nicht in Wind-Kaskade, nicht in Lokal-Regen. Fix: `p.get('altitude', p.get('alt', p.get('elevation')))` – `altitude` als primäres Feld.

---

## [0.9.57] – 2026-07-01

### Behoben
- **INCA `ff`-Wert: `None`-Check fehlte**: `float(None)` hätte `TypeError` ausgelöst wenn die API einen fehlenden `ff`-Zeitschritt zurückgibt. Fix: `values[0] is not None`-Guard analog zu `fx`, `rr`, `pt`.
- **INCA `rr`-Serie: NaN-Werte nicht gefiltert**: `float(v)` konnte `NaN` liefern bei beschädigten API-Daten. `NaN is not None` → NaN blieb in der Serie und wurde publiziert. Fix: `math.isnan`-Check ergänzt.
- **Wind-Kaskade ETA: Böengeschwindigkeit statt Frontgeschwindigkeit**: ETA wurde mit FFX (Spitzenböe) berechnet, was systematisch ~30–50% zu kurze Zeiten ergibt. Fix: Frontgeschwindigkeit = FF (mittl. Wind) der nächsten Kaskaden-Station; Fallback 65% der Böe wenn FF nicht verfügbar.
- **`stark_zunehmend` Regen-Trend: Threshold zu niedrig**: `beschleunigt AND rr_slope > 0.1` konnte `stark_zunehmend` auslösen obwohl `zunehmend` erst bei `slope > 0.3` startet – alarmistisch bei Kleinstbeschleunigung. Fix: Threshold auf `> 0.3` vereinheitlicht.
- **TAWES String-Topics: Default `0` statt `""`**: `dominante_windrichtung_name` und `regen_lokal_station` erhielten Default-Wert `0` (int) wenn Key fehlte → Loxone sah `"0"` als Stationsname. Fix: String-Keys explizit mit `''` defaulten.
- **ZAMG Warnungen ohne Zeitstempel**: Wenn Start- und Endzeit fehlen wurde die Warnung 24h als aktiv markiert (Zombie-Alarm). Fix: Warnung mit Warning-Log überspringen wenn beide Zeitstempel fehlen.
- **`[GeoSphere`-Check in `publish_all` wirkungslos**: Prüfte auf `'[GeoSphere'` das nie im `zusammenfassung`-Text vorkommt. Schutz gegen Duplikate lag ohnehin beim zweiten Check (`zamg_txt not in notif_alle`). Fix: Ersten sinnlosen Check entfernt.

---

## [0.9.56] – 2026-07-01

### Geändert
- **Gate-Logik für MQTT-Topics umgekehrt**:
  - `alarm/zusammenfassung` hat jetzt ein **Level-Gate**: Publikation nur noch wenn sich `alarm/gesamt` ändert (0→1, 1→2, 2→3 usw.). Innerhalb des gleichen Levels bleibt der Topic stabil – ideal für Loxone-Automatisierungen die auf Zustandswechsel triggern.
  - `notification/alle` hat jetzt ein **Inhalts-Gate** (war: Level-Gate): Publikation wenn sich der gerundete Text ändert, plus 30-Min-Heartbeat. Level-Changes ohne Textänderung lösen keinen neuen Publish aus.
  - `notification/tawes` und `notification/inca` haben jetzt ebenfalls ein **Inhalts-Gate**: Publikation nur wenn sich der Text ändert (war: jeder Zyklus). Dank der Rundungshelfer (`_nkm` 10 km/h, `_nmm` 10 mm/h, `_neta` 5 min) kein Spam durch kleine Messwert-Schwankungen.
  - `alarm/wind_quelle` und `alarm/regen_quelle` bleiben unverändert: werden jeden Zyklus publiziert (Diagnose-Topics).
- **Log-Ausgaben angepasst**: `[Status]` feuert bei Level-Änderung (nicht Textänderung), `[Notification]` bei Inhaltsänderung.

---

## [0.9.55] – 2026-07-01

### Behoben
- **Lokal-Regen: Alpine Stationen nicht gefiltert**: `regen_lokal` konnte durch Stationen ausgelöst werden die über der konfigurierten Seehöhe liegen (z.B. Feuerkogel 1618 m). Regen auf einem Berggipfel ist nicht „lokaler Regen" im Tal. Fix: Alpine Stationen (> `MAX_UPSTREAM_HOEHE_M`) aus der Lokal-Regen-Berechnung ausgeschlossen.
- **ETA-Extrapolation: Guard inkonsistent**: `_linreg_slope()` braucht mind. 2 Punkte, aber die ETA-Extrapolation prüfte auf `>= 3` → ETA-Trend mit exakt 2 Punkten wurde nie berechnet. Fix: Guard auf `>= 2` angepasst.
- **`notification/alle` konnte leer sein bei aktivem Alarm**: Wenn `alarm/zusammenfassung` leer war (Randfall), wurde `notification/alle` als leerer String publiziert obwohl `alarm/gesamt >= 1`. Fix: Fallback-Text + Warning-Log.
- **Stationsliste UI: Alpine Stationen nicht als solche erkennbar**: Stationen über der Seehöhengrenze (z.B. KOLOMANSBERG 879 m, FEUERKOGEL 1618 m) erschienen in der Stationsliste gleichwertig mit Tal-Stationen – sogar mit ⬆ (Upstream) Markierung – obwohl sie aus Wind-Alarm-Berechnungen ausgeschlossen sind. Fix: Alpine Stationen werden mit ⛰-Symbol und 45% Transparenz dargestellt; erhalten keinen roten Böen-Alarm-Highlight; Legende erklärt die Bedeutung.

---

## [0.9.54] – 2026-07-01

### Neu
- **Alarm-Logging verbessert**: Notification- und Alarm-Texte werden jetzt vollständig im Log sichtbar:
  - `[Status] ...` – bei jeder Änderung der `alarm/zusammenfassung` wenn Alarm aktiv (inkl. ETA, km/h, Quelle). Macht die Alarmhistorie im Log nachvollziehbar.
  - `[Notification] Level X→Y | ...` – vollständiger `notification/alle` Text bei Level-Änderung (war: auf 80 Zeichen abgeschnitten).
  - `[Notification] Heartbeat ...` – stiller 30-Min-Publish als DEBUG sichtbar (kein Rauschen in INFO).
  - `[Status] Alarm aufgehoben` – expliziter Eintrag wenn Alarm von ≥1 auf 0 fällt.

---

## [0.9.53] – 2026-07-01

### Behoben
- **Alpine Stationen in Wind-Kaskade nicht gefiltert**: Die Höhengrenze (Max. Seehöhe Upstream) wurde beim Konsens-Check korrekt angewendet, aber nicht beim Wind-Kaskade-Check. Stationen über der konfigurierten Seehöhe (z.B. Kolomansberg 879 m bei 600 m Limit) konnten die Kaskaden-Vorwarnung fälschlicherweise auslösen. Fix: gleicher `TAWES_MAX_UPSTREAM_HOEHE`-Filter wie beim Konsens.
- **Notification-Text Kaskade** (Singular→Plural): Text in `_w_quelle()` für `TAWES_KASKADE` jetzt „Vorwarnung – Böenanstieg an mind. 2 Upstream-Stationen erkannt" (war: „an Upstream-Station").
- **Settings-Hinweis** aktualisiert: Seehöhen-Slider erklärt jetzt explizit, dass die Grenze auch für Wind-Kaskade gilt (nicht nur Wind-Konsens).

---

## [0.9.52] – 2026-07-01

### Behoben
- **Wind-Kaskade löste bei Einzelstation aus**: Eine einzige Upstream-Station mit Böenanstieg reichte für `wind_kaskade=1` und damit Alarm-Level 1 aus – eine einzelne Station kann ein lokales Phänomen oder Messartefakt sein. Fix: Kaskade-Trigger erfordert jetzt mindestens 2 Upstream-Stationen mit zunehmenden Böen (≥15% Anstieg, ≥ Kaskade-Schwelle). Bei nur 1 qualifizierter Station wird ein Debug-Log geschrieben, aber kein Alarm ausgelöst.

---

## [0.9.51] – 2026-07-01

### Behoben
- **Falsche Quellenangabe bei Wind-Kaskade**: `_w_quelle()` prüfte `'TAWES' in wq_str` → trifft auch auf `'TAWES_KASKADE'` zu → Notification/alle zeigte "Wetterstationen in der Umgebung **bestätigt**" obwohl die Wind-Kaskade eine Einzel-Station-Vorwarnung ohne Konsens ist. Fix: `TAWES_KASKADE` vor `TAWES` prüfen → Text jetzt "Vorwarnung – Böenanstieg an Upstream-Station erkannt".
- **ETA fehlte in notification/alle bei Kaskade**: Die wichtigste Information ("Ankunft in ~46 Min") erschien nur in `notification/tawes`, nicht im Echtzeit-Alarm. Fix: Bei `TAWES_KASKADE` wird `wind_kaskade_eta_min` aus dem TAWES-State in die `zusammenfassung` eingebaut.

---

## [0.9.50] – 2026-07-01

### Behoben
- **Watchdog löschte `state.json`** (kritisch): Der Cron-Watchdog (`*/5 * * * *`) löschte bei einem Daemon-Absturz die `state.json` mit – damit wurde `_prev_alarm_gesamt` beim Neustart gelöscht und der v0.9.49-Fix zur Notification-Spam-Verhinderung unwirksam. Fix: `state.json` wird im Watchdog nicht mehr gelöscht (nur noch `daemon.pid`).
- **Watchdog Race Condition mit 03:00-Restart**: Falls der Watchdog (xx:05) kurz nach dem täglichen Neustart (03:00) feuerte, konnte er einen soeben gestarteten Daemon als "abgestürzt" erkennen und einen Doppelstart auslösen. Fix: Watchdog wartet 15 Sekunden nach PID-Erkennung und prüft via `pgrep` ob der Prozess wirklich noch fehlt, bevor er neustartet.
- **Hard-Reset-Cooldown fehlte**: Bei dauerhafter Broker-Nichterreichbarkeit (>5 Min) wurde `mqtt_connect()` bei jedem Loop-Zyklus aufgerufen – potentielle Socket-Akkumulation. Fix: `_last_hard_reset`-Cooldown von 5 Minuten zwischen Hard-Resets.
- **`save_state()` schluckte Fehler stumm**: Exceptions beim JSON-Schreiben (z.B. NaN-Werte durch `allow_nan=False`) wurden mit `except: pass` unterdrückt – State-Verlust ohne jede Log-Ausgabe. Fix: `log.warning()` bei Fehler.
- **LAT/LON-Crash beim Daemon-Start**: `float()` auf ungültige Koordinaten aus der Config warf `ValueError` ohne try/except – Daemon crashte mit unkontrolliertem Traceback. Fix: try/except mit `log.critical()` + `sys.exit(1)`.
- **Session-Log wuchs unbegrenzt**: Langzeit-Betrieb (Wochen ohne Restart) ließ die Log-Session-Datei auf hunderte MB wachsen – Hauptgrund für den täglichen 03:00-Restart. Fix: `RotatingFileHandler` (max 10 MB, 3 Backups) statt `FileHandler`.
- **CSRF-Schutz fehlte in Einstellungen**: Das Settings-Formular validierte keinen CSRF-Token. Fix: Token-Generierung war bereits in `common.php` vorhanden – nun auch als Hidden-Input im Formular und Validierung beim POST-Handler.
- **Koordinaten-Bereichsprüfung fehlte**: Settings-Formular akzeptierte beliebige Zahlenwerte für LAT/LON (z.B. 9999). Fix: Prüfung ob LAT ∈ [-90, 90] und LON ∈ [-180, 180].
- **Stop-Button ohne Bestätigung**: Direkter `<a href>`-Link für Stop konnte versehentlich angeklickt werden. Fix: `<button>` mit `confirm()`-Dialog und AJAX-Call statt Seitennavigation.
- **Geocoding-Timeout fehlte**: Nominatim-API-Call in `ajax.php` (action=geocode) hatte keinen HTTP-Timeout – konnte PHP-Request bis zu 30s blockieren. Fix: `timeout=10` ergänzt.

---

## [0.9.49] – 2026-07-01

### Behoben
- **Notification-Spam trotz Level-Gate**: `_prev_alarm_gesamt` wurde bei jedem Daemon-Neustart auf -1 zurückgesetzt. Wenn der RC=7-Self-Healing-Mechanismus den Daemon neu startete (sys.exit → Watchdog), wurde beim ersten Zyklus immer ein "Level-Wechsel" erkannt (z.B. -1→1), obwohl sich der Alarm-Level gar nicht geändert hatte. Fix: Auf Startup wird `alarm.gesamt` aus der letzten `state.json` gelesen und als Startwert für `_prev_alarm_gesamt` gesetzt.
- **RC=7-Startup-Race verbessert**: Nach SIGTERM auf alte Instanz wird jetzt 5s statt 4s gewartet; nach SIGKILL 3s statt 2s. Zusätzlich: wenn keine eigene Prozess-Instanz gefunden wurde (Daemon bereits via `daemon.sh stop` gestoppt), folgt eine 2s-Pause bevor MQTT-Connect, damit der Broker die alte Session freigeben kann.

---

## [0.9.48] – 2026-06-30

### Behoben
- **ETA-Extrapolation komplett nicht-funktional** (`_linreg_slope`): Guard war `n < 4` statt `n < 2` – mit weniger als 4 Punkten wurde immer Steigung 0 zurückgegeben. Folge: Trend-ETA und Beschleunigungserkennung (`stark_zunehmend`) feuerten nie. Fix: Minimum auf 2 Punkte reduziert.
- **INCA Partial-Failure brach alle API-Calls ab**: Eine Exception in einem der 4 parallelen INCA-Calls (ff/fx/rr/pt) beendete den ganzen `as_completed`-Loop via `break`. Fix: pro-Future inner try/except – ein fehlgeschlagener Call lässt die anderen 3 laufen.
- **Regen-Upstream-Konsens zu früh gesetzt**: `reg_up = 1` wurde sofort bei der ersten Upstream-Station mit Regen gesetzt, vor dem Konsens-Check. Folge: eine einzelne Station konnte INCA+TAWES Kombination freischalten → Level 2-3 ohne echten Konsens. Fix: `reg_up = 1` erst nach `len(r_start) >= _regen_min_konsens`.
- **Plugin-Version im Header immer "?"**: `common.php` suchte `plugin.cfg` im Config-Verzeichnis statt im Plugin-Root. Fix: primärer Pfad `$lbpplugindir/plugin.cfg` mit Fallback.
- **Cron-Zeit falsch**: `postroot.sh` schrieb `2 3 * * *` (03:02 Uhr) statt `0 3 * * *` (03:00 Uhr) für den täglichen Neustart.
- **Daemon-Fallback als Root**: `postroot.sh` startete den Daemon als Root wenn `runuser` und `su` fehlschlugen – Sicherheitsproblem. Fix: Fallback entfernt, Warnung ausgegeben.
- **`apt-get` in `postinstall.sh` ohne Root-Rechte**: `apt-get install python3-paho-mqtt` schlug als loxberry-User immer fehl. Fix: nur noch `pip3 install` (benötigt kein Root).
- **UI zeigte `wind_kaskade_speed_kmh`, `wind_kaskade_eta_min`, `front_speed_kmh` nicht an**: Diese Felder waren in state.json vorhanden aber wurden in `app_status.php` nicht gerendert. Fix: Einträge ergänzt.
- **`notification/entwarnung` existiert nicht**: War in README und Help als MQTT-Topic dokumentiert, wird vom Daemon aber nicht publiziert. Entwarnung läuft über `notification/alle` + `alarm/entwarnung`. Korrigiert.
- **~10 MQTT Topics in README und Help fehlten**: `status/last_seen`, `status/api_fehler`, `status/api_ok`, `status/mqtt_reconnects`, `zamg/letzter_abruf`, `inca/letzter_abruf`, `tawes/upstream_zu_wenig`, `tawes/regen_konfidenz`, `tawes/front_speed_kmh`, `tawes/stationen_anzahl`, `tawes/api_ok` ergänzt.

---

## [0.9.47] – 2026-06-30

### Geändert
- **Notification-Gate auf Alarm-Level-Basis**: `notification/alle` wird nur noch publiziert wenn sich das Alarm-Level ändert (0→1, 1→2, 2→3 oder zurück). Detail-Änderungen innerhalb desselben Levels (aktuelle Windgeschwindigkeit, ETA-Minuten, Sub-Alarm-Text) lösen keine neue Push-Meldung mehr aus. Der 30-Minuten-Heartbeat bleibt erhalten (MQTT-Reconnect-Robustheit). Folge: statt dutzender Meldungen pro Unwetterereignis erscheint die Zusammenfassung nur bei echten Lage-Eskalationen oder -Entschärfungen.

---

## [0.9.46] – 2026-06-29

### Geändert
- **Notification-Rundung verschärft**: Wind auf 10 km/h (statt 5), Regen auf 10 mm/h (statt 1). Damit ändert sich ein Benachrichtigungstext nur noch bei wirklich relevanten Lageänderungen – nicht bei Messrauschen von ±1–2 Einheiten. ETA bleibt auf 5 Minuten.

---

## [0.9.45] – 2026-06-29

### Behoben
- **Notification-Spam durch Messpräzision**: Kleine Schwankungen (41 → 42 km/h, 8.4 → 8.5 mm/h, ETA 47 → 48 min) änderten den Meldungstext jedes Zyklus → neue Push-Nachricht. Fix: Notification-Texte runden Werte auf gröbere Auflösung (Wind auf 5 km/h, Regen auf 1 mm/h, ETA auf 5 Minuten). Alarm-Berechnungen bleiben unverändert – nur die Anzeige ist geglättet.

---

## [0.9.44] – 2026-06-29

### Hinzugefügt
- **Konfigurierbare Wind-Kaskade Schwelle** (`WIND_KASKADE_SCHWELLE_PCT`): Neuer Slider in Einstellungen → TAWES 360°. Bestimmt ab welchem Prozentsatz der Böen-Alarmschwelle die Kaskaden-Vorwarnung anspringt. Default 70 % (= 42 km/h bei 60 km/h Böen-Schwelle), einstellbar von 30–100 %. Daemon-Log zeigt den aktiven Wert beim Start.
- **Default-Config** (`unwetter4lox.cfg.default`) um `WIND_KASKADE_SCHWELLE_PCT=70` ergänzt

### Aktualisiert
- README: Einstellungstabelle um Wind-Kaskade Schwelle ergänzt, alarm/wind-Tabelle präzisiert
- Hilfe-Tab: Wind-Kaskade FAQ erklärt jetzt die Einstellungsmöglichkeit

---

## [0.9.43] – 2026-06-29

### Behoben
- **Konfidenz-Score ignorierte Gewitter/Hagel/Schnee**: `alarm/konfidenz` war 0 bei reinen Gewitter- oder Hagelalarmen. Jetzt werden alle Alarm-Typen in den Score einbezogen (Gewitter/Hagel = 40 Pkt bei aktiver ZAMG-Warnung, 20 Pkt sonst).
- **Wind-Kaskade vollständig implementiert**: Feature war referenziert aber nie berechnet. Erkennt jetzt zunehmende Böen an Upstream-Stationen (≥15% Anstieg, ≥40% Alarmschwelle) und setzt `tawes/wind_kaskade=1` mit geschätzter ETA als Vorwarnung.
- **Drucktendenz (`tawes/druck_trend`)**: War in UI angezeigt und per MQTT publiziert, aber immer 0. Wird jetzt aus dem TAWES-Puffer berechnet (Luftdruck-Differenz über ~20 Minuten). Fallende Tendenz < -0,5 hPa/20min im Log markiert.
- **Fehlende MQTT-Topics publiziert**: `tawes/regen_eta_min`, `tawes/wind_kaskade_speed_kmh`, `tawes/front_speed_kmh` – vorher immer 0, jetzt mit echten Werten.
- **ETA-Trend-Schwelle gelockert**: Schwelle von -1,5 auf -0,5 gesenkt – die INCA-ETA-Korrektur wird nun häufiger und sinnvoller aktiviert.
- **INCA Fallback-Wind-Schwelle**: Hinweis "Böen bis X km/h möglich" nur noch ab 50% der konfigurierten Alarmschwelle (vorher fester Wert 20 km/h, unabhängig von Konfiguration).
- **Gewitter-Notifikationstext**: "Blitze in der Umgebung messbar" (war nie wahr, da Gewitter-Signal nicht berechnet) durch korrekten Radar-Text ersetzt.

### Aktualisiert
- README: Konfidenz-Tabelle, TAWES-MQTT-Tabelle (wind_kaskade, regen_eta_min, druck_trend, gewitter_signal), Beschreibungen präzisiert
- Hilfe-Tab: Konfidenz-Erklärung ergänzt, Wind-Kaskade detaillierter erklärt, gewitter_signal als "geplant" markiert

---

## [0.9.42] – 2026-06-29

### Behoben
- **Notification/alle Spam**: Identische MQTT-Nachrichten wurden bei jedem Abruf-Zyklus erneut gepubliziert. Jetzt Spam-Gate: publish nur bei geändertem Inhalt oder nach 30-Minuten-Heartbeat.
- **TAWES Wind-Konsens zu permissiv**: `round()` (Banker's Rounding) konnte Schwelle unterschreiten. Auf `math.ceil()` umgestellt.
- **TAWES Wind-Benachrichtigung irreführend**: Windmeldungen bei harmlosen 21 km/h vermieden; Schwelle auf 75% der Alarmschwelle angehoben.

### Hinzugefügt
- UI-Warnung bei weniger als 3 Upstream-Stationen ohne alpine Ausreißer

---

## [0.9.41] – 2026-06-29

### Behoben
- GeoSphere-Karte öffnet sich nicht bei reiner Tageswarnung: Variable `$notif_tages` war innerhalb des Karten-Divs deklariert, Collapse-Bedingung aber davor → Karte blieb immer zugeklappt

---

## [0.9.40] – 2026-06-29

### Hinzugefügt
- Tagesvorschau in UI: `notification_tageswarnung` wird im GeoSphere-Kachel und in der Meldungen-Kachel angezeigt
- Hilfe-Tab: Vergleichstabelle "Tageswarnung vs. Echtzeit-Alarm"
- README: Abschnitt zu Tageswarnung, `notification/tageswarnung` Beispiel, FAQ

---

## [0.9.0] – 2026-06-17 – Erstes öffentliches Release

### Hinzugefügt
- **TAWES 360° Stationsnetz**: Automatische Erkennung von Upstream-Stationen basierend auf der vorherrschenden Windrichtung. Böen- und Regenwarnungen aus ~360° des lokalen Wetternetzes.
- **Lokal-Regen-Erkennung**: Stationen bis 25 km (Alarm) bzw. 40 km (Anzeige) überwacht für Echtzeit-Regendetection.
- **MQTT-Robustheit**: Watchdog erkennt tote Verbindungen und erzwingt Reconnect. LWT (Last Will) wird sofort nach Reconnect überschrieben. Detailliertes Logging bei Trennung inkl. RC-Code.
- **Automatischer Neustart**: Täglicher Daemon-Restart um 03:00 Uhr und automatischer Start nach LoxBerry-Neustart via `/etc/cron.d/`.
- **Alarm-Level-Schema**: 0 = Ruhig, 1 = Vorsicht, 2 = Warnung, 3 = Extrem – aus ZAMG, INCA und TAWES aggregiert.
- **Notification-Topics**: `notification/inca`, `notification/tawes`, `notification/alle`, `notification/geosphere` für Push-Benachrichtigungen in Loxone.
- **Wind-Kaskaden-Erkennung**: Zeitliche Abfolge von Böen in Windrichtung → ETA-Berechnung.
- **Mehrsprachigkeit**: Deutsch und Englisch (automatisch via LoxBerry-Spracheinstellung).

### Technisches
- GeoSphere Austria API (ZAMG-Warnungen, INCA Nowcast, TAWES Stationsdaten)
- MQTT mit LWT, retained Messages, konfigurierbarem Topic-Prefix
- LoxBerry-Standard-Logging mit Log-Viewer-Integration
- Konfigurierbar über LoxBerry-Plugin-UI

---

## Frühere Versionen (interne Entwicklungshistorie)

### Behoben (2026-06-13)
- Kompatibilität mit älteren Python-Versionen: `datetime.fromisoformat` entfernt (erst ab Python 3.7 verfügbar).
- Fehlerdiagnose: Crash-Logging in `crash.log` bei fatalen Fehlern.
- Historische Daten-Initialisierung: TAWES-Daten der letzten 60 Minuten werden beim Start geladen.
- MQTT LWT (Last Will and Testament) implementiert.

---

## [0.4.33] – 2026-06-13

### Behoben
- **Kompatibilität mit älteren Python-Versionen**: `datetime.fromisoformat` entfernt, da dies erst ab Python 3.7 verfügbar ist und auf älteren LoxBerry-Systemen zum Absturz führte.
- **Fehlerdiagnose**: Der Daemon schreibt nun bei fatalen Fehlern einen Traceback in `log/plugins/unwetter4lox/crash.log` und ins reguläre Plugin-Log.
- **Robustheit**: Die Initialisierungs-Logik und das Publizieren der Daten wurden weiter vereinfacht, um "lautlose" Abstürze zu verhindern.

---

## [0.4.32] – 2026-06-13

### Hinzugefügt
- **Historische Daten-Initialisierung**: Beim Start des Daemons werden nun automatisch die TAWES-Daten der letzten 60 Minuten abgerufen. Dies stellt sicher, dass der Puffer sofort gefüllt ist und die Stationsliste in der UI nicht mehr leer ("-") erscheint.
- **Start-Feedback**: Der Status wird beim Start explizit auf "Initialisierung..." gesetzt, um sofortiges Feedback in der UI zu geben, während die Daten geladen werden.

### Behoben
- **Leere Stationslisten nach Update**: Das Problem, dass nach einem Neustart/Update erst nach 10-20 Minuten Daten angezeigt wurden, wurde durch den Initialisierungs-Abruf behoben.

---

## [0.4.31] – 2026-06-13

### Hinzugefügt
- **Heartbeat-Monitoring**: Neues MQTT-Topic `status/last_seen` (Epoch) zur Überwachung der Loop-Aktivität. Erlaubt Loxone oder der UI zu erkennen, ob der Datenabruf hinkt.
- **MQTT LWT (Last Will)**: Der MQTT-Status wird nun automatisch auf „Offline (LWT)“ gesetzt, falls der Daemon abstürzt oder die Verbindung verliert.

### Behoben
- **Erkennung von hängendem Daemon**: Die UI zeigt nun eine auffällige Warnung (Rot), wenn die Daten älter als zwei Abrufintervalle sind – selbst wenn der Daemon-Prozess noch läuft.
- **Robustes TAWES-Parsing**: Fehlerbehandlung bei der Verarbeitung von Stationsdaten verbessert (Schutz gegen `null`, `NaN` oder ungültige Datentypen von der API).
- **Speichereffizienz**: Verhindert das Starten multipler MQTT-Hintergrundthreads bei Verbindungsneuaufbau.
- **Daemon-Status Fix**: Das Status-Badge in der UI bleibt nun zuverlässig rot, wenn der Prozess nicht läuft, auch wenn der letzte gespeicherte Status „OK“ war.

---

## [0.4.30] – 2026-06-11

### Behoben
- **TAWES Stations-Tabelle zeigt oft `–` für Wind/Böen**: Das `tawes-v1-10min` API liefert viele Stationen als `null` wenn sie im aktuellen 10min-Fenster noch keine Messung eingespielt haben. Fix: Buffer-Fallback in `_disp_val()` — wenn aktuelle API-Daten `null`, wird der letzte gültige Wert aus den letzten 3 Buffer-Einträgen (≤30min) verwendet. Alarm-Logik bleibt auf aktuellen Rohwerten (kein Buffer-Fallback dort, kein False-Alarm durch veralteten Wind).
- **Atomarer `save_state()`**: State wurde mit `open('w')` direkt in `state.json` geschrieben → wenn PHP die Datei genau in diesem Moment las, las es eine leere/halbfertige Datei. Fix: Write in `state.json.tmp`, dann `os.replace()` (atomar auf POSIX).
- **NaN-Guard in `_v()`**: GeoSphere API könnte `"NaN"` als Sentinel-Wert liefern. `float("NaN")` = `nan` → `json.dump()` mit `allow_nan=False` würde fehlschlagen → state.json nicht gespeichert. Fix: NaN/Inf wird in `_v()` abgefangen und als `None` behandelt.
- **Wind-Kaskade ignorierte alpine Ausschluss-Logik**: FEUERKOGEL (1618m) und andere alpine Stationen (> 800m) wurden zwar aus dem Alarm-Konsens ausgeschlossen, aber weiterhin in der Wind-Kaskade verwendet. Dadurch erschienen alpine Stationsnamen in der Kaskaden-Notification und beeinflussten die ETA-Berechnung. Fix: `upstream_tal_kaskade` filtert alpine Stationen aus der Kaskade – konsistent mit der Alarm-Konsens-Logik.
- **Daemon startet nach Plugin-Installation nicht automatisch**: `postinstall.sh` (loxberry user) wartete nur 1s auf die sudoers-Datei (zu kurz). Fix: `postroot.sh` (root) startet den Daemon jetzt direkt via `runuser`/`su` ohne sudo; `postinstall.sh` dient als Fallback mit `sleep 3`.
- **UI aktualisiert sich nach Daemon-Start zu langsam**: Erste Polling-Prüfung nach 10s zu spät für schnellen Daemon-Start. Fix: erste Prüfung jetzt nach 5s.

---

## [0.4.29] – 2026-06-11

### Behoben
- **Notifications wurden nach Daemon-Restart nicht gelöscht**: Im Clearing-Pfad (kein Alarm) verhinderte die Dedup-Logik (`'' != '' → False`) das Publizieren von leeren Strings nach einem Neustart. Alte retained Messages im MQTT-Broker blieben sichtbar. Fix: Beim Clearing (`alarm/gesamt == 0`) werden alle drei Notification-Topics immer publiziert, ohne Dedup.
- **`regen_lokal`-Alarm ohne TAWES Notification-Text**: Wenn `alarm/regen` nur durch lokalen Regen (`regen_lokal_mm ≥ REGEN_ALARM`) ausgelöst wurde, hatte `notification/tawes` keinen Text → `notification/alle` fiel auf INCA „✅ kein Alarm"-Fallback zurück, obwohl ein Alarm aktiv war. Fix: `regen_lokal` generiert jetzt einen eigenen Notification-Text (z.B. `🌧️ Lokal-Regen: VÖCKLABRUCK (12km) 8.4mm/h`).
- **`regen_upstream` ohne ETA/Konfidenz ohne Notification-Text**: Bei Konfidenz < 50% gab es keine TAWES-Notification. Fix: auch bei niedriger Konfidenz wird `🌧️ Regen bei Station (km) aus Richtung | Ankunft unbekannt` publiziert.

### Geändert
- **TAWES Stationsanzeige: Regen in mm/h**: Stationswerte wurden bisher in mm/10min (API-Rohwert) angezeigt. Jetzt ×6 auf mm/h umgerechnet – einheitlich mit allen anderen Regen-Werten im Plugin. Farbgebung: blau = Regen vorhanden, rot = ≥ konfigurierter REGEN_ALARM Schwelle.

---

## [0.4.28] – 2026-06-11

### Behoben
- **`regen_lokal` Alarm-Radius reduziert (40 → 25 km)**: Getrennte Radien eingeführt: 40 km für Anzeige/Info-Log, 25 km für `regen_lokal_mm` das in `alarm/regen` einfließt. Stationen 25–40 km entfernt (z.B. GALLSPACH 28 km nordwärts bei lokaler Gewitterzelle) lösen keinen `alarm/regen` mehr aus, sind aber weiterhin in der Stations-Anzeige sichtbar. Neues Log: `TAWES Lokal-Regen: Regen nur außerhalb 25km (kein alarm/regen-Beitrag)`.
- **`notification/alle` zeigte `✅ kein Alarm`** obwohl `alarm/gesamt ≥ 1`: Wenn INCA keinen eigenen Alarm hatte (nur TAWES/ZAMG-Alarm aktiv), stand der INCA-Fallback-Text in der kombinierten Notification. Fix: `n_alle` enthält INCA-Text nur wenn INCA echte Alarm-Inhalte hat (nicht nur den Status-Fallback).

### Hinzugefügt
- **`alarm/regen_quelle` MQTT Topic**: Analog zu `alarm/wind_quelle` zeigt es die Alarm-Quelle: `ZAMG`, `INCA (0.5mm/h)`, `TAWES_UPSTREAM (12mm/h)`, `TAWES_LOKAL (GALLSPACH 25km 31.8mm/h)` oder `–`. Macht sofort klar warum `alarm/regen > 0` auslöst.
- **`tawes/regen_lokal_station`**: Name, Distanz und mm/h der Alarm-auslösenden lokalen Station (≤ 25km). Leer wenn keine Station im Alarmradius Regen meldet.

---

## [0.4.27] – 2026-06-11

### Behoben
- **`regen_upstream` Stale-Alarm** (Buffer zu lang): `regen_upstream=1` blieb bis zu 2 Stunden aktiv, da der gesamte 12-Einträge-Buffer (2h) auf Regen geprüft wurde. Fix: nur noch letzte 3 Einträge (30min) → `regen_upstream` zeigt nur aktiven oder sehr frischen Regen upstream.
- **`wind_kaskade` Stale-Alarm** (Buffer zu lang): Eine Böe von vor 90min + aktuelle Einzelstation konnten fälschlich als "Kaskade" erkannt werden (weit entfernte Station vor Stunden + nahe Station jetzt → `kaskade_ok=True`). Fix: Wind-Kaskade prüft nur letzte 6 Einträge (60min) → eine echte Sturm-Kaskade muss innerhalb 60min stattfinden.

### Hinzugefügt
- **`alarm/wind_quelle` MQTT Topic**: Zeigt exakt welche Quelle den Wind-Alarm ausgelöst hat: `ZAMG`, `INCA (52.3km/h)`, `TAWES_STURM (65km/h)`, `TAWES_KASKADE` oder `–`. Damit sofort sichtbar warum `alarm/wind > 0` ohne Log lesen zu müssen.

---

## [0.4.26] – 2026-06-11

### Behoben (kritisch)
- **`build_alarm()` ignorierte `sturm_upstream`-Konsens**: `wind_upstream_kmh` (Max-FFX einer einzigen Upstream-Station) konnte direkt `alarm/wind` auslösen, ohne dass der Konsens-Check griff. Fix: `alarm/wind` via TAWES nur wenn `sturm_upstream == 1`. Dies war der Grund warum einzelne Stationen mit hohen Böen sofort Alarm auslösten.
- **Konsens-Minimum 1 → 2 Stationen**: `max(1, round(N×30%))` ergab für N≤4 immer 1 — Konsens war effektiv deaktiviert. Neu: `max(2, round(N×30%))` + explizite Prüfung `len(ffx_vals) >= 2`. Eine einzige Upstream-Station kann nie mehr Wind-Alarm auslösen.

### Hinzugefügt
- **Robuste API-Fehlerklassifikation** in `fetch_json()`: unterscheidet HTTP-Statusfehler, Netzwerk-/Timeout-Fehler und JSON-Parse-Fehler. Loggt URL-Snippet für schnelle Diagnose.
- **INCA Partial-Fehler**: Einzelne Parameter (ff/fx/rr/pt) werden übersprungen statt das ganze Ergebnis zu verwerfen. Nur wenn alle 4 fehlschlagen → `None`. Warnung bei Teilausfall.
- **TAWES `_api_ok` Flag**: `correlate_tawes()` erkennt leere Antwort (API-Fehler) und gibt `{'_api_ok': False}` zurück. `run()` behält dann den letzten gültigen Datensatz und setzt `_tawes_last_fetch` zurück sodass Retry in 90s statt 480s erfolgt.
- **TAWES Buffer-Cleanup**: Nach erfolgreichem Abruf werden Stationen die nicht mehr im Umkreis liegen aus `TAWES_BUFFER` entfernt (Windrichtung/Radius geändert → kein Stale-State).
- **Datenquellen-Status Topics**: `status/zamg_ok`, `status/inca_ok`, `status/tawes_ok` (0/1) für Monitoring in Loxone/UI.
- **TAWES `tawes/api_ok`** Topic (0/1) — zeigt ob letzter TAWES-Abruf Daten lieferte.
- **Wind-Kaskaden-Erkennung** (`tawes/wind_kaskade`, `tawes/wind_kaskade_eta_min`, `tawes/wind_kaskade_speed_kmh`): Erkennt wenn Upstream-Stationen in zeitlicher Abfolge (weiter entfernt → näher) Böen ≥ BOEN_ALARM melden — Indikator dass ein Sturm gerade in Windrichtung auf den User zuzieht. Berechnet ETA analog zur Regen-Front. Gibt Vorwarnung (`alarm/wind = 1`) auch wenn Konsens noch nicht erreicht, liefert Notification `💨 Sturmfront naht aus NW | ETA ~10min`.
- Fehler-Zähler `_tawes_fehler_count` für konsekutive TAWES-Fehler im Log.

---

## [0.4.25] – 2026-06-11

### Hinzugefügt
- **TAWES Stations-Seehöhe**: Metadaten-Abruf speichert jetzt die Höhe (`alt`) jeder Station. Upstream-Log zeigt Höhe: `Feuerkogel (70km, 1618m, FFX=85km/h)`.
- **Alpine Upstream-Ausschluss** (`MAX_UPSTREAM_HOEHE_M`, Standard: 1200m): Upstream-Stationen über dieser Seehöhe werden aus dem Wind-Alarm-Konsens ausgeschlossen. Verhindert False-Alarms durch natürlich höhere Bergwind-Werte (z.B. Feuerkogel 1618m, Schafberg 1783m). Konfigurierbar per Schieberegler in den Einstellungen. Neues MQTT Topic: `tawes/alpine_upstream` (Anzahl ausgeschlossener alpiner Stationen).
- **Lokal-Regen-Erkennung** (`tawes/regen_lokal`, `tawes/regen_lokal_mm`): Prüft alle Stationen innerhalb 40km auf aktuellen Regen – unabhängig von der Windrichtung. Erkennt "es regnet JETZT hier" auch wenn die regnenden Stationen nicht upstream liegen. `regen_lokal_mm` (mm/h) fließt in den `alarm/regen`-Level ein.
- Log-Meldung für Lokal-Regen zeigt welche Stationen Regen melden und mit welcher Intensität.

### Geändert
- `TAWES Wind: X/Y Stationen`-Log zeigt jetzt "Tal-Stationen" vs. "alpine Stationen" klar getrennt.

---

## [0.4.24] – 2026-06-11

### Hinzugefügt
- **TAWES Konsens-Schwelle** (`MIN_ALARM_PROZENT`, Standard: 30%): TAWES Wind- und Regen-Alarm wird nur ausgelöst wenn mindestens N% der Upstream-Stationen MIT Daten den Schwellwert überschreiten. Verhindert False-Positives durch einzelne Ausreißer-Stationen (z.B. eine Station mit hohen Böen während alle anderen ruhig sind).
- **TAWES Max-Stationen** (`MAX_STATIONS`, Standard: 25): konfigurierbare Obergrenze für API-Abfragen (war bisher hardcoded 25). Mehr Stationen = genauerer Konsens, mehr Netzlast.
- Beide Parameter in Einstellungen (Settings-UI) konfigurierbar mit Schieberegler.
- Log-Meldung wenn Konsens-Schwelle nicht erreicht: `TAWES Wind: X/Y Stationen >= Z km/h (Minimum: N = 30%) → kein Alarm`

---

## [0.4.23] – 2026-06-10

### Behoben
- `notification/inca`, `notification/tawes`, `notification/alle` wurden trotz inaktivem Alarm im MQTT-Broker retained gehalten. Ursache: `publish()` nutzt `retain=True`, d.h. der Broker liefert den letzten Wert auch ohne erneute Publikation aus. Fix: bei `alarm/gesamt == 0` wird aktiv ein leerer String publiziert (löscht die retained Message). Gilt auch beim ersten Zyklus nach Daemon-Neustart wenn noch alte retained Werte im Broker liegen.

---

## [0.4.22] – 2026-06-10

### Geändert
- **Notification-Gate:** `notification/inca`, `notification/tawes` und `notification/alle` werden nur noch publiziert wenn `alarm/gesamt >= 1`. Verhindert Push-Nachrichten bei informativem Dauerregen ohne Alarm-Level.
- `notification/geosphere` bleibt unverändert – offizielle ZAMG-Warnungen werden immer publiziert.

### Hinzugefügt
- Neues MQTT-Topic `alarm/entwarnung` (0/1): Wird einmalig auf `1` gesetzt wenn `alarm/gesamt` von ≥1 auf 0 fällt (Entwarnung), danach wieder `0`. Erlaubt Loxone auf den Entwarnung-Event direkt zu reagieren.
- Bei Entwarnung: `notification/alle` sendet einmalig "✅ Entwarnung – alle Wetterwarnungen aufgehoben."

---

## [0.4.21] – 2026-06-09

### Behoben
- `_canon_sid()`: Compound-IDs mit kurzem Suffix nach Bindestrich (z.B. `"ST.11035-01"`) gaben fälschlicherweise `"1"` statt `"11035"` zurück (letzter statt längster Ziffernblock). Jetzt wird die längste Zifferngruppe verwendet.
- `_canon_sid()`: Float-Strings wie `"11035.0"` wurden nicht korrekt behandelt (fehlende `int(float(s))` Konvertierung).
- TAWES ID-Format-Log von DEBUG auf INFO hochgestuft: zeigt jetzt im normalen Log welche raw IDs die API zurückgibt und wie sie kanonisiert werden – erleichtert Diagnose von ID-Mismatches erheblich.
- TAWES Match-Warnung zeigt jetzt konkret welche Station-IDs kein Match haben.

## [0.4.20] – 2026-06-09

### Behoben
- TAWES Stations-Cache wird jetzt beim Daemon-Start automatisch gelöscht (`run()` löscht `tawes_stations.json` direkt beim Start). Verhindert zuverlässig veraltete oder fehlende Stationsdaten nach jedem Plugin-Update, Neuinstallation oder manuellem Neustart – ohne Race-Condition und ohne Abhängigkeit von `postinstall.sh`-Timing.
- `_tawes_startup_fresh_done` Flag entfernt (war unzuverlässig, da Race-Conditions möglich blieben).

---

## [0.4.19] – 2026-06-09

### Geändert
- **Alarm-Level nach Schwellwert-Vielfachem** (Breaking Change – konsistentere Logik):
  - `alarm/regen`: INCA `rr_jetzt` und TAWES `upstream_mm` lösen jetzt Level 1/2/3 aus bei 1×/2×/3× `REGEN_ALARM` (statt bisher: max Level 2 bei Schwelle, mit ETA-Abhängigkeit)
  - `alarm/wind`: INCA `fx_max_60min` und TAWES `upstream_kmh` lösen Level 1/2/3 aus bei 1×/2×/3× `BOEN_ALARM` (statt bisher: bald_sturm_30→2, bald_sturm_60→1)
  - ZAMG bleibt unverändert: Gelb→1, Orange→2, Rot/Lila→3
  - INCA und TAWES können jetzt Level 3 erreichen (bisher war Max = 2)
- `alarm/zusammenfassung`: neuer Text "🌧 Extremregen" für `alarm/regen=3`

### Verbesserungen
- **Restart/Start-Button** (index.php): Buttons senden jetzt AJAX-Request statt Seiten-Redirect. Zeigt Status "Neustart läuft…" und wartet bis Daemon läuft, dann automatische Seitenaktualisierung (alle 3s polling, max 60s).
- **Stationen neu laden** (settings.php): Löscht TAWES-Cache UND startet Daemon neu – Stationen werden sofort frisch geladen. UI zeigt Wartestatus und lädt Seite nach erfolgreichem Daemon-Start automatisch neu.

---

## [0.4.18] – 2026-06-09

### Behoben
- `alarm/regen` Level 1 feuerte noch immer wenn TAWES `regen_upstream=1` aber `regen_upstream_mm=0`: Der konservative Fallback (`upstream_mm==0 → alarmieren`) war falsch – `upstream_mm=0` bedeutet Regen nur im 2h-Buffer gefunden, letzte 30 min aber trocken. Jetzt: Alarm nur wenn `upstream_mm >= REGEN_ALARM / 3.0` (strikte Bedingung ohne Fallback).

---

## [0.4.17] – 2026-06-09

### Behoben
- TAWES Stationen nach Installation fehlend: Daemon lädt beim ersten Start nach Plugin-Update die Stationsliste jetzt immer frisch von der API (Cache-File wird beim Daemon-Start einmalig ignoriert). Verhindert Race-Condition zwischen postinstall.sh und Daemon-Start.
- `alarm/regen` Level 1 feuerte bei Nieselregen obwohl REGEN_ALARM=30 mm/h gesetzt: TAWES `regen_upstream` löst jetzt nur einen Alarm aus wenn die Upstream-Intensität (`tawes/regen_upstream_mm`) ≥ REGEN_ALARM/3 ist.
- Unit-Bug: TAWES RR war in mm/10min, `regen_upstream_mm` wurde ohne ×6-Faktor mit REGEN_ALARM (mm/h) verglichen (bei hohen Schwellen durch Zufall korrekt, bei 2 mm/h falsch).

### Hinzugefügt
- Neues MQTT-Topic `tawes/regen_upstream_mm` (mm/h): Max. Regenintensität an Upstream-Stationen – für Diagnose und als Alarm-Gate
- UI zeigt Upstream-Regenintensität in der Regenfront-Zeile an (z.B. "Ankunft unbekannt (3.6 mm/h)")

### Dokumentation
- README + help.php: Alarm/regen-Tabelle mit TAWES Intensitäts-Gate (REGEN_ALARM/3) ergänzt
- README + help.php: `tawes/regen_upstream_mm` als neues Topic dokumentiert
- Regen-Alarmschwelle Beschreibung erklärt TAWES-Threshold-Beziehung
- help.php FAQ: Startup-Fresh-Load Verhalten bei TAWES-Stationen erklärt
- Versionsstrings im Daemon korrigiert (waren noch v0.4.5)

---

## [0.4.16] – 2026-06-09

### Behoben
- Notification-Spam: ETA-Werte und Windstärken werden auf 5er-Schritte gerundet bevor Dedup-Vergleich (verhindert Push alle 5 min durch reine Countdown-Änderung)
- `bald_regen`-Notification nur noch wenn REGEN_ALARM ≤ 2.0 mm/h oder `regen_alarm=1` aktiv – verhindert Spam bei hoher Alarmschwelle
- TAWES Wind-Notification zeigt jetzt Stationsname und Distanz: "💨 Sturmböen Rax (78km): 90 km/h" statt nur "90 km/h"

---

## [0.4.15] – 2026-06-08

### Behoben
- `notification/tawes` wurde doppelt publiziert (in `publish_tawes()` ohne Dedup + in `publish_all()` mit Dedup) – Duplikat entfernt
- `notification/tawes` zeigt jetzt "keine aktiven Warnungen" wenn leer (wie geosphere und inca)

### Dokumentation
- README + help.php: alle MQTT Topics vollständig dokumentiert mit Wertebereichen

---

## [0.4.14] – 2026-06-08

### Hinzugefügt
- `inca/pt_bald` und `inca/pt_bald_name`: Niederschlagstyp des nächsten erwarteten Regens (z.B. "Regen" wenn aktuell trocken aber in 8 min Regen kommt)
- UI zeigt "kein Niederschlag → Regen in ~8 min" wenn pt_jetzt=255 aber Regen vorhergesagt

### Behoben
- INCA-UI zeigte "kein Niederschlag" und "Regen in ~8 min" gleichzeitig – war kein Bug, aber verwirrend. Neue UI-Logik erklärt den Zusammenhang.

---

## [0.4.13] – 2026-06-07

### Geändert (Breaking Change – intentional)
- Alarm-Level-Schema komplett vereinheitlicht: **ZAMG Gelb→1, Orange→2, Rot/Lila→3** für alle 5 Kategorien (Gewitter, Wind, Regen, Hagel, Schnee)
- `aktiv`-Flag ändert den Level nicht mehr (war früher teilweise +1)
- INCA und TAWES können auf max. Level 2 anheben (niemals 3)
- Schnee/Glatteis-Berechnung hatte alten Bug der ZAMG-Stufen (0-4) als Alarm-Level interpretierte

### Dokumentation
- help.php + README: vollständige Alarm-Berechnungstabellen je Kategorie mit Level-Prinzip-Erklärung

---

## [0.4.12] – 2026-06-07

### Dokumentation
- help.php: Alarm-Logik, Wind/Regen-Schwellwerte, Quellenübersicht vollständig dokumentiert
- README: Alle Abschnitte auf aktuellen Stand gebracht

---

## [0.4.11] – 2026-06-07

### Behoben
- Miniserver-Koordinaten-Abruf über HTTPS (Loxone 14+ erzwingt HTTPS)
- Alarm-Schwellen: Wind-Level war bei hohem BOEN_ALARM nicht konsistent

---

## [0.1.5] – 2026-06-05

### Behoben
- MQTT rc=5: mqttgateway.json hat verschachtelte Struktur – Credentials sind unter `Main`-Key, nicht auf oberster Ebene
- Credential-Suche durchsucht jetzt alle Sub-Dicts der Config (Main, Gateway, etc.) nicht nur Top-Level
- Debug-Log zeigt jetzt auch Keys aller Sub-Dicts für vollständige Diagnose

## [0.1.4] – 2026-06-05

### Behoben
- MQTT rc=5: Wurzelursache gefunden – LoxBerry speichert JSON-Keys großgeschrieben (`Brokeruser`, `Brokerpass`, `Brokerhost`, `Brokerport`), Code suchte nur lowercase → Credentials wurden nie gelesen
- MQTT Credential-Lookup jetzt case-insensitiv (funktioniert mit Groß- und Kleinschreibung)
- Suchreihenfolge optimiert: Credentials zuerst direkt in der Haupt-Config suchen (LoxBerry Standard), dann in separaten Dateien
- Debug-Log zeigt jetzt die tatsächlich vorhandenen JSON-Keys der Config-Datei für einfachere Fehlerdiagnose

## [0.1.3] – 2026-06-05

### Behoben
- MQTT rc=5: Erweiterte Suche nach LoxBerry MQTT Credentials in allen bekannten Pfaden und Key-Varianten (cred.json, mqttgatewaycred.json, credentials.json; brokeruser/user/username/mqttuser etc.)
- MQTT: Manueller User/Pass-Override in `unwetter4lox.cfg` wirkt jetzt auch bei `USE_LOXBERRY_MQTT=1` – Workaround wenn Auto-Erkennung fehlschlägt
- MQTT: Detailliertes Logging welche Config-Datei gefunden/nicht gefunden wurde + Hinweis wenn keine Credentials gefunden
- Config-Default: Dokumentation für manuellen Credential-Override direkt in der cfg-Datei

## [0.1.2] – 2026-06-05

### Behoben
- MQTT: Race Condition behoben – Daemon wartete nicht auf erfolgreichen TCP-Verbindungsaufbau bevor Topics publiziert wurden (QoS 0 hat Messages verworfen)
- MQTT: `on_connect` Callback mit klarer Fehlerdiagnose (rc-Code + Klartext) hinzugefügt
- MQTT: `on_disconnect` Callback für automatischen Reconnect im Hauptloop
- MQTT: `publish()` prüft nun ob Verbindung aktiv ist (`_mqtt_connected` Event) statt nur ob Client-Objekt existiert
- MQTT: Verbindungs-Timeout nach 8s mit Log-Meldung statt stillem Fehlschlag

## [0.1.1] – 2026-06-05

### Behoben
- MQTT-Verbindung: Umstellung auf das offizielle LoxBerry Python SDK (`loxberry.mqtt`). Dies behebt Probleme mit dem LoxBerry MQTT Gateway unter LoxBerry 3.0 (korrekte Port- und Credential-Erkennung).
- Logging: Umstellung auf `loxberry.log`. Die Log-Sessions werden nun korrekt in der LoxBerry-Datenbank registriert und im Standard-LogViewer farbig angezeigt.
- Bereinigung der Perl-Log-Bridge, um doppelte `<LOGEND>` Tags zu vermeiden.

## [0.1.0] – 2026-06-05

### Neu
- GeoSphere Austria Warn-API Integration (Windwarnungen, Gewitter, Regen, Schnee, Glatteis, Hitze, Kälte, Hagel)
- INCA Nowcast via GeoSphere Dataset API (Böen, Windgeschwindigkeit, Niederschlagstyp, Hagel/Graupel-Alarm)
- MQTT-Veröffentlichung aller Warnwerte über LoxBerry MQTT Gateway oder manuellem Broker
- Automatische Erkennung der LoxBerry MQTT Gateway Konfiguration
- Web-Frontend: Status-Seite mit Daemon-Steuerung, GeoSphere-Warnlage und INCA-Werten
- Web-Frontend: Einstellungsseite (Standort, MQTT, Intervall, Böen-Schwellwert, Notifications)
- Web-Frontend: Log-Viewer mit LoxBerry-kompatiblem Log-Format
- Notification-Texte für Loxone Push (`notification/alle`, `/geosphere`, `/inca`)
- Entwarnung-Topic wenn alle Warnungen aufgehoben werden

### Behoben
- Daemon-Start-Fehler: `LBHOMEDIR` wird nun robust aus `/etc/environment` gelesen (sudo strippt Env-Vars)
- Log-Verzeichnis wird vor Python-Start sichergestellt
- Kein doppeltes Logging mehr (FileHandler statt StreamHandler+Redirect)
- paho-mqtt >= 2.0 Kompatibilität (CallbackAPIVersion)

### Hinzugefügt
- `preinstall.sh` – Python3-Versionscheck vor Installation
- `uninstall/uninstall` – saubere Deinstallation (Daemon stoppen, Sudoers entfernen)
- `create-plugin-zip.sh` – Build-Script für LoxBerry-installierbare ZIP-Datei
