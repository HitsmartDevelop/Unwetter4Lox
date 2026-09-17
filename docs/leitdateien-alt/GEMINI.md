# gemini.md – Unwetter4Lox Übergabe an Gemini

> **Zuerst lesen:** `AGENTS.md` für den vollständigen Projektzustand. Diese Datei ergänzt AGENTS.md mit Gemini-spezifischem Kontext.

---

## Aktueller Stand (2026-09-17, nach Claude-Session – Vollaudit)

**Version:** v0.9.78
**Versionsregel: KEIN 1.0 bis Langzeitstabilität vom User bestätigt ist!**

**Wichtig falls du an Automatisierungs-Beispielen/Doku arbeitest:** `alarm/hagel` und `alarm/schnee` haben seit v0.9.78 Wertebereich `0`–`3` (vorher `0`–`2`) – der Hagel/Schnee-Stufe-3-Cap wurde auf User-Freigabe entfernt.

Letzte Versionen:
- **v0.9.78 (2026-09-17, User-Freigabe „Nimm den Deckel raus bitte für alle"):** Der v0.9.77-Fund (Hagel/Schnee auf `min(2,...)` gedeckelt) wurde vom User bestätigt und entfernt. `a_h`/`a_s` in `build_alarm()` erreichen jetzt bei ZAMG Rot/Lila wie Wind/Regen/Gewitter Stufe 3. Doku (README, app_help.php, das ältere legacy `help.php`) auf `0`–`3` angepasst, inkl. Hinweis für Nutzer eigener Loxone-Automatisierungen (`>= 2`-Schwellen ggf. auf `>= 3` erweitern). 3 neue Tests, 139 Tests grün.
- **v0.9.77 (2026-09-17, User-Anfrage „gesamten Code auf Logikfehler/nicht gezogene Schwellwerte prüfen"):** Vollaudit gegen alle Config-Keys. `[NOTIFICATIONS] MIN_STUFE` (`MIN_STUFE_PUSH`) war geladen aber nie ausgewertet (nur 1 Treffer bei `grep -c` = eigene Definition) – Einstellungs-UI "Mindest-Alarmstufe für Notification" wirkungslos. Fix: `notification/alle` filtert jetzt danach; eigener gefilterter Level `_notify_ges` + eigenes Level-Gate `_prev_notif_alle_ges` (NICHT den rohen `_level_changed` wiederverwenden – sonst unnötiger Publish bei jedem Flip unterhalb der Schwelle). `alarm/*`, `alarm/zusammenfassung`, Detail-Notifications unverändert. "Entwarnung" nur wenn zuvor tatsächlich ≥ Mindeststufe gemeldet wurde. Zweiter Fund s.o. (Hagel/Schnee-Cap) nicht automatisch gefixt. Tests: `TestMinStufePushGate` (7 neu), 136 Tests grün. `gh` nicht authentifiziert → kein Issue.
- **v0.9.76 (2026-09-17, User-Meldung „Regen der irgendwann in X Stunden kommt oder schon da ist"):** TAWES-Physik-ETA (`eta_physik_min`, Distanz nächste Upstream-Regenstation ÷ Windgeschwindigkeit) hatte kein Sanity-Limit. Weit entfernte Station (bis 120km) + schwacher Wind (Formel ab 5 km/h) → live 585–675 Minuten, unverändert als "Ankunft in ca. X Minuten" im aktiven `alarm/zusammenfassung` gezeigt. Fix: `TAWES_REGEN_ETA_MAX_MIN` (Config `[TAWES] REGEN_ETA_MAX_MIN`, Default 180 Min) verwirft zu große Werte in `correlate_tawes()` auf `-1` – wirkt automatisch auf `tawes/regen_eta_min` + `eta_best` in `build_alarm()`. Nebenbefund: "0 mm/h bereits vor Ort" bei sehr leichtem Regen (Rundungsartefakt `_nmm()`) behoben – Mengenangabe nur noch bei sichtbarem Rundungswert. Tests: `TestRegenPhysikEtaGate` (2 neu) + 1 in `TestBuildAlarm`, 129 Tests grün.
- **v0.9.75 (2026-09-16, User-Meldung „extrem viele Meldungen nacheinander"):** `notification/geosphere` + `notification/tageswarnung` publizierten bisher JEDEN ZAMG-Zyklus (5 Min) bedingungslos, auch ohne Textänderung. Bei einer über Stunden aktiven GELB-Warnung führte das zu dutzenden fast identischen retained-MQTT-Nachrichten. Fix: gleiches Inhalts-Gate + 30-Min-Heartbeat wie `alarm/zusammenfassung` (`_prev_notif_geosphere(_ts)`, `_prev_notif_tages(_ts)`). Tests: `TestGeosphereTagesGate` (5 neu), 126 Tests grün. **Offen:** ob die Loxone-seitige Notification-Logik ("UWZ Meldung Tracker", nicht in diesem Repo) selbst ebenfalls einen Timer statt eines echten On-Change-Triggers verwendet, konnte von hier aus nicht geprüft werden – falls die Flut anhält, dort weitersuchen.
- **v0.9.74 (2026-09-09, Live-Log-Audit LoxBerry 10.0.0.157):** Zwei live bestätigte Bugs.
  1. **INCA-Timeouts trotz v0.9.72.** Log zeigte weiter `The read operation timed out` + HTTP 503 „failure to get a peer from the ring-balancer". Ursache: 4 parallele Requests derselben IP = 4× Last. Fix: **ein** kombinierter Abruf `parameters=ff,fx,rr,pt`, `timeout=25`, `retries=2`. `ThreadPoolExecutor`/`as_completed` raus. `_inca_last_good`-Cache aus v0.9.72 bleibt (fehlender Parameter → letzter guter Wert). INCA-Fehler-Streak 3→4 (`_FAIL_STREAK_LIMIT`).
  2. **Leerer Windkegel.** TAWES-`current` liefert 2 Zehn-Minuten-Slots, Stationen melden zeitversetzt. Code nahm `p[-1]` → ~50 % „keine Daten". Jetzt: beide Slots je Station+Parameter zum jüngsten Nicht-None-Wert mergen (`fetch_tawes_data`).
  - `TestIncaTimeoutResilienz` auf Kombi-Abruf umgestellt, `TestTawesMehrslotMerge` neu. `gh` hier nicht authentifiziert → kein Issue.
- **v0.9.73 (2026-09-08, `HitMachine[bot]`, Issue #3):** Kein Release-ZIP wurde je erzeugt – `.github/workflows/release.yml` scheiterte bei jedem `v*`-Tag-Push an `chmod +x create-plugin-zip.sh`. Diese Datei ist laut `.gitignore` bewusst eine lokale, nicht versionierte Entwickler-Hilfsdatei und existierte im CI-Checkout nie; der fehlgeschlagene `chmod` brach den gesamten Release-Job vor dem eigentlichen ZIP-Build ab. Fix: Aufruf + Referenz entfernt, der Workflow enthält die komplette Staging-/ZIP-Logik ohnehin bereits selbst. Lokal mit identischer Logik nachgebaut (42 Dateien, gültiges ZIP) – keine Codeänderung an `daemon.py`, Tests unverändert grün.
- **v0.9.72 (2026-09-07, `HitMachine[bot]`, Issue #3):** Log zeigte laufend `HTTP INCA ff/fx/rr/pt: The read operation timed out` – GeoSphere-Nowcast-API antwortet einzelne Parameter im Praxisbetrieb gelegentlich erst nach >12s. Fix: `fetch_json` für INCA 15s Timeout + 2 Retries (vorher 12s/1, Gesamt-Deadline 35s→60s). Zusätzlich latenten Bug behoben: `fetch_inca()` initialisierte bei jedem Aufruf alle Felder hart auf 0.0/255 und überschrieb sie nur bei Erfolg – scheiterte nur EIN Parameter (z.B. `ff`), fiel dessen Wert auf 0 zurück, obwohl die anderen 3 Parameter im selben Zyklus erfolgreich neue Daten geliefert hatten. Jetzt `_inca_last_good`-Cache: `res` wird aus dem letzten bekannt-guten Zustand initialisiert, ein Fehlschlag verändert die betroffenen Felder nicht mehr (Erfolg überschreibt weiterhin korrekt, inkl. Rücksetzen transienter Felder wie `minuten_bis_regen`). 114 Tests grün.
- **v0.9.71 (2026-09-04, `HitMachine[bot]`, Issue #2):** Regressionstests `TestZusammenfassungGate` für das `alarm/zusammenfassung`-Leerstring-/Heartbeat-Gate. Keine Änderung am Fix selbst (der ist in v0.9.70). 103 Tests grün.
- **v0.9.70 (2026-08-29):** Multi-Agenten-Audit. Drei Problemklassen behoben (Details in CHANGELOG.md + AGENTS.md „Aktueller Fokus"):
  1. `alarm/zusammenfassung`/`notification/alle` hingen dauerhaft auf altem Text – Gate-State wurde bei verlorenem `publish()` trotzdem fortgeschrieben. Jetzt: State nur bei `publish()==True`, `alarm/zusammenfassung` zusätzlich Inhalts-Gate + 30-Min-Heartbeat + `first`-Resync. Leerer String statt `'–'` bei alarm=0.
  2. Phantom-Böen – `_kaskade_konsistenz` zählte auf gecachten TAWES-Daten hoch (v0.9.69-Gate wirkungslos). Jetzt `build_alarm(..., tawes_fresh, tawes_stale)`: Zähler nur bei frischem TAWES, veraltete TAWES-Daten → `t = {}`. `_dv()` mit `max_age_s`, verspätete Punkte (>30 Min) verworfen, Kaskade-`None`-Filter, INCA-Wind-Persistenz (`fx_alarm_persist`), Regen-Konsens Alpin-Filter.
  3. Restart – Enable-Marker `data/plugins/unwetter4lox/daemon.enabled` (`start`/`stop`), Watchdog auf `pgrep -f`, Hänge-Watchdog (state.json > 20 Min), `sys.exit(2)` behält PID, Erst-Connect-Retry. `preupgrade.sh` kein `daemon stop` mehr. `uninstall` räumt Cron/tmp. `apt.txt` + `python3-paho-mqtt`. `AUTOMATIC_UPDATES=false`.
  Dazu: API-Fehler-Streak (`_fail_streak`, erst ab 3 Fehlversuchen `status`-Fehler), `fetch_json(retries=2)`, `_on_connect` leert `_last_mqtt_error_text`, `save_state` NaN-sicher, ZAMG unparsebare Startzeit → skip. 109 Tests grün (14 neu).
- **v0.9.68 (2026-07-06):** Banker's Rounding Fix – `_nkm()`/`_nmm()` via `int(v/10 + 0.5)*10` statt `round()` (Python rundet 4.5→4, nicht 4.5→5)
- **v0.9.67 (2026-07-06):** `notification/alle` nur noch bei Level-Wechsel oder 30-Min-Heartbeat – Textänderungen bei gleichem Level (ETA-Drift, Richtungswechsel W→WNW) vollständig unterdrückt
- **v0.9.66 (2026-07-06):** Notification-Spam-Drosselung – `notification/tawes` + `notification/inca` 30-Min-Mindestabstand bei gleichem Alarm-Level; `_neta()` zweistufig (< 60 Min: 5-Min, ≥ 60 Min: 15-Min-Schritte)
- **v0.9.63 (2026-07-02):** MQTT Reconnect-Sturm behoben – paho Backoff 30→300s, keepalive 120s, Hard-Reset erst nach 10min

---

## Kritischste Dinge die du wissen musst

### 1. LoxBerry Script-Reihenfolge (KRITISCH!)

1. `preupgrade.sh` (loxberry): Config-Backup + Daemon stoppen
2. LoxBerry: Dateien löschen/installieren
3. `postinstall.sh` (loxberry): paho-mqtt, default-config, chmod – **KEIN Daemon-Start!**
4. `postroot.sh` (root): sudoers, Config-Restore aus /tmp, cron, **Daemon starten**

**NIEMALS Daemon-Start in postinstall.sh** – kein sudo, keine Config!

### 2. MQTT Client-ID & RC=7-Schutz (KRITISCH – nie zurückändern!)

- `_MQTT_CLIENT_ID = f"Unwetter4Lox-{hostname}"` – lesbar im Broker, stabil ohne PID
- RC=7-Schutz übernimmt `fcntl.flock` Exklusiv-Lock in `run()` – nie zwei Instanzen gleichzeitig
- NIEMALS auf fixen String ohne Hostname zurückändern – Konflikte wenn mehrere LoxBerry im Netz!
- RC=7 in paho = `MQTT_ERR_CONN_LOST` – NICHT "Not authorized"!

### 3. MQTT-Robustheit (v0.9.63 – KRITISCH, nie zurückbauen!)

```python
c.reconnect_delay_set(min_delay=30, max_delay=300)  # war 5/60 → Reconnect-Sturm!
c.connect(MQTT_BROKER, MQTT_PORT, keepalive=120)    # war 60 → zu viel PING-Traffic
```

Hard-Reset im Main-Loop:
- Nur wenn `elapsed_disco > 600` UND `(now - _last_hard_reset) > 900` (war 300/300!)
- Zombie-TCP-Watchdog nur noch Fallback bei 3600s (keepalive erkennt zombie TCP in 180s)

### 4. RC=7 Self-Healing (v0.9.34 – KRITISCH! Nicht zurückbauen!)

```python
# _first_disco_time NIEMALS in _on_connect zurücksetzen! Nur nach 120s Stabilität im Main-Loop.
total_disco = now - _first_disco_time if _first_disco_time > 0 else 0
if total_disco > 600:     # 10 Min → selbst beenden, Watchdog startet neu
    sys.exit(2)
```

### 5. Daemon-Start User (v0.9.62 – KRITISCH!)

`daemon/daemon` start-Case:
```bash
if [ "$(id -u)" -eq 0 ] && command -v runuser >/dev/null 2>&1; then
    runuser -u loxberry -- nohup $PYTHON "$DAEMON" > /dev/null 2>&1 &
else
    nohup $PYTHON "$DAEMON" > /dev/null 2>&1 &
fi
```
**Warum:** Web-UI ruft `sudo daemon start` → läuft als root → Python als root → Cron (loxberry) kann nicht SIGKILLen.

### 6. Notification Spam-Schutz (v0.9.56 + v0.9.66 + v0.9.70 + v0.9.75 + v0.9.77 – KRITISCH!)

**`alarm/zusammenfassung`** – v0.9.70: Level-Gate (primär) + Inhalts-Gate + 30-Min-Heartbeat + `first`-Resync (Daemon-Start publiziert einmal bedingungslos). Bei alarm=0 leerer String (löscht retained), NICHT `'–'`.
**`notification/alle`** – Level-Gate + 30-Min-Heartbeat + `first`-Resync. **v0.9.77:** zusätzlich `MIN_STUFE_PUSH`-Filter (`[NOTIFICATIONS] MIN_STUFE`) – Inhalt nur ab konfigurierter Mindeststufe, eigener gefilterter Level `_notify_ges`/`_prev_notif_alle_ges` als Gate-Trigger (nicht den rohen Level wiederverwenden!).
**`notification/tawes`, `/inca`** – Inhalts-Gate + 30-Min-Mindestabstand.
**`notification/geosphere`, `/tageswarnung`** (v0.9.75) – Inhalts-Gate + 30-Min-Heartbeat + `first`-Resync, gleiches Muster wie `alarm/zusammenfassung`. Vorher bedingungslos jeden ZAMG-Zyklus publiziert – Hauptursache der vom User gemeldeten Notification-Flut bei lang aktiver Warnung.
**v0.9.70-Grundregel:** `publish()` gibt bei getrenntem MQTT `False` zurück → `_prev_alarm_gesamt`/`_prev_zusammenfassung`/`_prev_notif_*`(+`_ts`) werden NUR bei `publish()==True` fortgeschrieben. Sonst hängt die retained Message für immer (war der Bug den der User gemeldet hat).

Rundungs-Helfer (nur für Notification-Texte, NICHT für Alarm-Berechnung!):
```python
def _nkm(v):  return int(float(v or 0) / 10 + 0.5) * 10   # Wind: arithm. Rundung, 45→50 (v0.9.68)
def _nmm(v):  return int(float(v or 0) / 10 + 0.5) * 10   # Regen: arithm. Rundung, 25→30 (v0.9.68)
def _neta(v):  # ETA: < 60 Min → 5-Min-Schritte, ≥ 60 Min → 15-Min-Schritte (v0.9.70: arithm. Rundung)
    v = float(v or 0)
    if v < 60: return max(5, int(v / 5 + 0.5) * 5)
    return int(v / 15 + 0.5) * 15 or 15
```

State-Restore beim Start (v0.9.49 – KRITISCH!):
```python
_prev_alarm_gesamt = int(state.get('alarm', {}).get('gesamt', -1))
# Verhindert false-positive Re-Publish nach Watchdog/Neustart
```

### 7. Wind-Kaskade (v0.9.52: mind. 2 Stationen, v0.9.69: ETA-Gate, v0.9.70: Fresh-Gate!)

- `if len(kask_st) >= 2:` – 1 Station = lokales Phänomen/Messartefakt → kein Alarm
- `recent`/`earlier` in `correlate_tawes()` filtern `None` heraus (NICHT `b.get('FFX') or 0`!) – Messlücke darf +15%-Anstieg nicht künstlich erfüllen (v0.9.70)
- **ETA-Gate:** Alarm nur wenn `wind_kaskade_eta_min <= KASKADE_ALARM_MAX_ETA` (Default 90); ETA=-1 → 3 statt 2 Konsistenz-Zyklen nötig (v0.9.70)
- **Konsistenz-Gate (v0.9.70 gefixt):** `build_alarm(..., tawes_fresh, tawes_stale)`. `_kaskade_konsistenz` NUR bei `tawes_fresh` verändern – `build_alarm` läuft jeden `INTERVAL` (300s), TAWES nur alle `TAWES_INTERVAL` (480s). Ohne Fresh-Gate zählte der Zähler auf gecachten Daten hoch → Alarm nach 1 Erkennung.
- **`tawes_stale`** (Alter > 2×`TAWES_INTERVAL` ODER aus state.json restauriert + nie frisch): `build_alarm` setzt `t = {}`, `_kaskade_konsistenz = 0`. Neustart-Restore = 1 (nicht 2).
- `KASKADE_ALARM_MAX_ETA` aus Config `[TAWES] WIND_KASKADE_MAX_ETA_MIN`, Default 90, Bereich 30-240
- `TAWES_KASKADE_PCT` aus Config `[TAWES] WIND_KASKADE_SCHWELLE_PCT`, Default 70%, Bereich 30-100%

### 7a. Regen-Physik-ETA Sanity-Gate (v0.9.76 – KRITISCH!)

`eta_physik_min` in `correlate_tawes()` = Distanz nächste Upstream-Regenstation ÷ Windgeschwindigkeit. Ohne Limit ergab das bei einer Station bis 120km (`MAX_DISTANCE_KM`) und schwachem Wind (Formel greift schon ab 5 km/h) live 585–675 Minuten – als "Ankunft in ca. X Minuten" in `alarm/zusammenfassung` angezeigt, obwohl das für eine Nowcast-Aussage sinnlos ist.

```python
if eta_physik > TAWES_REGEN_ETA_MAX_MIN:   # Default 180, Config [TAWES] REGEN_ETA_MAX_MIN
    eta_physik = -1
    eta_physik_station = ''
```

Gate sitzt direkt in `correlate_tawes()` nach der Berechnung → wirkt automatisch auf `tawes/eta_physik_min`, den Alias `tawes/regen_eta_min` UND `eta_best` in `build_alarm()` (fällt dann auf `eta_korr`/rohe INCA-`eta` zurück). **NICHT verwechseln** mit `KASKADE_ALARM_MAX_ETA` (Wind-Kaskade, Default 90) – zwei getrennte Gates.

Nebenbefund im selben Text: `_nmm(rr)` rundet auf 10er-Schritte → bei `rr` knapp über 0.1mm ergab das "0 mm/h bereits vor Ort" (widersprüchlich). Jetzt zusätzliches Gate `_nmm(rr) > 0` bzw. `_nmm(up_mm) > 0` vor der Mengenangabe.

### 7b. Autostart/Watchdog (v0.9.70)

- Enable-Marker `data/plugins/unwetter4lox/daemon.enabled`: `daemon start` legt an, `daemon stop` entfernt, `restart`/`_stop_all` NICHT. ALLE Cron-Jobs (`@reboot`, `03:00`, 2 Watchdogs) prüfen ihn zuerst.
- Watchdog-Liveness über `pgrep -f unwetter4lox_daemon.py`, NICHT `[ -f PIDFILE ] && kill -0`
- 2. Watchdog: `state.json` > 20 Min alt + Prozess lebt → `restart` (Hänge-Erkennung)
- `sys.exit(2)` (RC=7) löscht die PID-Datei NICHT mehr (sonst greift der Watchdog nicht)
- `preupgrade.sh`: KEIN `daemon stop` (löscht Marker) – direkter PID/pkill
- Erst-Connect-Retry: solange `_mqtt_connect_time == 0.0` → `mqtt_connect()` im Loop wiederholen (Cooldown 60s, `_last_connect_retry`)

### 8. INCA API URL (häufigste Fehlerquelle!)

```
RICHTIG: ?lat_lon=LAT%2CLON&parameters=ff,fx,rr,pt&output_format=geojson
FALSCH:  ?lat=LAT&lon=LON (gibt 422 Unprocessable Content)
```
v0.9.74: EIN kombinierter Abruf für alle 4 Parameter (`fetch_json(..., retries=2, timeout=25)`),
kein ThreadPoolExecutor mehr. Antwortstruktur wie TAWES: `features[0].properties.parameters.{ff,fx,rr,pt}.data`.
Fehlt ein Parameter → `_fehler`-Liste + `_inca_last_good`-Fallback; `data` komplett leer → `return None`.
NICHT auf 4 parallele Einzel-Calls zurückändern (produzierte Dauer-Timeouts + HTTP 503).

### 9. INCA Feldnamen (KRITISCH!)

`fetch_inca()` muss zurückgeben: `ff_jetzt`, `fx_jetzt`, `rr_jetzt`, `pt_jetzt` (MIT `_jetzt`!)
NICHT `ff`, `fx`, `rr`, `pt` – sonst zeigt UI 0!

### 10. Log-Architektur (KRITISCH!)

Session-Dateien in `DATADIR/logs/` – NICHT in LOGDIR (log_maint.pl Stage4 löscht rekursiv!)
`loxberry.log.Logger` NIEMALS verwenden.

### 11. `_parse_iso()` gibt int zurück!

```python
t = _parse_iso(ts)           # int (Unix-Timestamp)
if t <= now.timestamp() + 1800: ...  # RICHTIG
if t.timestamp() <= ...: ...         # FALSCH (AttributeError)
```

---

## Wichtige Dateien

- `bin/unwetter4lox_daemon.py` – Haupt-Python-Daemon (~2000 Zeilen), v0.9.70
- `daemon/daemon` – Bash-Control-Script (start/stop/restart/status) + Enable-Marker (v0.9.70)
- `config/unwetter4lox.cfg.default` – Default-Config inkl. `WIND_KASKADE_SCHWELLE_PCT=70`
- `preupgrade.sh` – Config-Backup + Daemon-Stop (direkt via PID/pkill, NICHT `daemon stop`!) VOR Update
- `postroot.sh` – sudoers, Config-Restore, cron (Enable-Marker-Gate, 2 Watchdogs), **Daemon-Start**
- `postinstall.sh` – pip3 (Fallback zu apt.txt), default-config, chmod – KEIN Daemon-Start!
- `webfrontend/htmlauth/common.php` – Header/Footer; Version via `LBSystem::pluginversion()` (v0.9.70-Fix)
- `webfrontend/htmlauth/app_status.php` – Dashboard, Deaktiviert-Hinweis
- `webfrontend/htmlauth/app_settings.php` – Einstellungen inkl. Wind-Kaskade Schwelle Slider
- `webfrontend/htmlauth/app_help.php` – Hilfe inkl. MQTT-Referenz, Spam-Schutz FAQ
- `README.md` – zeitlose Doku (KEIN Versions-Changelog darin)
- `CHANGELOG.md` – bis v0.9.70 dokumentiert (beim 1.0-Release komplett eindampfen, siehe Roadmap)
- `plugin.cfg` – VERSION=0.9.70, `AUTOMATIC_UPDATES=false`
- `apt/apt.txt` – `python3-pip` + `python3-paho-mqtt`
- `build_zip.ps1` – ZIP-Build (Windows PowerShell, IMMER statt Compress-Archive verwenden!)

---

## Was noch aussteht — `@hitmachine` (offenes Thema, Testfall für das Hitmachine-Projekt)

- `git push origin master`, danach `.\build_zip.ps1 -Version 0.9.75` auf LoxBerry installieren
- v0.9.75 im Livebetrieb beobachten: kommen bei einer lang aktiven Warnung spürbar weniger Push-Meldungen an? Falls die Flut anhält, liegt die Ursache vermutlich im Loxone-seitigen "UWZ Meldung Tracker"-Baustein (nicht in diesem Repo) – dort prüfen, ob der Trigger auf echtem MQTT-Wertwechsel basiert oder auf einem Timer, der unabhängig vom Daemon periodisch sendet.
- Live-Befund 2026-09-09 (v0.9.72/73 im Betrieb): INCA-Timeouts im Minutentakt + HTTP 503, TAWES-Windkegel chronisch leer → beides in v0.9.74 gefixt (Kombi-Abruf, Mehrslot-Merge). Im Log prüfen: keine `HTTP INCA … timed out`-Flut mehr; `TAWES-API (aktuell): N/M` mit N nahe M.

## → v1.0.0 Roadmap — `@hitmachine`

Wenn v0.9.70 im Langzeittest sauber läuft, ist der **nächste und letzte Schritt das v1.0.0-Release** – danach öffentliche GitHub-Bereitstellung für andere Nutzer.

**Beim 1.0-Release:**
- `CHANGELOG.md`: die gesamte 0.9.x-Historie **entfernen**, ersetzen durch **einen** Eintrag `## [1.0.0] – <Datum>  Erstveröffentlichung` mit Feature-Zusammenfassung. Alle bisherigen Releases = „Release 1".
- `DAEMON_VERSION`, `plugin.cfg VERSION`, README, CLAUDE.md → `1.0.0`
- Git-Tag `v1.0.0` + GitHub-Release – NUR wenn der User es explizit freigibt.

---

## Typischer Workflow

1. Änderungen in Dateien machen
2. `DAEMON_VERSION` in `daemon.py` bumpen
3. `VERSION` in `plugin.cfg` bumpen
4. `CHANGELOG.md` ergänzen
5. `README.md` Versionsnummer aktualisieren
6. `AGENTS.md` + `gemini.md` aktualisieren
7. `.\build_zip.ps1 -Version X.X.X`
8. ZIP auf LoxBerry über Plugin-Manager installieren
9. Log prüfen: "Unwetter4Lox v0.9.XX gestartet"
10. `git add ... && git commit -m "fix: v0.9.XX – ..."`
11. `git push origin master` (User muss selbst pushen wegen Schutzregel)

---

## Commit-Regeln (ÖFFENTLICHES REPO!)

**NIEMALS:** Claude, Gemini, AI, AGENTS, gemini.md in Commit-Messages!
Format: `fix: v0.9.XX – kurze Beschreibung`
