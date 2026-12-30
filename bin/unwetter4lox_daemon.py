"""Unwetter4Lox Daemon – GeoSphere (ZAMG) + INCA + TAWES 360° -> MQTT"""
DAEMON_VERSION = '0.9.85'
import os, sys, json, time, logging, configparser, urllib.request, signal, subprocess, glob, threading, math, re, traceback, socket
try: import fcntl  # Exklusiv-Lock – nur auf Linux/LoxBerry verfügbar
except ImportError: fcntl = None

# Prozessname setzen: erscheint in ss -tp / ps / top als "Unwetter4Lox" statt "python3"
try:
    with open('/proc/self/comm', 'w') as _f: _f.write('Unwetter4Lox')
except OSError:
    pass
from logging.handlers import RotatingFileHandler
from datetime import datetime, timezone, timedelta
from collections import deque

# LoxBerry SDK imports
try:
    import loxberry.log
    import loxberry.mqtt
    import loxberry.system
    LB_SDK = True
except ImportError:
    LB_SDK = False

LBHOMEDIR    = os.environ.get('LBHOMEDIR', '')
LBPPLUGINDIR = os.environ.get('LBPPLUGINDIR', 'unwetter4lox')
CONFIGDIR    = os.path.join(LBHOMEDIR, 'config', 'plugins', LBPPLUGINDIR)
DATADIR      = os.path.join(LBHOMEDIR, 'data',   'plugins', LBPPLUGINDIR)
LOGDIR       = os.path.join(LBHOMEDIR, 'log',    'plugins', LBPPLUGINDIR)

os.makedirs(DATADIR, exist_ok=True)
os.makedirs(LOGDIR,  exist_ok=True)
# Session-Log-Dateien in DATADIR speichern – LoxBerry's log_maint.pl (Stage 4) löscht
# rekursiv alle *.log Dateien unter /log/plugins/ bei Disk < 5%.
# DATADIR (/data/plugins/) ist NICHT im Scan-Pfad von log_maint.pl → sicher!
SESSIONDIR         = os.path.join(DATADIR, 'logs')
os.makedirs(SESSIONDIR, exist_ok=True)
STATE_FILE         = os.path.join(DATADIR, 'state.json')
TAWES_CACHE_FILE   = os.path.join(DATADIR, 'tawes_stations.json')
PID_FILE           = os.path.join(LOGDIR,  'daemon.pid')
LOCK_FILE          = os.path.join(LOGDIR,  'daemon.lock')

# ---------------------------------------------------------------------------
# LoxBerry Logging Initialisierung
# ---------------------------------------------------------------------------
log = None
LOGFILE = None

def _lb_level_to_python(lb_level):
    if lb_level <= 0: return 60
    if lb_level <= 2: return logging.CRITICAL
    if lb_level <= 3: return logging.ERROR
    if lb_level <= 4: return logging.WARNING
    if lb_level < 7:  return logging.INFO
    return logging.DEBUG

def get_loxberry_loglevel():
    try:
        bridge = os.path.join(LBHOMEDIR, 'bin', 'plugins', LBPPLUGINDIR, 'loglevel.pl')
        if not os.path.exists(bridge): bridge = os.path.join(os.path.dirname(__file__), 'loglevel.pl')
        res = subprocess.check_output(['perl', bridge], encoding='utf-8').strip()
        return int(res) if res.isdigit() else 6
    except: return 6

CURRENT_LOGLEVEL = get_loxberry_loglevel()

def _init_file_logger():
    """File-Logger mit LoxBerry-Tags. Session-Dateien in SESSIONDIR (Unterverzeichnis),
    damit LoxBerry-Log-Manager sie nicht löscht."""
    class LoxBerryFormatter(logging.Formatter):
        TAG_MAP = {'DEBUG': '<DEBUG>', 'INFO': '<OK>', 'WARNING': '<WARNING>', 'ERROR': '<ERR>', 'CRITICAL': '<CRIT>'}
        def format(self, record):
            tag = self.TAG_MAP.get(record.levelname, '<OK>')
            ts  = datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')
            return f'{ts} {tag} {record.getMessage()}'
    _ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    # Session-Datei im Unterverzeichnis – nicht im direkten Log-Dir (LoxBerry würde sie löschen)
    logfile = os.path.join(SESSIONDIR, f'Unwetter4Lox_Daemon_{_ts}.log')
    with open(logfile, 'w', encoding='utf-8') as _f:
        _f.write(f'{datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")} <LOGSTART> Unwetter4Lox Daemon\n')
    try:
        with open(os.path.join(LOGDIR, 'daemon.log.current'), 'w') as _f: _f.write(logfile)
    except: pass
    _make_stable_log_link(logfile)
    root = logging.getLogger()
    for h in root.handlers[:]: root.removeHandler(h)
    _fh = RotatingFileHandler(logfile, mode='a', encoding='utf-8', maxBytes=10*1024*1024, backupCount=3)
    _fh.setFormatter(LoxBerryFormatter())
    logging.basicConfig(level=_lb_level_to_python(CURRENT_LOGLEVEL), handlers=[_fh])
    return logging.getLogger('unwetter4lox'), logfile

def _make_stable_log_link(target_path):
    """Erstellt daemon.log als Symlink auf die aktuelle Session-Log-Datei.
    Ermöglicht LoxBerry logmanager.cgi stabile Pfad-Registrierung."""
    try:
        stable = os.path.join(LOGDIR, 'daemon.log')
        if os.path.exists(stable) or os.path.islink(stable):
            os.unlink(stable)
        os.symlink(target_path, stable)
    except: pass

def _cleanup_old_sessions(max_sessions=7):
    """Hält max. N Session-Log-Dateien in SESSIONDIR, löscht ältere."""
    pattern = os.path.join(SESSIONDIR, 'Unwetter4Lox_Daemon_????????_??????.log')
    existing = sorted(glob.glob(pattern), reverse=True)
    for old in existing[max_sessions - 1:]:
        try: os.remove(old)
        except OSError: pass

# Eigener File-Logger mit kontrollierter Rotation.
# LB SDK Logger wird NICHT verwendet (startet Background-Thread der Logs löscht).
_cleanup_old_sessions()
log, LOGFILE = _init_file_logger()

log.info(f'Logging initialisiert (Level {CURRENT_LOGLEVEL})')

def _on_signal(signum, frame):
    log.info(f'Daemon gestoppt (Signal {signum})')
    try:
        publish('status', L['status_err'].format(v='Gestoppt'), retain=True)
    except: pass
    # KRITISCHE REIHENFOLGE: disconnect() ZUERST, dann loop_stop()!
    # disconnect() setzt paho-internen State auf 'disconnecting' → Thread versucht
    # keinen Reconnect mehr. Danach blockiert loop_stop() sauber bis der Thread endet.
    # Falsche Reihenfolge (loop_stop zuerst) führt zu RC=7-Loop: Thread wacht auf,
    # macht einen Reconnect-Versuch BEVOR er den Stop-Flag prüft → Ghost-Reconnect
    # kickt die neue Daemon-Instanz.
    global mqtt_client, _lock_fd
    if mqtt_client:
        try: mqtt_client.disconnect()   # zuerst: verhindert Reconnect-Versuch im Thread
        except: pass
        try: mqtt_client.loop_stop()    # dann: wartet bis Thread sauber beendet
        except: pass
    if os.path.exists(PID_FILE):
        try: os.remove(PID_FILE)
        except: pass
    if _lock_fd is not None and fcntl is not None:
        try: fcntl.flock(_lock_fd, fcntl.LOCK_UN); _lock_fd.close()
        except: pass
    sys.exit(0)

signal.signal(signal.SIGTERM, _on_signal)
signal.signal(signal.SIGINT,  _on_signal)

# ---------------------------------------------------------------------------
# Konfiguration laden
# ---------------------------------------------------------------------------
cfg = configparser.ConfigParser()
try:
    cfg.read(os.path.join(CONFIGDIR, 'unwetter4lox.cfg'))
except Exception as e: log.critical(f'Fehler beim Laden der Konfiguration: {e}')

def get_cfg(section, key, default=''):
    try: return cfg.get(section, key, fallback=default)
    except: return default

_lat_raw = get_cfg('LOCATION', 'LAT', '')
_lon_raw = get_cfg('LOCATION', 'LON', '')
if not _lat_raw or not _lon_raw:
    log.critical('STANDORT NICHT KONFIGURIERT!')
    sys.exit(1)

try:
    LAT = float(_lat_raw.replace(',', '.'))
    LON = float(_lon_raw.replace(',', '.'))
except ValueError as e:
    log.critical(f'Ungültige Koordinaten in Config: {e} (LAT={_lat_raw!r}, LON={_lon_raw!r})')
    sys.exit(1)
INTERVAL       = int(get_cfg('SCHEDULE', 'INTERVAL',       '300'))
# Per-API-Intervalle: Fallback auf INTERVAL wenn nicht konfiguriert
ZAMG_INTERVAL  = max(60,  min(3600, int(get_cfg('SCHEDULE', 'ZAMG_INTERVAL',  str(INTERVAL)))))
INCA_INTERVAL  = max(60,  min(3600, int(get_cfg('SCHEDULE', 'INCA_INTERVAL',  str(INTERVAL)))))
TAWES_INTERVAL = max(120, min(3600, int(get_cfg('SCHEDULE', 'TAWES_INTERVAL', '480'))))
try:
    BOEN_ALARM  = float(get_cfg('THRESHOLDS', 'BOEN_ALARM',  '60'))
    REGEN_ALARM = float(get_cfg('THRESHOLDS', 'REGEN_ALARM', '10.0'))
except ValueError:
    BOEN_ALARM  = 60.0; REGEN_ALARM = 10.0
    log.warning('THRESHOLDS: Ungültige Werte in Config – Standardwerte BOEN=60, REGEN=10 werden verwendet')
ZAMG_ENABLED   = get_cfg('ZAMG', 'ENABLED',           '1') == '1'
INCA_ENABLED   = get_cfg('INCA', 'ENABLED',           '1') == '1'
INCA_HORIZON   = max(15, min(60, int(get_cfg('INCA', 'HORIZON_MINUTES', '60'))))
MIN_STUFE_PUSH = max(1, int(get_cfg('NOTIFICATIONS', 'MIN_STUFE', '1')))
TOPIC_PREFIX = get_cfg('MQTT',             'TOPIC_PREFIX',         'unwetter')
TAWES_ENABLED        = get_cfg('TAWES', 'ENABLED',           '1') == '1'
TAWES_MAX_KM         = float(get_cfg('TAWES', 'MAX_DISTANCE_KM',  '120'))
TAWES_MAX_STATIONS   = max(5, int(get_cfg('TAWES', 'MAX_STATIONS',   '25')))
TAWES_MIN_ALARM_PCT  = max(1, min(100, int(get_cfg('TAWES', 'MIN_ALARM_PROZENT', '30'))))
TAWES_MAX_UPSTREAM_HOEHE = float(get_cfg('TAWES', 'MAX_UPSTREAM_HOEHE_M', '1200'))
TAWES_REGEN_LOKAL_KM     = max(5.0, min(100.0, float(get_cfg('TAWES', 'REGEN_LOKAL_KM', '25'))))
# Upstream-Kegel: Halbwinkel in Grad (45° = 90° Gesamtkegel; war 70° = zu breit)
TAWES_UPSTREAM_WINKEL    = max(20, min(90, int(get_cfg('TAWES', 'UPSTREAM_WINKEL_GRAD', '45'))))
TAWES_KASKADE_PCT        = max(30, min(100, int(get_cfg('TAWES', 'WIND_KASKADE_SCHWELLE_PCT', '70'))))
# ETA-Gate: Kaskade-Alarm nur wenn Sturmfront ≤ X Minuten entfernt (Default 90 Min)
KASKADE_ALARM_MAX_ETA    = max(30, min(240, int(get_cfg('TAWES', 'WIND_KASKADE_MAX_ETA_MIN', '90'))))
# ETA-Gate für die Regen-Physik-ETA (Distanz/Windgeschwindigkeit): bei sehr entfernten
# Upstream-Stationen (bis MAX_DISTANCE_KM=120km) und schwachem Wind (ab 5 km/h zulässig)
# ergibt die Formel sonst absurde Werte (z.B. 600+ Minuten) – als "Ankunft in X Minuten"
# in einer aktiven Warnung völlig irreführend. Jenseits dieser Grenze gilt der Wert als
# unzuverlässig und wird verworfen (v0.9.76).
TAWES_REGEN_ETA_MAX_MIN  = max(30, min(360, int(get_cfg('TAWES', 'REGEN_ETA_MAX_MIN', '180'))))
# Welche ZAMG-Warntypen sollen berücksichtigt werden (kommagetrennte Typ-IDs oder Namen)
# Standard: alle außer Hitze (6) und Kälte (7)
_ZAMG_TYPEN_RAW = get_cfg('ZAMG', 'AKTIVE_TYPEN', '1,2,3,4,5,8')
_ZAMG_TYPE_MAP  = {'wind':1,'regen':2,'schnee':3,'glatteis':4,'gewitter':5,'hitze':6,'kaelte':7,'hagel':8}
ZAMG_AKTIVE_TYPEN: set[int] = set()
for _t in _ZAMG_TYPEN_RAW.split(','):
    _t = _t.strip()
    if _t.isdigit():
        ZAMG_AKTIVE_TYPEN.add(int(_t))
    elif _t.lower() in _ZAMG_TYPE_MAP:
        ZAMG_AKTIVE_TYPEN.add(_ZAMG_TYPE_MAP[_t.lower()])
if not ZAMG_AKTIVE_TYPEN:
    ZAMG_AKTIVE_TYPEN = {1, 2, 3, 4, 5, 8}

# ---------------------------------------------------------------------------
# Trend-Engine – Zeitreihe der letzten Zyklen (Multi-Source Fusion)
# ---------------------------------------------------------------------------
# Puffert Schlüsselwerte aus INCA + TAWES für Trend-Analyse.
# max 8 Einträge × ~5min Zykluszeit = ~40 Minuten Verlaufsfenster.
# Daraus werden ETA-Korrekturen, Konfidenz-Bonus und Trendaussagen berechnet.
_TREND_HISTORY = deque(maxlen=8)

def _add_trend(inca, tawes):
    """Fügt aktuellen Messzyklus zur Trend-History hinzu."""
    _TREND_HISTORY.append({
        'ts':           int(time.time()),
        'inca_rr':      (inca  or {}).get('rr_jetzt',        0) or 0,
        'inca_fx60':    (inca  or {}).get('fx_max_60min',     0) or 0,
        'inca_eta':     (inca  or {}).get('minuten_bis_regen',-1),
        'tawes_rr_up':  (tawes or {}).get('regen_upstream_mm',0) or 0,
        'tawes_fx_up':  (tawes or {}).get('wind_upstream_kmh', 0) or 0,
        'tawes_regen':  int(bool((tawes or {}).get('regen_upstream',0) or (tawes or {}).get('regen_lokal',0))),
        'tawes_sturm':  int(bool((tawes or {}).get('sturm_upstream',0) or (tawes or {}).get('wind_kaskade',0))),
    })

def _analyse_trend():
    """Multi-Source Trendanalyse über den Verlauf der letzten Zyklen.

    Berechnet:
    - regen_trend / wind_trend: 'zunehmend' | 'abnehmend' | 'stabil'
    - konfidenz_bonus (0-25): Aufschlag wenn mehrere Zyklen in gleiche Richtung zeigen
    - eta_korrigiert: extrapolierter ETA (Minuten) aus INCA-Zeitreihe
    - n_quellen_aktiv: Anzahl Quellen mit Signal in letztem Zyklus (0-3)
    - rr_slope / fx_slope: Steigung der kombinierten Intensitätsserie (mm/h pro Zyklus)
    - inca_trend_zyklen: wie viele aufeinander folgende Zyklen zeigt INCA Regen-Signal

    Gibt Default-Dict zurück wenn < 2 Einträge vorhanden.
    """
    h = list(_TREND_HISTORY)
    if len(h) < 2:
        return {'regen_trend': 'unbekannt', 'wind_trend': 'unbekannt',
                'konfidenz_bonus': 0, 'eta_korrigiert': -1, 'n_quellen_aktiv': 0,
                'rr_slope': 0.0, 'fx_slope': 0.0, 'inca_trend_zyklen': 0}

    # Trend-Serien: INCA und TAWES GETRENNT – sie messen verschiedene Orte!
    # rr_inca: Regen am Standort (INCA-Modell) – für Slope-Berechnung maßgeblich
    # rr_tawes: Regen upstream (echte Messung) – als Bestätigung, nicht addiert
    rr_inca  = [e['inca_rr']      for e in h]
    rr_tawes = [e['tawes_rr_up']  for e in h]
    fx_serie = [max(e['inca_fx60'], e['tawes_fx_up']) for e in h]

    rr_slope = _linreg_slope(rr_inca)   # Slope nur aus INCA (sauber, ein Ort)
    fx_slope = _linreg_slope(fx_serie)

    # Beschleunigung: aktueller Slope (letzte 3 Zyklen) vs. Gesamtslope
    # Wenn aktuell > 2× Gesamt → Storm intensiviert sich gerade
    beschleunigt = False
    if len(h) >= 4:
        rr_slope_aktuell = _linreg_slope(rr_inca[-3:])
        if rr_slope_aktuell > 0 and rr_slope > 0 and rr_slope_aktuell > rr_slope * 2.0:
            beschleunigt = True
        fx_slope_aktuell = _linreg_slope(fx_serie[-3:])
        if fx_slope_aktuell > 0 and fx_slope > 0 and fx_slope_aktuell > fx_slope * 2.0:
            beschleunigt = True

    regen_trend = ('stark_zunehmend' if beschleunigt and rr_slope > 0.3
                   else ('zunehmend' if rr_slope > 0.3
                   else ('abnehmend' if rr_slope < -0.3 else 'stabil')))
    wind_trend  = ('stark_zunehmend' if beschleunigt and fx_slope > 0.5
                   else ('zunehmend' if fx_slope > 1.0
                   else ('abnehmend' if fx_slope < -1.0 else 'stabil')))

    # Konsistenz: wie viele Schritte zeigen gleiche Richtung?
    n_cons_rr = sum(1 for i in range(1, len(h)) if (rr_inca[i]  - rr_inca[i-1])  * rr_slope > 0)
    n_cons_fx = sum(1 for i in range(1, len(h)) if (fx_serie[i] - fx_serie[i-1]) * fx_slope > 0)
    # Basis-Bonus aus Konsistenz + Extra-Bonus bei Beschleunigung
    konfidenz_bonus = min(25, max(n_cons_rr, n_cons_fx) * 5 + (10 if beschleunigt else 0))

    # Zyklen-Zähler: eta > 0 (eta == 0 heißt Regen ist da → das ist rr_jetzt-Territorium)
    inca_trend_zyklen = 0
    for e in reversed(h):
        if e['inca_rr'] >= REGEN_ALARM or e['inca_eta'] > 0: inca_trend_zyklen += 1
        else: break

    # ETA-Korrektur: lineare Extrapolation der INCA minuten_bis_regen-Serie
    eta_serie = [e['inca_eta'] for e in h if e['inca_eta'] >= 0]
    eta_korrigiert = -1
    if len(eta_serie) >= 2:  # _linreg_slope() braucht nur >= 2 Punkte
        eta_sl = _linreg_slope(eta_serie)
        if eta_sl < -0.5:  # ETA nimmt ab → Regen nähert sich
            # v0.9.70: nicht unter die Hälfte des aktuellen INCA-Rohwerts extrapolieren –
            # bei steiler Steigung sprang eta_korrigiert sonst auf 0 ("Regen jetzt") obwohl
            # INCA noch 40 Min sagt.
            _floor = int(eta_serie[-1] * 0.5)
            eta_korrigiert = max(0, _floor, int(eta_serie[-1] + eta_sl))

    # Aktive Quellen im letzten Zyklus
    last = h[-1]
    n_quellen = int(last['inca_rr'] >= REGEN_ALARM or last['inca_eta'] >= 0) + \
                int(last['tawes_regen']) + \
                int(last['inca_fx60'] >= BOEN_ALARM or last['tawes_sturm'])
    # Normiert auf max 3 (Regen-Quellen + Wind-Quellen ≠ 3, aber als Näherungswert OK)
    n_quellen_aktiv = min(3, n_quellen)

    return {
        'regen_trend': regen_trend, 'wind_trend': wind_trend,
        'konfidenz_bonus': konfidenz_bonus, 'eta_korrigiert': eta_korrigiert,
        'n_quellen_aktiv': n_quellen_aktiv, 'rr_slope': round(rr_slope, 2),
        'fx_slope': round(fx_slope, 2), 'inca_trend_zyklen': inca_trend_zyklen,
    }

MQTT_BROKER = '127.0.0.1'; MQTT_PORT = 1883; MQTT_USER = ''; MQTT_PASS = ''
USE_LB_MQTT = get_cfg('MQTT', 'USE_LOXBERRY_MQTT', '1') == '1'

def _read_mqtt_creds_from_files():
    global MQTT_BROKER, MQTT_PORT, MQTT_USER, MQTT_PASS
    for p in [os.path.join(LBHOMEDIR, 'config', 'system', 'general.json'),
              os.path.join(LBHOMEDIR, 'config', 'system', 'mqttgateway.json')]:
        if not os.path.exists(p): continue
        try:
            with open(p, 'r') as f: data = json.load(f)
            search = [data]
            for k in ['Mqtt', 'Main']:
                if k in data and isinstance(data[k], dict): search.append(data[k])
            for sd in search:
                for bk in ['Brokerhost', 'brokerhost', 'brokeraddress']:
                    if bk in sd: MQTT_BROKER = sd[bk]; break
                for pk in ['Brokerport', 'brokerport']:
                    if pk in sd: MQTT_PORT = int(sd[pk]); break
            for sd in search:
                for uk in ['Brokeruser', 'brokeruser']:
                    if uk in sd:
                        MQTT_USER = sd[uk]
                        for pk in ['Brokerpass', 'brokerpass']:
                            if pk in sd: MQTT_PASS = sd[pk]; break
                        return True
        except: pass
    return False

if USE_LB_MQTT:
    if LB_SDK:
        try:
            m = loxberry.mqtt.mqtt_connectiondetails()
            MQTT_BROKER = m.get('brokeraddress', m.get('brokerhost', '127.0.0.1'))
            MQTT_PORT   = int(m.get('brokerport', 1883))
            MQTT_USER   = m.get('brokeruser', '')
            MQTT_PASS   = m.get('brokerpass', '')
        except: _read_mqtt_creds_from_files()
    else: _read_mqtt_creds_from_files()
else:
    MQTT_BROKER, MQTT_PORT = get_cfg('MQTT','BROKER','127.0.0.1'), int(get_cfg('MQTT','PORT','1883'))
    MQTT_USER, MQTT_PASS   = get_cfg('MQTT','USER',''), get_cfg('MQTT','PASS','')

# ---------------------------------------------------------------------------
# Mehrsprachigkeit (i18n)
# ---------------------------------------------------------------------------
LBLANG = 'de'
if LB_SDK:
    try: LBLANG = loxberry.system.lblanguage()
    except: pass

T = {
    'de': {
        'wind': 'Wind', 'regen': 'Regen', 'schnee': 'Schnee', 'glatteis': 'Glatteis', 'gewitter': 'Gewitter', 'hitze': 'Hitze', 'kaelte': 'Kälte', 'hagel': 'Hagel',
        'sturmböen': 'Sturmböen erwartet', 'gewitter_desc': 'Gewitter möglich', 'hagel_desc': 'Hagelschlag möglich', 'regen_desc': 'Starkregen erwartet',
        'schnee_desc': 'Schneefall erwartet', 'glatteis_desc': 'Glatteis-Gefahr', 'heute': 'heute', 'morgen': 'morgen',
        'akut_active': '🚨 Automatische Akutwarnung aktiv', 'hagel_60': '🔴 Hagel in <60 min erwartet', 'graupel_60': '⚠️ Graupel in <60 min möglich',
        'sturm_30': '🟠 Sturmböen <30 min: max {v} km/h', 'sturm_60': '⚠️ Sturmböen <60 min: max {v} km/h',
        'regen_in': '🌧️ Regen in ~{v} min', 'regen_jetzt': '🌧️ Regen: {v} mm/h', 'kein_alarm': '✅ kein Alarm | Böen: {v} km/h',
        'no_warns': 'keine aktiven Warnungen', 'entwarnung': '✅ Entwarnung – alle Wetterwarnungen aufgehoben.',
        'pt_none': 'kein Niederschlag', 'status_ok': 'OK', 'status_err': 'Fehler - {v}', 'status_init': 'Initialisierung...'
    },
    'en': {
        'wind': 'Wind', 'regen': 'Rain', 'schnee': 'Snow', 'glatteis': 'Ice', 'gewitter': 'Thunderstorm', 'hitze': 'Heat', 'kaelte': 'Cold', 'hagel': 'Hail',
        'sturmböen': 'Storm gusts expected', 'gewitter_desc': 'Thunderstorms possible', 'hagel_desc': 'Hail possible', 'regen_desc': 'Heavy rain expected',
        'schnee_desc': 'Snowfall expected', 'glatteis_desc': 'Ice hazard', 'heute': 'today', 'morgen': 'tomorrow',
        'akut_active': '🚨 Automatic acute warning active', 'hagel_60': '🔴 Hail expected in <60 min', 'graupel_60': '⚠️ Graupel possible in <60 min',
        'sturm_30': '🟠 Storm gusts <30 min: max {v} km/h', 'sturm_60': '⚠️ Storm gusts <60 min: max {v} km/h',
        'regen_in': '🌧️ Rain in ~{v} min', 'regen_jetzt': '🌧️ Rain: {v} mm/h', 'kein_alarm': '✅ no alarm | Gusts: {v} km/h',
        'no_warns': 'no active warnings', 'entwarnung': '✅ All-clear – all weather warnings lifted.',
        'pt_none': 'no precipitation', 'status_ok': 'OK', 'status_err': 'Error - {v}', 'status_init': 'Initializing...'
    }
}
L = T.get(LBLANG, T['en'])
WARN_TYPES = {1: 'wind', 2: 'regen', 3: 'schnee', 4: 'glatteis', 5: 'gewitter', 6: 'hitze', 7: 'kaelte'}
STUFE_NAME = {0: 'KEINE', 1: 'GELB', 2: 'ORANGE', 3: 'ROT', 4: 'LILA'} if LBLANG == 'de' else {0: 'NONE', 1: 'YELLOW', 2: 'ORANGE', 3: 'RED', 4: 'EXTREME'}
# v0.9.84: Codes anhand der Live-Daten der Nowcast-API verifiziert (Code 5 tritt bei -10 °C auf = SCHNEE, Code 7
# bei +2 °C mit leichtem Niederschlag = Schneeregen/Mischniederschlag). Die API liefert KEINEN Hagel-Code –
# die frühere Zuordnung 5=Hagel löste bei jedem Schneefall eine Hagelwarnung aus.
# Tabelle entspricht der gängigen Niederschlagsart-Kodierung (ECMWF-Stil); 2/4 sind nicht belegt.
PT_NAME    = {255: L['pt_none'], 1: 'Regen' if LBLANG=='de' else 'Rain',
              3: 'Gefrierender Regen' if LBLANG=='de' else 'Freezing rain',
              5: 'Schnee' if LBLANG=='de' else 'Snow',
              6: 'Nasser Schnee' if LBLANG=='de' else 'Wet snow',
              7: 'Schneeregen' if LBLANG=='de' else 'Sleet',
              8: 'Eiskörner' if LBLANG=='de' else 'Ice pellets'}

def fmt_dt(epoch_s):
    d, now = datetime.fromtimestamp(epoch_s, tz=timezone.utc).astimezone(), datetime.now().astimezone()
    t, days = d.strftime('%H:%M'), (['So','Mo','Di','Mi','Do','Fr','Sa'] if LBLANG == 'de' else ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'])
    if d.date() == now.date(): return f'{L["heute"]} {t}'
    if d.date() == (now + timedelta(days=1)).date(): return f'{L["morgen"]} {t}'
    return f'{days[d.weekday()]} {d.strftime("%d.%m.")} {t}'

# ---------------------------------------------------------------------------
# MQTT Client
# ---------------------------------------------------------------------------
try:
    import paho.mqtt.client as mqtt
    MQTT_OK = True
except: MQTT_OK = False

# Client-ID: lesbarer Name + Hostname → erscheint sauber im Broker (z.B. "Unwetter4Lox-loxberry").
# Stabil über Neustarts hinweg (kein PID-Suffix) → Mosquitto sieht Reconnect als selben Client.
# RC=7-Schutz übernimmt der fcntl.flock Exklusiv-Lock in run() – nie zwei Instanzen gleichzeitig.
_MQTT_CLIENT_ID = f"Unwetter4Lox-{socket.gethostname().split('.')[0][:20].replace(' ', '-')}"

mqtt_client     = None
_mqtt_connected = threading.Event()

_mqtt_connect_time        = 0.0
_mqtt_reconnect_count     = 0
_last_successful_publish  = 0.0   # Watchdog: wann hat zuletzt ein Publish geklappt
_disconnect_since         = 0.0   # Watchdog: seit wann sind wir getrennt
_first_disco_time         = 0.0   # Zeit des ERSTEN Disconnects – nur bei rc=0 (Connect) zurückgesetzt
_last_hard_reset          = 0.0   # Cooldown-Schutz: verhindert mqtt_connect()-Dauerschleifen bei Broker-Ausfall
_last_connect_retry       = 0.0   # Cooldown für aktiven Erst-Connect-Retry (Broker beim Boot noch nicht erreichbar)
_prev_notif_alle          = ''    # Inhalts-Gate: letzter publizierter notification/alle Text
_prev_notif_alle_ts       = 0.0   # Zeitstempel der letzten notification/alle Veröffentlichung (Heartbeat)
_prev_notif_alle_ges      = -1    # Level-Gate NACH MIN_STUFE_PUSH-Filter (separat von _prev_alarm_gesamt!)
_prev_notif_tawes         = ''    # Inhalts-Gate: letzter publizierter notification/tawes Text
_prev_notif_tawes_ts      = 0.0   # Zeitstempel der letzten notification/tawes-Veröffentlichung
_prev_notif_inca          = ''    # Inhalts-Gate: letzter publizierter notification/inca Text
_prev_notif_inca_ts       = 0.0   # Zeitstempel der letzten notification/inca-Veröffentlichung
_prev_notif_geosphere     = ''    # Inhalts-Gate: letzter publizierter notification/geosphere Text
_prev_notif_geosphere_ts  = 0.0   # Zeitstempel der letzten notification/geosphere-Veröffentlichung (Heartbeat)
_prev_notif_tages         = ''    # Inhalts-Gate: letzter publizierter notification/tageswarnung Text
_prev_notif_tages_ts      = 0.0   # Zeitstempel der letzten notification/tageswarnung-Veröffentlichung (Heartbeat)
_prev_alarm_gesamt        = -1    # Level-Gate: letztes publiziertes Alarm-Level (−1 = noch nie publiziert)
_prev_zusammenfassung     = ''    # Inhalts-Gate: letzter publizierter alarm/zusammenfassung Text
_HEARTBEAT_S              = 14400  # v0.9.79: Heartbeat 4 h (vorher 30 Min) – identische Texte erzeugten sonst alle 30 Min eine Loxone-Meldung
# v0.9.85: Alarm-Aufhebung erst nach so langer Zeit ununterbrochen Level 0 melden (Standard 120 Min; vorher fest 30 Min –
# Böen um die Schwelle erzeugten über Nacht mehrmals Entwarnung und Neu-Alarm). [NOTIFICATIONS] ENTWARNUNG_NACH_MIN
try:
    _CLEAR_HOLD_S = max(0, min(720, int(get_cfg('NOTIFICATIONS', 'ENTWARNUNG_NACH_MIN', '120')))) * 60
except ValueError:
    _CLEAR_HOLD_S = 7200
# v0.9.85: höchster in der laufenden Wetterlage bereits gemeldeter Stand je Gefahr (leer = keine Lage aktiv)
_episode                  = {}
_zero_since               = 0.0   # Beginn der aktuellen Level-0-Phase (0 = kein Level-0 seit letztem Alarm)
_prev_details             = ''    # Gate: letzter publizierter alarm/details Text
_prev_zusammenfassung_ts  = 0.0  # Zeitstempel der letzten alarm/zusammenfassung-Veröffentlichung (Heartbeat)
_fail_streak              = {'zamg': 0, 'inca': 0, 'tawes': 0}  # aufeinanderfolgende API-Fehlversuche pro Quelle
# Ab wie vielen aufeinanderfolgenden Fehlversuchen eine Quelle als "Fehler" gemeldet wird
# (status, status/api_fehler, status/*_ok → Loxone-Push). INCA (GeoSphere-Nowcast) ist
# erfahrungsgemäß am instabilsten (Timeouts/503 im Minutentakt) – eine kurze Lücke in einer
# 60-min-Vorhersage ist noch kein meldenswerter Ausfall (v0.9.74).
_FAIL_STREAK_LIMIT        = {'zamg': 3, 'inca': 4, 'tawes': 3}
_last_mqtt_error_text     = ''    # Letzter MQTT-Disconnect-Grund (für status/mqtt_fehler Topic)
_lock_fd                  = None  # Exklusiv-Lock File-Descriptor (fcntl.flock)
_kaskade_konsistenz       = 0     # Aufeinanderfolgende Zyklen mit Kaskaden-Erkennung (ETA-Konsistenz-Gate)

# RC-Code Bedeutungen (MQTT 3.1.1 CONNACK + paho-interne Disconnect-Codes)
_MQTT_RC = {
    0: 'Verbindung akzeptiert',
    1: 'Protokoll-Version nicht unterstützt',
    2: 'Client-ID abgelehnt',
    3: 'Broker nicht verfügbar',
    4: 'Ungültige Zugangsdaten',
    5: 'Nicht autorisiert',
    7: 'Verbindung unterbrochen – andere Instanz mit gleicher Client-ID?',
}

def _on_connect(c, u, f, rc):
    global _mqtt_connect_time, _mqtt_reconnect_count, _disconnect_since, _last_mqtt_error_text
    if rc == 0:
        _mqtt_connected.set()
        _mqtt_connect_time = time.time()
        _disconnect_since  = 0.0
        # v0.9.70: Fehlertext bei erfolgreichem (Re-)Connect leeren. Vorher wurde
        # _last_mqtt_error_text nur bei einem SAUBEREN Disconnect (rc==0) geleert – der
        # kommt praktisch nur beim Herunterfahren vor. Nach jedem transienten MQTT-Blip
        # blieb status/mqtt_fehler sonst dauerhaft retained gesetzt.
        _last_mqtt_error_text = ''
        # _first_disco_time wird NICHT hier zurückgesetzt!
        # Beim RC=7-Loop reconnectet paho alle ~5s mit RC=0 und würde sonst den
        # 10-Min-Timer jedes Mal nullen. Stattdessen: Reset erst nach 120s Stabilität im Main-Loop.
        if _mqtt_reconnect_count > 0:
            log.info(f'MQTT: Verbunden mit {MQTT_BROKER}:{MQTT_PORT} (Reconnect #{_mqtt_reconnect_count})')
        else:
            log.info(f'MQTT: Verbunden mit {MQTT_BROKER}:{MQTT_PORT}')
    else:
        reason = _MQTT_RC.get(rc, f'unbekannt RC={rc}')
        log.error(f'MQTT: Verbindung fehlgeschlagen – {reason} (RC={rc}) | Broker={MQTT_BROKER}:{MQTT_PORT}')

def _on_disconnect(c, u, rc):
    global _mqtt_reconnect_count, _disconnect_since, _first_disco_time, _last_mqtt_error_text
    _mqtt_connected.clear()
    if rc != 0:
        _mqtt_reconnect_count += 1  # Nur bei unerwarteter Trennung zählen (nicht bei sauberem Disconnect)
    if _disconnect_since == 0.0:
        _disconnect_since = time.time()
    if _first_disco_time == 0.0:
        _first_disco_time = time.time()   # Startzeitpunkt der aktuellen Disconnect-Serie
    if rc == 0:
        _last_mqtt_error_text = ''
        log.info(f'MQTT: Verbindung sauber getrennt (Reconnect #{_mqtt_reconnect_count})')
    else:
        reason = _MQTT_RC.get(rc, f'unbekannt RC={rc}')
        _last_mqtt_error_text = f'RC={rc}: {reason}'
        log.warning(f'MQTT: Getrennt RC={rc} ({reason}) | Reconnect #{_mqtt_reconnect_count}')

def mqtt_connect():
    """Erstellt neuen MQTT-Client und verbindet. Paho's loop_start() übernimmt
    danach alle Auto-Reconnects – diese Funktion wird im Normalbetrieb nur EINMAL
    beim Start aufgerufen, und nur als Hard-Reset nach sehr langer Unterbrechung."""
    global mqtt_client, _mqtt_reconnect_count
    if not MQTT_OK: return False
    # Alten Client vollständig beenden bevor neuer erstellt wird
    # KRITISCHE REIHENFOLGE: disconnect() ZUERST, dann loop_stop()!
    # disconnect() setzt paho-intern cs_disconnecting → Thread macht keinen Reconnect mehr.
    if mqtt_client is not None:
        try:
            mqtt_client.disconnect()  # ZUERST: verhindert Ghost-Reconnect im Background-Thread
        except: pass
        try:
            mqtt_client.loop_stop()   # DANN: wartet bis Thread sauber beendet
        except: pass
        mqtt_client = None
        time.sleep(1.5)  # Längere Pause: OS-Socket-Release + Broker-Cleanup
    _mqtt_connected.clear()
    try:
        try:
            c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id=_MQTT_CLIENT_ID, clean_session=True)
        except:
            c = mqtt.Client(client_id=_MQTT_CLIENT_ID, clean_session=True)
        c.on_connect    = _on_connect
        c.on_disconnect = _on_disconnect
        # Paho Auto-Reconnect: nach Disconnect wartet paho 5–60s und reconnectet selbst.
        # Kein manueller Reconnect im Haupt-Loop nötig – das verhindert Client-ID-Konflikte.
        # Reconnect-Backoff: 30s→60s→120s→…→300s – verhindert Reconnect-Sturm bei
        # kurzem Broker-Ausfall wenn mehrere Plugins gleichzeitig reconnecten.
        c.reconnect_delay_set(min_delay=30, max_delay=300)
        lwt_topic = f'{TOPIC_PREFIX}/status'
        c.will_set(lwt_topic, L['status_err'].format(v='Offline (LWT)'), qos=1, retain=True)
        if MQTT_USER: c.username_pw_set(MQTT_USER, MQTT_PASS)
        # keepalive=120: PINGREQ alle 120s statt 60s – weniger Traffic, zombie TCP
        # wird trotzdem in max. 180s erkannt (1.5× keepalive) → paho reconnectet dann automatisch.
        c.connect(MQTT_BROKER, MQTT_PORT, keepalive=120)
        mqtt_client = c
        c.loop_start()
        connected = _mqtt_connected.wait(timeout=15)
        if connected:
            try: c.publish(f'{TOPIC_PREFIX}/status', L['status_ok'], qos=1, retain=True)
            except: pass
        else:
            log.warning(f'MQTT: Verbindungsaufbau Timeout (15s) | Broker={MQTT_BROKER}:{MQTT_PORT}')
        return connected
    except Exception as e:
        log.error(f'MQTT: Verbindungsfehler: {e} | Broker={MQTT_BROKER}:{MQTT_PORT}')
        return False

def publish(topic, value, retain=True):
    global _last_successful_publish
    if not (mqtt_client and _mqtt_connected.is_set()):
        return False
    try:
        res = mqtt_client.publish(
            f'{TOPIC_PREFIX}/{topic}',
            str(value) if value is not None else '',
            qos=0, retain=retain
        )
        if res.rc != 0:
            log.warning(f'MQTT: Publish fehlgeschlagen ({topic}), RC={res.rc} – erzwinge Reconnect')
            _mqtt_connected.clear()
            return False
        _last_successful_publish = time.time()
        return True
    except Exception as e:
        log.warning(f'MQTT: Publish Exception ({topic}): {e} – erzwinge Reconnect')
        _mqtt_connected.clear()
        return False

def fetch_json(url, provider, retries=2, timeout=22):
    """HTTP GET + JSON-Parse mit Retry.
    v0.9.70: Bis zu `retries` Wiederholungen mit kurzem Backoff bei Timeout / 5xx /
    Verbindungsfehler. GeoSphere/ZAMG liefern regelmäßig transiente Fehler – ein
    einzelner Fehlversuch soll NICHT sofort zu 'API Fehler' im Status führen
    (das übernimmt der Fehler-Streak-Zähler im Main-Loop)."""
    log.debug(f'[{provider}] → GET {url}')
    _last_err = None
    for _versuch in range(retries + 1):
        if _versuch > 0:
            time.sleep(min(5, 2 * _versuch))
            log.debug(f'[{provider}] Retry {_versuch}/{retries}')
        try:
            req = urllib.request.Request(url, headers={'User-Agent': f'Unwetter4Lox/{DAEMON_VERSION}'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode()
                data = json.loads(raw)
            # Kompakte Debug-Zusammenfassung der Antwort (kein Dump des vollen JSON)
            try:
                if isinstance(data, dict):
                    keys = list(data.keys())[:8]
                    summary = f'dict keys={keys}'
                    if 'features' in data:
                        summary += f' features={len(data["features"])}'
                    if 'timestamps' in data:
                        summary += f' timestamps={len(data["timestamps"])}'
                    if 'properties' in data and isinstance(data['properties'], dict):
                        if 'warnings' in data['properties']:
                            summary += f' warnings={len(data["properties"]["warnings"])}'
                elif isinstance(data, list):
                    summary = f'list len={len(data)}'
                else:
                    summary = str(type(data))
            except Exception:
                summary = '(Zusammenfassung nicht möglich)'
            log.debug(f'[{provider}] ← HTTP 200 | {summary} | {len(raw)} Bytes')
            return data
        except urllib.error.HTTPError as e:
            _last_err = e
            body = ''
            try: body = e.read().decode('utf-8', errors='replace')[:300]
            except: pass
            # 5xx / 429 → transient, Retry sinnvoll. 4xx (außer 429) → dauerhaft, kein Retry.
            _transient = e.code >= 500 or e.code == 429
            log.error(f'HTTP {provider}: {e} | {url[:120]} | API-Antwort: {body}')
            if not _transient:
                return None
        except Exception as e:
            _last_err = f'{type(e).__name__}: {e}'
            log.error(f'HTTP {provider}: {type(e).__name__}: {e} | {url[:120]}')
    log.error(f'HTTP {provider}: nach {retries + 1} Versuchen aufgegeben ({_last_err})')
    return None

# ---------------------------------------------------------------------------
# TAWES 360° Stationsnetz
# ---------------------------------------------------------------------------
_tawes_all_stations = []
TAWES_BUFFER = {}

def _haversine(lat1, lon1, lat2, lon2):
    R = 6371; dlat = math.radians(lat2 - lat1); dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2)**2
    return 2 * R * math.asin(math.sqrt(max(0, min(1, a))))

def _bearing(lat1, lon1, lat2, lon2):
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(math.radians(lat2))
    x = math.cos(math.radians(lat1)) * math.sin(math.radians(lat2)) - math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360) % 360

def _bearing_to_name(b):
    dirs = ['N','NNO','NO','ONO','O','OSO','SO','SSO','S','SSW','SW','WSW','W','WNW','NW','NNW']
    return dirs[round(b / 22.5) % 16]

def _linreg_slope(series):
    y = [v for v in series if v is not None]; n = len(y)
    if n < 2: return 0.0  # Mindestens 2 Punkte für eine Steigung notwendig (vorher n<4 → ETA-Extrapolation und Beschleunigungscheck lieferten immer 0)
    xm = (n - 1) / 2.0; ym = sum(y) / n; denom = sum((i - xm)**2 for i in range(n))
    return sum((i - xm) * (v - ym) for i, v in enumerate(y)) / denom if denom != 0 else 0.0

def _canon_sid(x):
    s = str(x).strip()
    try: return str(int(s))
    except: pass
    try: return str(int(float(s)))
    except: pass
    nums = re.findall(r'\d+', s)
    return str(int(max(nums, key=len))) if nums else s

def _parse_iso(ts):
    """Sicherer ISO-Parser ohne fromisoformat."""
    if not ts: return 0  # 0 → caller setzt Fallback (e_ep = s_ep + 86400)
    try:
        s = ts.replace('Z', '').split('+')[0].replace('T', ' ')
        for f in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']:
            try: return int(datetime.strptime(s, f).replace(tzinfo=timezone.utc).timestamp())
            except: continue
    except: pass
    return 0  # ungültig → 0, nicht time.time() (würde Zeitfenster-Checks verfälschen)

def load_tawes_stations():
    global _tawes_all_stations
    cache_age = time.time() - os.path.getmtime(TAWES_CACHE_FILE) if os.path.exists(TAWES_CACHE_FILE) else 999999
    if _tawes_all_stations and cache_age < 86400: return _tawes_all_stations
    if os.path.exists(TAWES_CACHE_FILE) and cache_age < 86400:
        try:
            with open(TAWES_CACHE_FILE, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
                cleaned = []
                for s in loaded:
                    sid = _canon_sid(s.get('id', ''))
                    if sid and sid != 'None': cleaned.append({**s, 'id': sid})
                if cleaned: _tawes_all_stations = cleaned; return cleaned
        except: pass
    data = fetch_json('https://dataset.api.hub.geosphere.at/v1/station/current/tawes-v1-10min/metadata', 'TAWES-Metadata')
    if not data: return _tawes_all_stations
    stations = []
    for s in data.get('stations', data.get('features', [])):
        try:
            p = s.get('properties', s); raw_id = p.get('id') or p.get('station_id') or s.get('id') or ''
            sid = _canon_sid(raw_id)
            if not sid or sid == 'None': continue
            def _f(v, d=0.0):
                try: return float(v) if v is not None else d
                except: return d
            lat, lon, alt = _f(p.get('lat', p.get('latitude'))), _f(p.get('lon', p.get('longitude'))), _f(p.get('altitude', p.get('alt', p.get('elevation'))))
            if sid and lat and lon: stations.append({'id': sid, 'name': p.get('name', sid), 'lat': lat, 'lon': lon, 'alt': alt})
        except: continue
    if stations:
        _tawes_all_stations = stations
        try:
            with open(TAWES_CACHE_FILE, 'w', encoding='utf-8') as f: json.dump(stations, f, ensure_ascii=False)
        except: pass
    return stations

def fetch_tawes_data(station_ids, duration_min=0):
    if not station_ids: return {}
    ids = station_ids[:TAWES_MAX_STATIONS]; sid_params = '&'.join(f'station_ids={sid}' for sid in ids)
    if duration_min > 0:
        # Historischer Endpoint braucht start UND end (beide mit Z-Suffix für UTC)
        start_ts = (datetime.now(timezone.utc) - timedelta(minutes=duration_min)).strftime('%Y-%m-%dT%H:%MZ')
        end_ts   = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
        url = f'https://dataset.api.hub.geosphere.at/v1/station/historical/tawes-v1-10min?parameters=RR,FF,FFX,DD,P,RF&{sid_params}&start={start_ts}&end={end_ts}&output_format=geojson'
    else:
        url = f'https://dataset.api.hub.geosphere.at/v1/station/current/tawes-v1-10min?parameters=RR,FF,FFX,DD,P,RF&{sid_params}&output_format=geojson'
    data = fetch_json(url, 'TAWES-Data')
    if not data: return {}
    canon_to_orig = {_canon_sid(str(i)): str(i) for i in ids}
    if len(canon_to_orig) < len(ids):
        log.warning(f'TAWES: Stations-ID-Kollision nach Kanonisierung ({len(ids)} IDs → {len(canon_to_orig)} eindeutig) – Messwerte könnten vermischt werden')
    ts_list, features, res = data.get('timestamps', []), data.get('features', []), {}
    for f in features:
        p = f.get('properties', {}); raw_sid = p.get('station') or p.get('id') or f.get('id') or ''
        sid = canon_to_orig.get(_canon_sid(str(raw_sid)), str(raw_sid)); params = p.get('parameters', {}); points = []
        for i, ts in enumerate(ts_list):
            def _v(k):
                d = params.get(k, {}).get('data', [])
                if i >= len(d) or d[i] is None: return None
                try:
                    fv = float(d[i])
                    return None if (math.isnan(fv) or math.isinf(fv)) else fv
                except: return None
            points.append({'ts': _parse_iso(ts), 'RR': _v('RR'), 'FF': _v('FF'), 'FFX': _v('FFX'), 'DD': _v('DD'), 'P': _v('P'), 'RF': _v('RF')})
        if points: res[sid] = points
    if duration_min > 0:
        log.debug(f'TAWES-API (hist): {len(res)}/{len(ids)} Stationen mit Messwerten')
        return res
    # v0.9.74: Der 'current'-Endpoint von tawes-v1-10min liefert die letzten ZWEI
    # 10-Minuten-Slots. Die Stationen melden zeitversetzt – etwa die Hälfte hat nur im
    # ersten Slot Werte, der Rest nur im zweiten (der jeweils andere Slot ist komplett None).
    # Bisher wurde starr p[-1] (der neuere Slot) genommen → rund 50 % der Stationen fielen
    # als "keine Daten" heraus. Das war die Ursache für "zu wenige Stationen im Windkegel"
    # und "Max. Böen upstream 0.0 km/h" (live bestätigt 2026-09-09).
    # Jetzt: pro Parameter den jüngsten Nicht-None-Wert über alle gelieferten Slots nehmen.
    # Die 30-Min-Altersprüfung (v0.9.70) bleibt – bezogen auf den jüngsten beitragenden Slot.
    _now_ts = int(time.time())
    _PARAMS = ('RR', 'FF', 'FFX', 'DD', 'P', 'RF')
    out = {}
    _verworfen = 0
    for s, p in res.items():
        if not p: continue
        merged = {}
        newest_ts = 0
        for pt in p:  # p ist chronologisch sortiert (alt → neu)
            _pt_ts = pt.get('ts', 0) or 0
            for k in _PARAMS:
                v = pt.get(k)
                if v is not None:
                    merged[k] = v
                    if _pt_ts > newest_ts:
                        newest_ts = _pt_ts
        if not any(merged.get(k) is not None for k in ('RR', 'FF', 'FFX')):
            continue  # Station hat in keinem Slot brauchbare Messwerte geliefert
        merged['ts'] = newest_ts or (p[-1].get('ts', 0))
        if merged['ts'] and merged['ts'] < _now_ts - 1800:
            _verworfen += 1
            continue
        out[s] = merged
    log.debug(f'TAWES-API (aktuell): {len(out)}/{len(ids)} Stationen mit frischen Messwerten'
              + (f' ({_verworfen} veraltet verworfen)' if _verworfen else ''))
    return out

def correlate_tawes(initial_history=False):
    global TAWES_BUFFER
    nearby = sorted([dict(st, dist_km=round(_haversine(LAT, LON, st['lat'], st['lon']), 1),
                          bearing=round(_bearing(LAT, LON, st['lat'], st['lon']), 1))
                     for st in load_tawes_stations()], key=lambda x: x['dist_km'])
    nearby = [st for st in nearby if 2 < st['dist_km'] <= TAWES_MAX_KM][:TAWES_MAX_STATIONS]
    if not nearby:
        # v0.9.70: Stationsliste leer (Metadata-Endpoint aus) → als API-Fehler melden statt
        # stumm {} zurückzugeben (sonst dachte der Loop "OK" und TAWES verstummte lautlos).
        log.warning('TAWES: keine Stationen in Reichweite / Stationsliste nicht ladbar')
        return {'_api_ok': False}
    if initial_history:
        # 120 Minuten entspricht maxlen=12 × 10min – Buffer vollständig befüllen
        hist = fetch_tawes_data([s['id'] for s in nearby], duration_min=120)
        for sid, points in hist.items():
            if sid not in TAWES_BUFFER: TAWES_BUFFER[sid] = deque(maxlen=12)
            for p in points: TAWES_BUFFER[sid].append(p)
    raw = fetch_tawes_data([s['id'] for s in nearby])
    if not raw:
        # v0.9.70: auch beim ersten Zyklus (initial_history) als API-Fehler melden wenn der
        # 'current'-Abruf nichts liefert – der Puffer ist dann zwar aus der 2h-Historie gefüllt,
        # aber eine Alarm-Auswertung auf bis zu 2h alten Daten wäre falsch.
        return {'_api_ok': False}
    for sid, vals in raw.items():
        # Nur Einträge mit mindestens einem Messwert speichern – verhindert dass
        # Stationen die vorübergehend keine Daten liefern den Buffer mit None-Werten
        # überschreiben und nach 12 Zyklen (~96min) verschwinden.
        if any(vals.get(k) is not None for k in ('RR', 'FF', 'FFX')):
            if sid not in TAWES_BUFFER: TAWES_BUFFER[sid] = deque(maxlen=12)
            TAWES_BUFFER[sid].append(vals)
    def _dv(sid, k, m=1.0, max_age_s=None):
        """Aktueller Messwert, sonst jüngster Puffer-Wert als Fallback.
        v0.9.70: max_age_s begrenzt den Fallback zeitlich – für alarm-relevante Parameter
        (RR/FF/FFX) auf 15 Min, damit keine 30–40 Min alten Geisterböen als 'aktuell' gelten."""
        v = raw.get(sid, {}).get(k)
        if v is not None: return round(v * m, 1)
        _cut = (int(time.time()) - max_age_s) if max_age_s else None
        for e in reversed(list(TAWES_BUFFER.get(sid, []))[-3:]):
            if e.get(k) is None: continue
            _ets = e.get('ts') or 0
            if _cut is not None and _ets and _ets < _cut: continue
            return round(e[k] * m, 1)
        return None
    sin_sum = cos_sum = 0.0; wr_count = 0
    for sid, v in raw.items():
        ff, dd = v.get('FF'), v.get('DD')
        if ff is not None and dd is not None and ff > 1.0: rad = math.radians(dd); sin_sum += math.sin(rad)*ff; cos_sum += math.cos(rad)*ff; wr_count += 1
    dom_wr = (math.degrees(math.atan2(sin_sum, cos_sum)) + 360) % 360 if wr_count > 0 else 0.0
    dom_wr_name = _bearing_to_name(dom_wr) if wr_count > 0 else '–'
    upstream, all_st = [], []
    for st in nearby:
        sid = st['id']; vals = list(TAWES_BUFFER.get(sid, [{}]))[-1]; up = False
        if wr_count > 0:
            diff = abs(dom_wr - st['bearing']); up = min(diff, 360 - diff) < TAWES_UPSTREAM_WINKEL
        ist_alpin = TAWES_MAX_UPSTREAM_HOEHE > 0 and st.get('alt', 0) > TAWES_MAX_UPSTREAM_HOEHE
        entry = dict(st, ist_upstream=up, ist_alpin=ist_alpin, RR=_dv(sid,'RR',1.0,900), FF_kmh=_dv(sid,'FF',3.6,900), FFX_kmh=_dv(sid,'FFX',3.6,900),
                     DD=vals.get('DD'), P=vals.get('P'), RF=vals.get('RF'), bearing_name=_bearing_to_name(st['bearing']))
        if up: upstream.append(entry)
        all_st.append(entry)
    # Wind/Sturm
    w_up_kmh = 0.0; sturm_up = 0; alp_cnt = 0
    ffx_v = [s['FFX_kmh'] for s in upstream if s.get('FFX_kmh') is not None and not (TAWES_MAX_UPSTREAM_HOEHE > 0 and s.get('alt', 0) > TAWES_MAX_UPSTREAM_HOEHE)]
    alp_cnt = sum(1 for s in upstream if TAWES_MAX_UPSTREAM_HOEHE > 0 and s.get('alt', 0) > TAWES_MAX_UPSTREAM_HOEHE)
    if ffx_v:
        w_up_kmh = round(max(ffx_v), 1)
        min_c = max(2, math.ceil(len(ffx_v) * TAWES_MIN_ALARM_PCT / 100))
        sturm_up = int(sum(1 for v in ffx_v if v >= BOEN_ALARM) >= min_c)
    # Warnung wenn zu wenige Upstream-Stationen (ohne alpine Ausreißer)
    up_tal_cnt = len(ffx_v)
    if up_tal_cnt < 3:
        log.warning(f'TAWES: Nur {up_tal_cnt} Upstream-Stationen ohne Alpenausreißer – Radius oder Upstream-Winkel erhöhen empfohlen!')

    # Wind-Kaskade: zunehmende Böen an Upstream-Stationen → Sturmfront nähert sich
    # Trigger: mind. 2 Tal-Stationen (keine Alpinstationen!) >= Kaskaden-Schwelle UND Böen um >= 15% gestiegen (letzten 20 Min)
    # → alarm/wind=1 als Vorwarnung auch ohne Konsens (sturm_upstream=0)
    wk = 0; wk_eta = -1; wk_speed = 0.0; wk_front_kmh = 0.0
    _kask_frac = TAWES_KASKADE_PCT / 100.0
    if not sturm_up and w_up_kmh >= BOEN_ALARM * _kask_frac:
        kask_st = []
        for st in upstream:
            # Alpine Stationen auch aus Kaskade ausschließen (identisch zum Konsens-Filter)
            if TAWES_MAX_UPSTREAM_HOEHE > 0 and st.get('alt', 0) > TAWES_MAX_UPSTREAM_HOEHE:
                continue
            sid = st['id']
            buf = list(TAWES_BUFFER.get(sid, []))
            if len(buf) < 4: continue
            # Letzte 2 Messungen (= ~10-20 Min) vs. 2-4 Zyklen davor (= ~20-40 Min)
            # v0.9.70: None-Werte HERAUSFILTERN statt auf 0 setzen. Vorher machte eine Messlücke
            # (b['FFX'] is None → 0) die earlier-Baseline künstlich klein → "+15% Anstieg"
            # scheinbar erfüllt obwohl es nur eine Datenlücke war.
            recent  = [b['FFX'] * 3.6 for b in buf[-2:]   if b.get('FFX') is not None]
            earlier = [b['FFX'] * 3.6 for b in buf[-5:-2] if b.get('FFX') is not None]
            if not recent or len(earlier) < 2: continue
            r_max = max(recent); e_max = max(earlier)
            # Zunehmend: Aktuell >= konfigurierte Kaskaden-Schwelle UND um mind. 15% gestiegen
            if r_max >= BOEN_ALARM * _kask_frac and e_max > 0 and r_max >= e_max * 1.15:
                # FF (mittl. Windgeschwindigkeit) als Frontgeschwindigkeit – besser als Böe (FFX)
                recent_ff = max(((b.get('FF') or 0) * 3.6 for b in buf[-2:]), default=0)
                kask_st.append({'dist_km': st['dist_km'], 'ffx': r_max, 'ff': recent_ff, 'name': st['name']})
        if len(kask_st) >= 2:  # mind. 2 Stationen – 1 Station = lokales Phänomen oder Messartefakt
            wk = 1
            wk_speed = round(max(s['ffx'] for s in kask_st), 1)
            nearest_kask = min(kask_st, key=lambda x: x['dist_km'])
            # Frontgeschwindigkeit = mittl. Wind (FF), Fallback: 65% der Böe (empirisch)
            front_kmh = nearest_kask.get('ff') or (nearest_kask['ffx'] * 0.65)
            wk_front_kmh = round(front_kmh, 1)
            if front_kmh >= 5:
                wk_eta = max(0, round(nearest_kask['dist_km'] / (front_kmh / 60)))
            log.debug(f'[TAWES wind_kaskade] {len(kask_st)} Stationen zunehmend | stärkste: {wk_speed}km/h | ETA: {wk_eta}min')
        elif kask_st:
            log.debug(f'[TAWES wind_kaskade] Nur {len(kask_st)} Station zunehmend – zu wenig für Vorwarnung (mind. 2 nötig)')

    # Drucktrend: Luftdruck-Änderung über die letzten ~20 Minuten (2 Zyklen)
    # Fallende Drucktendenz < -0.5 hPa/20min kann auf herannahende Unwetter hinweisen
    druck_trend = 0.0
    p_diffs = []
    for st in (upstream or nearby)[:5]:
        buf = list(TAWES_BUFFER.get(st['id'], []))
        if len(buf) >= 3:
            p_now  = buf[-1].get('P')
            p_prev = buf[-3].get('P')
            if p_now is not None and p_prev is not None:
                p_diffs.append(round(p_now - p_prev, 2))
    if p_diffs:
        druck_trend = round(sum(p_diffs) / len(p_diffs), 2)
        if druck_trend < -0.5:
            log.debug(f'[TAWES druck] Fallende Tendenz: {druck_trend} hPa/20min – mögliche Wetterfront')

    # Regen – v0.9.70: alpine Stationen aus dem Upstream-Regen-Konsens ausschließen
    # (identisch zum Wind-Konsens-Filter; CLAUDE.md: "Alpine Stationen aus Konsens ausgeschlossen").
    # Regen auf 1600 m Seehöhe ≠ Tal-Regen und darf den Konsens-Nenner nicht aufblähen.
    upstream_tal = [st for st in upstream
                    if not (TAWES_MAX_UPSTREAM_HOEHE > 0 and st.get('alt', 0) > TAWES_MAX_UPSTREAM_HOEHE)]
    reg_up = 0; r_up_mm = 0.0; r_start = {}
    for st in upstream_tal:
        buf = list(TAWES_BUFFER.get(st['id'], []))
        for i in range(len(buf)-1, max(-1, len(buf)-4), -1):
            if (buf[i].get('RR') or 0) > 0.1: r_start[st['id']] = -(len(buf)-1-i); break
    # reg_up = 1 nur wenn Konsens-Schwelle erreicht – verhindert false-positive TAWES-Boost in build_alarm()
    # (vorher: reg_up=1 bei erster Station mit Regen → INCA+TAWES-Kombination auch ohne Konsens)
    _regen_min_konsens = max(1, math.ceil(len(upstream_tal) * TAWES_MIN_ALARM_PCT / 100))
    if len(r_start) >= _regen_min_konsens:
        reg_up = 1
        for sid in r_start:
            m = max((b.get('RR') or 0 for b in list(TAWES_BUFFER[sid])[-3:]), default=0)
            if m*6 > r_up_mm: r_up_mm = round(m*6, 1)
    # Lokal-Regen – alpine Stationen ausschließen (Regen auf 1600m ≠ lokaler Regen im Tal)
    r_lok = 0; r_lok_mm = 0.0; r_lok_st = ''
    lok_r = [s for s in all_st if s['dist_km'] <= 40 and (s.get('RR') or 0) > 0.1
             and not (TAWES_MAX_UPSTREAM_HOEHE > 0 and s.get('alt', 0) > TAWES_MAX_UPSTREAM_HOEHE)]
    if lok_r:
        r_lok = 1; lok_a = [s for s in lok_r if s['dist_km'] <= TAWES_REGEN_LOKAL_KM]
        if lok_a:
            best = max(lok_a, key=lambda s: s.get('RR') or 0); r_lok_mm = round((best.get('RR') or 0)*6, 1)
            r_lok_st = f'{best["name"]} ({best["dist_km"]:.0f}km) {r_lok_mm}mm/h'

    # Physik-ETA: nächste Upstream-Station mit Regen + Windgeschwindigkeit → Reisezeit
    # Regenfront bewegt sich in Windrichtung mit ~Windgeschwindigkeit.
    # Formel: eta_min = dist_km / (wind_kmh / 60) → Minuten bis Ankunft
    eta_physik = -1
    eta_physik_station = ''
    if w_up_kmh >= 5 and reg_up:
        up_mit_regen = sorted(
            [s for s in upstream if (s.get('RR') or 0) > 0.1],
            key=lambda s: s['dist_km']
        )
        if up_mit_regen:
            naechste = up_mit_regen[0]
            # FF (mittl. Wind) als Frontgeschwindigkeit – konsistent mit Kaskade-ETA; Fallback: 65% der Böe
            _front_kmh_p = naechste.get('FF_kmh') or (w_up_kmh * 0.65)
            eta_physik = max(0, round(naechste['dist_km'] / (_front_kmh_p / 60)))
            eta_physik_station = f'{naechste["name"]} ({naechste["dist_km"]:.0f}km)'
            # Sanity-Gate (v0.9.76): bei großer Distanz + schwachem Wind liefert die lineare
            # Extrapolation unrealistische Werte (mehrere Stunden) – als unzuverlässig verwerfen
            # statt sie als "Ankunft in X Minuten" in den Alarmtext einfließen zu lassen.
            if eta_physik > TAWES_REGEN_ETA_MAX_MIN:
                log.debug(f'[TAWES] Physik-ETA {eta_physik}min ({eta_physik_station}, {_front_kmh_p:.1f}km/h) '
                          f'> {TAWES_REGEN_ETA_MAX_MIN}min – als unzuverlässig verworfen')
                eta_physik = -1
                eta_physik_station = ''

    ns = upstream[0] if upstream else (nearby[0] if nearby else None)
    n_mit_daten = sum(1 for s in all_st if s.get('FF_kmh') is not None or s.get('FFX_kmh') is not None or s.get('RR') is not None)
    eta_log = f' | eta_physik={eta_physik}min ({eta_physik_station})' if eta_physik >= 0 else ''
    log.info(f'TAWES OK | {n_mit_daten}/{len(nearby)} Stationen aktiv | upstream={len(upstream)} (±{TAWES_UPSTREAM_WINKEL}° von {dom_wr_name}) | wind_up={w_up_kmh}km/h | regen_up={reg_up}{eta_log}')
    # Debug: Upstream-Stationen mit Messwerten
    for _s in upstream[:8]:
        log.debug(f'[TAWES upstream] {_s["name"]} ({_s.get("dist_km",0):.1f}km, {_s.get("bearing_name","?")}): FF={_s.get("FF_kmh")} FFX={_s.get("FFX_kmh")} RR={_s.get("RR")} Höhe={_s.get("alt",0)}m')
    if n_mit_daten < len(nearby) // 2:
        offline = [s['name'] for s in all_st if s.get('FF_kmh') is None and s.get('FFX_kmh') is None and s.get('RR') is None]
        log.debug(f'TAWES: {len(offline)} Stationen ohne aktuelle Messwerte: {", ".join(offline[:10])}{"..." if len(offline)>10 else ""}')
    return {
        'letztes_update': datetime.now().astimezone().strftime('%d.%m.%Y %H:%M:%S'),
        'dominante_windrichtung': round(dom_wr, 1), 'dominante_windrichtung_name': dom_wr_name,
        'wind_upstream_kmh': w_up_kmh, 'sturm_upstream': sturm_up, 'regen_upstream': reg_up, 'regen_upstream_mm': r_up_mm,
        'upstream_aktiv': len(upstream), 'upstream_zu_wenig': int(up_tal_cnt < 3),
        'regen_lokal': r_lok, 'regen_lokal_mm': r_lok_mm, 'regen_lokal_station': r_lok_st,
        'alpine_upstream': alp_cnt, 'naechste_station_name': ns['name'] if ns else '–',
        'naechste_station_km': ns['dist_km'] if ns else 0, 'naechste_station_richtung': ns.get('bearing_name', '–') if ns else '–',
        'eta_physik_min': eta_physik, 'eta_physik_station': eta_physik_station,
        'wind_kaskade': wk, 'wind_kaskade_eta_min': wk_eta, 'wind_kaskade_speed_kmh': wk_speed,
        'regen_eta_min': eta_physik,  # Alias für Regen-ETA (wird als tawes/regen_eta_min publiziert)
        'druck_trend': druck_trend,
        'gewitter_signal': 0,   # Reserviert – Blitzortung-Integration geplant
        'regen_konfidenz': 0,   # Reserviert – wird durch alarm/konfidenz abgedeckt
        'front_speed_kmh': wk_front_kmh if wk else 0,  # Frontgeschwindigkeit bei Kaskade (FF, nicht FFX)
        'alle_stationen': all_st, '_api_ok': True,
    }

# ---------------------------------------------------------------------------
# ZAMG – GeoSphere Austria Offizielle Warnungen
# ---------------------------------------------------------------------------
WARN_TYPES_FULL = {1:'wind', 2:'regen', 3:'schnee', 4:'glatteis', 5:'gewitter', 6:'hitze', 7:'kaelte', 8:'hagel'}
_STUFE_FARBE    = {1:'⚠️ GELB', 2:'🟠 ORANGE', 3:'🔴 ROT', 4:'🟣 LILA'}

def fetch_zamg():
    url  = f'https://warnungen.zamg.at/wsapp/api/getWarningsForCoords?lat={LAT:.6f}&lon={LON:.6f}&lang={LBLANG}'
    data = fetch_json(url, 'ZAMG')
    if data is None: return None
    now_ts = int(time.time())

    # API-Antwort: {"type":"Feature","properties":{"location":{...},"warnings":[...]}}
    # Warnungen sind in data['properties']['warnings'] – NICHT in data['warnings']!
    raw = []
    if isinstance(data, dict):
        raw = data.get('properties', {}).get('warnings', [])
        if not raw:  # Fallback für alte/alternative Formate
            raw = data.get('warnings', data.get('features', []))
            if not raw:
                for k in ('items', 'data', 'Warnings'):
                    if k in data: raw = data[k]; break
    if not raw:
        log.debug(f'ZAMG: Keine Warnungen in Antwort – Top-Keys: {list(data.keys())[:10]}')

    result = {wt: {'stufe':0,'aktiv':0,'bald':0,'tageswarnung':0,'start_epoch':0,'end_epoch':0,'notification':''} for wt in WARN_TYPES_FULL.values()}
    max_stufe = 0; akut = 0; irgendwas = 0; warn_texts = []; tages_texts = []
    # Tageswarnung-Horizont: bis zu 8 Stunden voraus (für Morgeninfo im notification/tageswarnung)
    TAGES_HORIZONT = 8 * 3600
    for w in raw:
        p = w.get('properties', w)
        # rawinfo enthält wtype/wlevel + Unix-Timestamps (bevorzugt!)
        rawinfo = p.get('rawinfo', {})
        try:
            wtype = int(rawinfo.get('wtype') or p.get('warntypid') or p.get('wtype') or
                        p.get('type') or p.get('warningtype') or 0)
        except: continue
        try:
            wlevel = int(rawinfo.get('wlevel') or p.get('warnstufeid') or p.get('wlevel') or
                         p.get('level') or p.get('warninglevel') or p.get('severity') or 0)
        except: continue
        typ = WARN_TYPES_FULL.get(wtype)
        if not typ or wlevel == 0: continue
        if wtype not in ZAMG_AKTIVE_TYPEN:
            log.debug(f'[ZAMG] Warntyp {wtype} ({typ}) ignoriert (nicht in AKTIVE_TYPEN)')
            continue
        # rawinfo.start/end sind Unix-Timestamps als Strings → direkt int()
        try: s_ep = int(rawinfo['start']) if rawinfo.get('start') else 0
        except: s_ep = 0
        try: e_ep = int(rawinfo['end'])   if rawinfo.get('end')   else 0
        except: e_ep = 0
        # Fallback auf ISO-Felder
        if not s_ep: s_ep = _parse_iso(p.get('startzeit', p.get('validFrom', p.get('start', ''))))
        if not e_ep: e_ep = _parse_iso(p.get('endzeit',   p.get('validTo',   p.get('end',   ''))))
        if e_ep == 0:
            if s_ep == 0:
                log.warning(f'[ZAMG] Warnung ohne Start/Endzeit empfangen – wird übersprungen')
                continue
            e_ep = s_ep + 86400
        # v0.9.70: unparsebare Startzeit (s_ep==0) NICHT als "sofort aktiv" (0 <= now <= e_ep) werten –
        # eine eigentlich erst morgen beginnende Warnung würde sonst sofort einen Alarm-Level auslösen.
        if s_ep == 0:
            log.warning(f'[ZAMG] Warnung ohne parsebare Startzeit (Typ {wtype}) – wird übersprungen')
            continue
        is_act   = s_ep <= now_ts <= e_ep
        is_soon  = not is_act and 0 < (s_ep - now_ts) <= 1800
        is_today = not is_act and not is_soon and 0 < (s_ep - now_ts) <= TAGES_HORIZONT
        if not (is_act or is_soon or is_today): continue
        if p.get('akutwarnung', rawinfo.get('gwa', p.get('gwa', p.get('isGWA', 0)))): akut = 1
        if wlevel > result[typ]['stufe']:
            result[typ]['stufe'] = wlevel; result[typ]['start_epoch'] = s_ep; result[typ]['end_epoch'] = e_ep
        result[typ]['aktiv']       = max(result[typ]['aktiv'],       int(is_act))
        result[typ]['bald']        = max(result[typ]['bald'],        int(is_soon))
        result[typ]['tageswarnung']= max(result[typ]['tageswarnung'], int(is_today))
        sf = _STUFE_FARBE.get(wlevel, f'Stufe {wlevel}')
        tn = L.get(typ, typ.upper())
        nt = f'{sf} – {tn} | {fmt_dt(s_ep)} – {fmt_dt(e_ep)}'
        result[typ]['notification'] = nt
        if is_act or is_soon:
            max_stufe = max(max_stufe, wlevel); irgendwas = 1
            if nt not in warn_texts: warn_texts.append(nt)
        elif is_today:
            irgendwas = 1  # Tageswarnung vorhanden → irgendwas_aktiv=1 für Morgenroutine-Gate in Loxone
            # Kurzbeschreibung was die Warnung in der Praxis bedeutet
            _TAGES_BED = {
                'gewitter': 'Gewitter mit Blitz und Donner möglich',
                'wind':     'Starke Böen und Sturmgefahr',
                'regen':    'Starkregen möglich',
                'hagel':    'Hagelschlag – Schäden an Fahrzeugen möglich',
                'schnee':   'Starker Schneefall – Behinderungen möglich',
                'glatteis': 'Glatteis und Rutschgefahr',
                'hitze':    'Extreme Hitze – ausreichend Flüssigkeit',
                'kaelte':   'Starker Frost – Kälteschutz beachten',
            }
            bed = _TAGES_BED.get(typ, tn)
            tt = f'📅 {fmt_dt(s_ep)}–{fmt_dt(e_ep)} | {sf} {bed} | Amtl. GeoSphere-Warnung'
            if tt not in tages_texts: tages_texts.append(tt)
    n_active = len([t for t, v in result.items() if v['aktiv']])
    n_today  = len([t for t, v in result.items() if v['tageswarnung']])
    log.info(f'GeoSphere ZAMG: OK | {n_active} aktiv | {n_today} Tageswarnungen | max_stufe={max_stufe} | akut={akut}')
    if n_active or n_today:
        for typ, v in result.items():
            if v['stufe']:
                log.debug(f'[ZAMG] {typ}: stufe={v["stufe"]} aktiv={v["aktiv"]} bald={v["bald"]} tages={v["tageswarnung"]} | {v["notification"]}')
    notif_tages = ' | '.join(tages_texts) if tages_texts else ''
    return {**result, 'max_stufe':max_stufe, 'akutwarnung':akut, 'irgendwas_aktiv':irgendwas,
            'letzter_abruf':datetime.now().astimezone().strftime('%d.%m.%Y %H:%M:%S'),
            'notification_geosphere':(' | '.join(warn_texts) if warn_texts else L['no_warns']),
            'notification_tageswarnung': notif_tages, '_api_ok':True}

# ---------------------------------------------------------------------------
# INCA Nowcast
# ---------------------------------------------------------------------------
# v0.9.72/74: Die GeoSphere-Nowcast-API ist regelmäßig überlastet ("The read operation
# timed out", HTTP 503 "failure to get a peer from the ring-balancer"). fetch_inca() macht
# deshalb EINEN kombinierten Abruf (v0.9.74, s.u.). Fehlt ein Parameter in der Antwort,
# soll das betroffene Feld nicht auf 0/255 zurückfallen (fälschlich "kein Wind"/"kein
# Regen"), sondern seinen letzten erfolgreich abgerufenen Wert behalten. Dafür wird pro
# Parameter der letzte gute Wert zwischengespeichert. Der Fehler-Streak-Zähler (siehe
# run()) bleibt davon unberührt und markiert `status`/`status/inca_ok` erst nach mehreren
# aufeinanderfolgenden Zyklen mit komplettem INCA-Ausfall (_FAIL_STREAK_LIMIT).
_inca_last_good = dict(
    ff_jetzt=0.0, fx_jetzt=0.0, fx_max_30min=0.0, fx_max_60min=0.0,
    rr_jetzt=0.0, rr_max_30min=0.0, rr_max_60min=0.0,
    pt_jetzt=255, pt_name=L['pt_none'],
    pt_bald=255, pt_bald_name='',
    bald_regen=0, bald_hagel=0, bald_graupel=0,
    bald_sturm_30=0, bald_sturm_60=0, minuten_bis_regen=-1, regen_alarm=0,
    fx_alarm_persist=0,
)
_INCA_PARAM_FELDER = {
    'ff': ('ff_jetzt',),
    'fx': ('fx_jetzt', 'fx_max_30min', 'fx_max_60min', 'bald_sturm_30', 'bald_sturm_60', 'fx_alarm_persist'),
    'rr': ('rr_jetzt', 'regen_alarm', 'rr_max_30min', 'rr_max_60min', 'minuten_bis_regen', 'bald_regen'),
    'pt': ('pt_jetzt', 'pt_name', 'pt_bald', 'pt_bald_name', 'bald_hagel', 'bald_graupel'),
}

def fetch_inca():
    """INCA Nowcast – alle 4 Parameter in EINEM kombinierten Abruf.
    URL-Format: lat_lon=LAT%2CLON&parameters=ff,fx,rr,pt&output_format=geojson"""
    if not INCA_ENABLED: return {}
    now = datetime.now(tz=timezone.utc)
    n_steps = max(1, INCA_HORIZON // 15)
    # Baseline = letzte bekannt-gute Werte, NICHT hart 0/255 – ein in der Antwort
    # fehlender Parameter darf die anderen 3 nicht überschreiben (s.o.).
    res = dict(_inca_last_good)
    _fehler = []
    _base = 'https://dataset.api.hub.geosphere.at/v1/timeseries/forecast/nowcast-v1-15min-1km'

    # v0.9.74: EIN kombinierter Abruf statt 4 parallelen Einzel-Calls. Das Live-Log
    # (2026-09-09) zeigte trotz 15s/2-Retry (v0.9.72) weiter Dauer-Timeouts UND
    # HTTP 503 "failure to get a peer from the ring-balancer" – 4 gleichzeitige Requests
    # derselben IP = 4× Last auf die überlastete API. Der Endpoint akzeptiert
    # parameters=ff,fx,rr,pt in einer Antwort (Struktur identisch zum TAWES-Abruf).
    # Timeout großzügig wie bei TAWES – der GeoSphere-Hub antwortet unter Last oft erst
    # nach 15–20 s.
    url = f'{_base}?lat_lon={LAT:.6f}%2C{LON:.6f}&parameters=ff,fx,rr,pt&output_format=geojson'
    data = fetch_json(url, 'INCA', retries=2, timeout=25)
    if not data:
        log.error('INCA: Alle 4 Parameter fehlgeschlagen (API-Timeout/Fehler)')
        return None
    ts_list  = data.get('timestamps', [])
    _params0 = (data.get('features') or [{}])[0].get('properties', {}).get('parameters', {})

    for param in ('ff', 'fx', 'rr', 'pt'):
        values = _params0.get(param, {}).get('data', [])
        if not values:
            _fehler.append(param)
            continue
        if param == 'ff':
            res['ff_jetzt'] = round(float(values[0]) * 3.6, 1) if values and values[0] is not None else 0.0
        elif param == 'fx':
            serie = [round(float(v) * 3.6, 1) for v in values[:n_steps] if v is not None and not (isinstance(v, float) and math.isnan(v))]
            res['fx_jetzt'] = serie[0] if serie else 0.0
            m30 = m60 = 0.0
            for i, ts in enumerate(ts_list[:n_steps]):
                if i >= len(serie): break
                v = serie[i]; t = _parse_iso(ts)  # t ist Unix-Timestamp als int
                if t <= now.timestamp() + 1800 and v > m30: m30 = v
                if t <= now.timestamp() + 3600 and v > m60: m60 = v
            res['fx_max_30min'] = round(m30, 1); res['fx_max_60min'] = round(m60, 1)
            res['bald_sturm_30'] = int(m30 >= BOEN_ALARM); res['bald_sturm_60'] = int(m60 >= BOEN_ALARM)
            # v0.9.70: Persistenz-Flag – INCA-only Wind-Alarm nur wenn ≥ 2 aufeinanderfolgende
            # 15-Min-Schritte die Schwelle reißen (INCA-Böenprognosen springen; ein einzelner
            # Modell-Spike ist kein belastbarer Alarm).
            _consec = _best = 0
            for i, ts in enumerate(ts_list[:n_steps]):
                if i >= len(serie): break
                if _parse_iso(ts) <= now.timestamp() + 3600 and serie[i] >= BOEN_ALARM:
                    _consec += 1; _best = max(_best, _consec)
                else:
                    _consec = 0
            res['fx_alarm_persist'] = int(_best >= 2)
        elif param == 'rr':
            serie = [round(float(v), 2) if v is not None and not (isinstance(v, float) and math.isnan(v)) else 0.0 for v in values[:n_steps]]
            res['rr_jetzt'] = serie[0] if serie else 0.0
            res['regen_alarm'] = int(res['rr_jetzt'] >= REGEN_ALARM)
            # Spitzenwerte der nächsten 30/60 min – gleiche Logik wie fx_max_30/60min
            m30r = m60r = 0.0
            for j, ts in enumerate(ts_list[:n_steps]):
                if j >= len(serie): break
                v = serie[j]; t_ts = _parse_iso(ts)
                if t_ts <= now.timestamp() + 1800 and v > m30r: m30r = v
                if t_ts <= now.timestamp() + 3600 and v > m60r: m60r = v
            res['rr_max_30min'] = round(m30r, 2)
            res['rr_max_60min'] = round(m60r, 2)
            # Erster Zeitschritt mit signifikantem Regen → ETA und bald_regen.
            # v0.9.72: bei erfolgreichem Abruf explizit zurücksetzen (statt vom
            # _inca_last_good-Fallback zu erben) – sonst bleibt eine frühere
            # Regen-ETA nach Wegfall des Signals fälschlich aktiv.
            res['minuten_bis_regen'] = -1; res['bald_regen'] = 0
            # Schwelle: 25% von REGEN_ALARM – filtert Modellrauschen (<0.01mm/h Artefakte)
            _eta_threshold = REGEN_ALARM * 0.25
            for i, ts in enumerate(ts_list[:n_steps]):
                if i < len(serie) and serie[i] >= _eta_threshold:
                    t_ts = _parse_iso(ts)
                    dt = max(0, int((t_ts - now.timestamp()) / 60))
                    res['minuten_bis_regen'] = dt; res['bald_regen'] = int(dt <= 30)
                    res['_regen_idx'] = i
                    break
        elif param == 'pt':
            serie = [int(v) if v is not None and not (isinstance(v, float) and math.isnan(v)) else 255 for v in values[:n_steps]]
            res['pt_jetzt'] = serie[0] if serie else 255
            res['pt_name'] = PT_NAME.get(res['pt_jetzt'], 'unbekannt')
            # v0.9.72: explizit zurücksetzen (siehe rr oben) statt fallback-Wert zu erben
            res['pt_bald'] = 255; res['pt_bald_name'] = ''
            res['bald_hagel'] = 0; res['bald_graupel'] = 0
            ri = res.get('_regen_idx', -1)
            if 0 <= ri < len(serie) and serie[ri] not in (255,):
                res['pt_bald'] = serie[ri]; res['pt_bald_name'] = PT_NAME.get(serie[ri], 'Regen')
            for i, ts in enumerate(ts_list[:n_steps]):
                if i < len(serie):
                    t = _parse_iso(ts)  # int Unix-Timestamp
                    if t <= now.timestamp() + 3600:
                        # v0.9.84: kein Hagel-Code in der API (5 = Schnee!) → bald_hagel bleibt 0;
                        # 8 = Eiskörner wird als bald_graupel (Information, kein Hagel-Alarm) geführt
                        if serie[i] == 8: res['bald_graupel'] = 1
        _inca_last_good.update({k: res[k] for k in _INCA_PARAM_FELDER[param]})
    if len(_fehler) == 4:
        log.error('INCA: Alle 4 Parameter fehlgeschlagen')
        return None
    if _fehler:
        log.warning(f'INCA: {len(_fehler)}/4 Parameter fehlen in der Antwort ({", ".join(_fehler)}) – letzter guter Wert verwendet')
    fx60 = res['fx_max_60min']
    rr_peak_log = res['rr_max_30min']
    peak_hint = f' (max30: {rr_peak_log})' if rr_peak_log > res['rr_jetzt'] else ''
    log.info(f'INCA OK | Böen {fx60} km/h | Regen {res["rr_jetzt"]}{peak_hint} mm/h | ETA {res["minuten_bis_regen"]}min | PT={res["pt_name"]}')
    # Debug: erste 4 Zeitschritte jedes Parameters als Überblick
    for _dbg_param, _dbg_key, _dbg_unit in (('ff','ff_jetzt','km/h'),('fx','fx_max_60min','km/h'),('rr','rr_jetzt','mm/h'),('pt','pt_name','')):
        if _dbg_param not in _fehler:
            try:
                _vals = _params0.get(_dbg_param, {}).get('data', [])[:4]
                log.debug(f'[INCA {_dbg_param}] Zeitschritte[0..3]: {_vals} | Resultat: {res[_dbg_key]}{_dbg_unit}')
            except Exception:
                pass
    res.pop('_regen_idx', None)
    res['letzter_abruf'] = datetime.now().astimezone().strftime('%d.%m.%Y %H:%M:%S')
    res['_api_ok'] = True
    return res

# ---------------------------------------------------------------------------
# Alarm-Aggregation (ZAMG + INCA + TAWES → alarm/ Topics)
# ---------------------------------------------------------------------------
def _stufe_al(s): return 0 if s<=0 else (1 if s==1 else (2 if s==2 else 3))
def _mm_al(mm):   return 0 if mm < REGEN_ALARM else (3 if mm >= 3*REGEN_ALARM else (2 if mm >= 2*REGEN_ALARM else 1))
def _fx_al(fx):   return 0 if fx < BOEN_ALARM  else (3 if fx >= 3*BOEN_ALARM  else (2 if fx >= 2*BOEN_ALARM  else 1))
# Notification-Rundung: verhindert Spam durch Mini-Schwankungen (41→42 km/h etc.)
# Alarm-Berechnungen bleiben unverändert – nur Anzeige-Text wird gröber gerundet.
def _nkm(v):  return int(float(v or 0) / 10 + 0.5) * 10  # Wind auf 10 km/h (arithm. Rundung: 45→50, nicht 40!)
def _nmm(v):  return int(float(v or 0) / 10 + 0.5) * 10  # Regen auf 10 mm/h (arithm. Rundung: 25→30, nicht 20!)
def _neta(v):  # ETA-Rundung: fein bei < 60 Min (5-Min), grob bei ≥ 60 Min (15-Min) – dämpft Stationswechsel-Artefakte
    v = float(v or 0)
    # v0.9.70: arithmetische Rundung (int(x+0.5)) statt round() – kein Banker's Rounding (konsistent zu _nkm/_nmm)
    if v < 60: return max(5, int(v / 5 + 0.5) * 5)
    return int(v / 15 + 0.5) * 15 or 15

# v0.9.79: Stabile Push-Texte. Die Zusammenfassung enthält nur noch GROBE Stufen (Wind-Band,
# ETA-Fenster) – die exakten Werte stehen in alarm/details. Dadurch ändert sich der Text
# nicht mehr bei jeder 10-km/h-Schwankung der Prognose (live: ~20 Meldungen an einem Tag).
_wind_band_idx = -1   # zuletzt angezeigtes Wind-Band (Hysterese), -1 = keine aktive Windwarnung
_WIND_BAND_BREITE = 30   # km/h pro Band
_WIND_BAND_HYST   = 10   # km/h: nach unten wechselt das Band erst, wenn der Wert deutlich darunter liegt

def _wind_band_label(peak):
    """Grobes Wind-Band mit Hysterese: nach oben sofort, nach unten erst mit 10 km/h Abstand."""
    global _wind_band_idx
    raw = int(float(peak or 0) // _WIND_BAND_BREITE)
    if _wind_band_idx < 0 or raw > _wind_band_idx:
        _wind_band_idx = raw
    elif raw < _wind_band_idx and float(peak or 0) < _wind_band_idx * _WIND_BAND_BREITE - _WIND_BAND_HYST:
        _wind_band_idx = raw
    idx = _wind_band_idx
    if idx <= 0: return f'unter {_WIND_BAND_BREITE} km/h'
    return f'{idx * _WIND_BAND_BREITE}–{(idx + 1) * _WIND_BAND_BREITE} km/h'

def _eta_band_label(v):
    """Grobes ETA-Fenster statt minutengenauer Angabe."""
    v = float(v or 0)
    if v <= 15: return 'in den nächsten 15 Minuten'
    if v <= 30: return 'in 15–30 Minuten'
    if v <= 60: return 'in 30–60 Minuten'
    return 'in über einer Stunde'

def build_alarm(zamg, inca, tawes, prev_alarm, trend=None, tawes_fresh=True, tawes_stale=False):
    """Multi-Source Alarm-Fusion mit Konfidenz-Scoring und Trend-Eskalation.

    Datenschichten:
      ZAMG  – amtl. GeoSphere Warnung → direktes Vertrauen, Level 1-3 ohne Korroboration
      INCA  – 15-min Nowcast (Modell) → allein max Level 1; mit Trend-Bestätigung max Level 2
      TAWES – Realmessungen der Umgebungsstationen → allein max Level 1;
              kombiniert mit INCA → voller Level 1-3

    Konfidenz-Score 0-100:
      Basis: ZAMG aktiv = 40 | INCA Signal = 30 | TAWES Signal = 20
      Bonus: Trend konsistent über ≥3 Zyklen = +10…+25 (aus trend['konfidenz_bonus'])
    """
    z = zamg or {}; i = inca or {}
    # v0.9.70: veraltete TAWES-Daten (API-Ausfall > 2 Intervalle) NICHT für die Alarm-Berechnung
    # verwenden – eingefrorene Messwerte (Kaskade/Sturm/Regen-Upstream) sonst Dauer-Fehlalarm.
    # Das ungefilterte tawes-Dict wird in publish_all() separat (mit _stale-Flag) publiziert.
    t = {} if tawes_stale else (tawes or {})
    tr = trend or {}

    trend_bonus   = tr.get('konfidenz_bonus', 0)
    inca_zyklen   = tr.get('inca_trend_zyklen', 0)
    regen_trend   = tr.get('regen_trend', 'unbekannt')
    eta_korr      = tr.get('eta_korrigiert', -1)

    # Physik-ETA aus TAWES: Entfernung der nächsten Upstream-Station mit Regen ÷ Windgeschwindigkeit
    eta_physik    = t.get('eta_physik_min', -1)

    # === REGEN ===
    a_r = 0; rq = '–'; conf_r = 0
    # ZAMG nur wenn aktiv ODER bald (< 30 Min) – fernere Warnungen nur in notification/tageswarnung
    _zr_d = z.get('regen', {})
    zr = _stufe_al(_zr_d.get('stufe', 0)) if (_zr_d.get('aktiv') or _zr_d.get('bald')) else 0
    if zr: a_r = max(a_r, zr); rq = 'ZAMG'; conf_r = max(conf_r, 40)

    rr       = i.get('rr_jetzt', 0) or 0
    rr_max30 = i.get('rr_max_30min', 0) or 0
    eta      = i.get('minuten_bis_regen', -1)
    ir_raw   = _mm_al(rr) or (1 if eta > 0 else 0)
    tawes_regen = bool(t.get('regen_upstream', 0) or t.get('regen_lokal', 0))
    up_mm    = t.get('regen_upstream_mm', 0) or 0
    lok_mm   = t.get('regen_lokal_mm', 0) or 0

    # Physik-ETA Konfidenz: INCA-Modell und TAWES-Reisezeit stimmen überein?
    # Übereinstimmung innerhalb 10 Min = starke gegenseitige Bestätigung → +15 Konfidenzpunkte
    eta_physik_bonus = 0
    if eta > 0 and eta_physik >= 0 and abs(eta - eta_physik) <= 10:
        eta_physik_bonus = 15

    if ir_raw:
        conf_r += 30
        rr_peak = max(rr, rr_max30)
        if tawes_regen or zr:
            ir  = max(_mm_al(rr_peak), 1)
            rq  = f'INCA+TAWES ({rr}→{rr_peak}mm/h)' if tawes_regen else f'INCA+ZAMG ({rr}→{rr_peak}mm/h)'
        elif inca_zyklen >= 4:
            ir  = min(2, max(_mm_al(rr_peak), 1))
            rq  = f'INCA ({rr}→{rr_peak}mm/h, {inca_zyklen} Zyklen)'
        else:
            ir  = min(1, _mm_al(rr)) if rr >= REGEN_ALARM else (1 if eta > 0 else 0)
            rq  = f'INCA ({rr}mm/h)' if rr > 0 else f'INCA (Regen ~{eta}min)'
        a_r = max(a_r, ir)

    if tawes_regen:
        conf_r += 20
    # TAWES upstream: Stufe aus gemessenen mm/h → immer durch _mm_al (Schwelle gilt)
    # Ohne INCA-Signal: max Stufe 1 (single-source Messung)
    if up_mm >= REGEN_ALARM:
        tr_lvl = _mm_al(up_mm) if ir_raw else min(1, _mm_al(up_mm))
        a_r = max(a_r, tr_lvl)
        if rq == '–': rq = f'TAWES_UP ({up_mm}mm/h)'
    # TAWES lokal: immer max Stufe 1 (nur Lokal-Station, kein Upstream-Konsens)
    if lok_mm >= REGEN_ALARM:
        a_r = max(a_r, 1)
        if rq == '–': rq = f'TAWES_LOK ({t.get("regen_lokal_station","")}) {lok_mm}mm/h'

    # Trend-Bonus auf Konfidenz, limitiert auf max Level
    conf_r = min(100, conf_r + trend_bonus + eta_physik_bonus)

    # === WIND ===
    a_w = 0; wq = '–'; conf_w = 0
    _zw_d = z.get('wind', {})
    zw = _stufe_al(_zw_d.get('stufe', 0)) if (_zw_d.get('aktiv') or _zw_d.get('bald')) else 0
    if zw: a_w = max(a_w, zw); wq = 'ZAMG'; conf_w = max(conf_w, 40)

    fx60     = i.get('fx_max_60min', 0) or 0
    iw_raw   = _fx_al(fx60)
    fx_persist = bool(i.get('fx_alarm_persist', 0))
    # v0.9.70: bei veralteten TAWES-Daten (API-Ausfall > 2 Intervalle) alle TAWES-Wind-Signale ignorieren
    _t_kaskade = bool(t.get('wind_kaskade', 0)) and not tawes_stale
    _t_sturm   = bool(t.get('sturm_upstream', 0)) and not tawes_stale
    tawes_wind = bool(_t_kaskade or _t_sturm)
    w_up     = t.get('wind_upstream_kmh', 0) or 0

    if iw_raw:
        conf_w += 30
        if tawes_wind or zw:
            iw = iw_raw; wq = f'INCA+TAWES ({fx60}km/h)' if tawes_wind else f'INCA+ZAMG ({fx60}km/h)'
        elif fx_persist:
            iw = min(1, iw_raw); wq = f'INCA ({fx60}km/h)'
        else:
            # v0.9.70: INCA-only Wind-Alarm nur bei ≥ 2 aufeinanderfolgenden Prognose-Schritten
            iw = 0; wq = f'INCA ({fx60}km/h – Einzelspitze, kein Alarm)'
            log.debug(f'[Alarm] INCA-Wind {fx60}km/h nur ein Prognose-Schritt – kein INCA-only Alarm')
        a_w = max(a_w, iw)
    if tawes_wind: conf_w += 20
    if _t_sturm:
        tw = _fx_al(w_up) if iw_raw else min(1, _fx_al(w_up))
        if tw: a_w = max(a_w, tw); wq = wq if wq != '–' else f'TAWES_STURM ({w_up}km/h)'
    global _kaskade_konsistenz
    if tawes_stale:
        _kaskade_konsistenz = 0
    if _t_kaskade:
        # v0.9.70: Konsistenz-Zähler NUR bei frischem TAWES-Abruf hochzählen – nicht auf den
        # Zwischen-Loop-Zyklen die dasselbe gecachte tawes-Dict wiederverwenden (sonst feuerte
        # der Alarm nach einer einzigen echten Erkennung statt nach 2 Zyklen).
        if tawes_fresh:
            _kaskade_konsistenz += 1
        _keta   = t.get('wind_kaskade_eta_min', -1)
        _eta_ok = (_keta < 0 or _keta <= KASKADE_ALARM_MAX_ETA)
        # ETA unbekannt → strengeres Gate (3 statt 2 bestätigte Zyklen)
        _need   = 2 if _keta >= 0 else 3
        if a_w == 0 and _eta_ok and _kaskade_konsistenz >= _need:
            a_w = 1; wq = 'TAWES_KASKADE'
        elif a_w == 0:
            if not _eta_ok:
                log.debug(f'[Alarm] Kaskade: ETA {_keta} Min > {KASKADE_ALARM_MAX_ETA} Min – Alarm unterdrückt')
            else:
                log.debug(f'[Alarm] Kaskade: Zyklus {_kaskade_konsistenz}/{_need} (frisch={tawes_fresh}) – warte auf Bestätigung')
    else:
        _kaskade_konsistenz = 0
    conf_w = min(100, conf_w + trend_bonus)

    # === GEWITTER / HAGEL / SCHNEE ===
    # ZAMG-Stufen nur wenn aktiv ODER bald (< 30 Min) – fernere Warnungen nur in notification/tageswarnung
    _zg_d = z.get('gewitter', {})
    a_g = _stufe_al(_zg_d.get('stufe', 0)) if (_zg_d.get('aktiv') or _zg_d.get('bald')) else 0
    gs  = int(t.get('gewitter_signal', 0) or 0)
    if gs >= 1: a_g = max(a_g, 1)
    if gs >= 2: a_g = max(a_g, 2)
    if z.get('akutwarnung', 0): a_g = max(a_g, 2)

    # v0.9.78: min(2,...)-Deckel entfernt – eine offizielle ZAMG Rot/Lila-Warnung erreicht
    # jetzt wie bei Wind/Regen/Gewitter auch für Hagel und Schnee/Glatteis Alarm-Stufe 3.
    _zh_d = z.get('hagel', {})
    a_h = _stufe_al(_zh_d.get('stufe', 0)) if (_zh_d.get('aktiv') or _zh_d.get('bald')) else 0
    # v0.9.84: INCA-Niederschlagsart löst keinen Hagel-Alarm mehr aus (API kennt keinen Hagel; Schnee wurde fälschlich als Hagel gewertet)

    _zs_d = z.get('schnee', {}); _ze_d = z.get('glatteis', {})
    a_s = max(
        _stufe_al(_zs_d.get('stufe', 0)) if (_zs_d.get('aktiv') or _zs_d.get('bald')) else 0,
        _stufe_al(_ze_d.get('stufe', 0)) if (_ze_d.get('aktiv') or _ze_d.get('bald')) else 0
    )
    # v0.9.84: nur Glatteis-Typen (3 gefrierender Regen, 8 Eiskörner) – normaler Schnee/Schneeregen löst bewusst keinen Alarm aus
    if i.get('pt_jetzt',255) in (3,8): a_s = max(a_s, 1)

    a_ges = max(a_w, a_r, a_g, a_h, a_s)
    # Konfidenz: Basis 40 Punkte wenn ZAMG-Warnung aktiv/bald, 20 Punkte für INCA-basierte Signale
    conf_g_val = (40 if z.get('gewitter',{}).get('aktiv') or z.get('gewitter',{}).get('bald') else 20) if a_g > 0 else 0
    conf_h_val = (40 if z.get('hagel',{}).get('aktiv')   or z.get('hagel',{}).get('bald')   else 20) if a_h > 0 else 0
    conf_s_val = (40 if (z.get('schnee',{}).get('aktiv') or z.get('schnee',{}).get('bald') or
                         z.get('glatteis',{}).get('aktiv') or z.get('glatteis',{}).get('bald')) else 20) if a_s > 0 else 0
    konfidenz = max(conf_r, conf_w, conf_g_val, conf_h_val, conf_s_val) if a_ges > 0 else 0
    prev_g = int((prev_alarm or {}).get('gesamt', 0))
    entw = int(prev_g >= 1 and a_ges == 0)

    # ETA-Auswahl: Reihenfolge der Verlässlichkeit
    # 1. Trendkorrigierter INCA-ETA (Extrapolation der Zeitreihe)
    # 2. Physik-ETA aus TAWES Reisezeit (wenn INCA und Physik sich einig sind → nimm den früheren)
    # 3. INCA-Rohwert
    if eta_korr >= 0 and eta_physik >= 0 and eta_physik_bonus > 0:
        # Beide Quellen aktiv und sie stimmen überein → früherer Wert = konservativer
        eta_best = min(eta_korr, eta_physik)
    elif eta_korr >= 0:
        eta_best = eta_korr
    elif eta_physik >= 0 and tawes_regen:
        # Kein INCA-Trend, aber Physik-ETA aus bestätigtem TAWES-Regen
        eta_best = eta_physik
    else:
        eta_best = eta if eta >= 0 else -1

    # Zusammenfassung in Alltagssprache: Was wird gewarnt, Warum (Quelle), Wie sicher, Was bedeutet das.
    # Kein Fachjargon – verständlich auch ohne Meteorologie-Kenntnisse.
    def _w_quelle(zd, wq_str):
        """Lesbare Quellenangabe für Wind-Warnung."""
        sf = _STUFE_FARBE.get(zd.get('stufe') or 0, '')
        if zd.get('stufe'):            return f'Amtliche Warnung {sf} (GeoSphere Austria)'
        # TAWES_KASKADE vor TAWES prüfen – Kaskade ist Vorwarnung (mind. 2 Tal-Stationen), KEIN Konsens!
        if 'TAWES_KASKADE' in wq_str:  return 'Vorwarnung – Böenanstieg an mind. 2 Upstream-Stationen erkannt'
        if 'TAWES' in wq_str:          return 'Wetterstationen in der Umgebung bestätigt'
        if 'INCA'  in wq_str:          return 'Wetterradar-Prognose'
        return 'Wetterradar-Prognose'

    def _r_quelle(zd, rq_str):
        """Lesbare Quellenangabe für Regen-Warnung."""
        sf = _STUFE_FARBE.get(zd.get('stufe') or 0, '')
        if zd.get('stufe'):              return f'Amtliche Warnung {sf} (GeoSphere Austria)'
        if 'TAWES' in rq_str and 'INCA' in rq_str: return 'Radar + Wetterstationen bestätigt'
        if 'TAWES' in rq_str:           return 'Wetterstationen in der Umgebung'
        if 'INCA'  in rq_str:           return 'Wetterradar-Prognose'
        return 'Wetterradar-Prognose'

    kfz_txt = ('sehr zuverlässig' if konfidenz >= 80 else
               ('zuverlässig'     if konfidenz >= 60 else
               ('wahrscheinlich'  if konfidenz >= 40 else 'unsicher')))
    parts = []
    det   = []   # exakte Werte für alarm/details (ändern sich häufig – NICHT im Push-Text)

    # --- WIND ---
    global _wind_band_idx
    if a_w <= 0:
        _wind_band_idx = -1   # Windwarnung beendet → nächste Episode startet ohne Hysterese-Altlast
    if a_w > 0:
        zw_d    = z.get('wind', {})
        peak    = max(fx60, i.get('fx_jetzt', 0) or 0, w_up)
        wr_name = t.get('dominante_windrichtung_name', '') if tawes_wind else ''
        W_LBL   = ['', 'Böen erwartet', 'Sturm erwartet', 'Extremsturm']
        w_part  = f'💨 {W_LBL[min(a_w,3)]} (Warnstufe {a_w}/3)'
        if peak > 0:
            w_part += f' – Böen {_wind_band_label(peak)}'
            det.append(f'💨 Böen bis {_nkm(peak)} km/h' + (f' aus {wr_name}' if wr_name else ''))
        # v0.9.80b: Quelle im Push-Text nur grob (amtlich ODER Radar/Stationen) – die genaue Quelle
        # wechselt zwischen INCA/TAWES/Kaskade hin und her und erzeugte sonst Text-Änderungen
        # bei identischem Wind-Band. Genaue Quelle → alarm/details.
        w_q = _w_quelle(zw_d, wq)
        w_part += f' | {w_q if zw_d.get("stufe") else "Wetterradar / Wetterstationen"}'
        if not zw_d.get('stufe'): det.append(f'Quelle Wind: {w_q}')
        # Kaskade: ETA nur in den Details (minutengenau, schwankt stark)
        if 'TAWES_KASKADE' in wq:
            _keta = t.get('wind_kaskade_eta_min', -1)
            if _keta > 0: det.append(f'Sturmfront-Ankunft in ~{_neta(_keta)} Min')
        if zw_d.get('aktiv') and zw_d.get('end_epoch', 0) > 0:
            det.append(f'Wind-Warnung gültig bis {fmt_dt(zw_d["end_epoch"])}')
        elif zw_d.get('bald') and zw_d.get('start_epoch', 0) > 0:
            det.append(f'Wind-Warnung gültig ab {fmt_dt(zw_d["start_epoch"])}')
        parts.append(w_part)

    # --- REGEN ---
    if a_r > 0:
        zr_d = z.get('regen', {})
        R_LBL = ['', 'Regen möglich', 'Regen im Anmarsch', 'Starkregen']
        rp    = f'🌧️ {R_LBL[min(a_r,3)]} (Warnstufe {a_r}/3)'
        # v0.9.76: _nmm() rundet auf 10 mm/h-Schritte – bei rr knapp über der 0.1mm-Schwelle
        # (z.B. 0.3 mm/h) ergab das den widersprüchlichen Text "0 mm/h bereits vor Ort".
        # Menge nur zeigen wenn nach Rundung noch etwas Sichtbares übrig bleibt.
        # v0.9.79: Push-Text nur mit grobem ETA-Fenster; Menge/Trend/genaue ETA → alarm/details
        if rr > 0.1 and _nmm(rr) > 0:
            det.append(f'🌧️ {_nmm(rr)} mm/h bereits vor Ort')
        elif up_mm > 0 and _nmm(up_mm) > 0:
            det.append(f'🌧️ {_nmm(up_mm)} mm/h in der näheren Umgebung gemessen')
        if eta_best > 0:
            rp += f' | Ankunft {_eta_band_label(eta_best)}'
            det.append(f'Regen-Ankunft in ca. {_neta(eta_best)} Minuten')
        elif eta_best == 0: rp += ' | Regen ist jetzt vor Ort'
        if zr_d.get('aktiv') and zr_d.get('end_epoch', 0) > 0:
            det.append(f'Regen-Warnung gültig bis {fmt_dt(zr_d["end_epoch"])}')
        elif zr_d.get('bald') and zr_d.get('start_epoch', 0) > 0:
            det.append(f'Regen-Warnung gültig ab {fmt_dt(zr_d["start_epoch"])}')
        if regen_trend == 'stark_zunehmend': det.append('Regen-Intensität nimmt rasch zu')
        elif regen_trend == 'zunehmend':     det.append('Regen-Intensität nimmt zu')
        elif regen_trend == 'abnehmend':     det.append('Regen lässt nach')
        r_q = _r_quelle(zr_d, rq)
        rp += f' | {r_q if zr_d.get("stufe") else "Wetterradar / Wetterstationen"}'
        if not zr_d.get('stufe'): det.append(f'Quelle Regen: {r_q}')
        parts.append(rp)

    # --- GEWITTER ---
    if a_g > 0:
        zg_d   = z.get('gewitter', {})
        gs_sig = int(t.get('gewitter_signal', 0) or 0)
        G_LBL  = ['', 'Gewitter möglich', 'Gewitter wahrscheinlich', 'Heftiges Gewitter']
        sf_g   = _STUFE_FARBE.get(zg_d.get('stufe') or 0, '')
        if zg_d.get('stufe'):
            g_src = f'Amtliche Warnung {sf_g} (GeoSphere Austria)'
        elif i.get('bald_hagel') or i.get('bald_graupel'):
            g_src = 'Wetterradar zeigt Hagelzellen / Graupel'
        else:
            g_src = 'Wetterradar-Prognose'
        g_part = f'⚡ {G_LBL[min(a_g,3)]} (Warnstufe {a_g}/3) | Blitz und Donner erwartet | {g_src}'
        if zg_d.get('aktiv') and zg_d.get('end_epoch', 0) > 0:
            det.append(f'Gewitter-Warnung gültig bis {fmt_dt(zg_d["end_epoch"])}')
        elif zg_d.get('bald') and zg_d.get('start_epoch', 0) > 0:
            det.append(f'Gewitter-Warnung gültig ab {fmt_dt(zg_d["start_epoch"])}')
        parts.append(g_part)

    # --- HAGEL ---
    if a_h > 0:
        zh_d = z.get('hagel', {})
        sf_h = _STUFE_FARBE.get(zh_d.get('stufe') or 0, '')
        if zh_d.get('stufe'):
            h_src = f'Amtliche Warnung {sf_h} (GeoSphere Austria)'
        elif i.get('bald_hagel'):
            h_src = 'Hagelkörner laut Wetterradar möglich'
        else:
            h_src = 'Graupel laut Wetterradar möglich'
        h_part = f'🌨 Hagelgefahr (Warnstufe {a_h}/3) | Schäden an Fahrzeugen und Pflanzen möglich | {h_src}'
        if zh_d.get('aktiv') and zh_d.get('end_epoch', 0) > 0:
            det.append(f'Hagel-Warnung gültig bis {fmt_dt(zh_d["end_epoch"])}')
        parts.append(h_part)

    # --- SCHNEE / EIS ---
    if a_s > 0:
        zs_d  = z.get('schnee', {})
        ze_d  = z.get('glatteis', {})
        zse_d = zs_d if (zs_d.get('stufe') or 0) >= (ze_d.get('stufe') or 0) else ze_d
        sf_s  = _STUFE_FARBE.get(zse_d.get('stufe') or 0, '')
        s_src = f'Amtliche Warnung {sf_s} (GeoSphere Austria)' if zse_d.get('stufe') else 'Wetterradar-Prognose'
        s_part = f'❄️ Schnee- und Glatteisgefahr (Warnstufe {a_s}/3) | Rutschgefahr auf Straßen möglich | {s_src}'
        if zse_d.get('aktiv') and zse_d.get('end_epoch', 0) > 0:
            det.append(f'Schnee/Glatteis-Warnung gültig bis {fmt_dt(zse_d["end_epoch"])}')
        parts.append(s_part)

    # v0.9.79: Zuverlässigkeit schwankt zyklisch (wahrscheinlich ↔ zuverlässig ↔ sehr zuverlässig)
    # und war der zweithäufigste Auslöser für Text-Änderungen → nur noch in alarm/details.
    if parts and konfidenz >= 40:
        det.append(f'Prognose-Zuverlässigkeit: {kfz_txt}')
    zusf = ' | '.join(parts) if parts else ('Entwarnung – kein Unwetter mehr aktiv' if entw else '')
    details = ' | '.join(det)

    return {'details':details,'gesamt':a_ges,'wind':a_w,'regen':a_r,'gewitter':a_g,'hagel':a_h,'schnee':a_s,
            'stufe':z.get('max_stufe',0),'wind_quelle':wq,'regen_quelle':rq,
            'konfidenz':konfidenz,'eta_min':eta_best,'regen_trend':regen_trend,
            'entwarnung':entw,'zusammenfassung':zusf}

def _notification_inca(i, alarm=None):
    """Nowcast-Nachricht in Klartext – 60-Minuten-Vorschau, für Loxone gut lesbar."""
    if not i: return ''
    fx60 = i.get('fx_max_60min', 0) or 0
    rr   = i.get('rr_jetzt', 0) or 0
    eta  = i.get('minuten_bis_regen', -1)
    al   = alarm or {}
    rq   = al.get('regen_quelle', '')
    kfz  = al.get('konfidenz', 0)
    rtr  = al.get('regen_trend', '')
    eta_b= al.get('eta_min', eta)
    kfz_txt = ('sehr zuverlässig' if kfz >= 80 else ('zuverlässig' if kfz >= 60 else ('wahrscheinlich' if kfz >= 40 else 'unsicher')))
    parts = []
    # Wind/Sturm
    if i.get('bald_sturm_30'):
        parts.append(f'💨 Starke Sturmböen bis {_nkm(fx60)} km/h in weniger als 30 Minuten erwartet')
    elif i.get('bald_sturm_60'):
        parts.append(f'💨 Sturmböen bis {_nkm(fx60)} km/h in den nächsten 60 Minuten möglich')
    # Hagel / Graupel
    if i.get('bald_hagel'):     parts.append('🌨 Hagelgefahr in den nächsten 60 Minuten – Schäden an Fahrzeugen möglich')
    elif i.get('bald_graupel'): parts.append('Eiskörner in den nächsten 60 Minuten möglich')
    # Regen
    if rr >= REGEN_ALARM:
        best  = ' – von Wetterstationen in der Umgebung bestätigt' if 'TAWES' in rq else (' – laut amtlicher GeoSphere-Warnung' if 'ZAMG' in rq else '')
        trend = (', intensiviert sich rasch' if rtr == 'stark_zunehmend'
                 else (', Intensität nimmt zu' if rtr == 'zunehmend'
                 else (', lässt nach' if rtr == 'abnehmend' else '')))
        parts.append(f'🌧️ Regen ist vor Ort: {_nmm(rr)} mm/h{best}{trend}')
    elif eta_b > 0:
        best = ' – von Wetterstationen in der Umgebung bestätigt' if 'TAWES' in rq else ''
        sicherheit = f' (Zuverlässigkeit: {kfz_txt})' if kfz >= 40 else ''
        parts.append(f'🌧️ Regen erwartet in ca. {_neta(eta_b)} Minuten{best}{sicherheit}')
    # Fallback: nur dann Windhinweis wenn Böen >= 50% der Alarmschwelle (nicht bei harmlosem Wind)
    if not parts:
        if fx60 >= BOEN_ALARM * 0.5:
            parts.append(f'💨 Böen bis {_nkm(fx60)} km/h prognostiziert (Alarmschwelle: {_nkm(BOEN_ALARM)} km/h) – kein Regenalarm')
        else:
            pt = i.get('pt_name', '')
            parts.append(f'Kein Alarm – {pt if pt else "kein Niederschlag erwartet"}')
    return ' | '.join(parts)

def _notification_tawes(t, alarm=None):
    """Messnetz-Nachricht in Klartext – zeigt was Umgebungsstationen gerade messen."""
    if not t: return ''
    al   = alarm or {}
    eta_b= al.get('eta_min', -1)
    rtr  = al.get('regen_trend', '')
    wr   = t.get('dominante_windrichtung_name', '–')
    n_up = t.get('upstream_aktiv', 0) or 0
    n_ges= len(t.get('alle_stationen', []))
    parts = []
    # Wind
    w_up = t.get('wind_upstream_kmh', 0) or 0
    if t.get('sturm_upstream'):
        parts.append(f'💨 Sturmböen aus {wr} in der Umgebung – {_nkm(w_up)} km/h ({n_up} Stationen)')
    elif t.get('wind_kaskade'):
        keta = t.get('wind_kaskade_eta_min', -1)
        if (keta < 0 or keta <= KASKADE_ALARM_MAX_ETA) and _kaskade_konsistenz >= 2:
            s = f'💨 Sturmfront aus {wr} nähert sich'
            if keta > 0: s += f' – Ankunft in ~{_neta(keta)} Minuten'
            parts.append(s)
    elif w_up >= BOEN_ALARM * 0.75 and n_up > 0:
        parts.append(f'💨 Wind aus {wr} nimmt zu – {_nkm(w_up)} km/h gemessen, nähert sich der Alarmschwelle ({_nkm(BOEN_ALARM)} km/h)')
    # Regen
    up_mm = t.get('regen_upstream_mm', 0) or 0
    if up_mm > 0:
        s = f'🌧️ Regen aus {wr} nähert sich – {_nmm(up_mm)} mm/h gemessen'
        if eta_b > 0: s += f', Ankunft in ~{_neta(eta_b)} Minuten'
        if rtr == 'stark_zunehmend': s += ', intensiviert sich rasch'
        elif rtr == 'zunehmend': s += ', Intensität nimmt zu'
        parts.append(s)
    elif t.get('regen_lokal'):
        lok    = t.get('regen_lokal_station', '') or ''
        lok_mm = t.get('regen_lokal_mm', 0) or 0
        s = f'🌧️ Regen in der Nähe: {_nmm(lok_mm)} mm/h'
        if lok: s += f' (bei {lok})'
        parts.append(s)
    # Fallback
    if not parts:
        if n_ges > 0:
            parts.append(f'{n_ges} Wetterstationen in der Umgebung – aktuell kein Unwetter-Signal')
    return ' | '.join(parts)

# ---------------------------------------------------------------------------
# State & Hauptloop
# ---------------------------------------------------------------------------
def load_state():
    try:
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, 'r', encoding='utf-8') as f: return json.load(f)
    except: pass
    return {}

def _sanitize_nan(o):
    """Ersetzt NaN/Inf rekursiv durch None – json.dump(allow_nan=False) wirft sonst
    ValueError und die komplette State-Datei wird NICHT aktualisiert (v0.9.57–59: real
    aufgetreten). Danach lud jeder Neustart einen veralteten alarm.gesamt."""
    if isinstance(o, float):
        return None if (math.isnan(o) or math.isinf(o)) else o
    if isinstance(o, dict):
        return {k: _sanitize_nan(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_sanitize_nan(v) for v in o]
    return o

def save_state(data):
    tmp = STATE_FILE + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        os.replace(tmp, STATE_FILE)
        return
    except ValueError as e:
        log.error(f'save_state: NaN/Inf im State ({e}) – bereinige und schreibe erneut')
    except Exception as e:
        log.error(f'save_state Fehler (State-Datei nicht aktualisiert): {e}')
        return
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(_sanitize_nan(data), f, ensure_ascii=False, indent=2, allow_nan=False)
        os.replace(tmp, STATE_FILE)
    except Exception as e:
        log.error(f'save_state: auch nach NaN-Bereinigung fehlgeschlagen: {e}')

def _episode_stand(alarm):
    """Schwere des aktuellen Alarms je Gefahr – Grundlage dafür, ob etwas NEUES oder SCHLIMMERES zu melden ist."""
    a = alarm or {}
    stand = {k: int(a.get(k, 0) or 0) for k in ('wind', 'regen', 'gewitter', 'hagel', 'schnee')}
    stand['gesamt'] = int(a.get('gesamt', 0) or 0)
    stand['amtlich'] = str(a.get('zusammenfassung', '')).count('Amtliche Warnung')
    stand['windband'] = _wind_band_idx if stand['wind'] > 0 else -1
    return stand

def _episode_verschaerft(stand):
    """True, wenn gegenüber dem bereits Gemeldeten irgendetwas zugenommen hat (neue Gefahr, höhere Stufe,
    höheres Windband, neue amtliche Warnung). Abschwächungen und Schwankungen zurück zählen nicht."""
    return any(v > _episode.get(k, -1 if k == 'windband' else 0) for k, v in stand.items())

def publish_all(status_msg, tawes=None, zamg=None, inca=None, alarm=None, prev=None, first=False):
    global _prev_notif_alle, _prev_notif_alle_ts, _prev_notif_alle_ges, _prev_notif_tawes, _prev_notif_tawes_ts, _prev_notif_inca, _prev_notif_inca_ts, _prev_notif_geosphere, _prev_notif_geosphere_ts, _prev_notif_tages, _prev_notif_tages_ts, _prev_alarm_gesamt, _prev_zusammenfassung, _prev_zusammenfassung_ts, _prev_details, _zero_since, _last_mqtt_error_text, _episode
    now =datetime.now().astimezone(); ts_iso = now.strftime('%d.%m.%Y %H:%M:%S'); ts_epoch = int(now.timestamp())
    _now = time.time()
    publish('letzter_abruf_datum',  ts_iso); publish('letzter_abruf_epoch', ts_epoch); publish('status/last_seen', ts_epoch)
    publish('status', L['status_ok'] if status_msg == 'OK' else L['status_err'].format(v=status_msg), retain=True)
    # v0.9.70: ok-Flags aus dem Fehler-Streak-Zähler (nicht aus dem _api_ok-Flag des
    # gecachten Dicts). So sind status, status/api_fehler und status/*_ok konsistent:
    # "Fehler" erst nach mehreren aufeinanderfolgenden Fehlversuchen (_FAIL_STREAK_LIMIT) –
    # ein einzelner transienter Timeout erzeugt keine Loxone-Push mehr.
    zamg_ok  = 1 if (zamg  and _fail_streak['zamg']  < _FAIL_STREAK_LIMIT['zamg'])  else 0
    inca_ok  = 1 if (inca  and _fail_streak['inca']  < _FAIL_STREAK_LIMIT['inca'])  else 0
    tawes_ok = 1 if (tawes and _fail_streak['tawes'] < _FAIL_STREAK_LIMIT['tawes']) else 0
    publish('status/zamg_ok',         zamg_ok)
    publish('status/inca_ok',         inca_ok)
    publish('status/tawes_ok',        tawes_ok)
    publish('status/mqtt_reconnects', _mqtt_reconnect_count)
    publish('status/mqtt_fehler',     _last_mqtt_error_text)   # leer = OK, sonst letzter Disconnect-Grund
    # Fehlertext für Loxone Push-Notifications (leer = alles OK)
    fehler_teile = []
    if ZAMG_ENABLED  and not zamg_ok:  fehler_teile.append('ZAMG: API-Fehler')
    if INCA_ENABLED  and not inca_ok:  fehler_teile.append('INCA: API-Fehler')
    if TAWES_ENABLED and not tawes_ok: fehler_teile.append('TAWES: API-Fehler')
    publish('status/api_fehler', ' | '.join(fehler_teile), retain=True)
    publish('status/api_ok', 1 if not fehler_teile else 0)

    # ZAMG
    if zamg:
        publish('zamg/max_stufe',       zamg.get('max_stufe', 0))
        publish('zamg/irgendwas_aktiv', zamg.get('irgendwas_aktiv', 0))
        publish('zamg/akutwarnung',     zamg.get('akutwarnung', 0))
        publish('zamg/letzter_abruf',   zamg.get('letzter_abruf', ''))
        for typ in WARN_TYPES_FULL.values():
            d = zamg.get(typ, {})
            publish(f'zamg/{typ}/stufe',       d.get('stufe', 0))
            publish(f'zamg/{typ}/aktiv',       d.get('aktiv', 0))
            publish(f'zamg/{typ}/bald',        d.get('bald', 0))
            publish(f'zamg/{typ}/start_epoch', d.get('start_epoch', 0))
            publish(f'zamg/{typ}/end_epoch',   d.get('end_epoch', 0))
            publish(f'zamg/{typ}/notification',d.get('notification', ''))
        # notification/geosphere: Inhalts-Gate + 30-Min-Heartbeat (v0.9.75).
        # Vorher jeden ZAMG-Zyklus (Standard alle 5 Min) bedingungslos publiziert – bei
        # dauerhaft aktiver Warnung ohne Textänderung sorgte das für eine retained-Message-
        # Flut auf diesem Topic. State wird nur bei erfolgreichem publish() fortgeschrieben.
        _geo_txt = zamg.get('notification_geosphere', L['no_warns'])
        _geo_changed   = (_geo_txt != _prev_notif_geosphere)
        _geo_heartbeat = (_now - _prev_notif_geosphere_ts) > _HEARTBEAT_S
        if first or _geo_changed or _geo_heartbeat:
            if publish('notification/geosphere', _geo_txt):
                _prev_notif_geosphere    = _geo_txt
                _prev_notif_geosphere_ts = _now

    # INCA – MQTT-Topics behalten alte Namen (inca/fx, inca/ff, inca/rr, inca/pt)
    # Interne Feldnamen sind jetzt fx_jetzt, ff_jetzt, rr_jetzt, pt_jetzt
    if inca:
        publish('inca/fx',       inca.get('fx_jetzt', 0))
        publish('inca/ff',       inca.get('ff_jetzt', 0))
        publish('inca/rr',       inca.get('rr_jetzt', 0))
        publish('inca/pt',       inca.get('pt_jetzt', 255))
        for k in ('regen_alarm','pt_name','pt_bald','pt_bald_name',
                  'fx_max_30min','fx_max_60min','bald_regen','bald_hagel','bald_graupel',
                  'bald_sturm_30','bald_sturm_60','minuten_bis_regen','letzter_abruf'):
            publish(f'inca/{k}', inca.get(k, '' if k in ('pt_name','pt_bald_name','letzter_abruf') else 0))

    # TAWES
    if tawes and tawes.get('_api_ok', True):
        _tawes_str_keys = {'dominante_windrichtung_name', 'regen_lokal_station'}
        for k in ('dominante_windrichtung','dominante_windrichtung_name','upstream_aktiv','upstream_zu_wenig',
                  'wind_upstream_kmh','sturm_upstream','regen_upstream','regen_upstream_mm',
                  'regen_lokal','regen_lokal_mm','regen_lokal_station','alpine_upstream','letztes_update',
                  'wind_kaskade','wind_kaskade_eta_min','wind_kaskade_speed_kmh',
                  'regen_eta_min','regen_konfidenz','front_speed_kmh','druck_trend','gewitter_signal'):
            publish(f'tawes/{k}', tawes.get(k, '' if k in _tawes_str_keys else 0))
        ns = f'{tawes.get("naechste_station_name","–")} ({tawes.get("naechste_station_km",0)}km) {tawes.get("naechste_station_richtung","–")}'
        publish('tawes/naechste_station', ns)
        publish('tawes/stationen_anzahl',  len(tawes.get('alle_stationen', [])))
        publish('tawes/stale', int(bool(tawes.get('_stale', 0))))
        publish('tawes/api_ok', tawes_ok)

    # Alarm
    a_ges = 0
    if alarm:
        a_ges = alarm.get('gesamt', 0)
        for k in ('gesamt','wind','regen','gewitter','hagel','schnee','stufe','entwarnung'):
            publish(f'alarm/{k}', alarm.get(k, 0))
        # konfidenz: 0-100 Score aus Multi-Source-Fusion (ersetzt binäres regen_konfidenz)
        publish('alarm/konfidenz',     alarm.get('konfidenz', 0))
        publish('alarm/eta_min',       alarm.get('eta_min', -1))
        publish('alarm/regen_trend',   alarm.get('regen_trend', 'unbekannt'))
        # wind_quelle/regen_quelle immer senden (Diagnose-Topics für Loxone-Visualisierung)
        for k in ('wind_quelle','regen_quelle'):
            publish(f'alarm/{k}', alarm.get(k, '–'))
        # alarm/zusammenfassung: Level-Gate – nur wenn sich Alarm-Level ändert (siehe unten)

    # Notification-Texte berechnen (Gate-Entscheidung weiter unten)
    notif_alle = ''
    nt_inca  = _notification_inca(inca, alarm)    if inca  else ''
    nt_tawes = _notification_tawes(tawes, alarm)  if tawes else ''

    # Tageswarnung: ZAMG-Warnungen 0-8h in der Zukunft → Frühinfo für Morgenroutine
    # Inhalts-Gate + 30-Min-Heartbeat (v0.9.75) – gleiches Muster wie notification/geosphere.
    notif_tages = (zamg or {}).get('notification_tageswarnung', '')
    _tages_changed   = (notif_tages != _prev_notif_tages)
    _tages_heartbeat = (_now - _prev_notif_tages_ts) > _HEARTBEAT_S
    if first or _tages_changed or _tages_heartbeat:
        if publish('notification/tageswarnung', notif_tages):
            _prev_notif_tages    = notif_tages
            _prev_notif_tages_ts = _now

    # MIN_STUFE_PUSH ([NOTIFICATIONS] MIN_STUFE, Einstellungen → Notifications): Mindest-
    # Alarmstufe, ab der notification/alle (das "Push-Empfehlungs"-Topic) überhaupt Inhalt
    # bekommt. Gilt NUR für dieses eine Topic – alarm/*, alarm/zusammenfassung und die
    # Detail-Notifications (tawes/inca) sind Statustexte für Loxone-Automatisierungen und
    # bleiben von der Notification-Präferenz des Users unberührt.
    # v0.9.82: Haltefrist beim Aufheben. Schwankt der Wind um die Schwelle, fiel der Alarm kurz auf
    # 0 und kam 20 Min später zurück (live 17:22 Entwarnung → 17:42 neuer Alarm = 2 Meldungen).
    # Die Aufhebung (Level ≥1 → 0) wird erst nach _CLEAR_HOLD_S ununterbrochen 0 gemeldet.
    # alarm/* Rohwerte bleiben unverändert – nur die Meldungs-Topics werden gehalten.
    global _zero_since
    _hold_clear = False
    if a_ges == 0 and _prev_alarm_gesamt >= 1 and not first:
        if _zero_since == 0.0: _zero_since = _now
        if (_now - _zero_since) < _CLEAR_HOLD_S:
            _hold_clear = True
            a_ges = _prev_alarm_gesamt
            alarm = dict(alarm or {}, gesamt=a_ges, zusammenfassung=_prev_zusammenfassung)
            log.debug(f'[Status] Aufhebung gehalten (seit {int(_now - _zero_since)}s Level 0, Haltefrist {_CLEAR_HOLD_S}s)')
    else:
        _zero_since = 0.0
    # v0.9.85: Während einer Wetterlage nur Verschärfungen melden. Geht die Lage zurück (Stufe, Windband, Regen endet)
    # oder pendelt sie, bleiben die Meldungs-Topics unverändert; aktuelle Werte stehen weiter in alarm/* und alarm/details.
    _stand = None
    if not _hold_clear and a_ges >= 1:
        _stand = _episode_stand(alarm)
        if _episode and not first and _prev_zusammenfassung and not _episode_verschaerft(_stand):
            _stand = None
            a_ges  = _prev_alarm_gesamt
            alarm  = dict(alarm or {}, zusammenfassung=_prev_zusammenfassung)
    elif not _hold_clear:
        _episode = {}   # Entwarnung: die nächste Wetterlage wird wieder von vorne gemeldet
    _notify_ges  = a_ges if a_ges >= MIN_STUFE_PUSH else 0
    _notify_entw = int(_prev_notif_alle_ges >= 1 and _notify_ges == 0)
    if _notify_ges >= 1:
        # notification/alle: zusammenfassung enthält Quelle + Zeit + Messwerte.
        # ZAMG-Offizialtext anhängen wenn nicht bereits enthalten.
        notif_alle = (alarm or {}).get('zusammenfassung', '')
        if zamg and zamg.get('irgendwas_aktiv'):
            zamg_txt = zamg.get('notification_geosphere', '')
            if zamg_txt and zamg_txt not in notif_alle:
                notif_alle = (notif_alle + ' | ' + zamg_txt) if notif_alle else zamg_txt
    # Fallback: Alarm vorhanden aber zusammenfassung leer (sollte nicht passieren, aber sicher ist sicher)
    if _notify_ges >= 1:
        # Fallback wenn zusammenfassung leer (sollte nicht passieren)
        if not notif_alle:
            notif_alle = f'⚠️ Unwetter-Alarm (Stufe {a_ges}/3) – Details in alarm/zusammenfassung'
            log.warning(f'notification/alle: Fallback-Text (zusammenfassung war leer bei alarm={a_ges})')
    elif _notify_entw:
        notif_alle = L['entwarnung']
    else:
        # Kein Alarm (oder unter MIN_STUFE_PUSH): Tageswarnung weiterleiten wenn vorhanden, sonst leer
        notif_alle = notif_tages if notif_tages else ''
    if _hold_clear:
        notif_alle = _prev_notif_alle   # Haltefrist: letzten Text unverändert lassen

    # alarm/zusammenfassung: Level-Gate (primär) + Inhalts-Gate + 30-Min-Heartbeat (Selbstheilung).
    # v0.9.70: Vorher NUR Level-Gate → ging der eine Publish beim Level-Wechsel verloren
    # (MQTT kurz getrennt), blieb die retained Message für immer stehen und das Gate feuerte
    # nie wieder. Jetzt: (a) Inhalts-Gate fängt einen verpassten Publish im nächsten Zyklus auf,
    # (b) Heartbeat begrenzt die max. Standzeit auf 30 Min, (c) beim Daemon-Start (first)
    # wird einmal bedingungslos publiziert um die Broker-Retained-Message zu resynchronisieren,
    # (d) der Gate-State wird NUR bei erfolgreichem publish() fortgeschrieben.
    _prev_level      = _prev_alarm_gesamt
    _level_changed   = (a_ges != _prev_alarm_gesamt)
    _zusf_aktuell    = (alarm or {}).get('zusammenfassung', '')
    _content_changed = (_zusf_aktuell != _prev_zusammenfassung)
    _zusf_heartbeat  = (_now - _prev_zusammenfassung_ts) > _HEARTBEAT_S
    if first or _level_changed or _content_changed or _zusf_heartbeat:
        # leerer String (kein Alarm) → löscht die retained Message im Broker
        if publish('alarm/zusammenfassung', _zusf_aktuell or ''):
            _prev_zusammenfassung    = _zusf_aktuell
            _prev_zusammenfassung_ts = _now
            _prev_alarm_gesamt       = a_ges
            if _stand:   # Gemeldetes merken (erst nach erfolgreichem Publish, sonst Wiederholung im nächsten Zyklus)
                _episode = {k: max(v, _episode.get(k, v)) for k, v in _stand.items()}
            if _level_changed and a_ges >= 1:
                log.info(f'[Status] Level {_prev_level}→{a_ges} | {_zusf_aktuell}')
            elif _level_changed:
                log.info(f'[Status] Alarm aufgehoben (Level {_prev_level}→0)')
        else:
            log.warning('[Status] alarm/zusammenfassung Publish fehlgeschlagen – Gate-State nicht fortgeschrieben, Retry im nächsten Zyklus')
    else:
        _prev_alarm_gesamt = a_ges   # Level unverändert: State nachziehen, kein Publish nötig

    # alarm/details: exakte Werte (Böen km/h, Richtung, mm/h, ETA, Zuverlässigkeit) – ändert sich
    # häufig, ist NICHT für Push gedacht, sondern für Visualisierung/Detailansicht in Loxone.
    _det_aktuell = (alarm or {}).get('details', '')
    if first or _det_aktuell != _prev_details:
        if publish('alarm/details', _det_aktuell or '', retain=True):
            _prev_details = _det_aktuell

    # notification/alle: Level-Wechsel / Text-Änderung / first → sofort; sonst Heartbeat (4 h).
    # Textänderungen bei GLEICHEM Level (ETA-Drift, Richtungswechsel W→WNW) feuern NICHT –
    # das verhindert Spam bei instabilen Kaskaden-ETAs oder Stationswechsel-Artefakten.
    # v0.9.70: _prev_* wird nur bei erfolgreichem publish() gesetzt (sonst Heartbeat-Uhr-Reset trotz verlorenem Publish).
    # v0.9.77: Trigger ist der MIN_STUFE_PUSH-gefilterte Level (_notify_ges), NICHT der rohe
    # a_ges – sonst würde z.B. bei MIN_STUFE_PUSH=2 jeder 0↔1-Flip (der inhaltlich für dieses
    # Topic IMMER leer bleibt) trotzdem einen Publish auslösen (unnötiger MQTT-Traffic).
    _notify_level_changed = (_notify_ges != _prev_notif_alle_ges)
    _heartbeat = (_now - _prev_notif_alle_ts) > _HEARTBEAT_S
    # v0.9.79: Der Text ist jetzt grob/stabil (Wind-Band, ETA-Fenster) → eine Textänderung ist
    # eine echte Änderung (z.B. Wind-Band springt 30–60 → 60–90) und wird sofort gemeldet.
    _notify_content_changed = (_notify_ges >= 1 and notif_alle != _prev_notif_alle)
    if first or _notify_level_changed or _notify_content_changed or _heartbeat:
        if publish('notification/alle', notif_alle):
            _prev_notif_alle     = notif_alle
            _prev_notif_alle_ts  = _now
            _prev_notif_alle_ges = _notify_ges
            if _notify_level_changed:
                log.info(f'[Notification] Level-Wechsel | {notif_alle}')
            else:
                log.debug(f'[Notification] Heartbeat | {notif_alle}')
        else:
            log.warning('[Notification] notification/alle Publish fehlgeschlagen – Retry im nächsten Zyklus')

    # notification/tawes + notification/inca: Inhalts-Gate + 30-Min-Mindestabstand bei gleichem Level.
    # Verhindert Notification-Spam durch ETA-Drift oder Stationswechsel-Artefakte.
    # Ausnahmen: sofort publishen bei Level-Wechsel ODER leerem Text (Entwarnung/Löschen).
    _DETAIL_MIN = 1800  # 30 Minuten
    _tawes_ok = first or _level_changed or not nt_tawes or (_now - _prev_notif_tawes_ts) > _DETAIL_MIN
    if nt_tawes != _prev_notif_tawes or first:
        if _tawes_ok:
            if publish('notification/tawes', nt_tawes or ''):   # v0.9.70: State nur bei Publish-Erfolg fortschreiben
                _prev_notif_tawes    = nt_tawes
                _prev_notif_tawes_ts = _now
        else:
            log.debug(f'[Notification/TAWES] Throttled (< 30 Min bei Level {a_ges}) | {nt_tawes[:80] if nt_tawes else "leer"}')
    _inca_ok = first or _level_changed or not nt_inca or (_now - _prev_notif_inca_ts) > _DETAIL_MIN
    if nt_inca != _prev_notif_inca or first:
        if _inca_ok:
            if publish('notification/inca', nt_inca or ''):
                _prev_notif_inca    = nt_inca
                _prev_notif_inca_ts = _now
        else:
            log.debug(f'[Notification/INCA] Throttled (< 30 Min bei Level {a_ges}) | {nt_inca[:80] if nt_inca else "leer"}')

    # INCA: Felder heißen direkt fx_jetzt/ff_jetzt/rr_jetzt/pt_jetzt – keine Aliases nötig
    inca_st = {k: v for k, v in (inca or {}).items() if k != '_api_ok'}

    # TAWES: alle_stationen auf UI-relevante Felder reduzieren (Stationsliste in index.php)
    tawes_st = {k: v for k, v in (tawes or {}).items() if k != '_api_ok'}
    tawes_st['alle_stationen'] = [
        {'name': s.get('name',''), 'dist_km': s.get('dist_km', 0),
         'bearing_name': s.get('bearing_name', '–'), 'ist_upstream': s.get('ist_upstream', False),
         'ist_alpin': s.get('ist_alpin', False),
         'FF_kmh': s.get('FF_kmh'), 'FFX_kmh': s.get('FFX_kmh'), 'RR': s.get('RR')}
        for s in (tawes or {}).get('alle_stationen', [])
    ]

    # State speichern
    save_state({
        'letztes_update': ts_iso, 'letzter_abruf_epoch': ts_epoch, 'status': status_msg,
        # Top-Level: index.php liest diese direkt (nicht verschachtelt)
        'akutwarnung':          (zamg or {}).get('akutwarnung', 0),
        'irgendwas_aktiv':      (zamg or {}).get('irgendwas_aktiv', 0),
        'max_stufe':            (zamg or {}).get('max_stufe', 0),
        'zamg_letztes_update':  (zamg or {}).get('letzter_abruf', ''),
        'inca_letztes_update':  (inca or {}).get('letzter_abruf', ''),
        'tawes_letztes_update': (tawes or {}).get('letztes_update', ''),
        'notification_alle':    notif_alle,
        'notification_tageswarnung': notif_tages,
        # Trend-Snapshot für UI-Anzeige
        'trend': {
            'regen':     (alarm or {}).get('regen_trend', ''),
            'eta_min':   (alarm or {}).get('eta_min', -1),
            'konfidenz': (alarm or {}).get('konfidenz', 0),
            'n_zyklen':  len(_TREND_HISTORY),
        },
        # Verschachtelt
        'zamg':  {k: v for k, v in (zamg or {}).items() if k != '_api_ok'},
        'inca':  inca_st,
        'alarm': alarm or {},
        'tawes': tawes_st,
    })

# Fallback-Watchdog: Hard Reset wenn seit sehr langer Zeit kein Publish geklappt hat.
# Normalfall: paho erkennt zombie TCP via keepalive (180s) und reconnectet automatisch.
# Dieser Watchdog ist nur letzter Ausweg für sehr defekte TCP-Stacks.
MQTT_WATCHDOG_TIMEOUT = 3600

def run():
    # Instanz-Exklusiv-Lock: verhindert Doppelstart auch bei Race-Conditions.
    # (LoxBerry-Restart UND @reboot-Cron starten gleichzeitig → erster gewinnt Lock)
    # Der Lock wird in _on_signal() freigegeben wenn der Daemon sauber beendet wird.
    global _lock_fd
    my_pid = os.getpid()
    if fcntl is not None:
        try:
            _lock_fd = open(LOCK_FILE, 'w')
            fcntl.flock(_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (IOError, OSError):
            log.warning('Lock belegt – warte bis alte Instanz beendet (max. 12s)...')
            deadline = time.time() + 12
            got_lock = False
            while time.time() < deadline:
                try:
                    fcntl.flock(_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    got_lock = True
                    break
                except (IOError, OSError):
                    time.sleep(1)
            if not got_lock:
                log.warning('Lock-Timeout – töte alle alten Instanzen')
                try:
                    r = subprocess.run(['pgrep', '-f', 'unwetter4lox_daemon.py'], capture_output=True, text=True)
                    for pid_str in r.stdout.strip().split():
                        try:
                            other = int(pid_str)
                            if other == my_pid: continue
                            try:
                                os.kill(other, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                            except PermissionError:
                                # Prozess gehört anderem User (z.B. root wenn Web-UI gestartet hat)
                                log.warning(f'Lock-Timeout: SIGKILL PID {other} verweigert – SIGTERM Fallback')
                                try: os.kill(other, signal.SIGTERM)
                                except: pass
                        except ValueError: pass
                except: pass
                # Timed wait statt blockierendem flock – verhindert ewigen Hang wenn Kill fehlschlug
                dl2 = time.time() + 15
                got_lock2 = False
                while time.time() < dl2:
                    try:
                        fcntl.flock(_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        got_lock2 = True
                        break
                    except (IOError, OSError):
                        time.sleep(1)
                if not got_lock2:
                    log.warning('Lock nach Kill-Timeout nicht freigegeben – starte trotzdem weiter')

    # PID-Datei früh schreiben: schließt Watchdog-Race-Window.
    # Ohne frühes Schreiben könnte der Watchdog (1-59/5 cron) uns als abgestürzt
    # werten und einen zweiten Start auslösen bevor wir die PID-Datei anlegen.
    try:
        with open(PID_FILE, 'w') as f: f.write(str(my_pid))
    except: pass

    # Alte Instanzen hart beenden. Wir verwenden SIGKILL weil:
    # - SIGTERM kann mit PermissionError fehlschlagen (z.B. LoxBerry-Restart startet als anderer User)
    # - Bei SIGTERM-Fehler blieb killed=[] → kein SIGKILL-Nachlegen → alte Instanz lief weiter → RC=7
    # - SIGKILL wird vom Kernel direkt ausgeführt, OS sendet sofort TCP-RST an MQTT-Broker
    # - flock Exklusiv-Lock stellt sicher dass nie zwei Instanzen gleichzeitig laufen
    #   → kein RC=7-Loop trotz stabilem (nicht PID-basiertem) Client-ID
    try:
        result = subprocess.run(
            ['pgrep', '-f', 'unwetter4lox_daemon.py'],
            capture_output=True, text=True
        )
        killed = []
        for pid_str in result.stdout.strip().split():
            try: other = int(pid_str)
            except ValueError: continue
            if other == my_pid: continue
            log.warning(f'Alte Instanz PID {other} – SIGKILL')
            try:
                os.kill(other, signal.SIGKILL)
                killed.append(other)
            except ProcessLookupError:
                pass  # Bereits beendet
            except PermissionError:
                log.warning(f'SIGKILL PID {other} verweigert (anderer User) – SIGTERM Fallback')
                try: os.kill(other, signal.SIGTERM); killed.append(other)
                except: pass
        if killed:
            time.sleep(5)   # OS-Zeit für TCP-RST-Propagation nach SIGKILL
    except Exception as e:
        log.warning(f'pgrep fehlgeschlagen: {e}')
        time.sleep(8)   # Fallback: warten falls pgrep nicht verfügbar

    log.info(f'Unwetter4Lox v{DAEMON_VERSION} gestartet | ZAMG={ZAMG_INTERVAL}s INCA={INCA_INTERVAL}s TAWES={TAWES_INTERVAL}s Loop={INTERVAL}s | Broker={MQTT_BROKER}:{MQTT_PORT} | MQTT-ID={_MQTT_CLIENT_ID} | Upstream=±{TAWES_UPSTREAM_WINKEL}° | Kaskade={TAWES_KASKADE_PCT}% | KaskadeMaxETA={KASKADE_ALARM_MAX_ETA}Min')
    log.info(f'Standort: LAT={LAT:.6f} LON={LON:.6f}')
    _typ_namen = {1:'wind',2:'regen',3:'schnee',4:'glatteis',5:'gewitter',6:'hitze',7:'kaelte',8:'hagel'}
    _aktiv_str = ', '.join(_typ_namen[t] for t in sorted(ZAMG_AKTIVE_TYPEN) if t in _typ_namen)
    _inaktiv   = [_typ_namen[t] for t in sorted(_typ_namen) if t not in ZAMG_AKTIVE_TYPEN]
    log.info(f'ZAMG Warntypen aktiv: {_aktiv_str}' + (f' | ignoriert: {", ".join(_inaktiv)}' if _inaktiv else ''))

    # TAWES-Cache beim Start löschen – frische Stationsdaten erzwingen
    if os.path.exists(TAWES_CACHE_FILE):
        try: os.remove(TAWES_CACHE_FILE)
        except: pass

    st = load_state(); st['status'] = 'Initialisierung...'; save_state(st)

    # Letzten Alarm-Level aus state.json wiederherstellen – verhindert Re-Notification bei
    # Daemon-Neustart wenn sich der Alarm-Level seit dem letzten Lauf nicht geändert hat.
    # Ohne diese Wiederherstellung würde _prev_alarm_gesamt=-1 dazu führen dass beim ersten
    # publish_all()-Aufruf immer "Level geändert" erkannt wird (z.B. -1→1 = false positive).
    global _prev_alarm_gesamt, _kaskade_konsistenz
    _saved_ges = int((st.get('alarm') or {}).get('gesamt', -1))
    if _saved_ges >= 0:
        _prev_alarm_gesamt = _saved_ges
        log.info(f'alarm/zusammenfassung Gate: Letzter Alarm-Level {_saved_ges} aus State geladen – kein Re-Publish bei gleichem Level')
    # Kaskade-Konsistenz-Gate: bei aktivem Kaskade-Alarm auf 2 setzen damit kein false Entwarnung
    # beim Neustart entsteht (analog zur _prev_alarm_gesamt-Wiederherstellung in v0.9.49)
    _saved_wq = (st.get('alarm') or {}).get('wind_quelle', '')
    if _saved_ges >= 1 and _saved_wq == 'TAWES_KASKADE':
        # v0.9.70: auf 1 statt 2 setzen – nach Neustart eine frische Bestätigung verlangen
        # (verhindert dass ein Neustart einen bereits ausgelaufenen Kaskade-Alarm re-armt).
        _kaskade_konsistenz = 1
        log.info('Kaskade-Gate: wind_quelle=TAWES_KASKADE aus State geladen – Konsistenz-Zähler auf 1 gesetzt (eine frische Bestätigung nötig)')

    # Initiale MQTT-Verbindung
    if not mqtt_connect():
        log.warning('MQTT: Startverbindung fehlgeschlagen – Daemon läuft weiter, aktiver Reconnect folgt im Main-Loop')

    global _first_disco_time, _last_hard_reset, _last_connect_retry
    first = True; last_zamg = 0; last_inca = 0; last_tawes = 0
    zamg = {}; inca = {}; tawes = st.get('tawes', {}); prev_alarm = st.get('alarm', {})

    while True:
        try:
            now = time.time()

            # --- MQTT-Status-Check ---
            # RC=7-Loop-Erkennung: _first_disco_time wird beim ERSTEN Disconnect gesetzt
            # und erst nach 120s stabiler Verbindung zurückgesetzt (NICHT bei jedem RC=0!).
            # Dieser Check läuft bei JEDER Loop-Iteration – auch wenn paho gerade verbunden ist,
            # weil im RC=7-Loop jeder Reconnect nach ~5s wieder gekickt wird.
            total_disco = now - _first_disco_time if _first_disco_time > 0 else 0
            if total_disco > 600:
                log.error(
                    f'MQTT: RC=7-Loop seit {total_disco/60:.1f}min '
                    f'({_mqtt_reconnect_count} Reconnects) – '
                    f'Daemon beendet sich, Watchdog startet sauber neu'
                )
                # v0.9.70: PID-Datei NICHT löschen! Der Watchdog-Cron prüft `[ -f PIDFILE ] && ! kill -0`.
                # Löschten wir sie hier, wäre die Guard-Bedingung false → Watchdog würde NICHT neu starten
                # (genau der Fall für den das Self-Healing gebaut wurde). Stale PID-Datei lassen → kill -0
                # schlägt fehl → Watchdog räumt selbst auf und startet neu.
                sys.exit(2)

            if not _mqtt_connected.is_set():
                elapsed_disco = now - _disconnect_since if _disconnect_since > 0 else 0
                if _mqtt_connect_time == 0.0:
                    # K2: Der Erst-Connect ist fehlgeschlagen (Broker beim Systemstart noch nicht
                    # erreichbar). paho's loop_start() läuft dann NICHT → es gibt keinen Auto-Reconnect.
                    # Deshalb hier aktiv erneut versuchen (Cooldown 60s gegen Dauerschleife).
                    if (now - _last_connect_retry) > 60:
                        _last_connect_retry = now
                        log.warning('MQTT: noch nie verbunden – aktiver Verbindungsversuch')
                        mqtt_connect()
                else:
                    log.info(f'MQTT: Warte auf Verbindung (seit {elapsed_disco:.0f}s getrennt, '
                             f'RC=7-Serie seit {total_disco:.0f}s, Reconnects: {_mqtt_reconnect_count})')
                    # Hard-Reset erst nach 600s Disconnect UND Cooldown 900s:
                    # paho versucht selbst mit Backoff 30→300s zu reconnecten – wir greifen
                    # nur ein wenn paho sich in einem Zombie-Zustand befindet (sehr selten).
                    if elapsed_disco > 600 and (now - _last_hard_reset) > 900:
                        log.warning(f'MQTT: {elapsed_disco/60:.1f}min getrennt – Hard Reset')
                        _last_hard_reset = now
                        mqtt_connect()
            else:
                # Verbunden: nach 120s Stabilität UND mind. einem erfolgreichen Publish seit
                # Beginn der Disconnect-Serie die Serie als beendet markieren (v0.9.70: vorher
                # reichte reine Verbindungszeit → bei flatterndem Broker wurde nie zurückgesetzt
                # und nach 600s griff unnötig sys.exit(2)).
                stable_for = now - _mqtt_connect_time if _mqtt_connect_time > 0 else 0
                _publish_seit_disco = _last_successful_publish > _first_disco_time
                if _first_disco_time > 0 and stable_for > 120 and _publish_seit_disco:
                    log.info(
                        f'MQTT: {stable_for:.0f}s stabil – RC=7-Serie beendet '
                        f'(Dauer {total_disco:.0f}s, {_mqtt_reconnect_count} Reconnects)'
                    )
                    _first_disco_time = 0.0
                elif (_last_successful_publish > 0 and
                      (now - _last_successful_publish) > MQTT_WATCHDOG_TIMEOUT and
                      (now - _last_hard_reset) > 900):
                    # Zombie-TCP-Fallback: keepalive=120s erkennt toten TCP in max. 180s und
                    # triggert automatischen paho-Reconnect. Dieser Zweig ist nur letzter Ausweg.
                    log.warning(
                        f'MQTT-Watchdog: Kein Publish seit {(now-_last_successful_publish)/60:.0f}min '
                        f'obwohl verbunden – Hard Reset (Reconnects gesamt: {_mqtt_reconnect_count})'
                    )
                    _last_hard_reset = now
                    mqtt_connect()

            status = 'OK'
            _api_fehler = []   # gefüllt erst ab _FAIL_STREAK_LIMIT[q] aufeinanderfolgenden Fehlversuchen
            zamg_fresh = inca_fresh = tawes_fresh = False

            def _quelle_fehler(q):
                _fail_streak[q] += 1
                if _fail_streak[q] >= _FAIL_STREAK_LIMIT[q]:
                    _api_fehler.append(f'{q.upper()} API Fehler')

            # ZAMG – konfiguriertes Intervall (Standard: INTERVAL, min 60s)
            if ZAMG_ENABLED and (first or now - last_zamg >= ZAMG_INTERVAL):
                try:
                    new_z = fetch_zamg()
                    if new_z and new_z.get('_api_ok'):
                        zamg = new_z; last_zamg = now; zamg_fresh = True; _fail_streak['zamg'] = 0
                    else:
                        _quelle_fehler('zamg')
                except Exception:
                    log.error(f'ZAMG Fehler: {traceback.format_exc()}'); _quelle_fehler('zamg')

            # INCA – konfiguriertes Intervall (Standard: INTERVAL, min 60s)
            if INCA_ENABLED and (first or now - last_inca >= INCA_INTERVAL):
                try:
                    new_i = fetch_inca()
                    if new_i and new_i.get('_api_ok'):
                        inca = new_i; last_inca = now; inca_fresh = True; _fail_streak['inca'] = 0
                    else:
                        _quelle_fehler('inca')
                except Exception:
                    log.error(f'INCA Fehler: {traceback.format_exc()}'); _quelle_fehler('inca')

            # TAWES – konfiguriertes Intervall (Standard: 480s, min 120s)
            if TAWES_ENABLED and (first or now - last_tawes >= TAWES_INTERVAL):
                try:
                    new_t = correlate_tawes(initial_history=first)
                    if new_t.get('_api_ok', True):
                        tawes = new_t; last_tawes = now; tawes_fresh = True; _fail_streak['tawes'] = 0
                    else:
                        _quelle_fehler('tawes')
                except Exception:
                    log.error(f'TAWES Fehler: {traceback.format_exc()}'); _quelle_fehler('tawes')

            if _api_fehler:
                status = ' | '.join(_api_fehler)

            # TAWES-Daten veraltet? (API seit > 2 Intervallen kein frisches Ergebnis, ODER
            # noch kein einziger erfolgreicher Abruf in diesem Daemon-Lauf → aus state.json
            # restaurierte tawes-Daten sind von unbekanntem Alter).
            # → transiente Signale (Kaskade, sturm_upstream) in build_alarm() ignorieren.
            tawes_stale = bool(TAWES_ENABLED and tawes and
                               (last_tawes == 0 or (now - last_tawes) > 2 * TAWES_INTERVAL))
            if isinstance(tawes, dict):
                tawes['_stale'] = tawes_stale

            # Trend-Engine: nur einbuchen wenn mindestens eine Quelle in diesem Zyklus frisch war
            # (v0.9.70: sonst wurden auf den Zwischen-Zyklen gecachte Werte doppelt gezählt →
            #  Slope/Konsistenz/konfidenz_bonus durch Duplikate verzerrt).
            if first or zamg_fresh or inca_fresh or tawes_fresh:
                _add_trend(inca or None, tawes or None)
            trend = _analyse_trend()
            if len(_TREND_HISTORY) >= 3 and (trend.get('regen_trend') != 'unbekannt' or trend.get('wind_trend') != 'unbekannt'):
                log.debug(f'Trend | Regen: {trend["regen_trend"]} (slope={trend["rr_slope"]}) '
                          f'| Wind: {trend["wind_trend"]} (slope={trend["fx_slope"]}) '
                          f'| ETA korr.: {trend["eta_korrigiert"]}min | Bonus: +{trend["konfidenz_bonus"]}')

            # Alarm aggregieren und publizieren
            alarm = build_alarm(zamg or None, inca or None, tawes or None, prev_alarm, trend=trend,
                                tawes_fresh=tawes_fresh, tawes_stale=tawes_stale)
            publish_all(status, tawes or None, zamg or None, inca or None, alarm, prev_alarm, first=first)
            prev_alarm = alarm
            first = False

        except Exception:
            log.error(f'Loop Fehler: {traceback.format_exc()}')
        time.sleep(INTERVAL)

if __name__ == '__main__':
    try: run()
    except Exception:
        with open(os.path.join(LOGDIR, 'crash.log'), 'a') as f:
            f.write(f'{datetime.now()} CRASH: {traceback.format_exc()}\n')
        sys.exit(1)
