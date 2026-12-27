> Ausführliche Projektregeln (bisher `CLAUDE.md`). Bei Widerspruch gilt `AGENTS.md`; Absätze zur
> Synchronisation zwischen Claude und Gemini sind überholt – der Stand steht in `STATUS.md`.

# CLAUDE.md – Unwetter4Lox

LoxBerry-Plugin: Österreichische Unwetterwarnungen (GeoSphere Austria API + INCA Nowcast + TAWES 360°) → MQTT → Loxone Miniserver.

**Aktuelle Version: 0.9.74** *(bleibt bei 0.9.x bis Langzeitstabilität bestätigt – kein 1.0 ohne User-Freigabe!)*
*v0.9.74 (Log-Audit 2026-09-09): INCA jetzt EIN kombinierter API-Call (`parameters=ff,fx,rr,pt`, Timeout 25s, retries=2) statt 4 paralleler Einzel-Calls – behebt die im Live-Log weiter auftretenden Dauer-Timeouts + HTTP 503 „ring-balancer" (4 gleichzeitige Requests = 4× Last). `_inca_last_good`-Cache aus v0.9.72 bleibt. TAWES `current`-Endpoint: die 2 gelieferten 10-Min-Slots werden pro Station+Parameter zum jüngsten Nicht-None-Wert gemerged (vorher `p[-1]` → ~50% der Stationen fielen als „keine Daten" raus → leerer Windkegel). INCA-Fehler-Streak 3→4 (`_FAIL_STREAK_LIMIT`).*
*v0.9.73 (HitMachine[bot], Issue #3): Release-ZIP wurde nie gebaut – `.github/workflows/release.yml` brach bei jedem Tag-Push an `chmod +x create-plugin-zip.sh` ab (laut `.gitignore` lokale Hilfsdatei, im CI-Checkout nie da). Aufruf + Referenz entfernt.*
*v0.9.72 (HitMachine[bot], Issue #3): INCA-Timeout-Erstfix – `_inca_last_good`-Cache (fehlender Parameter behält letzten guten Wert). Der Kombi-Call-Ansatz in v0.9.74 baut darauf auf.*

### 🎯 Roadmap → v1.0.0 (öffentliches GitHub-Release) — `@hitmachine`
*(Offenes Thema, als Testfall für das Hitmachine-Projekt markiert.)*
- v0.9.70 im Langzeittest bestätigen (siehe AGENTS.md „Was noch aussteht"). Wenn stabil: **nächster und letzter Schritt ist das 1.0-Release** – danach wird das Plugin öffentlich über GitHub für andere Nutzer bereitgestellt.
- **Beim 1.0-Release:** die komplette `CHANGELOG.md`-Historie der 0.9.x-Versionen **entfernen** und durch **einen** Eintrag ersetzen: `## [1.0.0] – <Datum>  Erstveröffentlichung` mit einer Feature-Zusammenfassung (GeoSphere-Warnungen + INCA-Nowcast + TAWES-360°-Korrelation → MQTT, Multi-Source-Alarm-Fusion, Konfidenz-Scoring, Notification-Gates, Autostart/Watchdog). Alle bisherigen Releases = „Release 1".
- Erst 1.0 taggen/pushen wenn der User es explizit freigibt.

---

## Sync-Instruktionen

1. **Beim Start:** `AGENTS.md` lesen – dort steht der aktuelle Projektzustand.
2. **Beim Abschluss / Wechsel zu Gemini:** `AGENTS.md` UND `gemini.md` aktualisieren.

---

## Architektur & Standards (v0.9.x)

### Mehrsprachigkeit (i18n)
- **PHP:** Nutzt `LBSystem::readlanguage("language.ini")`. Sprachdateien in `templates/lang/`.
- **Python:** Alle MQTT-Klartexte und Notifications über das `L`-Dictionary (inline in daemon.py).

### MQTT Topic Struktur
- Präfix: `unwetter/` (konfigurierbar)
- **System:** `status`, `status/last_seen`, `status/zamg_ok`, `status/inca_ok`, `status/tawes_ok`, `status/api_fehler`, `status/api_ok`, `status/mqtt_reconnects`, `letzter_abruf_datum`, `letzter_abruf_epoch`
- **ZAMG:** `zamg/{typ}/{subtopic}` (Typen: wind, regen, gewitter, hagel, schnee, glatteis, hitze, kaelte)
- **INCA:** `inca/{parameter}` (Topics: `inca/fx`, `inca/ff`, `inca/rr`, `inca/pt`, `inca/fx_max_30min`, `inca/fx_max_60min`, `inca/regen_alarm`, `inca/minuten_bis_regen`, ...)
- **TAWES:** `tawes/{parameter}` (inkl. `wind_kaskade`, `wind_kaskade_eta_min`, `wind_kaskade_speed_kmh`, `regen_eta_min`, `front_speed_kmh`, `druck_trend`, `stationen_anzahl`, `api_ok`, `stale`)
- **Alarm:** `alarm/{kategorie}` (gesamt, wind, regen, gewitter, hagel, schnee, stufe, entwarnung, konfidenz, eta_min, regen_trend, wind_quelle, regen_quelle, zusammenfassung)
- **Notification:** `notification/alle`, `notification/inca`, `notification/tawes`, `notification/tageswarnung`, `notification/geosphere`

### APIs (KRITISCH – URL-Parameter genau beachten!)
- **ZAMG:** `https://warnungen.zamg.at/wsapp/api/getWarningsForCoords?lat=LAT&lon=LON&lang=de`
- **INCA:** `https://dataset.api.hub.geosphere.at/v1/timeseries/forecast/nowcast-v1-15min-1km?lat_lon=LAT%2CLON&parameters=ff,fx,rr,pt&output_format=geojson`
  - ⚠️ `lat_lon=LAT%2CLON` (URL-encoded Komma!) – NICHT `lat=LAT&lon=LON` (gibt 422!)
  - ⚠️ **EIN kombinierter Abruf** für alle 4 Parameter (`parameters=ff,fx,rr,pt`), `fetch_json(..., retries=2, timeout=25)` (v0.9.74). NICHT auf 4 parallele Einzel-Calls zurückändern – das produzierte im Live-Log Dauer-Timeouts + HTTP 503 „failure to get a peer from the ring-balancer" (Überlast).
  - ⚠️ `output_format=geojson` beibehalten
  - Antwortstruktur wie TAWES: `features[0].properties.parameters.{ff,fx,rr,pt}.data`. Fehlt ein Parameter → `_fehler`-Liste, `_inca_last_good`-Cache liefert den letzten guten Wert; `data`/Antwort komplett leer → `return None`.
- **TAWES current:** `...station/current/tawes-v1-10min?parameters=RR,FF,FFX,DD,P,RF&{station_ids}&output_format=geojson`
  - ⚠️ Liefert die **letzten 2** 10-Min-Slots. Stationen melden zeitversetzt → `fetch_tawes_data()` merged beide Slots je Station+Parameter zum jüngsten Nicht-None-Wert (v0.9.74). NICHT auf `last = p[-1]` zurückändern – das war die Ursache für den leeren Windkegel.
- **TAWES historical:** `...historical/tawes-v1-10min?...&start=YYYY-MM-DDTHH:MMZ&end=YYYY-MM-DDTHH:MMZ&output_format=geojson` (beide + Z-Suffix!)
- **Geocoding:** Nominatim via `ajax.php`

### INCA Feldnamen (KRITISCH!)
- **Return-Dict aus `fetch_inca()`:** `ff_jetzt`, `fx_jetzt`, `rr_jetzt`, `pt_jetzt` (MIT `_jetzt` Suffix!)
- **MQTT Topics:** `inca/ff`, `inca/fx`, `inca/rr`, `inca/pt` (publish_all() mapped)
- **state.json:** speichert `ff_jetzt` etc. – index.php liest diese direkt
- Weitere Keys: `rr_max_30min`, `rr_max_60min`, `fx_max_30min`, `fx_max_60min`, `pt_name`, `pt_bald_name`, `minuten_bis_regen`, `regen_alarm`, ...
- NIEMALS `fx`/`ff`/`rr`/`pt` (ohne `_jetzt`) in inca-Dict zurückgeben – index.php zeigt dann 0!

### state.json Struktur (index.php liest diese!)
- **Top-Level:** `letztes_update`, `letzter_abruf_epoch`, `status`, `akutwarnung`, `irgendwas_aktiv`, `max_stufe`, `zamg_letztes_update`, `inca_letztes_update`, `tawes_letztes_update`, `notification_alle`, `notification_tageswarnung`
- **`trend{}`:** `{regen, eta_min, konfidenz, n_zyklen}`
- **Nested:** `zamg{}`, `inca{}` (mit `ff_jetzt`, `rr_max_30min` etc.), `alarm{}`, `tawes{}` (inkl. `alle_stationen`!, `wind_kaskade`, `druck_trend`, `wind_kaskade_speed_kmh`, `front_speed_kmh`)
- `alle_stationen` MUSS in state.json enthalten sein – index.php line 318 zeigt Stationsliste

### Notification Spam-Schutz (KRITISCH – nie entfernen!)

**Zwei getrennte Gate-Mechanismen (ab v0.9.56, überarbeitet v0.9.70):**

**`alarm/zusammenfassung` – Level-Gate + Inhalts-Gate + Heartbeat (v0.9.70):** `_prev_alarm_gesamt = -1`, `_prev_zusammenfassung = ''`, `_prev_zusammenfassung_ts = 0.0`
- Publish wenn: `first` (Daemon-Start, bedingungsloser Resync) ODER `alarm/gesamt` ändert sich ODER der Text ändert sich ODER 30-Min-Heartbeat
- **Gate-State wird NUR bei erfolgreichem `publish()` fortgeschrieben** – `publish()` gibt bei getrenntem MQTT `False` zurück; ein verlorener Publish darf `_prev_alarm_gesamt` NICHT weiterzählen (sonst hängt die retained Message für immer – v0.9.70-Bug)
- Bei `alarm == 0`: leerer String (löscht retained Message), NICHT `'–'`
- Level-Gate weiterhin primär (stabiler Statustext für Loxone); Inhalts-Gate + Heartbeat sind die Selbstheilung gegen verlorene Publishes

**`notification/alle`, `notification/tawes`, `notification/inca` – Inhalts-Gate:**
- `_prev_notif_alle`, `_prev_notif_tawes`, `_prev_notif_inca` (Globals, init '')
- Publish wenn sich der gerundete Text ändert; `notification/alle` zusätzlich 30-Min-Heartbeat
- Dank Rundungshelfer (`_nkm` 10 km/h, `_nmm` 10 mm/h, `_neta` 5 min) kein Spam bei Kleinschwankungen
- Level-Change OHNE Textänderung → kein redundanter Publish

**State-Wiederherstellung beim Start (v0.9.49 – KRITISCH!):**
- In `run()` wird nach `st = load_state()` sofort `_prev_alarm_gesamt` aus `state.json` (alarm.gesamt) gelesen
- Verhindert false-positive "Level-Änderung" nach Daemon-Neustart (RC=7 Self-Healing, Watchdog, Tagesrestart)
- Ohne Wiederherstellung: Neustart sieht -1 → alarm=1 → "Änderung" → Re-Publish trotz gleichem Level

**Rundungs-Helfer** (direkt nach `_fx_al` definiert):
- `_nkm(v)`: Wind → 10 km/h-Schritte (41→40, 45→50)
- `_nmm(v)`: Regen → 10 mm/h-Schritte (14→10, 15→20)
- `_neta(v)`: ETA → 5-Minuten-Schritte (47→45, 48→50)
- Diese Funktionen in `_notification_inca()`, `_notification_tawes()` und `build_alarm()` (zusammenfassung) verwenden
- **Alarm-Berechnung NICHT runden** – nur Notification-Texte

### Wind-Kaskade (konfigurierbar seit v0.9.44, mind. 2 Stationen seit v0.9.52, Fresh-Gate seit v0.9.70)
- Config: `[TAWES] WIND_KASKADE_SCHWELLE_PCT=70` (Bereich 30–100)
- Global: `TAWES_KASKADE_PCT = max(30, min(100, int(get_cfg('TAWES', 'WIND_KASKADE_SCHWELLE_PCT', '70'))))`
- In `correlate_tawes()`: `if len(kask_st) >= 2:` – mind. 2 Stationen mit Böen ≥ `BOEN_ALARM * (TAWES_KASKADE_PCT/100)` UND +15% Anstieg in 20 Min
- `recent`/`earlier` filtern `None` heraus (nicht `or 0`!) – Messlücke darf die Baseline nicht künstlich senken (v0.9.70)
- 1 Station allein reicht NICHT – lokales Phänomen / Messartefakt möglich
- **`_kaskade_konsistenz` nur bei frischem TAWES-Abruf (`tawes_fresh`) verändern** – `build_alarm()` läuft jeden `INTERVAL` (300s), TAWES nur alle `TAWES_INTERVAL` (480s). Auf Zwischenzyklen wird dasselbe gecachte `tawes`-Dict verarbeitet → ohne Fresh-Gate feuerte der Alarm nach EINER Erkennung (v0.9.70-Fix)
- **Veraltete TAWES-Daten** (`tawes_stale`: Alter > 2×`TAWES_INTERVAL` ODER aus `state.json` restauriert + noch nie frisch): `build_alarm()` setzt `t = {}` → alle TAWES-Signale ignoriert, `_kaskade_konsistenz = 0`
- ETA `-1` (unbekannt) → strengeres Konsistenz-Gate: 3 statt 2 Zyklen
- Neustart-Restore: `_kaskade_konsistenz = 1` (nicht 2) – eine frische Bestätigung nötig
- Einstellbar über Slider in app_settings.php → TAWES 360°-Karte

### LoxBerry Logging
- **Daemon:** Eigener `RotatingFileHandler` (max 10 MB, 3 Backups) – loxberry.log.Logger NIEMALS verwenden!
- **Session-Files:** in `DATADIR/logs/` (NICHT LOGDIR – log_maint.pl löscht rekursiv!)
- **Rotation:** `max_log_files=7` Session-Dateien (pro Daemon-Start), dazu FileHandler-Rotation auf 10 MB
- **Viewer:** `LBWeb::logfile_button_html(...)` in PHP

---

## LoxBerry Plugin Framework – Pflicht-Regeln

### Pfade (NIEMALS hardcoden)
- Immer `REPLACELBHOMEDIR` und `REPLACELBPPLUGINDIR` verwenden.

### Log-Format
Standard LoxBerry Tags (`<OK>`, `<ERR>`, `<LOGSTART>`, etc.) sind zwingend für den Viewer.

### Persistence
`postinstall.sh` darf die `unwetter4lox.cfg` niemals überschreiben, wenn sie bereits existiert.

---

## Kritische Implementierungs-Details (v0.9.x)

### Alarm-Level Schema
- **0** Ruhig / **1** Vorsicht / **2** Warnung / **3** Extrem
- ZAMG: Gelb→1, Orange→2, Rot/Lila→3
- INCA/TAWES: **1×Schwellwert→1, 2×→2, 3×→3** (ALLE Level erreichbar!)
- Wind: INCA verwendet `fx_max_60min` direkt; TAWES braucht Konsens (`sturm_upstream=1`) oder Kaskade
- Regen: INCA `rr_jetzt`/`rr_max_30min` und TAWES `regen_upstream_mm` gegen 1×/2×/3× REGEN_ALARM
- `aktiv`-Flag beeinflusst Level NICHT
- **Regen-Upstream-Konsens:** `reg_up=1` erst nach Konsens-Check (`len(r_start) >= _regen_min_konsens`), NICHT sofort bei erster Station!

### MQTT-Robustheit (v0.9.9 – KRITISCH!)
- `mqtt_connect()` wird NUR EINMAL beim Daemon-Start aufgerufen
- `loop_start()` + `reconnect_delay_set(30, 300)` – paho übernimmt alle Reconnects automatisch
- KEIN `mqtt_connect()` im Main-Loop außer Hard-Reset nach 600s Disconnect (Cooldown 900s)
- **AUSNAHME (v0.9.70): Erst-Connect-Retry.** Wenn `mqtt_connect()` beim Start synchron scheitert (Broker beim Boot noch nicht da → `ConnectionRefusedError`), läuft `loop_start()` NIE → kein Auto-Reconnect. Solange `_mqtt_connect_time == 0.0` wird `mqtt_connect()` im Main-Loop aktiv wiederholt (Cooldown 60s via `_last_connect_retry`).
- **`publish()` gibt bei getrenntem MQTT `False` zurück (qos=0, keine Queue).** Aufrufer die Gate-State fortschreiben (`alarm/zusammenfassung`, `notification/*`) MÜSSEN den Rückgabewert prüfen und `_prev_*` nur bei `True` setzen (v0.9.70 – sonst hängt die retained Message für immer).
- **`_on_connect()` leert `_last_mqtt_error_text`** bei jedem erfolgreichen (Re-)Connect (sonst hängt `status/mqtt_fehler` nach dem ersten Blip).
- **RC=7-Serie** wird erst als beendet markiert wenn 120s stabil UND seit dem Disconnect wieder ein Publish erfolgreich war (`_last_successful_publish > _first_disco_time`).
- **RC=7 = `MQTT_ERR_CONN_LOST`** (paho-Code, NICHT "Not authorized"!) = anderer Client übernimmt Session
- **Client-ID: `_MQTT_CLIENT_ID = f"Unwetter4Lox-{hostname}"`** – lesbarer Name im Broker, stabil über Neustarts
  - RC=7-Schutz übernimmt fcntl.flock (nie zwei Instanzen gleichzeitig) – kein PID-Suffix mehr nötig
  - NIEMALS auf fixen String ohne Hostname zurückändern – Konflikte wenn mehrere LoxBerry im Netz!
- Self-Healing: Nach 10 Min Dauertrennung → `sys.exit(2)`, Watchdog startet neu
- **Hard-Reset-Cooldown:** `_last_hard_reset` (global) – `mqtt_connect()` höchstens alle 15 Min (Cooldown 900s)
- **Startup:** pgrep nach anderen Instanzen + SIGTERM – verhindert Duplikat-Instanz

### INCA Kombi-Abruf (v0.9.74 – vorher „Parallel-Abruf" v0.9.9–v0.9.72)
- fetch_inca() macht **einen** `fetch_json(url, 'INCA', retries=2, timeout=25)` mit `parameters=ff,fx,rr,pt`. Kein ThreadPoolExecutor mehr.
- Grund: Live-Log 2026-09-09 zeigte trotz v0.9.72 (15s/2 Retry) weiter „read operation timed out" + HTTP 503 „ring-balancer". 4 gleichzeitige Requests derselben IP = 4× Last.
- Parsen: `_params0 = data['features'][0]['properties']['parameters']`, dann pro `param` `_params0.get(param, {}).get('data', [])`. Leer/fehlend → `_fehler`-Liste. `data` komplett leer → `return None`.
- **`_inca_last_good` Cache (v0.9.72, KRITISCH – bleibt!):** `res` wird aus `dict(_inca_last_good)` initialisiert, NICHT hart auf `0.0`/`255`. Fehlt ein Parameter in der (kombinierten) Antwort, behält das betroffene Feld den zuletzt erfolgreich abgerufenen Wert. `_INCA_PARAM_FELDER` mappt Parameter → betroffene `res`-Keys; Cache-Update NUR bei erfolgreichem Parse. Transiente „in diesem Zyklus erkannt"-Felder (`minuten_bis_regen`, `bald_regen`, `pt_bald`, `pt_bald_name`, `bald_hagel`, `bald_graupel`) werden bei jedem ERFOLGREICHEN Abruf explizit zurückgesetzt, bevor sie neu gesucht werden.

### API-Fehler-Toleranz (v0.9.70, Streak-Limits v0.9.74)
- `fetch_json(url, provider, retries=2, timeout=22)` – 1–2 Retries mit Backoff bei Timeout/5xx/429; 4xx (außer 429) → sofort abbrechen
- **Fehler-Streak pro Quelle:** `_fail_streak = {'zamg':0,'inca':0,'tawes':0}`, Limits `_FAIL_STREAK_LIMIT = {'zamg':3,'inca':4,'tawes':3}` – `status`, `status/api_fehler`, `status/*_ok` melden "Fehler" erst ab so vielen aufeinanderfolgenden Fehlversuchen; bei Erfolg Reset. INCA höher, weil die GeoSphere-Nowcast-API notorisch flakey ist. Bis dahin: alte Daten weiterverwenden, `status='OK'`.
- Deaktivierte Quellen (`*_ENABLED=0`) melden nie einen Fehler.

### Linreg-Slope (v0.9.48 Fix – KRITISCH!)
- `_linreg_slope(series)`: Guard ist `if n < 2` (NICHT `n < 4`!)
- Mit n<4 feuerten Trend-ETA und Beschleunigungserkennung (`stark_zunehmend`) NIE

### _parse_iso() – gibt int zurück!
- Gibt `int` (Unix-Timestamp) zurück, KEIN `datetime`-Objekt
- Vergleiche IMMER als: `t <= now.timestamp() + 1800` (NICHT `t.timestamp()`)

### Update-Lifecycle (KRITISCH!)
LoxBerry führt Installationsskripte in dieser Reihenfolge aus:
1. **preupgrade.sh**: Config-Backup nach /tmp + Daemon stoppen
2. **[LoxBerry: Dateien löschen/installieren]**
3. **postinstall.sh** (loxberry, VOR postroot!): `pip3 install paho-mqtt` als Fallback (`python3-paho-mqtt` kommt via `apt/apt.txt`), default-config (Erstinstall), chmod, TAWES-cache löschen – **KEIN Daemon-Start** (kein sudo, kein LAT/LON da Config noch nicht restored!)
4. **postroot.sh** (root): sudoers, Config-Restore aus /tmp, Enable-Marker-Restore, chmod, cron, **Daemon starten wenn vorher aktiviert / Erstinstallation** (runuser, NIEMALS als Root!)

⚠️ NIEMALS Daemon-Start in postinstall.sh!
⚠️ NIEMALS Daemon-Fallback als Root in postroot.sh!

### Autostart & Watchdog (postroot.sh) – v0.9.70
- **Enable-Marker `data/plugins/unwetter4lox/daemon.enabled`**: `daemon start` legt an, `daemon stop` entfernt (expliziter User-Stop), `daemon restart` / `_stop_all` fassen ihn NICHT an. ALLE Cron-Jobs (`@reboot`, `03:00`, beide Watchdogs) prüfen ihn zuerst → ein per UI gestopptes Plugin wird von Reboot/Watchdog NICHT wieder gestartet.
- `postroot.sh` startet den Daemon nach Installation/Update wie bisher (sofern LAT/LON gesetzt) – `daemon start` legt dabei den Marker (neu) an. Ein Plugin-**Update** reaktiviert ein gestopptes Plugin also (bewusste Aktion); nur Reboot/Watchdog respektieren den Stop.
- `preupgrade.sh` verwendet NICHT `daemon stop` (das würde den Marker löschen) – direkter PID/pkill.
- `/etc/cron.d/unwetter4lox` (root-owned, Update-sicher) enthält:
  - `@reboot`: Autostart 120s nach Systemstart (nur wenn Enable-Marker da)
  - `0 3 * * *`: Täglicher `restart` um **03:00 Uhr** (NICHT `stop; start` – ein fehlschlagender Start darf den Daemon nicht dauerhaft ausschalten)
  - `1-59/5 * * * *`: **Liveness-Watchdog** – `! pgrep -f unwetter4lox_daemon.py` (NICHT mehr `[ -f PIDFILE ] && kill -0`!), 15s Wartezeit + pgrep-Doppelcheck, `rm daemon.pid` + `start`
  - `3-59/5 * * * *`: **Hänge-Watchdog** – Prozess lebt aber `state.json` > 20 Min alt (Deadlock) → `restart`
- **`sys.exit(2)` (RC=7-Self-Healing) löscht die PID-Datei NICHT** (sonst greift der PID-basierte Teil des Watchdogs nicht; stale PID → `kill -0` schlägt fehl, `pgrep` findet nichts → Neustart)
- `uninstall/uninstall` räumt `/etc/cron.d/unwetter4lox` + `/tmp`-Backups + laufende Prozesse auf

### TAWES RR Einheit
TAWES API liefert `RR` in **mm/10min** (nicht mm/h!). Intern mit ×6 umgerechnet. Schwellwert-Vergleiche immer in mm/h.

### TAWES Cache
`run()` löscht `tawes_stations.json` beim Daemon-Start automatisch. Stationen werden immer frisch geladen.

### TAWES `current`-Endpoint: Mehrslot-Merge (v0.9.74 – KRITISCH!)
`station/current/tawes-v1-10min` liefert die **letzten 2** 10-Min-Slots. Stationen melden zeitversetzt → ~50 % haben nur im ersten Slot Werte, der Rest nur im zweiten. `fetch_tawes_data()` merged in der `duration_min==0`-Branch pro Station+Parameter (`RR/FF/FFX/DD/P/RF`) zum **jüngsten Nicht-None-Wert** über beide Slots; `merged['ts']` = jüngster beitragender Slot; 30-Min-Altersgrenze bleibt. Stationen ohne RR/FF/FFX in beiden Slots fallen raus. **NICHT auf `last = p[-1]` zurückändern** – das war die Ursache für „zu wenige Stationen im Windkegel" / „Max. Böen upstream 0.0 km/h" trotz laufender API.

### TAWES ID-Matching (`_canon_sid`)
Nutzt **längste** Zifferngruppe (nicht letzte!): `"ST.11035-01"` → `"11035"`.

### TAWES Konsens-Schwelle
- `MAX_STATIONS` (Standard 25): Anzahl Stationen pro API-Abruf.
- `MIN_ALARM_PROZENT` (Standard 30): % der Upstream-Tal-Stationen (absolut mind. 2).
- **Konsens-Berechnung:** `math.ceil` (NICHT `round` – Banker's Rounding Bug!)
- Wind-Kaskade: Erkennt gestaffelte Böen (mind. 2 Stationen!) → `alarm/wind=1` als Vorwarnung auch ohne Konsens.
- Alpine Stationen (>konfigurierte Seehöhe) aus Konsens ausgeschlossen.

### TAWES Lokal-Regen Radius
- Anzeigeradius 40km (Log, UI). Alarmradius 25km (`regen_lokal_mm` → `alarm/regen`).
- Stationen 25–40km erscheinen im Log aber lösen keinen Alarm aus.

### TAWES Buffer-Fenster
- `REGEN_PUFFER_FENSTER = 3` (30min): `regen_upstream` nur letzte 30min.
- `WIND_KASKADE_FENSTER = 6` (60min): Wind-Kaskade nur letzte 60min.

### Notification-Gate (v0.9.70)
- `alarm/zusammenfassung`: Level-Gate + Inhalts-Gate + 30-Min-Heartbeat + `first`-Resync; State nur bei `publish()==True` fortschreiben
- `notification/alle`: **Level-Gate + 30-Min-Heartbeat** (+ `first`-Resync); State nur bei `publish()==True`
- `notification/tawes`, `notification/inca`: **Inhalts-Gate + 30-Min-Mindestabstand**; State nur bei `publish()==True`
- `alarm/wind_quelle`, `alarm/regen_quelle`: immer gesendet (Diagnose-Topics)
- `notification/geosphere`: immer aktiv (ZAMG jeder Zyklus)
- Bei `alarm == 0`: leerer String → löscht retained Message im Broker
- `alarm/entwarnung` (0/1): einmalig `1` bei Übergang alarm ≥1 → 0

### common.php – Plugin-Version
- Liest `plugin.cfg` aus `$lbpplugindir . '/plugin.cfg'` (NICHT `$lbpconfigdir`!)
- Fallback: `dirname($lbpconfigdir) . '/plugin.cfg'`

### ZIP-Erstellung (Windows)
Immer `build_zip.ps1 -Version X.X.X` verwenden. NICHT `Compress-Archive` (erzeugt Backslashes → LoxBerry bricht ab).
**Namenskonvention: `unwetter4Lox-V.X.X.X.zip`** (z.B. `unwetter4Lox-V.0.9.48.zip`)

### Release-ZIP via GitHub Actions (v0.9.73 – KRITISCH!)
`.github/workflows/release.yml` baut bei jedem `v*`-Tag-Push eine eigene, in sich geschlossene Staging-/ZIP-Logik – **referenziert `create-plugin-zip.sh` NICHT mehr**. Diese Datei steht bewusst in `.gitignore` (lokale Entwickler-Hilfsdatei) und existiert im CI-Checkout nie; ein `chmod +x` darauf brach den gesamten Release-Job vor dem eigentlichen ZIP-Build ab (kein Release/ZIP wurde je erzeugt). NIEMALS wieder ein Skript referenzieren, das nicht im Repo committet ist.

### Commit Messages (ÖFFENTLICHES REPO!)
NIEMALS "Claude", "Gemini", "AGENTS", "AI" oder ähnliches in Commit-Messages erwähnen!
