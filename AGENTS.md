<!-- hitmachine-leitdatei type=automation v=3 -->
# Unwetter4Lox – Regeln für alle KIs

> Einzige Regeldatei; `CLAUDE.md` und `GEMINI.md` verweisen hierher. Stand: `STATUS.md`.

## Branch: nur `master`

Bis Stefan etwas anderes sagt, gibt es nur `master`: kein dauerhafter `dev`-Branch. Kurze Arbeitsbranches (PR, HitMachine)
sofort mergen und löschen. Was auf `master` landet, gilt und rollt aus (wo ein Deployment dranhängt), daher vorher alle Prüfungen grün.

## Was das Projekt ist

LoxBerry-Plugin: österreichische Unwetterwarnungen (GeoSphere + INCA + TAWES 360°) → MQTT → Loxone. **Öffentliches Repo.**

## Stand und Übergabe (verbindlich für jede KI)

- **Zu Beginn:** `STATUS.md` lesen. **Vor dem Ende:** dort Stand und Hinweise (keine To-Dos) aktualisieren
  (ersetzen statt anhängen, höchstens 60 eigene Zeilen; „Aufgaben aus HitMachine“ nicht ändern) und mitcommitten.
- `AGENTS.md` enthält nur Regeln und dauerhafte Fakten (unter 8 KB). Offene Aufgaben sind GitHub Issues.
- Es zählt, was gepusht ist: andere Geräte und KIs sehen nur das.
- **Vor jedem Push:** `python -m pytest tests` über das ganze Projekt, ungefiltert (kein `| head`, `| grep`, `|| true`); es zählt Exit-Code 0. Bricht die Prüfung an einer anderen Datei ab, diese zuerst bereinigen oder melden, nie überspringen.

## Immer-Ablauf (vor jedem Abschluss, ohne Aufforderung)

1. Tests laufen lassen: `python -m pytest tests`.
2. Version gemeinsam erhöhen: `plugin.cfg` und `DAEMON_VERSION` in `bin/unwetter4lox_daemon.py`. `CHANGELOG.md` ergänzen.
3. `README.md` und `webfrontend/htmlauth/app_help.php` mitziehen, als zeitlose Beschreibung ohne „neu in Version …“. Versionshinweise nur in `CHANGELOG.md`.
4. **Plugin-ZIP bauen** nach jeder Code- oder Plugin-Änderung: `.\build_zip.ps1 -Version x.y.z` → `unwetter4Lox-V.x.y.z.zip`. Nie `Compress-Archive`.
5. Pfad und Version der fertigen ZIP nennen.
6. `STATUS.md` aktualisieren und im Bericht jeden Punkt oben als erledigt oder offen nennen.
7. Zu Beginn `docs/wissen.md` lesen. Neue Dauerregeln („immer“, „nie“, „ab jetzt“) und Erkenntnisse sofort ins Repo (Regel hierher, Wissen nach `docs/wissen.md`), nie nur ins Gedächtnis einer KI.

## Pflicht-Regeln (Details in `docs/regeln.md` – vor Code-Änderungen vollständig lesen)

- **Commit-Messages:** nie „Claude“, „Gemini“, „AGENTS“, „AI“ o. Ä. erwähnen, keine Attributionszeilen (auf Deutsch, neutral).
- Pfade nie hart codieren; `postinstall.sh` überschreibt nie die Config; kein Daemon-Start in `postinstall.sh`, nie als root.
- Logger: eigener `RotatingFileHandler`, Logs in `DATADIR/logs/`.
- MQTT: nur ein `mqtt_connect()` (Ausnahme Erst-Connect-Retry); Gate-State nur bei `publish()==True` fortschreiben;
  Client-ID `Unwetter4Lox-{hostname}`.
- Notification-Spam-Schutz nie entfernen.
- INCA: ein kombinierter Abruf, `lat_lon=LAT%2CLON`, Felder `*_jetzt`, `_inca_last_good` behalten.
- TAWES: beide 10-Min-Slots je Station mergen; `RR` ist mm/10 min.
- `_linreg_slope`: Guard `n < 2`; `_parse_iso()` gibt `int`.
- ZIP nur mit `build_zip.ps1`. Bleibt 0.9.x: v1.0.0 nur mit ausdrücklicher Freigabe.

## Nachschlagen

- `docs/regeln.md` (ausführliche Regeln: vor Änderungen den betroffenen Abschnitt lesen)
- `docs/verlauf.md` (bisheriger Verlauf, nur bei Bedarf und abschnittsweise lesen)

## Arbeit über HitMachine

Aufträge aus HitMachine: umsetzen und lokal committen, nicht pushen und keinen PR öffnen (macht der Orchestrator).
Nur den beauftragten Umfang ändern, weitere Funde als Issue nennen, am Ende kurz zusammenfassen.

## To-Dos

- **Jede offene Aufgabe ist ein GitHub Issue**, auch nächste Schritte und offene Probleme (vorher auf Duplikate prüfen,
  kein Freigabe-Label). `STATUS.md` und andere MD-Dateien führen keine To-Do-Listen.

<!-- hitmachine:betrieb:start -->
## Betrieb

Von HitMachine gepflegt. Bestätigte Einstufung; nicht von Hand ändern.

- Art: intern

Keine bestätigte Instanz hinterlegt.
<!-- hitmachine:betrieb:end -->
