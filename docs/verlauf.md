## 📌 Projekt-Status
- **Version:** 0.9.74 (Live-Log-Audit 2026-09-09: INCA-Timeouts + leerer TAWES-Windkegel) | ZIP gebaut, **noch nicht gepusht**
- **Offenes Thema `@hitmachine`:** Langzeittest → danach v1.0.0-Release. Als Testfall für das Hitmachine-Projekt verwendbar (Details unten unter „Was noch aussteht" + „v1.0.0 Roadmap").
- **v0.9.74 (2026-09-09, Live-Log LoxBerry 10.0.0.157):** Zwei im echten Log/live bestätigte Bugs:
  1. **INCA-Dauertimeouts trotz v0.9.72.** Log zeigte weiter `The read operation timed out` + `HTTP 503 – failure to get a peer from the ring-balancer`. Ursache: 4 parallele Requests derselben IP. Fix: **ein** kombinierter Abruf `parameters=ff,fx,rr,pt`, Timeout 25s, retries=2; `ThreadPoolExecutor` raus. `_inca_last_good`-Cache aus v0.9.72 bleibt (fehlender Parameter → letzter guter Wert). INCA-Fehler-Streak 3→4 (`_FAIL_STREAK_LIMIT`).
  2. **Leerer TAWES-Windkegel.** `current`-Endpoint liefert 2 Zehn-Minuten-Slots, Stationen melden zeitversetzt; Code nahm `p[-1]` → ~50 % „keine Daten", `wind_upstream_kmh=0`. Fix: beide Slots je Station+Parameter zum jüngsten Nicht-None-Wert mergen (`fetch_tawes_data`).
  - Tests: `TestIncaTimeoutResilienz` auf Kombi-Abruf umgestellt, `TestTawesMehrslotMerge` neu. `gh` hier nicht authentifiziert → kein Issue.
- **v0.9.73 (2026-09-08, Issue #3):** Kein Release-ZIP wurde je erzeugt – `.github/workflows/release.yml` brach bei jedem `v*`-Tag-Push am Schritt `chmod +x create-plugin-zip.sh` ab, da diese Datei laut `.gitignore` eine lokale, nicht versionierte Entwickler-Hilfsdatei ist und im CI-Checkout nie existierte. Fix: Aufruf + Referenz auf `create-plugin-zip.sh` entfernt – der Workflow enthält die komplette Staging-/ZIP-Logik ohnehin bereits selbst. Lokal mit identischer Logik nachgebaut und verifiziert (42 Dateien, gültiges ZIP).
- **v0.9.72 (2026-09-07, Issue #3):** Im Live-Betrieb traten laufend `HTTP INCA ff/fx/rr/pt: The read operation timed out` auf (GeoSphere Nowcast-API antwortet einzelne Parameter gelegentlich erst nach >12s). Fix: `fetch_json` für INCA jetzt 15s Timeout + 2 Retries (Gesamt-Deadline 60s, vorher 12s/1/35s) UND `fetch_inca()` initialisiert `res` aus einem `_inca_last_good`-Cache statt hart 0/255 – ein einzelner timeoutender Parameter überschreibt die 3 erfolgreichen nicht mehr mit Fehlwerten (KRITISCH, war ein latenter Bug: Alarme konnten durch einen einzelnen Timeout verschwinden). 114 Tests grün.
- **Letzter Stand (2026-08-29):** Multi-Agenten-Audit → v0.9.70. Drei Problemklassen behoben:
  1. **`alarm/zusammenfassung` hing dauerhaft auf altem Text** – Gate-State wurde bei verlorenem Publish trotzdem fortgeschrieben. Jetzt: State nur bei `publish()==True` + Inhalts-Gate + Heartbeat + `first`-Resync.
  2. **Phantom-Böen** – `_kaskade_konsistenz` zählte auf gecachten TAWES-Daten hoch (v0.9.69-Gate wirkungslos). Jetzt: nur bei `tawes_fresh`; veraltete TAWES-Daten (`tawes_stale`) komplett ignoriert; `_dv()`-Fallback zeitlich begrenzt; verspätete Stationswerte verworfen.
  3. **Restart-Zuverlässigkeit** – `sys.exit(2)` löschte PID → Watchdog griff nicht. Enable-Marker `daemon.enabled`; Watchdog auf `pgrep`; Hänge-Watchdog; Erst-Connect-Retry.
  Dazu: API-Fehler-Streak (kein Alarm bei einzelnem Timeout), `status/mqtt_fehler` leert bei Reconnect, `save_state` NaN-sicher.
- **Nächste Schritte für Gemini/Claude:** v0.9.70 auf LoxBerry installieren, `alarm/zusammenfassung` + Kaskade-Alarme + INCA-Timeouts im Langzeittest beobachten. `git push origin master` manuell ausführen. Kein 1.0 ohne User-Freigabe!

---

## 🏗️ Architektur-Übersicht

### Daemon: `bin/unwetter4lox_daemon.py`
- Python-Daemon, ca. 1700+ Zeilen (v0.9.48)
- Funktionen: `fetch_zamg()`, `fetch_inca()`, `correlate_tawes()`, `build_alarm()`, `publish_all()`, `run()`
- **Trend-Engine:** `_TREND_HISTORY = deque(maxlen=8)`, `_add_trend()`, `_analyse_trend()`
- **Physik-ETA:** `correlate_tawes()` gibt `eta_physik_min` + `eta_physik_station` zurück
- Loop: alle INTERVAL Sekunden ZAMG+INCA abrufen, alle 480s TAWES, dann `_add_trend()` → `_analyse_trend()` → `build_alarm()` → `publish_all()`
- MQTT: `loop_start()` + `reconnect_delay_set(5, 60)` – paho übernimmt alle Reconnects automatisch

### Datenquellen & APIs
- **ZAMG:** `https://warnungen.zamg.at/wsapp/api/getWarningsForCoords?lat=LAT&lon=LON&lang=de`
- **INCA:** `https://dataset.api.hub.geosphere.at/v1/timeseries/forecast/nowcast-v1-15min-1km?lat_lon=LAT%2CLON&parameters={param}&output_format=geojson` – **4 separate Aufrufe** (ff, fx, rr, pt)!
- **TAWES current:** `...station/current/tawes-v1-10min?parameters=RR,FF,FFX,DD,P,RF&{station_ids}&output_format=geojson`
- **TAWES historical:** `...historical/tawes-v1-10min?...&start=...Z&end=...Z&output_format=geojson` (beide Timestamps + Z-Suffix!)

### INCA Feldnamen (KRITISCH!)
- **Intern (Return-Dict):** `ff_jetzt`, `fx_jetzt`, `rr_jetzt`, `pt_jetzt` (nicht `ff`/`fx`/`rr`/`pt`!)
- **NEU:** `rr_max_30min`, `rr_max_60min` – Peak-Werte für Alarm-Level-Berechnung
- **MQTT Topics:** `inca/ff`, `inca/fx`, `inca/rr`, `inca/pt` (publish_all() mapped intern→MQTT)

### state.json Struktur
- **Top-Level:** `letztes_update`, `letzter_abruf_epoch`, `status`, `akutwarnung`, `irgendwas_aktiv`, `max_stufe`, `zamg_letztes_update`, `inca_letztes_update`, `tawes_letztes_update`, `notification_alle`, `notification_tageswarnung`
- **`trend{}`:** `{regen, eta_min, konfidenz, n_zyklen}`
- **Nested:** `zamg{}`, `inca{}` (mit `ff_jetzt`, `rr_max_30min` etc.), `alarm{}`, `tawes{}` (inkl. `alle_stationen`!, `eta_physik_min`, `wind_kaskade`, `druck_trend`)

### Alarm-Korrelationslogik (KRITISCH)
| Kombination | Max. Alarm-Stufe |
|---|---|
| ZAMG allein | 1-3 (direkt) |
| INCA allein | max 1 |
| INCA (≥4 Zyklen Trend) | max 2 |
| INCA + TAWES bestätigt | 1-3 (Peak-basiert!) |
| TAWES allein | max 1 |
| TAWES Wind-Kaskade | 1 (Vorwarnung) |
- **Stufe 1 = 1×Schwelle, Stufe 2 = 2×, Stufe 3 = 3×**
- **Peak-basiert:** Bei INCA+TAWES: `rr_peak = max(rr_jetzt, rr_max_30min)` → 30 Min Vorlaufzeit
- `alarm/konfidenz` (0-100): ZAMG=40, INCA=30, TAWES=20, Trend-Bonus max+25, Physik-ETA-Übereinstimmung+15
- **Konfidenz deckt alle Typen ab:** Gewitter/Hagel/Schnee bekommen jetzt ebenfalls Konfidenz (40 Pkt bei aktiver ZAMG, 20 Pkt bei INCA-Only)

### MQTT-Robustheit (KRITISCH – nie zurückändern!)
- `mqtt_connect()` NUR EINMAL beim Start
- **Client-ID:** `Unwetter4Lox-{hostname}` (lesbar, stabil) – RC=7-Schutz via fcntl.flock, kein PID-Suffix mehr
- RC=7 in paho = MQTT_ERR_CONN_LOST – NICHT "Not authorized"!
- `_on_signal()`: `loop_stop()` + `disconnect()` VOR `sys.exit()` (v0.9.29)
- **Self-Healing (v0.9.32):** Nach 10 Min Dauertrennung → `sys.exit(2)`, Watchdog startet neu

### Notification Spam-Schutz (v0.9.56 + v0.9.66 – drei Ebenen!)
- **`alarm/zusammenfassung` → Level-Gate:** publish nur wenn sich `alarm/gesamt` (int 0-3) ändert. Stabil innerhalb gleichen Levels → ideal für Loxone-Automatisierungen.
- **`notification/alle` → Level-Gate + 30-Min-Heartbeat (v0.9.67):** publish NUR bei Level-Wechsel (0→1, 1→2, 1→0 Entwarnung) ODER 30-Min-Heartbeat. Textänderungen bei gleichem Level (ETA-Drift, Richtungswechsel) werden vollständig unterdrückt.
- **`notification/tawes`, `notification/inca` → Inhalts-Gate + 30-Min-Mindestabstand (v0.9.66):** publish wenn Text ändert UND (Level-Wechsel ODER letzter Publish > 30 Min ODER leer). Verhindert ETA-Drift-Spam.
- `_prev_alarm_gesamt` (init -1), `_prev_notif_alle/tawes/inca` (init ''), `_prev_notif_alle/tawes/inca_ts` (init 0.0) – Globals in publish_all()
- Rundungshelfer: `_nkm` 10 km/h, `_nmm` 10 mm/h, `_neta` < 60 Min → 5-Min-Schritte, ≥ 60 Min → 15-Min-Schritte (v0.9.66)
- `alarm/wind_quelle`, `alarm/regen_quelle`: immer gesendet (Diagnose-Topics)
- **State-Restore:** `_prev_alarm_gesamt` beim Start aus `state.json` laden → kein false-positive nach Neustart

### Wind-Kaskade (v0.9.43 – implementiert, konfigurierbar seit v0.9.44, mind. 2 Stationen seit v0.9.52, ETA+Konsistenz-Gate seit v0.9.69)
- Erkennt zunehmende Böen an Upstream-Stationen (≥15% Anstieg, ≥ TAWES_KASKADE_PCT % von BOEN_ALARM)
- **mind. 2 Kaskade-Stationen** erforderlich (1 Station = lokales Phänomen / Messartefakt) → `if len(kask_st) >= 2:`
- Setzt `wind_kaskade=1` + `wind_kaskade_eta_min` in correlate_tawes() return dict
- `build_alarm()` setzt `a_w=1` wenn `wind_kaskade=1` + ETA ≤ `KASKADE_ALARM_MAX_ETA` + mind. 2 konsistente Zyklen
- **ETA-Gate (v0.9.69):** `KASKADE_ALARM_MAX_ETA` aus Config `[TAWES] WIND_KASKADE_MAX_ETA_MIN`, Default 90 Min. ETA -1 (unbekannt) → strengeres Gate: 3 statt 2 Zyklen (v0.9.70)
- **Konsistenz-Gate (v0.9.69, v0.9.70 gefixt):** `_kaskade_konsistenz` Global – NUR bei `tawes_fresh` verändern (nicht auf den Zwischen-Loop-Zyklen mit gecachtem tawes-Dict). `tawes_stale` → `build_alarm` setzt `t = {}`, Zähler 0. Neustart-Restore = 1 (nicht 2).
- **TAWES_KASKADE_PCT**: aus Config `[TAWES] WIND_KASKADE_SCHWELLE_PCT`, Default 70%, Bereich 30-100%
- Einstellbar über Slider in app_settings.php (TAWES 360°-Karte)

### Drucktendenz (`tawes/druck_trend` – v0.9.43)
- Berechnet aus TAWES-Puffer: Luftdruck-Differenz der letzten ~20 Minuten (2 Zyklen)
- Werte unter -0.5 hPa/20min werden im Log markiert
- UI: app_status.php zeigt hPa/20min mit Alert-Färbung bei < -0.5

### RC=7 Self-Healing Mechanismus (v0.9.32 – KRITISCH!)
- `_first_disco_time`: Zeitstempel des ERSTEN Disconnects – NICHT bei `_on_disconnect` zurücksetzen, nur bei RC=0 in `_on_connect`
- Zwei-Stufen-Eskalation im Main-Loop:
  1. `elapsed_disco > 300s` → Hard Reset (`mqtt_connect()` neu) – mit `_last_hard_reset`-Cooldown (5 Min)
  2. `total_disco > 600s` (10 Min seit ERSTEM Disconnect) → `sys.exit(2)` + PID-File löschen
- Watchdog (`*/5 Cron`) erkennt toten Prozess → 15s warten → pgrep-Check → startet sauber neu
- **state.json wird vom Watchdog NICHT gelöscht** (nur daemon.pid) – v0.9.49 Level-Gate-Fix bleibt erhalten!
- **Max. Downtime bei RC=7-Loop: ~20 Min** (10 Min bis Exit + max. 5 Min Watchdog + 5 Min Cooldown)

### Update-Lifecycle (KRITISCH – LoxBerry-Reihenfolge!)
1. **preupgrade.sh**: Config-Backup nach /tmp, Daemon stoppen
2. **[LoxBerry: alte Dateien löschen, neue installieren]**
3. **postinstall.sh** (loxberry): paho-mqtt, default-config, chmod, TAWES-cache – KEIN Daemon-Start!
4. **postroot.sh** (root): sudoers, Config-Restore aus /tmp, cron, **Daemon starten** (runuser)

**NIEMALS Daemon-Start in postinstall.sh!**

---

## 🖥️ Web-UI Architektur (v0.9.30+)

### Iframe-Isolation Pattern
- `index.php` = LoxBerry-Wrapper: ruft `LBWeb::lbheader()` + rendert `<iframe src="app_status.php">`
- Inner pages (`app_*.php`) sind vollständig isoliert von jQuery Mobile CSS/JS
- `common.php`: `render_header(string $active)` / `render_footer()` – geteilt von allen app_*.php

### Neue UI-Dateien (`webfrontend/htmlauth/`)
| Datei | Zweck |
|---|---|
| `index.php` | LoxBerry-Wrapper mit iframe |
| `common.php` | Header/Footer, CSRF, Version aus plugin.cfg |
| `app_status.php` | Dashboard: Alarm-Kacheln, ZAMG, INCA, TAWES, Daemon-Controls |
| `app_settings.php` | Einstellungen: CSS Toggle-Switches, vanilla fetch(), self-POST |
| `app_log.php` | Log-Session-Liste, Viewer öffnet in neuem Tab |
| `app_help.php` | Hilfe: details/summary-Akkordeon, MQTT-Referenztabellen |
| `assets/style.css` | Wetter-Theme (navy #143a66 / amber #ffc857) |
| `assets/app.js` | SL-Singleton: toast, api(), card-accordion, iframe-height |

---

## ⚠️ Kritische Erkenntnisse

### Notification Spam-Ursachen (alle behoben)
1. `retain=True` → jedes publish() löst MQTT-Event aus → Spam-Gate mit `_prev_notif_alle` (v0.9.42)
2. Messwert-Schwankungen (41→42 km/h) → Text ändert sich → Spam-Gate umgangen (v0.9.45)
3. Fix: `_nkm()`, `_nmm()`, `_neta()` für Notification-Texte (v0.9.45/v0.9.46)
4. Detail-Änderungen innerhalb gleichen Alarm-Levels → laufende Push-Meldungen (v0.9.47)
5. Fix: Level-Gate `_prev_alarm_gesamt` – publish nur bei Level-Änderung (v0.9.47)
6. Daemon-Neustart (RC=7 Self-Healing, Watchdog, Tagesrestart) → `_prev_alarm_gesamt` reset auf -1 → false positive "Level-Änderung" (v0.9.49)
7. Fix: `_prev_alarm_gesamt` wird in `run()` aus `state.json` wiederhergestellt (v0.9.49)
8. Watchdog löschte state.json → Fix #7 wurde bei jedem Watchdog-Neustart zerstört (v0.9.50)
9. Fix: Watchdog löscht nur noch daemon.pid, nicht state.json (v0.9.50)

### RC=7-Loop (v0.9.29 + v0.9.32 + v0.9.34)
- **Ursache:** Zwei Daemon-Instanzen mit gleicher Client-ID kicken sich gegenseitig
- **Fix:** Hostname-basierte Client-ID + Self-Healing

### INCA API
- `lat_lon=LAT%2CLON` (URL-encoded Komma) – nicht `lat=LAT&lon=LON` (gibt 422)
- 4 separate Aufrufe: `parameters=ff`, `parameters=fx`, `parameters=rr`, `parameters=pt`

### `_parse_iso()` gibt `int` (Unix-TS) zurück, kein datetime!

### Log-Architektur (DATADIR – KRITISCH!)
- Session-Dateien in `DATADIR/logs/` – NICHT in LOGDIR (log_maint.pl Stage4 löscht rekursiv!)
- `loxberry.log.Logger` NIEMALS verwenden

### ZIP-Erstellung (Windows)
- `.\build_zip.ps1 -Version X.X.X` – NICHT `Compress-Archive` (Backslashes)
- **Name: `unwetter4Lox-V.X.X.X.zip`**

### Commit Messages (ÖFFENTLICHES REPO!)
- NIEMALS "Claude", "Gemini", "aimemory" oder "AI" erwähnen!

---

## 🛠️ Aktueller Fokus

**v0.9.74 – abgeschlossen 2026-09-09 (Live-Log-Audit LoxBerry 10.0.0.157):**
- **INCA:** `fetch_inca()` macht jetzt **einen** `fetch_json(url, 'INCA', retries=2, timeout=25)` mit `parameters=ff,fx,rr,pt`. `ThreadPoolExecutor`/`as_completed`-Import entfernt. Parsen über `_params0 = data['features'][0]['properties']['parameters']`. Der `_inca_last_good`-Cache + `_INCA_PARAM_FELDER` aus v0.9.72 bleiben unverändert – fehlt ein Parameter in der kombinierten Antwort, behält das betroffene Feld den letzten guten Wert. Kombi-Endpoint live verifiziert (Struktur wie TAWES).
- **TAWES:** `fetch_tawes_data()` current-Pfad: statt `last = p[-1]` werden alle gelieferten Slots je Station und Parameter (`RR/FF/FFX/DD/P/RF`) zum jüngsten Nicht-None-Wert gemerged; `merged['ts']` = jüngster beitragender Slot; 30-Min-Altersgrenze bleibt.
- **Fehler-Streak:** neues `_FAIL_STREAK_LIMIT = {'zamg':3,'inca':4,'tawes':3}`, verwendet in `publish_all()` und `run()._quelle_fehler()`.
- **Version:** daemon `DAEMON_VERSION` + `plugin.cfg` → 0.9.74 (bot hatte `DAEMON_VERSION` bei v0.9.73 auf 0.9.72 vergessen). Docs (CLAUDE.md APIs + INCA/TAWES-Abschnitte, README, CHANGELOG) angepasst.
- **Tests:** `TestIncaTimeoutResilienz` auf Kombi-Abruf umgestellt (ein Call, 25s/2 Retries; fehlender Parameter → `_inca_last_good`), `TestTawesMehrslotMerge` neu.
- **Nächste Schritte:** `.\build_zip.ps1 -Version 0.9.74` (erledigt), auf LoxBerry installieren, im Live-Log prüfen: (a) keine `HTTP INCA … timed out`-Flut mehr, (b) `TAWES-API (aktuell): N/M Stationen` – N nahe M, (c) Windkegel im UI zeigt wieder Böen. `git push origin master`.

**v0.9.70 – abgeschlossen 2026-08-29 (Multi-Agenten-Audit):**
- **Gate-Logik:** `publish()` liefert bei getrenntem MQTT `False`; `_prev_alarm_gesamt`/`_prev_zusammenfassung`/`_prev_notif_*` werden jetzt NUR bei `publish()==True` fortgeschrieben. `alarm/zusammenfassung` zusätzlich Inhalts-Gate + 30-Min-Heartbeat + `first`-Resync. `notification/alle` ebenfalls `first`-Resync. Bei `alarm==0` leerer String statt `'–'`.
- **`save_state()`** bereinigt NaN/Inf rekursiv zu `null` (vorher: eine NaN killte die ganze State-Datei → alter alarm.gesamt bei Neustart).
- **`_on_connect()`** leert `_last_mqtt_error_text` bei rc==0 (status/mqtt_fehler hing nach erstem Blip).
- **Kaskade:** `build_alarm(..., tawes_fresh, tawes_stale)`. `_kaskade_konsistenz` nur bei `tawes_fresh` verändern. `tawes_stale` (Alter > 2×TAWES_INTERVAL oder restauriert+nie frisch) → `t = {}`. ETA -1 → 3 statt 2 Zyklen. Neustart-Restore auf 1 statt 2.
- **`_dv()`** `max_age_s`-Param → RR/FF/FFX Fallback max. 15 Min. `fetch_tawes_data()` verwirft Punkte > 30 Min. Kaskade `recent`/`earlier` filtern `None` (nicht `or 0`). Regen-Upstream-Konsens: Alpin-Filter (`upstream_tal`).
- **INCA-Wind:** `fx_alarm_persist` – INCA-only Stufe 1 nur bei ≥ 2 aufeinanderfolgenden Schritten.
- **API-Fehler:** `fetch_json(retries=2, timeout=22)` + Backoff; `_fail_streak` pro Quelle → `status`/`status/*_ok`/`status/api_fehler` erst ab 3 Fehlversuchen. `correlate_tawes()` gibt `{'_api_ok': False}` bei leerer Stationsliste. ZAMG unparsebare Startzeit → skip. `_add_trend` nur bei frischer Quelle.
- **Infra:** Enable-Marker `data/plugins/unwetter4lox/daemon.enabled` (`start` legt an, `stop` entfernt, `restart`/`_stop_all` nicht). Alle Cron-Jobs (`@reboot`, `03:00`, 2 Watchdogs) prüfen ihn → gestopptes Plugin bleibt nach Reboot/Watchdog gestoppt (Plugin-Update startet wieder). Watchdog auf `pgrep -f` statt PID-File. Neuer Hänge-Watchdog (state.json > 20 Min). `sys.exit(2)` behält PID-Datei. Erst-Connect-Retry im Main-Loop (`_last_connect_retry`, Cooldown 60s). 03:00 = `restart` statt `stop;start`. `preupgrade.sh` nutzt kein `daemon stop` mehr (löscht sonst Marker). `uninstall` räumt Cron + /tmp + Prozesse. `apt.txt` + `python3-paho-mqtt`. `build_zip.ps1` `-Version` Pflicht + interne Dateien raus. `plugin.cfg` `AUTOMATIC_UPDATES=false`.
- **Tests:** 109 grün (14 neu). Stale `test_zu_kurz_null` an n<2 angepasst.

**v0.9.52 – abgeschlossen 2026-07-01:**
- Wind-Kaskade: `if len(kask_st) >= 2:` statt `if kask_st:` → 1 Station allein reicht nicht mehr
- Bei nur 1 qualifizierter Station: Debug-Log "Nur X Station – zu wenig für Vorwarnung (mind. 2 nötig)"

**v0.9.51 – abgeschlossen 2026-07-01:**
- `_w_quelle()`: `TAWES_KASKADE` vor `TAWES` prüfen (Fix: `'TAWES' in 'TAWES_KASKADE'` = True) → Text jetzt "Vorwarnung – Böenanstieg an Upstream-Station erkannt"
- Kaskade-ETA (`wind_kaskade_eta_min`) in `build_alarm()` zusammenfassung eingebaut – war vorher nur in notification/tawes sichtbar

**v0.9.50 – abgeschlossen 2026-07-01 (Stabilitäts-Vollaudit):**
- Watchdog löscht state.json nicht mehr → v0.9.49 Level-Gate-Fix bleibt nach Watchdog-Restart erhalten (KRITISCH!)
- Watchdog Race Condition behoben: 15s Pause + pgrep-Doppelcheck → kein Doppelstart nach 03:00-Neustart
- Hard-Reset-Cooldown `_last_hard_reset` (5 Min) → verhindert mqtt_connect()-Akkumulation bei Broker-Ausfall
- RotatingFileHandler (10 MB, 3 Backups) → Log wächst nicht mehr unbegrenzt → 03:00-Restart nicht mehr zwingend nötig
- save_state() loggt Fehler statt stumm zu schlucken
- LAT/LON try/except beim Daemon-Start verhindert unkontrollierten Crash
- CSRF-Schutz in app_settings.php (Token-Validierung + Hidden-Input im Formular)
- Koordinaten-Bereichsprüfung in app_settings.php (LAT: -90..90, LON: -180..180)
- Stop-Button mit confirm()-Dialog statt direktem Link
- Geocoding-Timeout (10s) in ajax.php (action=geocode) ergänzt

**v0.9.49 – abgeschlossen 2026-07-01:**
- Ursache Notification-Spam trotz Level-Gate gefunden: Daemon-Neustart setzt `_prev_alarm_gesamt=-1` → nächster Zyklus erkennt false "Level-Änderung"
- Fix: `_prev_alarm_gesamt` wird beim Start aus `state.json` (alarm.gesamt) wiederhergestellt
- MQTT Startup-Pause erhöht: 5+3s mit Altprozess, +2s auch ohne Altprozess (Broker-Session-Freigabe)

**v0.9.48 – abgeschlossen 2026-06-30 (Vollaudit):**
- ETA-Extrapolation: `_linreg_slope` n<4→n<2 (Trend-ETA + Beschleunigung feuerten NIE)
- INCA Partial-Failure: per-Future try/except statt Loop-abort
- Regen-Upstream-Konsens: reg_up=1 erst nach Konsens-Check (nicht sofort)
- common.php: Plugin-Version aus richtigem Pfad (war immer "?")
- postroot.sh: Cron 03:02→03:00, Root-Fallback entfernt
- postinstall.sh: apt-get entfernt (kein Root), nur pip3
- app_status.php: wind_kaskade_speed_kmh + front_speed_kmh jetzt angezeigt
- Docs: notification/entwarnung korrigiert, 10 MQTT-Topics ergänzt

**v0.9.47 – abgeschlossen 2026-06-30:**
- notification/alle Level-Gate: publish nur bei Änderung von alarm/gesamt (0→1, 1→2, 2→3 usw.)
- Detail-Änderungen (ETA, km/h, Sub-Alarm) innerhalb gleichen Levels lösen keine neue Push-Meldung
- README + Help aktualisiert

**v0.9.46 – abgeschlossen 2026-06-29:**
- Notification-Rundung auf 10 km/h / 10 mm/h / 5 Min (bisher 5 / 1 / 5)
- Damit braucht es wirklich relevante Lageänderung für neue Push-Meldung

**v0.9.45 – abgeschlossen 2026-06-29:**
- Notification-Spam durch Messpräzision behoben: `_nkm()`, `_nmm()`, `_neta()` Rundungs-Helfer
- Gilt für: `_notification_inca()`, `_notification_tawes()`, `build_alarm()` zusammenfassung

**v0.9.44 – abgeschlossen 2026-06-29:**
- Wind-Kaskade Schwelle konfigurierbar: Slider in Settings (30–100%, Default 70%)
- `WIND_KASKADE_SCHWELLE_PCT` in default.cfg, Config-Lesen im Daemon, Startup-Log

**v0.9.43 – abgeschlossen 2026-06-29 (Audit-Fixes):**
- Konfidenz deckt jetzt Gewitter/Hagel/Schnee ab (war immer 0 bei reinen G/H/S-Alarmen)
- Wind-Kaskade vollständig implementiert in `correlate_tawes()` (war referenziert aber nie berechnet)
- `tawes/druck_trend` aus TAWES-Puffer berechnet (war immer 0, aber in UI angezeigt)
- `tawes/regen_eta_min`, `wind_kaskade_speed_kmh`, `front_speed_kmh` mit echten Werten
- ETA-Trend-Schwelle -1.5 → -0.5 (häufiger aktiv)
- INCA Fallback-Windschwelle: 50% von BOEN_ALARM statt fix 20 km/h

**v0.9.42 – abgeschlossen 2026-06-29:**
- Notification/alle Spam-Gate: `_prev_notif_alle` vergleich
- TAWES Konsens-Schwelle: `round()` → `math.ceil()` (Banker's Rounding Fehler behoben)
- Upstream-Warnung wenn < 3 Stationen

**v0.9.41 – abgeschlossen 2026-06-29:**
- GeoSphere-Karte öffnet sich jetzt auch bei reiner Tageswarnung

**v0.9.40 – abgeschlossen 2026-06-29:**
- Tageswarnung in UI sichtbar (GeoSphere-Karte + Meldungen-Karte)

**Was noch aussteht:** — `@hitmachine` (offenes Thema, als Test für das Hitmachine-Projekt verwendbar)
- `git push origin master` manuell ausführen (ZIP `unwetter4Lox-V.0.9.70.zip` ist gebaut)
- v0.9.70 auf LoxBerry installieren
- **Langzeittest v0.9.70** `@hitmachine` (Live-Befund 2026-08-29: Daemon selbst stabil, aber `alarm/zusammenfassung` hing ~3 h auf altem ORANGE-Text; INCA-API-Timeouts alle 15–30 min – beides in v0.9.70 adressiert):
  1. `alarm/zusammenfassung` muss `alarm/gesamt` folgen (kein Hänger mehr)
  2. INCA-Timeouts dürfen keine Push-Meldungen mehr auslösen (erst nach 3 Fehlzyklen)
  3. Kaskade-Alarme nur bei ≥ 2 frischen TAWES-Zyklen
  4. Nach Reboot startet der Daemon zuverlässig; UI-Stop deaktiviert Autostart sauber
  5. UI zeigt echte Version statt „v?"

**→ v1.0.0 Roadmap:** `@hitmachine` — Wenn v0.9.70 im Langzeittest sauber läuft, ist der **nächste und letzte Schritt das v1.0.0-Release** – danach öffentliche GitHub-Bereitstellung für andere Nutzer. Beim 1.0-Release die gesamte 0.9.x-CHANGELOG-Historie durch **einen** Eintrag ersetzen (`## [1.0.0] – <Datum>  Erstveröffentlichung` + Feature-Zusammenfassung); alle bisherigen Releases = „Release 1". Nur taggen wenn der User es freigibt.

---

## 📋 Versionshistorie (ab v0.9.40)

- **v0.9.74:** Live-Log-Audit. INCA: 1 kombinierter API-Call (`parameters=ff,fx,rr,pt`, Timeout 25s, retries=2) statt 4 paralleler Einzel-Calls – behebt die trotz v0.9.72 weiter auftretenden Dauer-Timeouts + HTTP 503 „ring-balancer". `_inca_last_good`-Cache bleibt. TAWES `current`: die 2 gelieferten 10-Min-Slots werden pro Station+Parameter zum jüngsten Nicht-None-Wert gemerged (vorher `p[-1]` → ~50% Stationen „keine Daten" → leerer Windkegel). INCA-Fehler-Streak 3→4.
- **v0.9.73:** (`HitMachine[bot]`, Issue #3) Release-ZIP wurde nie gebaut: `.github/workflows/release.yml` scheiterte bei jedem `v*`-Tag-Push an `chmod +x create-plugin-zip.sh` (Datei laut `.gitignore` bewusst nicht versioniert, im CI-Checkout nie vorhanden). Aufruf + Referenz entfernt – Workflow hat die Staging-/ZIP-Logik bereits selbst. 117 Tests grün (keine Codeänderung, nur CI-Workflow).
- **v0.9.72:** (Issue #3) Wiederkehrende INCA-Timeouts behoben: `fetch_json` für INCA 12s/1 Retry → 15s/2 Retries (Deadline 35s→60s); `fetch_inca()` behält bei Ausfall eines einzelnen Parameters (ff/fx/rr/pt) den zuletzt erfolgreich abgerufenen Wert (`_inca_last_good`-Cache) statt auf 0.0/255 zurückzufallen – vorher konnte ein einzelner Timeout Alarme unbemerkt verschwinden lassen. 114 Tests grün.
- **v0.9.71:** (`HitMachine[bot]`, Issue #2) Regressionstests `TestZusammenfassungGate` in `tests/test_daemon.py` – sichern den v0.9.70-Fix ab (Leerstring-Publish beim Start / bei Alarm-Ende / per Heartbeat; Gate-State nicht fortgeschrieben bei fehlgeschlagenem Publish). Keine Änderung am Fix selbst. 103 Tests grün.
- **v0.9.70:** Multi-Agenten-Audit. `alarm/zusammenfassung`-Hänger behoben (Gate-State nur bei `publish()==True` + Inhalts-Gate + Heartbeat + `first`-Resync); Phantom-Böen behoben (`_kaskade_konsistenz` nur bei `tawes_fresh`, `tawes_stale`-Ignore, `_dv`-Zeitlimit, verspätete Punkte verworfen, INCA-Wind-Persistenz, Kaskade-None-Filter, Regen-Konsens Alpin-Filter); Restart-Zuverlässigkeit (Enable-Marker `daemon.enabled`, Watchdog auf `pgrep`, Hänge-Watchdog, `sys.exit(2)` behält PID, Erst-Connect-Retry); API-Fehler-Streak (3 Fehlversuche vor `status`-Fehler), `fetch_json`-Retry, `status/mqtt_fehler`-Reset bei Reconnect, `save_state` NaN-sicher, ZAMG unparsebare Startzeit übersprungen, `apt.txt` + `python3-paho-mqtt`, `AUTOMATIC_UPDATES=false`
- **v0.9.69:** Kaskade-Alarm ETA-Gate (≤90 Min) + Konsistenz-Gate (≥2 Zyklen) – keine Fehlalarme bei weit entfernten Fronten mehr
- **v0.9.68:** Banker's Rounding Fix – `_nkm()`/`_nmm()` verwenden `int(v/10 + 0.5)*10` statt `round()`
- **v0.9.67:** notification/alle nur noch bei Level-Wechsel oder 30-Min-Heartbeat (Textänderungen bei gleichem Level unterdrückt)
- **v0.9.66:** Notification-Spam-Drosselung: notification/tawes + notification/inca 30-Min-Gate bei gleichem Level; _neta() zweistufig (< 60 Min: 5-Min, ≥ 60 Min: 15-Min-Schritte)
- **v0.9.65:** Prozessname `Unwetter4Lox` in ss/ps/top via `/proc/self/comm`
- **v0.9.64:** MQTT Client-ID: `Unwetter4Lox-{hostname}` (lesbar im Broker), PID-Suffix entfernt (fcntl.flock übernimmt RC=7-Schutz)
- **v0.9.63:** MQTT-Reconnect-Sturm: paho min_delay 5s→30s, Hard-Reset 300/300→600/900s, Zombie-Watchdog nur noch Fallback bei 3600s (keepalive 120s erkennt zombie TCP in 180s), keepalive 60→120s
- **v0.9.62:** Root Cause "anderer User" SIGKILL-Fehler: daemon/daemon start jetzt mit `runuser -u loxberry` wenn als root; Lock-Timeout SIGTERM-Fallback + 15s-Timeout-Loop statt ewig blockierendem flock
- **v0.9.61:** RC=7-Loop Fix: PID-basierte MQTT Client-ID, fcntl.flock Exklusiv-Lock, SIGKILL im Startup, PID-Datei früh schreiben
- **v0.9.59:** Vollaudit-Fixes: notification/alle-Overwrite bei Alarm behoben (KRITISCH), eta_physik und front_speed_kmh auf FF statt FFX, INCA fx+pt NaN-Guards, DAEMON_VERSION Konstante
- **v0.9.58:** KRITISCH: Alpine Stationen – GeoSphere liefert `altitude`, Code las `alt`/`elevation` → alle Stationen hatten alt=0.0, Filter völlig wirkungslos seit Implementierung
- **v0.9.57:** 7 Code-Review-Fixes: ff None-Check, rr NaN-Filter, Kaskade-ETA FF statt FFX, stark_zunehmend Threshold, String-Topics Default, ZAMG kein Timestamp, sinnloser [GeoSphere-Check
- **v0.9.56:** Gate-Logik umgekehrt: alarm/zusammenfassung → Level-Gate; notification/alle+tawes+inca → Inhalts-Gate
- **v0.9.55:** Lokal-Regen alpine Filter, ETA-Guard n<2-Fix, notification/alle Fallback-Text, UI alpine Stationen ⛰
- **v0.9.54:** Alarm-Logging verbessert: [Status] bei zusammenfassung-Änderung, [Notification] vollständiger Text
- **v0.9.53:** Wind-Kaskade: alpine Stationen aus Kaskade-Loop ausgeschlossen; _w_quelle() TAWES_KASKADE vor TAWES
- **v0.9.52:** Wind-Kaskade: mind. 2 Upstream-Stationen für Alarm (war: 1 reichte – Einzelstation = Messartefakt möglich)
- **v0.9.51:** Wind-Kaskade Quellentext "bestätigt"→"Vorwarnung" Fix; ETA in notification/alle ergänzt
- **v0.9.50:** Stabilitäts-Vollaudit – Watchdog state.json Fix, Hard-Reset-Cooldown, Log-Rotation, CSRF, Koordinaten, Stop-Button, Geocoding-Timeout
- **v0.9.49:** _prev_alarm_gesamt aus state.json auf Startup laden → kein Re-Publish nach Daemon-Neustart; Startup-Pause erhöht (5+3s statt 4+2s + 2s ohne Altprozess)
- **v0.9.48:** Vollaudit – ETA-Extrapolation, INCA Partial-Failure, Regen-Konsens, Plugin-Version Header, Cron-Zeit, Root-Fallback, apt-get, UI-Anzeige, 10 fehlende MQTT-Topics
- **v0.9.47:** notification/alle Level-Gate – publish nur bei Alarm-Level-Änderung (nicht bei Detail-Schwankungen)
- **v0.9.46:** Notification-Rundung Wind 10km/h, Regen 10mm/h (statt 5/1)
- **v0.9.45:** Notification-Spam durch Messpräzision behoben – _nkm/_nmm/_neta Rundungs-Helfer
- **v0.9.44:** Wind-Kaskade Schwelle konfigurierbar in Settings (30-100%, Default 70%)
- **v0.9.43:** Audit-Fixes: Konfidenz G/H/S, Wind-Kaskade, Drucktendenz, tote MQTT-Felder, ETA-Schwelle
- **v0.9.42:** Notification-Spam-Gate, TAWES Konsens math.ceil, Upstream-Warnung <3 Stationen
- **v0.9.41:** GeoSphere-Karte Collapse-Fix bei reiner Tageswarnung
- **v0.9.40:** UI Tagesvorschau, README+Help Tageswarnung vs. Echtzeit-Alarm
- **v0.9.39:** irgendwas_aktiv=1 auch bei is_today (Loxone-Gate)
- **v0.9.38:** Tageswarnung Endzeit + Kurzbeschreibung + "Amtl. GeoSphere-Warnung"
- **v0.9.37:** ZAMG-Alarm-Gate: nur aktiv/bald (<30 Min) in alarm/gesamt
- **v0.9.36:** Benachrichtigungstexte Alltagssprache (Was/Woher/Wie lange/Wie sicher)
- **v0.9.34:** RC=7-Loop Fix _first_disco_time nicht in _on_connect zurücksetzen
- **v0.9.32:** RC=7 Self-Healing sys.exit(2) nach 10min Dauertrennung
- **v0.9.30:** Neue iframe-basierte UI (jQuery-Mobile-frei)
- **v0.9.9:** INCA parallel, MQTT Client-ID Hostname, RC=7-Fix

## Versionsnotizen 0.9.75 bis 0.9.85 (aus den bisher nur lokalen Regeldateien, übernommen am 30.12.2026)

- **Version:** 0.9.78 (2026-09-17: Hagel/Schnee-Stufe-3-Cap auf User-Freigabe entfernt – Wertebereich `alarm/hagel`/`alarm/schnee` jetzt `0`–`3`)
- **v0.9.78 (2026-09-17, User-Freigabe „Nimm den Deckel raus bitte für alle"):** Der in v0.9.77 gefundene `min(2,...)`-Deckel für Hagel (`a_h`) und Schnee/Glatteis (`a_s`) in `build_alarm()` wurde entfernt – eine offizielle ZAMG Rot/Lila-Warnung erreicht jetzt wie Wind/Regen/Gewitter Alarm-Stufe 3. `alarm/hagel`/`alarm/schnee` haben dadurch Wertebereich `0`–`3` (vorher `0`–`2`) – Doku (README, app_help.php, das ältere legacy `help.php`) entsprechend angepasst inkl. Hinweis für Nutzer eigener Loxone-Automatisierungen, `>= 2`-Schwellen ggf. auf `>= 3` zu erweitern. 3 neue Tests (Hagel/Schnee/Glatteis direkt auf Stufe 3), 139 Tests grün.
- **v0.9.77 (2026-09-17, User-Anfrage „gesamten Code auf Logikfehler prüfen, ob Schwellwerte nicht gezogen werden"):** Vollaudit von `bin/unwetter4lox_daemon.py` gegen alle Config-Keys/UI-Einstellungen. Gefunden: `[NOTIFICATIONS] MIN_STUFE` (Einstellungen-UI "Mindest-Alarmstufe für Notification", Stufe 1/2/3 wählbar) wurde als `MIN_STUFE_PUSH` geladen aber **im gesamten Code nie ausgewertet** (`grep -c` bestätigte genau 1 Treffer = die eigene Definition) – die UI-Einstellung tat schlicht nichts, `notification/alle` zeigte immer ab Stufe 1 vollen Inhalt. Fix: `notification/alle` filtert jetzt nach `MIN_STUFE_PUSH` (neuer gefilterter Level `_notify_ges`/`_prev_notif_alle_ges`, eigenes Level-Gate statt dem rohen `_level_changed` – sonst hätte ein 0↔1-Flip unterhalb der Schwelle unnötigen MQTT-Traffic erzeugt). `alarm/*`, `alarm/zusammenfassung`, `notification/tawes`/`inca` bleiben bewusst unverändert (Loxone-Statustexte, keine Push-Präferenz). "Entwarnung" erscheint nur wenn zuvor tatsächlich ≥ Mindeststufe gemeldet wurde. Nebenbefund entfernt: `entw`-Lokalvariable in `publish_all()` war nach dem Umbau tot, gelöscht. **Zweiter Fund, NICHT automatisch gefixt (Rückmeldung ausständig):** Hagel (`a_h`) und Schnee/Glatteis (`a_s`) werden in `build_alarm()` mit `min(2, ...)` auf max. Stufe 2 gedeckelt – eine offizielle ZAMG Rot/Lila-Warnung für Hagel/Starkschnee kann nie Stufe 3 erreichen, obwohl Wind/Regen/Gewitter das bei Rot/Lila korrekt können und das dokumentierte Schema keine Ausnahme für Hagel/Schnee vorsieht. Existiert unverändert seit den frühesten Versionen (`git log -p` zeigt den Cap schon in den ältesten Commits, kein erklärender Kommentar) – könnte Absicht oder übersehener Bug sein, daher nicht angefasst. Tests: `TestMinStufePushGate` (7 neu), 136 Tests grün.
- **v0.9.76 (2026-09-17, User-Meldung „Regen der irgendwann in X Stunden kommt oder schon da ist"):** Die TAWES-Physik-ETA (`eta_physik_min` in `correlate_tawes()` = Distanz nächste Upstream-Regenstation ÷ Windgeschwindigkeit) hatte kein Sanity-Limit. Bei einer weit entfernten Station (Upstream-Radius bis `MAX_DISTANCE_KM=120`) und schwachem Wind (Formel greift schon ab 5 km/h) ergab die lineare Extrapolation live beobachtete 585–675 Minuten (~10 Std.), die unverändert als "Ankunft in ca. X Minuten" in `alarm/zusammenfassung` landeten (gleichzeitig mit Warnstufe 1/3 – wirkte wie "Alarm + aber erst in 10 Std."). Fix: neues Gate `TAWES_REGEN_ETA_MAX_MIN` (Config `[TAWES] REGEN_ETA_MAX_MIN`, Default 180 Min) verwirft zu große Werte direkt an der Quelle auf `-1` – wirkt automatisch auf `tawes/regen_eta_min` UND `eta_best` in `build_alarm()` (fällt dann auf INCA-eigene ETA zurück). Nebenbefund im selben Text behoben: bei sehr leichtem Regen (rr knapp über 0.1mm) rundete `_nmm()` auf "0 mm/h" → widersprüchlicher Satz "0 mm/h bereits vor Ort", Mengenangabe wird jetzt nur bei sichtbarem Rundungswert angehängt. Tests: `TestRegenPhysikEtaGate` (2 neu) + 1 neuer Fall in `TestBuildAlarm`. 129 Tests grün. `gh` hier nicht authentifiziert → kein Issue.
- **v0.9.75 (2026-09-16, User-Meldung „extrem viele Meldungen nacheinander"):** `notification/geosphere` und `notification/tageswarnung` wurden bisher JEDEN ZAMG-Zyklus (Standard 5 Min) bedingungslos publiziert – auch ohne Textänderung. Bei einer über Stunden aktiven GELB-Warnung (16:00–22:00, Gewitter+Regen) erzeugte das dutzende fast identische retained-MQTT-Nachrichten, die vom Loxone-seitigen Push-Baustein ("UWZ Meldung Tracker", liegt NICHT in diesem Repo) offenbar 1:1 in Push-Meldungen übersetzt wurden. Fix: beide Topics haben jetzt dasselbe Inhalts-Gate + 30-Min-Heartbeat wie `alarm/zusammenfassung` (`_prev_notif_geosphere(_ts)`, `_prev_notif_tages(_ts)`, State nur bei `publish()==True` fortschreiben). Tests: `TestGeosphereTagesGate` (5 neue Fälle). **Hinweis für Gemini/User:** die Auslösefrequenz des Loxone-Bausteins selbst (Timer vs. echtes On-Change) konnte von hier aus nicht geprüft werden – falls die Flut trotz diesem Fix anhält, liegt die Ursache dort. `gh` hier nicht authentifiziert → kein Issue angelegt; offener Punkt bleibt ausschließlich hier in AGENTS.md.
### Notification Spam-Schutz (v0.9.56 + v0.9.66 + v0.9.75 – vier Ebenen!)
- **`notification/geosphere`, `notification/tageswarnung` → Inhalts-Gate + 30-Min-Heartbeat (v0.9.75):** publish nur bei Textänderung, `first` oder 30-Min-Heartbeat – vorher bedingungslos JEDEN ZAMG-Zyklus (5 Min), das war die Hauptursache der Notification-Flut bei lang aktiven Warnungen.
- [x] Hagel/Schnee-Stufe-3-Cap entfernt (v0.9.78, User-Freigabe) – siehe Versionshistorie.
- **v0.9.78:** Hagel/Schnee-Stufe-3-Cap entfernt (User-Freigabe des v0.9.77-Funds). `min(2,...)` in `build_alarm()` für `a_h`/`a_s` weg – ZAMG Rot/Lila erreicht jetzt wie Wind/Regen/Gewitter Stufe 3. `alarm/hagel`/`alarm/schnee` Wertebereich `0`–`3` statt `0`–`2`, Doku (README/app_help.php/help.php) angepasst. 139 Tests grün (3 neu).
- **v0.9.77:** Vollaudit auf Logikfehler/nicht gezogene Schwellwerte. `[NOTIFICATIONS] MIN_STUFE` (`MIN_STUFE_PUSH`) war komplett unbenutzt – Einstellung "Mindest-Alarmstufe für Notification" tat nichts. Fix: `notification/alle` filtert jetzt danach (eigenes Level-Gate `_notify_ges`/`_prev_notif_alle_ges`), andere Topics unverändert. Zweiter Fund (nicht gefixt, Rückmeldung ausständig): Hagel/Schnee-Alarme aus ZAMG auf max. Stufe 2 gedeckelt, Wind/Regen/Gewitter nicht. 136 Tests grün (7 neu: `TestMinStufePushGate`).
- **v0.9.76:** Unrealistische Regen-Physik-ETA behoben (live: "Ankunft in ca. 675 Minuten"). Neues Sanity-Gate `TAWES_REGEN_ETA_MAX_MIN` (Default 180 Min) verwirft zu große `eta_physik`-Werte direkt in `correlate_tawes()`. Zusätzlich: widersprüchlicher Text "0 mm/h bereits vor Ort" bei sehr leichtem Regen behoben. 129 Tests grün (3 neu: `TestRegenPhysikEtaGate` + 1 in `TestBuildAlarm`).
- **v0.9.75:** Notification-Flut behoben: `notification/geosphere` + `notification/tageswarnung` publizierten bisher bedingungslos jeden ZAMG-Zyklus (5 Min) ohne Rücksicht auf Textänderung – bei einer über Stunden aktiven Warnung dutzende fast identische retained-Nachrichten. Jetzt Inhalts-Gate + 30-Min-Heartbeat wie `alarm/zusammenfassung`. 126 Tests grün (5 neu: `TestGeosphereTagesGate`).
- **Version:** 0.9.85 (2026-12-14: nur Verschärfungen melden, Entwarnung erst nach 2 h Ruhe; Tests grün, noch nicht am LoxBerry geprüft. Offen in Loxone: Tracker schreibt `notification/alle` UND `alarm/zusammenfassung` → einen entfernen. Seit 0.9.79 alles uncommitted/ungepusht; davor: 2026-12-11: v0.9.84 INCA-`pt`-Code 5 = Schnee (nicht Hagel!) – Fehlalarm „Hagelgefahr" bei Schneefall behoben; 2026-11-19: v0.9.83 Gültigkeitszeiten „Warnung gültig ab/bis" nur noch in `alarm/details`; 2026-11-18: v0.9.81 Quelle im Push-Text stabil; v0.9.82 Haltefrist 30 Min bei Alarm-Aufhebung gegen Flackern um die Schwelle; davor v0.9.80 stabile Push-Texte + `alarm/details`)
- **v0.9.80 (2026-11-18, User-Meldung ~20 Meldungen/Tag bei einer Windwarnung):** Text von `alarm/zusammenfassung` wechselte bei jeder Prognoseschwankung (Böen 10-km/h-Schritte, Richtung, ETA, Zuverlässigkeitswort) + 30-Min-Heartbeat sendete identischen Text erneut. Jetzt: Wind-Band 30 km/h mit Hysterese, ETA-Fenster, exakte Werte in `alarm/details`, Heartbeat 4 h, `notification/alle` triggert auch bei Textänderung. 4 neue Tests, 140 grün. **Hinweis User:** Loxone-Seite – der Tracker-Baustein schreibt `notification/alle` (Detail) UND `alarm/zusammenfassung` doppelt; einen davon dort entfernen. Wer exakte Böen im Loxone-Display will, `alarm/details` abonnieren. `gh` nicht geprüft → kein Issue.
- **v0.9.79 (uncommitted vor v0.9.80):** `fetch_json()` loggt Exception-Typ bei Verbindungsfehlern.
