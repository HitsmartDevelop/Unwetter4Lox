# Projektwissen – Unwetter4Lox

Dauerhafte Erkenntnisse für alle KIs (Stand 28.12.2026). Regeln stehen in `AGENTS.md`.
Neues Wissen hier ergänzen, Veraltetes korrigieren. Keine Zugangsdaten.
Vor dem Verlassen auf Datei- oder Versionsangaben am Code prüfen.

## Zusammenarbeit
- HitMachine committet selbstständig auf `master`. Vor jeder Sitzung `git fetch`; bei Kollision rebasen, nie überschreiben.

## Release 1.0
- Nur mit ausdrücklicher Freigabe. Ablauf (CHANGELOG zusammenfassen) steht in `docs/regeln.md`; Version in `DAEMON_VERSION`, `plugin.cfg` und README setzen.

## LoxBerry-Fehlersuche
- Der Log-Viewer mit `format=template` kann hängen; `logfile.cgi?logfile=<Pfad>&format=raw` liefert den Text direkt.
- Bei Loglevel ERROR stehen nur `<ERR>`-Zeilen im Log; für INFO/DEBUG den Loglevel anheben.
