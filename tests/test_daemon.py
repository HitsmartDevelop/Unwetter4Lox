"""
Unit-Tests für Unwetter4Lox Daemon.
Ausführen: python -m pytest tests/test_daemon.py -v
"""
import sys
import os
import math
import time
import json
import tempfile
import shutil
import unittest
from unittest.mock import MagicMock, patch
from collections import deque

# ---------------------------------------------------------------------------
# Vor dem Import: Fake-Umgebung aufbauen
# ---------------------------------------------------------------------------
TMPDIR = tempfile.mkdtemp(prefix='u4l_test_')

FAKE_CFG = """[LOCATION]
LAT=48.306900
LON=14.285800
NAME=Testort

[MQTT]
USE_LOXBERRY_MQTT=0
BROKER=127.0.0.1
PORT=1883
USER=
PASS=
TOPIC_PREFIX=unwetter

[ZAMG]
ENABLED=1

[INCA]
ENABLED=1
HORIZON_MINUTES=60

[SCHEDULE]
INTERVAL=300
ZAMG_INTERVAL=300
INCA_INTERVAL=300
TAWES_INTERVAL=480

[THRESHOLDS]
BOEN_ALARM=60
REGEN_ALARM=10.0

[NOTIFICATIONS]
MIN_STUFE=1

[TAWES]
ENABLED=1
MAX_DISTANCE_KM=120
MAX_STATIONS=25
MIN_ALARM_PROZENT=30
MAX_UPSTREAM_HOEHE_M=1200
REGEN_LOKAL_KM=25
UPSTREAM_WINKEL_GRAD=45
"""

def _setup_env():
    """Temp-Verzeichnisse und Fake-Config anlegen."""
    cfg_dir  = os.path.join(TMPDIR, 'config', 'plugins', 'unwetter4lox')
    data_dir = os.path.join(TMPDIR, 'data',   'plugins', 'unwetter4lox')
    log_dir  = os.path.join(TMPDIR, 'log',    'plugins', 'unwetter4lox')
    for d in (cfg_dir, data_dir, log_dir):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(cfg_dir, 'unwetter4lox.cfg'), 'w') as f:
        f.write(FAKE_CFG)
    os.environ['LBHOMEDIR']    = TMPDIR
    os.environ['LBPPLUGINDIR'] = 'unwetter4lox'

def _mock_external_modules():
    """LoxBerry SDK und paho-mqtt durch Mocks ersetzen."""
    mock_lb = MagicMock()
    mock_log_inst = MagicMock()
    mock_log_inst.filename = os.path.join(TMPDIR, 'log', 'plugins', 'unwetter4lox', 'daemon.log')
    mock_log_inst.start.return_value = None
    mock_lb.log.Logger.return_value = mock_log_inst

    for name in ('loxberry', 'loxberry.log', 'loxberry.mqtt', 'loxberry.system'):
        sys.modules[name] = mock_lb

    mock_paho = MagicMock()
    mock_mqtt_client = MagicMock()
    mock_mqtt_client.MQTT_ERR_SUCCESS = 0
    mock_paho.client = mock_mqtt_client
    sys.modules['paho']              = MagicMock()
    sys.modules['paho.mqtt']         = MagicMock()
    sys.modules['paho.mqtt.client']  = mock_mqtt_client

_setup_env()
_mock_external_modules()

# Jetzt erst den Daemon importieren
_BIN_DIR = os.path.join(os.path.dirname(__file__), '..', 'bin')
sys.path.insert(0, os.path.abspath(_BIN_DIR))
import unwetter4lox_daemon as D


def teardown_module(module):
    shutil.rmtree(TMPDIR, ignore_errors=True)


# ===========================================================================
# TEST: _parse_iso
# ===========================================================================
class TestParseIso(unittest.TestCase):

    def test_leerer_string_gibt_null(self):
        """Leerer String muss 0 zurückgeben, NICHT time.time()!
        Wichtig: der Caller berechnet e_ep = s_ep + 86400 wenn e_ep == 0."""
        self.assertEqual(D._parse_iso(''), 0)

    def test_none_gibt_null(self):
        self.assertEqual(D._parse_iso(None), 0)

    def test_iso_mit_z(self):
        from datetime import datetime, timezone as tz
        expected = int(datetime(2026, 6, 23, 10, 0, 0, tzinfo=tz.utc).timestamp())
        result = D._parse_iso('2026-06-23T10:00:00Z')
        self.assertAlmostEqual(result, expected, delta=5)

    def test_iso_ohne_sekunden(self):
        from datetime import datetime, timezone as tz
        expected = int(datetime(2026, 6, 23, 10, 0, 0, tzinfo=tz.utc).timestamp())
        result = D._parse_iso('2026-06-23T10:00Z')
        self.assertAlmostEqual(result, expected, delta=5)

    def test_iso_nur_datum(self):
        result = D._parse_iso('2026-06-23T00:00:00Z')
        self.assertGreater(result, 0)

    def test_ungueltig_gibt_null(self):
        self.assertEqual(D._parse_iso('kein-datum'), 0)
        self.assertEqual(D._parse_iso('abc'), 0)

    def test_gibt_int_zurueck(self):
        result = D._parse_iso('2026-06-23T10:00:00Z')
        self.assertIsInstance(result, int)

    def test_leeres_ergebnis_nie_groesser_1970(self):
        """Fehlende Zeitangaben dürfen kein positives Epoch liefern."""
        self.assertEqual(D._parse_iso(''), 0)
        self.assertEqual(D._parse_iso(None), 0)


# ===========================================================================
# TEST: _haversine
# ===========================================================================
class TestHaversine(unittest.TestCase):

    def test_gleicher_punkt_null(self):
        self.assertAlmostEqual(D._haversine(48.3069, 14.2858, 48.3069, 14.2858), 0.0, places=3)

    def test_linz_wels(self):
        """Linz → Wels ≈ 27 km"""
        km = D._haversine(48.3069, 14.2858, 48.1667, 14.0244)
        self.assertAlmostEqual(km, 27, delta=5)

    def test_linz_salzburg(self):
        """Linz → Salzburg ≈ 116 km"""
        km = D._haversine(48.3069, 14.2858, 47.8095, 13.0550)
        self.assertAlmostEqual(km, 116, delta=10)

    def test_symmetrisch(self):
        a = D._haversine(48.0, 14.0, 47.0, 13.0)
        b = D._haversine(47.0, 13.0, 48.0, 14.0)
        self.assertAlmostEqual(a, b, places=5)

    def test_immer_positiv(self):
        self.assertGreater(D._haversine(47.0, 13.0, 48.0, 14.0), 0)


# ===========================================================================
# TEST: _bearing
# ===========================================================================
class TestBearing(unittest.TestCase):

    def test_nord(self):
        b = D._bearing(48.0, 14.0, 49.0, 14.0)
        self.assertAlmostEqual(b % 360, 0.0, delta=2)

    def test_sued(self):
        b = D._bearing(48.0, 14.0, 47.0, 14.0)
        self.assertAlmostEqual(b, 180.0, delta=2)

    def test_ost(self):
        b = D._bearing(48.0, 14.0, 48.0, 15.0)
        self.assertAlmostEqual(b, 90.0, delta=5)

    def test_west(self):
        b = D._bearing(48.0, 14.0, 48.0, 13.0)
        self.assertAlmostEqual(b, 270.0, delta=5)

    def test_bereich_0_360(self):
        for lat2, lon2 in [(49.0, 14.0), (47.0, 14.0), (48.0, 15.0), (48.0, 13.0)]:
            b = D._bearing(48.0, 14.0, lat2, lon2)
            self.assertGreaterEqual(b, 0.0)
            self.assertLess(b, 360.0)


# ===========================================================================
# TEST: _mm_al / _fx_al (Alarm-Level)
# ===========================================================================
class TestAlarmLevel(unittest.TestCase):

    def setUp(self):
        D.REGEN_ALARM = 10.0
        D.BOEN_ALARM  = 60.0

    def tearDown(self):
        D.REGEN_ALARM = 10.0
        D.BOEN_ALARM  = 60.0

    # --- mm ---
    def test_mm_unter_schwelle_0(self):
        self.assertEqual(D._mm_al(0.0),  0)
        self.assertEqual(D._mm_al(9.99), 0)

    def test_mm_genau_schwelle_1(self):
        self.assertEqual(D._mm_al(10.0), 1)

    def test_mm_stufe_1(self):
        self.assertEqual(D._mm_al(15.0), 1)
        self.assertEqual(D._mm_al(19.99), 1)

    def test_mm_stufe_2(self):
        self.assertEqual(D._mm_al(20.0), 2)
        self.assertEqual(D._mm_al(25.0), 2)
        self.assertEqual(D._mm_al(29.99), 2)

    def test_mm_stufe_3(self):
        self.assertEqual(D._mm_al(30.0), 3)
        self.assertEqual(D._mm_al(100.0), 3)

    def test_mm_custom_schwelle(self):
        D.REGEN_ALARM = 5.0
        self.assertEqual(D._mm_al(4.99), 0)
        self.assertEqual(D._mm_al(5.0),  1)
        self.assertEqual(D._mm_al(10.0), 2)
        self.assertEqual(D._mm_al(15.0), 3)

    # --- fx ---
    def test_fx_unter_schwelle_0(self):
        self.assertEqual(D._fx_al(0.0),  0)
        self.assertEqual(D._fx_al(59.9), 0)

    def test_fx_stufe_1(self):
        self.assertEqual(D._fx_al(60.0), 1)
        self.assertEqual(D._fx_al(90.0), 1)

    def test_fx_stufe_2(self):
        self.assertEqual(D._fx_al(120.0), 2)
        self.assertEqual(D._fx_al(150.0), 2)

    def test_fx_stufe_3(self):
        self.assertEqual(D._fx_al(180.0), 3)
        self.assertEqual(D._fx_al(200.0), 3)


# ===========================================================================
# TEST: _linreg_slope
# ===========================================================================
class TestLinregSlope(unittest.TestCase):

    def test_zu_kurz_null(self):
        # Guard ist n<2 (seit v0.9.48) – ab 2 Punkten wird eine Steigung berechnet.
        self.assertEqual(D._linreg_slope([]),              0.0)
        self.assertEqual(D._linreg_slope([1.0]),           0.0)
        self.assertAlmostEqual(D._linreg_slope([1.0, 2.0]),      1.0, places=5)
        self.assertAlmostEqual(D._linreg_slope([1.0, 2.0, 3.0]), 1.0, places=5)

    def test_konstante_serie_null(self):
        self.assertAlmostEqual(D._linreg_slope([5.0]*6), 0.0, places=5)

    def test_steigend_positiv(self):
        slope = D._linreg_slope([1.0, 2.0, 3.0, 4.0, 5.0])
        self.assertAlmostEqual(slope, 1.0, places=5)

    def test_fallend_negativ(self):
        slope = D._linreg_slope([5.0, 4.0, 3.0, 2.0, 1.0])
        self.assertAlmostEqual(slope, -1.0, places=5)

    def test_vier_werte_reichen(self):
        slope = D._linreg_slope([1.0, 2.0, 3.0, 4.0])
        self.assertAlmostEqual(slope, 1.0, places=3)

    def test_kein_divisionbyzerro(self):
        # Alle x-Werte identisch → denom=0 → slope=0
        slope = D._linreg_slope([3.0, 3.0, 3.0, 3.0])
        self.assertEqual(slope, 0.0)


# ===========================================================================
# TEST: _canon_sid
# ===========================================================================
class TestCanonSid(unittest.TestCase):

    def test_reiner_int_string(self):
        self.assertEqual(D._canon_sid('11035'), '11035')

    def test_int(self):
        self.assertEqual(D._canon_sid(11035), '11035')

    def test_float_string(self):
        self.assertEqual(D._canon_sid('11035.0'), '11035')

    def test_mit_prefix_punkt(self):
        """'ST.11035-01' → längste Zifferngruppe = '11035'"""
        self.assertEqual(D._canon_sid('ST.11035-01'), '11035')

    def test_mit_prefix_strich(self):
        self.assertEqual(D._canon_sid('ST-11060'), '11060')

    def test_kurze_nummer(self):
        self.assertEqual(D._canon_sid('123'), '123')


# ===========================================================================
# TEST: ZAMG-Parser – fetch_zamg() mit gemockten API-Antworten
# ===========================================================================
class TestFetchZamg(unittest.TestCase):

    NOW = int(time.time())

    def _warn(self, warntypid, warnstufeid, start_offset=-600, end_offset=3600, akut=0):
        """Erzeugt eine ZAMG-Warnung im echten API-Format."""
        s = self.NOW + start_offset
        e = self.NOW + end_offset
        return {
            "type": "Warning",
            "properties": {
                "warnid": 1,
                "warntypid": warntypid,
                "warnstufeid": warnstufeid,
                "begin": "23.06.2026 10:00",
                "end": "23.06.2026 22:00",
                "text": f"Testwarnung typ={warntypid}",
                "auswirkungen": "",
                "empfehlungen": "",
                "rawinfo": {
                    "wtype": warntypid,
                    "wlevel": warnstufeid,
                    "start": str(s),
                    "end": str(e),
                    "gwa": akut,
                }
            }
        }

    def _response(self, warnings):
        """Erzeugt eine ZAMG Feature-Antwort."""
        return {
            "type": "Feature",
            "geometry": {"type": "MultiPolygon", "coordinates": []},
            "properties": {
                "location": {"type": "Municipal", "properties": {}},
                "warnings": warnings
            }
        }

    def test_keine_warnungen_alles_null(self):
        with patch.object(D, 'fetch_json', return_value=self._response([])):
            r = D.fetch_zamg()
        self.assertIsNotNone(r)
        self.assertTrue(r['_api_ok'])
        self.assertEqual(r['max_stufe'], 0)
        self.assertEqual(r['irgendwas_aktiv'], 0)

    def test_api_none_gibt_none(self):
        with patch.object(D, 'fetch_json', return_value=None):
            self.assertIsNone(D.fetch_zamg())

    def test_gewitter_stufe_1_aktiv(self):
        with patch.object(D, 'fetch_json', return_value=self._response([
            self._warn(warntypid=5, warnstufeid=1, start_offset=-600, end_offset=3600)
        ])):
            r = D.fetch_zamg()
        self.assertEqual(r['gewitter']['stufe'], 1)
        self.assertEqual(r['gewitter']['aktiv'], 1)
        self.assertEqual(r['gewitter']['bald'],  0)
        self.assertEqual(r['max_stufe'], 1)
        self.assertEqual(r['irgendwas_aktiv'], 1)

    def test_hitze_stufe_2_aktiv(self):
        # Hitze (Typ 6) ist standardmäßig deaktiviert – für diesen Test aktivieren
        with patch.object(D, 'ZAMG_AKTIVE_TYPEN', {1,2,3,4,5,6,7,8}):
            with patch.object(D, 'fetch_json', return_value=self._response([
                self._warn(warntypid=6, warnstufeid=2, start_offset=-3600, end_offset=7200)
            ])):
                r = D.fetch_zamg()
        self.assertEqual(r['hitze']['stufe'], 2)
        self.assertEqual(r['hitze']['aktiv'], 1)
        self.assertEqual(r['max_stufe'], 2)

    def test_wind_stufe_3(self):
        with patch.object(D, 'fetch_json', return_value=self._response([
            self._warn(warntypid=1, warnstufeid=3, start_offset=-100, end_offset=3600)
        ])):
            r = D.fetch_zamg()
        self.assertEqual(r['wind']['stufe'], 3)
        self.assertEqual(r['max_stufe'], 3)

    def test_alle_8_warntypen_korrekt_gemappt(self):
        typen = {1:'wind', 2:'regen', 3:'schnee', 4:'glatteis',
                 5:'gewitter', 6:'hitze', 7:'kaelte', 8:'hagel'}
        # Alle 8 Typen für diesen Test aktivieren (inkl. Hitze/Kälte die standardmäßig deaktiviert sind)
        with patch.object(D, 'ZAMG_AKTIVE_TYPEN', {1,2,3,4,5,6,7,8}):
            for wtype, key in typen.items():
                with patch.object(D, 'fetch_json', return_value=self._response([
                    self._warn(warntypid=wtype, warnstufeid=1, start_offset=-60, end_offset=3600)
                ])):
                    r = D.fetch_zamg()
                self.assertIsNotNone(r, f"wtype={wtype} lieferte None")
                self.assertEqual(r[key]['stufe'], 1, f"wtype={wtype} ({key}): stufe erwartet 1")
                self.assertEqual(r[key]['aktiv'], 1, f"wtype={wtype} ({key}): aktiv erwartet 1")

    def test_abgelaufene_warnung_ignoriert(self):
        with patch.object(D, 'fetch_json', return_value=self._response([
            self._warn(warntypid=5, warnstufeid=2, start_offset=-7200, end_offset=-3600)
        ])):
            r = D.fetch_zamg()
        self.assertEqual(r['gewitter']['aktiv'], 0)
        self.assertEqual(r['max_stufe'], 0)

    def test_warnung_bald_in_20min(self):
        with patch.object(D, 'fetch_json', return_value=self._response([
            self._warn(warntypid=5, warnstufeid=1, start_offset=1200, end_offset=7200)
        ])):
            r = D.fetch_zamg()
        self.assertEqual(r['gewitter']['bald'],  1)
        self.assertEqual(r['gewitter']['aktiv'], 0)

    def test_warnung_in_6h_tageswarnung(self):
        with patch.object(D, 'fetch_json', return_value=self._response([
            self._warn(warntypid=5, warnstufeid=1, start_offset=3*3600, end_offset=6*3600)
        ])):
            r = D.fetch_zamg()
        self.assertEqual(r['gewitter']['tageswarnung'], 1)
        self.assertEqual(r['gewitter']['aktiv'], 0)
        self.assertEqual(r['gewitter']['bald'],  0)

    def test_mehrere_warnungen_max_stufe(self):
        # Hitze (Typ 6) für diesen Test aktivieren
        with patch.object(D, 'ZAMG_AKTIVE_TYPEN', {1,2,3,4,5,6,7,8}):
            with patch.object(D, 'fetch_json', return_value=self._response([
                self._warn(warntypid=5, warnstufeid=1, start_offset=-100, end_offset=3600),
                self._warn(warntypid=6, warnstufeid=2, start_offset=-3600, end_offset=7200),
            ])):
                r = D.fetch_zamg()
        self.assertEqual(r['max_stufe'], 2)
        self.assertEqual(r['gewitter']['stufe'], 1)
        self.assertEqual(r['hitze']['stufe'], 2)

    def test_akutwarnung_flag(self):
        with patch.object(D, 'fetch_json', return_value=self._response([
            self._warn(warntypid=5, warnstufeid=3, start_offset=-100, end_offset=3600, akut=1)
        ])):
            r = D.fetch_zamg()
        self.assertEqual(r['akutwarnung'], 1)

    def test_realistische_antwort_heute(self):
        """Reproduziert die echte API-Antwort von heute (6 Warnungen). Hitze aktiviert für Test."""
        now = int(time.time())
        mock = {
            "type": "Feature", "geometry": {},
            "properties": {"location": {}, "warnings": [
                # Hitze heute aktiv
                {"type":"Warning","properties":{"warntypid":6,"warnstufeid":2,"text":"Hitze",
                 "rawinfo":{"wtype":6,"wlevel":2,"start":str(now-3600),"end":str(now+7200)}}},
                # Gewitter heute aktiv
                {"type":"Warning","properties":{"warntypid":5,"warnstufeid":1,"text":"Gewitter",
                 "rawinfo":{"wtype":5,"wlevel":1,"start":str(now-1800),"end":str(now+5400)}}},
                # Hitze morgen (außerhalb 8h Horizont → ignoriert)
                {"type":"Warning","properties":{"warntypid":6,"warnstufeid":2,"text":"Hitze",
                 "rawinfo":{"wtype":6,"wlevel":2,"start":str(now+86400),"end":str(now+172800)}}},
            ]}
        }
        # Hitze für diesen Test aktivieren (standardmäßig deaktiviert)
        with patch.object(D, 'ZAMG_AKTIVE_TYPEN', {1,2,3,4,5,6,7,8}):
            with patch.object(D, 'fetch_json', return_value=mock):
                r = D.fetch_zamg()
        self.assertIsNotNone(r)
        self.assertEqual(r['hitze']['stufe'],    2)
        self.assertEqual(r['hitze']['aktiv'],    1)
        self.assertEqual(r['gewitter']['stufe'], 1)
        self.assertEqual(r['gewitter']['aktiv'], 1)
        self.assertEqual(r['max_stufe'],         2)
        self.assertEqual(r['irgendwas_aktiv'],   1)

    def test_hitze_standard_ignoriert(self):
        """Hitze und Kälte sind standardmäßig deaktiviert (AKTIVE_TYPEN=1,2,3,4,5,8)."""
        now = int(time.time())
        # ZAMG_AKTIVE_TYPEN standardmäßig ohne Hitze (6) und Kälte (7)
        with patch.object(D, 'ZAMG_AKTIVE_TYPEN', {1, 2, 3, 4, 5, 8}):
            with patch.object(D, 'fetch_json', return_value=self._response([
                self._warn(warntypid=6, warnstufeid=2, start_offset=-3600, end_offset=7200),
                self._warn(warntypid=7, warnstufeid=1, start_offset=-3600, end_offset=7200),
            ])):
                r = D.fetch_zamg()
        self.assertEqual(r['hitze']['stufe'],  0, 'Hitze muss ignoriert werden')
        self.assertEqual(r['kaelte']['stufe'], 0, 'Kälte muss ignoriert werden')
        self.assertEqual(r['max_stufe'],       0)
        self.assertEqual(r['irgendwas_aktiv'], 0)


# ===========================================================================
# TEST: build_alarm() – Alarm-Korrelationslogik
# ===========================================================================
class TestBuildAlarm(unittest.TestCase):

    def setUp(self):
        D.REGEN_ALARM = 10.0
        D.BOEN_ALARM  = 60.0

    def tearDown(self):
        D.REGEN_ALARM = 10.0
        D.BOEN_ALARM  = 60.0

    def _zamg(self, **kwargs):
        base = {wt: {'stufe':0,'aktiv':0,'bald':0,'tageswarnung':0,
                     'start_epoch':0,'end_epoch':0,'notification':''}
                for wt in ['wind','regen','schnee','glatteis','gewitter','hitze','kaelte','hagel']}
        for key, val in kwargs.items():
            typ, field = key.split('_', 1)
            base[typ][field] = val
        # max_stufe wie echtes fetch_zamg() setzen
        base['max_stufe'] = max(v['stufe'] for v in base.values() if isinstance(v, dict))
        base['irgendwas_aktiv'] = int(any(v.get('aktiv', 0) for v in base.values() if isinstance(v, dict)))
        return base

    def _inca(self, rr=0.0, fx60=0.0, rr30=0.0, eta=-1, regen_alarm=None):
        ra = regen_alarm if regen_alarm is not None else int(rr >= D.REGEN_ALARM)
        return {'ff_jetzt':0.0,'fx_jetzt':fx60,'fx_max_30min':fx60,'fx_max_60min':fx60,
                'rr_jetzt':rr,'rr_max_30min':rr30,'rr_max_60min':rr30,
                'pt_jetzt':255,'minuten_bis_regen':eta,
                'bald_regen':0,'bald_hagel':0,'regen_alarm':ra,'_api_ok':True}

    def _tawes(self, regen_up=0, rr_up=0.0, sturm_up=0, fx_up=0.0, eta_physik=-1):
        return {'sturm_upstream':sturm_up,'regen_upstream':regen_up,
                'regen_upstream_mm':rr_up,'regen_lokal':0,'regen_lokal_mm':0.0,
                'wind_upstream_kmh':fx_up,'eta_physik_min':eta_physik,
                'upstream_aktiv':1 if (regen_up or sturm_up) else 0,'_api_ok':True}

    def test_alles_leer_gesamt_0(self):
        r = D.build_alarm(self._zamg(), self._inca(), self._tawes(), {})
        self.assertEqual(r['gesamt'], 0)
        self.assertEqual(r['wind'],   0)
        self.assertEqual(r['regen'],  0)

    def test_zamg_wind_stufe_3_direkt(self):
        """ZAMG-Warnung → volle Stufe ohne Korroboration."""
        r = D.build_alarm(self._zamg(wind_stufe=3, wind_aktiv=1),
                          self._inca(), self._tawes(), {})
        self.assertEqual(r['wind'],   3)
        self.assertGreaterEqual(r['gesamt'], 1)

    def test_zamg_gewitter_stufe_1(self):
        r = D.build_alarm(self._zamg(gewitter_stufe=1, gewitter_aktiv=1),
                          self._inca(), self._tawes(), {})
        self.assertEqual(r['gewitter'], 1)
        self.assertGreaterEqual(r['gesamt'], 1)

    def test_zamg_hagel_stufe_3_direkt(self):
        """v0.9.78: min(2,...)-Deckel entfernt – Rot/Lila-Hagelwarnung erreicht jetzt Stufe 3
        wie Wind/Regen/Gewitter (vorher hart auf 2 gedeckelt)."""
        r = D.build_alarm(self._zamg(hagel_stufe=3, hagel_aktiv=1),
                          self._inca(), self._tawes(), {})
        self.assertEqual(r['hagel'], 3)
        self.assertGreaterEqual(r['gesamt'], 3)

    def test_zamg_schnee_stufe_3_direkt(self):
        """v0.9.78: min(2,...)-Deckel entfernt – Rot/Lila-Schneewarnung erreicht jetzt Stufe 3."""
        r = D.build_alarm(self._zamg(schnee_stufe=3, schnee_aktiv=1),
                          self._inca(), self._tawes(), {})
        self.assertEqual(r['schnee'], 3)
        self.assertGreaterEqual(r['gesamt'], 3)

    def test_zamg_glatteis_stufe_3_direkt(self):
        r = D.build_alarm(self._zamg(glatteis_stufe=3, glatteis_aktiv=1),
                          self._inca(), self._tawes(), {})
        self.assertEqual(r['schnee'], 3, "Glatteis fließt in den gemeinsamen 'schnee'-Alarmkanal ein")

    def test_inca_allein_max_stufe_1(self):
        """INCA allein: egal wie hoch rr/fx → nie über Stufe 1."""
        r = D.build_alarm(self._zamg(),
                          self._inca(rr=50.0, fx60=200.0, rr30=50.0, regen_alarm=1),
                          self._tawes(), {})
        self.assertLessEqual(r['regen'], 1, "INCA allein: max Stufe 1!")
        self.assertLessEqual(r['wind'],  1, "INCA allein: max Stufe 1!")

    def test_inca_plus_tawes_stufe_2(self):
        """INCA (2.5× Schwelle) + TAWES bestätigt → Stufe ≥ 2."""
        r = D.build_alarm(self._zamg(),
                          self._inca(rr=25.0, rr30=25.0, regen_alarm=1),
                          self._tawes(regen_up=1, rr_up=25.0), {})
        self.assertGreaterEqual(r['regen'], 2)

    def test_inca_plus_tawes_stufe_3(self):
        """INCA (3.5× Schwelle) + TAWES bestätigt → Stufe 3."""
        r = D.build_alarm(self._zamg(),
                          self._inca(rr=35.0, rr30=35.0, regen_alarm=1),
                          self._tawes(regen_up=1, rr_up=35.0), {})
        self.assertEqual(r['regen'], 3)

    def test_tawes_allein_max_stufe_1(self):
        """TAWES allein (ohne INCA-Signal) → max Stufe 1."""
        r = D.build_alarm(self._zamg(),
                          self._inca(rr=0.0, regen_alarm=0),
                          self._tawes(regen_up=1, rr_up=50.0), {})
        self.assertLessEqual(r['regen'], 1)

    def test_leichter_regen_zeigt_nicht_0mmh_bereits_vor_ort(self):
        """v0.9.76: rr knapp über der 0.1mm-Erkennungsschwelle (z.B. 0.3 mm/h) rundet über
        _nmm() auf 0 – der Text darf dann nicht '0 mm/h bereits vor Ort' behaupten
        (live beobachtet: widersprüchliche Meldung 'Regen möglich – 0 mm/h bereits vor Ort')."""
        r = D.build_alarm(self._zamg(), self._inca(rr=0.3, eta=45), self._tawes(), {})
        self.assertGreaterEqual(r['regen'], 1, "Testaufbau muss einen Regen-Alarm auslösen")
        self.assertNotIn('0 mm/h bereits vor Ort', r['zusammenfassung'])
        self.assertNotIn('mm/h bereits vor Ort', r['zusammenfassung'])

    def test_entwarnung_flag_bei_rueckgang(self):
        """Alarm fällt von ≥1 auf 0 → entwarnung=1."""
        prev = {'gesamt': 2}
        r = D.build_alarm(self._zamg(), self._inca(), self._tawes(), prev)
        self.assertEqual(r['gesamt'],     0)
        self.assertEqual(r['entwarnung'], 1)

    def test_kein_entwarnung_wenn_alarm_aktiv(self):
        prev = {'gesamt': 1}
        r = D.build_alarm(self._zamg(wind_stufe=1, wind_aktiv=1),
                          self._inca(), self._tawes(), prev)
        self.assertEqual(r['entwarnung'], 0)

    def test_kein_entwarnung_wenn_vorher_null(self):
        prev = {'gesamt': 0}
        r = D.build_alarm(self._zamg(), self._inca(), self._tawes(), prev)
        self.assertEqual(r['entwarnung'], 0)

    def test_konfidenz_zamg_mindestens_40(self):
        """ZAMG Wind/Regen aktiv → konfidenz >= 40 (Hitze zählt nicht zu konfidenz!)"""
        r = D.build_alarm(self._zamg(wind_stufe=1, wind_aktiv=1),
                          self._inca(), self._tawes(), {})
        self.assertGreaterEqual(r['konfidenz'], 40)

    def test_konfidenz_inca_plus_tawes_hoeher(self):
        r_inca_only = D.build_alarm(self._zamg(),
                                    self._inca(rr=12.0, regen_alarm=1),
                                    self._tawes(), {})
        r_both = D.build_alarm(self._zamg(),
                               self._inca(rr=12.0, regen_alarm=1),
                               self._tawes(regen_up=1, rr_up=12.0), {})
        self.assertGreater(r_both['konfidenz'], r_inca_only['konfidenz'])

    def test_stufe_gleich_max_zamg_stufe(self):
        """build_alarm['stufe'] spiegelt zamg['max_stufe'] (inkl. Hitze)."""
        r = D.build_alarm(self._zamg(hitze_stufe=3, hitze_aktiv=1),
                          self._inca(), self._tawes(), {})
        self.assertEqual(r['stufe'], 3)  # stufe = z.get('max_stufe', 0) = 3

    def test_keine_none_werte_in_result(self):
        r = D.build_alarm(self._zamg(), self._inca(), self._tawes(), {})
        for key, val in r.items():
            self.assertIsNotNone(val, f"build_alarm Result enthält None für Key '{key}'")

    def test_empty_dicts_kein_crash(self):
        """Alle None/leere Dicts dürfen keinen Exception verursachen."""
        try:
            r = D.build_alarm(None, None, None, {})
            self.assertIsNotNone(r)
        except Exception as e:
            self.fail(f"build_alarm(None, None, None, {{}}) crashte: {e}")


# ===========================================================================
# TEST: Trend-Engine
# ===========================================================================
class TestTrendEngine(unittest.TestCase):

    def setUp(self):
        D._TREND_HISTORY = deque(maxlen=8)
        D.REGEN_ALARM = 10.0
        D.BOEN_ALARM  = 60.0

    def _inca(self, rr=0.0, fx=0.0, eta=-1):
        return {'rr_jetzt': rr, 'fx_max_60min': fx, 'minuten_bis_regen': eta}

    def _tawes(self, rr_up=0.0, fx_up=0.0, regen=0, sturm=0):
        return {'regen_upstream_mm': rr_up, 'wind_upstream_kmh': fx_up,
                'regen_upstream': regen, 'sturm_upstream': sturm}

    def test_leerer_buffer_unbekannt(self):
        r = D._analyse_trend()
        self.assertEqual(r['regen_trend'], 'unbekannt')
        self.assertEqual(r['konfidenz_bonus'], 0)

    def test_weniger_2_eintraege_unbekannt(self):
        """< 2 Einträge → 'unbekannt'. Schwelle ist 2, nicht 4."""
        D._add_trend(self._inca(rr=5.0), self._tawes())
        r = D._analyse_trend()
        self.assertEqual(r['regen_trend'], 'unbekannt')

    def test_zunehmend(self):
        for i in range(6):
            D._add_trend(self._inca(rr=float(i) * 3.0), self._tawes())
        r = D._analyse_trend()
        self.assertIn(r['regen_trend'], ['zunehmend', 'stark_zunehmend'])

    def test_abnehmend(self):
        for i in range(6, 0, -1):
            D._add_trend(self._inca(rr=float(i) * 3.0), self._tawes())
        r = D._analyse_trend()
        self.assertEqual(r['regen_trend'], 'abnehmend')

    def test_stabil(self):
        for _ in range(6):
            D._add_trend(self._inca(rr=5.0), self._tawes())
        r = D._analyse_trend()
        self.assertEqual(r['regen_trend'], 'stabil')

    def test_buffer_max_8_eintraege(self):
        for _ in range(12):
            D._add_trend(self._inca(rr=5.0), self._tawes())
        self.assertLessEqual(len(D._TREND_HISTORY), 8)

    def test_eta_leer_minus_1(self):
        r = D._analyse_trend()
        self.assertEqual(r.get('eta_korrigiert', -1), -1)

    def test_konfidenz_bonus_positiv_bei_konsistentem_trend(self):
        for i in range(6):
            D._add_trend(self._inca(rr=float(i)*3, eta=30-i*2), self._tawes())
        r = D._analyse_trend()
        if r['regen_trend'] != 'unbekannt':
            self.assertGreaterEqual(r['konfidenz_bonus'], 0)


# ===========================================================================
# TEST: DD=0 Bug (Windrichtung Nord)
# ===========================================================================
class TestWindrichtungNord(unittest.TestCase):

    def test_alter_bug_reproduzieren(self):
        """Zeigt dass der alte Code 'if ff and dd' für Nord (DD=0) falsch war."""
        ff, dd = 5.0, 0.0
        old_check = bool(ff and dd)
        self.assertFalse(old_check, "Alter Bug: dd=0.0 → False (Nord-Wind wird ignoriert)")

    def test_neue_logik_korrekt(self):
        ff, dd = 5.0, 0.0
        new_check = ff is not None and dd is not None and ff > 1.0
        self.assertTrue(new_check, "Neue Logik: dd=0.0 ist gültig")

    def test_nord_vektoraddition(self):
        """Wind aus Nord (0°): sin=0, cos=ff → dominante Richtung bleibt 0°."""
        ff, dd = 10.0, 0.0
        rad = math.radians(dd)
        self.assertAlmostEqual(math.sin(rad) * ff, 0.0, places=5)
        self.assertAlmostEqual(math.cos(rad) * ff, 10.0, places=5)

    def test_kein_wind_wird_ignoriert(self):
        """ff=0 (Windstille) soll ignoriert werden."""
        ff, dd = 0.0, 90.0
        new_check = ff is not None and dd is not None and ff > 1.0
        self.assertFalse(new_check)


# ===========================================================================
# TEST: Koordinatenformat / Locale
# ===========================================================================
class TestKoordinaten(unittest.TestCase):

    def test_komma_zu_punkt(self):
        for raw in ['48,3069', '48.3069', ' 48.306900 ']:
            v = float(raw.strip().replace(',', '.'))
            self.assertAlmostEqual(v, 48.3069, delta=0.001)

    def test_url_kein_scientific_notation(self):
        for lat in [48.3069, 47.0, 46.300001, 49.0]:
            url_part = f'{lat:.6f}'
            self.assertNotIn('e', url_part.lower())
            self.assertIn('.', url_part)

    def test_lat_auf_daemon_gesetzt(self):
        """LAT/LON müssen aus der Config korrekt geladen sein."""
        self.assertAlmostEqual(D.LAT, 48.306900, places=4)
        self.assertAlmostEqual(D.LON, 14.285800, places=4)

    def test_oesterreich_koordinaten_realistisch(self):
        """Österreich: LAT 46-49, LON 9-18"""
        self.assertGreater(D.LAT, 46.0)
        self.assertLess(D.LAT, 49.5)
        self.assertGreater(D.LON, 9.0)
        self.assertLess(D.LON, 18.0)


# ===========================================================================
# TEST: Live-API Tests (echte GeoSphere-Endpunkte)
# ===========================================================================
class TestLiveAPIs(unittest.TestCase):
    """Ruft die echten APIs auf und prüft Struktur + Plausibilität."""

    LAT = 48.306900
    LON = 14.285800

    def _get(self, url):
        import urllib.request
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Unwetter4Lox/Test'})
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode())
        except Exception:
            return None

    # -- ZAMG --
    def test_zamg_erreichbar_und_korrekte_struktur(self):
        url = f'https://warnungen.zamg.at/wsapp/api/getWarningsForCoords?lat={self.LAT:.6f}&lon={self.LON:.6f}&lang=de'
        data = self._get(url)
        if data is None:
            self.skipTest("ZAMG API nicht erreichbar")
        self.assertIn('properties', data)
        self.assertIn('warnings', data['properties'],
                      "ZAMG: data.properties.warnings erwartet – API-Struktur geändert?")
        self.assertIsInstance(data['properties']['warnings'], list)

    def test_zamg_warnungsstruktur(self):
        url = f'https://warnungen.zamg.at/wsapp/api/getWarningsForCoords?lat={self.LAT:.6f}&lon={self.LON:.6f}&lang=de'
        data = self._get(url)
        if data is None:
            self.skipTest("ZAMG API nicht erreichbar")
        for w in data['properties']['warnings']:
            p = w.get('properties', {})
            self.assertIn('warntypid',   p, "Warnung: 'warntypid' fehlt")
            self.assertIn('warnstufeid', p, "Warnung: 'warnstufeid' fehlt")
            ri = p.get('rawinfo', {})
            self.assertIn('wtype', ri, "rawinfo: 'wtype' fehlt")
            self.assertIn('wlevel', ri, "rawinfo: 'wlevel' fehlt")
            self.assertIn('start',  ri, "rawinfo: 'start' (Unix-TS) fehlt")
            self.assertIn('end',    ri, "rawinfo: 'end' (Unix-TS) fehlt")
            # Unix-Timestamps müssen konvertierbar sein
            self.assertGreater(int(ri['start']), 1000000000)
            self.assertGreater(int(ri['end']),   1000000000)

    def test_zamg_warntypen_im_gueltigen_bereich(self):
        url = f'https://warnungen.zamg.at/wsapp/api/getWarningsForCoords?lat={self.LAT:.6f}&lon={self.LON:.6f}&lang=de'
        data = self._get(url)
        if data is None:
            self.skipTest("ZAMG API nicht erreichbar")
        for w in data['properties']['warnings']:
            ri = w['properties']['rawinfo']
            self.assertIn(int(ri['wtype']),  range(1, 9), f"wtype={ri['wtype']} ungültig")
            self.assertIn(int(ri['wlevel']), range(1, 5), f"wlevel={ri['wlevel']} ungültig")

    # -- INCA --
    def test_inca_alle_parameter_erreichbar(self):
        base = 'https://dataset.api.hub.geosphere.at/v1/timeseries/forecast/nowcast-v1-15min-1km'
        for param in ('rr', 'ff', 'fx', 'pt'):
            url = f'{base}?lat_lon={self.LAT:.6f}%2C{self.LON:.6f}&parameters={param}&output_format=geojson'
            data = self._get(url)
            if data is None:
                self.skipTest(f"INCA API nicht erreichbar (param={param})")
            self.assertIn('features',   data, f"INCA {param}: 'features' fehlt")
            self.assertIn('timestamps', data, f"INCA {param}: 'timestamps' fehlt")
            self.assertGreater(len(data['features']), 0, f"INCA {param}: leere features")
            vals = data['features'][0]['properties']['parameters'][param]['data']
            self.assertGreater(len(vals), 0)

    def test_inca_rr_plausibel(self):
        url = f'https://dataset.api.hub.geosphere.at/v1/timeseries/forecast/nowcast-v1-15min-1km?lat_lon={self.LAT:.6f}%2C{self.LON:.6f}&parameters=rr&output_format=geojson'
        data = self._get(url)
        if data is None:
            self.skipTest("INCA RR nicht erreichbar")
        for v in data['features'][0]['properties']['parameters']['rr']['data']:
            self.assertGreaterEqual(float(v), 0.0,   f"RR negativ: {v}")
            self.assertLess(float(v), 200.0,          f"RR unrealistisch: {v} mm")

    def test_inca_ff_plausibel(self):
        url = f'https://dataset.api.hub.geosphere.at/v1/timeseries/forecast/nowcast-v1-15min-1km?lat_lon={self.LAT:.6f}%2C{self.LON:.6f}&parameters=ff&output_format=geojson'
        data = self._get(url)
        if data is None:
            self.skipTest("INCA FF nicht erreichbar")
        for v in data['features'][0]['properties']['parameters']['ff']['data']:
            self.assertGreaterEqual(float(v), 0.0,  f"FF negativ: {v}")
            self.assertLess(float(v), 100.0,         f"FF > 100 m/s unrealistisch: {v}")

    def test_inca_pt_gueltige_codes(self):
        url = f'https://dataset.api.hub.geosphere.at/v1/timeseries/forecast/nowcast-v1-15min-1km?lat_lon={self.LAT:.6f}%2C{self.LON:.6f}&parameters=pt&output_format=geojson'
        data = self._get(url)
        if data is None:
            self.skipTest("INCA PT nicht erreichbar")
        gueltig = {1, 2, 3, 4, 5, 6, 7, 8, 66, 67, 255}
        for v in data['features'][0]['properties']['parameters']['pt']['data']:
            self.assertIn(int(v), gueltig, f"PT-Code {v} unbekannt")

    def test_inca_12_zeitschritte(self):
        """INCA liefert für Horizont 60min genau 4 Schritte × 15min = mindestens 4."""
        url = f'https://dataset.api.hub.geosphere.at/v1/timeseries/forecast/nowcast-v1-15min-1km?lat_lon={self.LAT:.6f}%2C{self.LON:.6f}&parameters=rr&output_format=geojson'
        data = self._get(url)
        if data is None:
            self.skipTest("INCA nicht erreichbar")
        self.assertGreaterEqual(len(data['timestamps']), 4)

    # -- TAWES --
    def test_tawes_stationen_api(self):
        url = 'https://dataset.api.hub.geosphere.at/v1/station/current/tawes-v1-10min/metadata'
        data = self._get(url)
        if data is None:
            self.skipTest("TAWES Meta-API nicht erreichbar")
        self.assertIn('stations', data)
        self.assertGreater(len(data['stations']), 100)
        ids = {str(s['id']) for s in data['stations']}
        self.assertIn('11060', ids, "Linz-Stadt (11060) nicht in TAWES-Stationsliste")

    def test_tawes_live_daten(self):
        url = 'https://dataset.api.hub.geosphere.at/v1/station/current/tawes-v1-10min?parameters=RR,FF,FFX,DD,P,RF&station_ids=11060,11010&output_format=geojson'
        data = self._get(url)
        if data is None:
            self.skipTest("TAWES Live-API nicht erreichbar")
        self.assertIn('features', data)
        self.assertGreater(len(data['features']), 0)
        for f in data['features']:
            params = f['properties']['parameters']
            for p in ('RR', 'FF', 'FFX', 'DD'):
                self.assertIn(p, params, f"TAWES: Parameter {p} fehlt")
            # Plausibilitätsprüfung
            ff = params['FF']['data'][-1]
            dd = params['DD']['data'][-1]
            if ff is not None:
                self.assertGreaterEqual(float(ff), 0.0)
                self.assertLess(float(ff), 50.0, f"FF > 50 m/s unrealistisch: {ff}")
            if dd is not None:
                self.assertGreaterEqual(float(dd), 0.0)
                self.assertLessEqual(float(dd), 360.0)

    def test_tawes_dd_null_nord_gueltig(self):
        """DD=0.0 (Windrichtung Nord) muss als gültiger Wert akzeptiert werden."""
        url = 'https://dataset.api.hub.geosphere.at/v1/station/current/tawes-v1-10min?parameters=DD,FF&station_ids=11060,11010,11012&output_format=geojson'
        data = self._get(url)
        if data is None:
            self.skipTest("TAWES nicht erreichbar")
        for f in data['features']:
            dd = f['properties']['parameters']['DD']['data'][-1]
            ff = f['properties']['parameters']['FF']['data'][-1]
            if dd is not None and ff is not None:
                # Korrekte Bedingung (neue Logik)
                should_use = ff is not None and dd is not None and float(ff) > 1.0
                # Alte kaputte Bedingung
                old_check = bool(float(ff)) and bool(float(dd))
                if float(dd) == 0.0 and float(ff) > 1.0:
                    self.assertTrue(should_use, "Nord-Wind muss verarbeitet werden")
                    self.assertFalse(old_check, "Alter Bug demonstriert: dd=0 war False")


# ===========================================================================
# TEST: v0.9.70 Fixes
# ===========================================================================
class TestV0970Fixes(unittest.TestCase):

    def setUp(self):
        D.REGEN_ALARM = 10.0
        D.BOEN_ALARM  = 60.0
        D.KASKADE_ALARM_MAX_ETA = 90
        D._kaskade_konsistenz = 0

    def tearDown(self):
        D._kaskade_konsistenz = 0

    # --- _neta: arithmetische Rundung statt Banker's Rounding ---
    def test_neta_arithmetische_rundung(self):
        self.assertEqual(D._neta(12), 10)   # 12/5=2.4 → 2 → 10
        self.assertEqual(D._neta(13), 15)   # 13/5=2.6 → 3 → 15
        self.assertEqual(D._neta(2.5 * 5), 15)  # 12.5 → 2.5 → arithm. 3 → 15 (round() gäbe 2 → 10)

    # --- _sanitize_nan / save_state ---
    def test_sanitize_nan_ersetzt_durch_none(self):
        src = {'a': float('nan'), 'b': [1.0, float('inf')], 'c': {'d': 2.5}}
        out = D._sanitize_nan(src)
        self.assertIsNone(out['a'])
        self.assertIsNone(out['b'][1])
        self.assertEqual(out['c']['d'], 2.5)

    def test_save_state_mit_nan_schreibt_trotzdem(self):
        D.STATE_FILE = os.path.join(TMPDIR, 'state_nan.json')
        D.save_state({'alarm': {'gesamt': 1, 'konfidenz': float('nan')}})
        self.assertTrue(os.path.exists(D.STATE_FILE))
        with open(D.STATE_FILE) as f:
            data = json.load(f)
        self.assertEqual(data['alarm']['gesamt'], 1)
        self.assertIsNone(data['alarm']['konfidenz'])

    # --- fetch_json Retry ---
    def test_fetch_json_retry_bei_500_dann_erfolg(self):
        import urllib.error
        calls = {'n': 0}
        class _Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"ok": true}'
        def _fake_urlopen(req, timeout=0):
            calls['n'] += 1
            if calls['n'] == 1:
                raise urllib.error.HTTPError(req.full_url, 503, 'busy', {}, None)
            return _Resp()
        with patch('urllib.request.urlopen', _fake_urlopen):
            r = D.fetch_json('http://x', 'TEST', retries=2)
        self.assertEqual(r, {'ok': True})
        self.assertEqual(calls['n'], 2)

    def test_fetch_json_kein_retry_bei_404(self):
        import urllib.error
        calls = {'n': 0}
        def _fake_urlopen(req, timeout=0):
            calls['n'] += 1
            raise urllib.error.HTTPError(req.full_url, 404, 'nf', {}, None)
        with patch('urllib.request.urlopen', _fake_urlopen):
            r = D.fetch_json('http://x', 'TEST', retries=2)
        self.assertIsNone(r)
        self.assertEqual(calls['n'], 1)   # 4xx → sofort abbrechen

    # --- Kaskade: Konsistenz nur bei frischem TAWES ---
    def _tawes_kaskade(self, eta=30):
        return {'wind_kaskade': 1, 'wind_kaskade_eta_min': eta, 'sturm_upstream': 0,
                'wind_upstream_kmh': 45.0, 'regen_upstream': 0, 'regen_lokal': 0, '_api_ok': True}
    def _zamg_leer(self):
        return {wt: {'stufe':0,'aktiv':0,'bald':0} for wt in
                ['wind','regen','schnee','glatteis','gewitter','hitze','kaelte','hagel']}

    def test_kaskade_kein_alarm_nach_einem_frischen_zyklus(self):
        r = D.build_alarm(self._zamg_leer(), None, self._tawes_kaskade(), {}, tawes_fresh=True)
        self.assertEqual(D._kaskade_konsistenz, 1)
        self.assertEqual(r['wind'], 0)   # 1 Zyklus reicht nicht

    def test_kaskade_alarm_nach_zwei_frischen_zyklen(self):
        D.build_alarm(self._zamg_leer(), None, self._tawes_kaskade(), {}, tawes_fresh=True)
        r = D.build_alarm(self._zamg_leer(), None, self._tawes_kaskade(), {}, tawes_fresh=True)
        self.assertEqual(D._kaskade_konsistenz, 2)
        self.assertEqual(r['wind'], 1)
        self.assertEqual(r['wind_quelle'], 'TAWES_KASKADE')

    def test_kaskade_zwischenzyklus_zaehlt_nicht_hoch(self):
        D.build_alarm(self._zamg_leer(), None, self._tawes_kaskade(), {}, tawes_fresh=True)
        # Zwischen-Loop-Zyklus mit gecachtem TAWES (nicht frisch) → Zähler bleibt 1
        D.build_alarm(self._zamg_leer(), None, self._tawes_kaskade(), {}, tawes_fresh=False)
        self.assertEqual(D._kaskade_konsistenz, 1)

    def test_kaskade_eta_ueber_gate_kein_alarm(self):
        D.build_alarm(self._zamg_leer(), None, self._tawes_kaskade(eta=200), {}, tawes_fresh=True)
        r = D.build_alarm(self._zamg_leer(), None, self._tawes_kaskade(eta=200), {}, tawes_fresh=True)
        self.assertEqual(r['wind'], 0)   # ETA 200 > 90 Min → unterdrückt

    def test_kaskade_eta_unbekannt_braucht_3_zyklen(self):
        for _ in range(2):
            D.build_alarm(self._zamg_leer(), None, self._tawes_kaskade(eta=-1), {}, tawes_fresh=True)
        r2 = D.build_alarm(self._zamg_leer(), None, self._tawes_kaskade(eta=-1), {}, tawes_fresh=True)
        # nach 2 Zyklen noch kein Alarm (bei ETA -1 sind 3 nötig), nach 3 dann ja
        self.assertEqual(D._kaskade_konsistenz, 3)
        self.assertEqual(r2['wind'], 1)

    def test_tawes_stale_ignoriert_sturm(self):
        t = {'sturm_upstream': 1, 'wind_upstream_kmh': 130.0, 'wind_kaskade': 0,
             'regen_upstream': 0, 'regen_lokal': 0, '_api_ok': True}
        r = D.build_alarm(self._zamg_leer(), None, t, {}, tawes_stale=True)
        self.assertEqual(r['wind'], 0)   # veraltete TAWES-Daten → kein Alarm

    # --- INCA-only Wind braucht Persistenz ---
    def _inca_wind(self, fx60, persist):
        return {'fx_max_60min': fx60, 'fx_jetzt': fx60, 'fx_max_30min': fx60,
                'rr_jetzt': 0.0, 'minuten_bis_regen': -1, 'fx_alarm_persist': persist,
                'pt_jetzt': 255, '_api_ok': True}

    def test_inca_wind_einzelspitze_kein_alarm(self):
        r = D.build_alarm(self._zamg_leer(), self._inca_wind(120.0, 0), None, {})
        self.assertEqual(r['wind'], 0)

    def test_inca_wind_persistent_stufe_1(self):
        r = D.build_alarm(self._zamg_leer(), self._inca_wind(120.0, 1), None, {})
        self.assertEqual(r['wind'], 1)


class TestZamgStartzeit(unittest.TestCase):
    def _resp(self, warnings):
        return {'type': 'Feature', 'properties': {'warnings': warnings}}

    def test_warnung_ohne_startzeit_uebersprungen(self):
        now = int(time.time())
        w = {'properties': {'rawinfo': {'wtype': '5', 'wlevel': '2',
                                        'start': '', 'end': str(now + 7200)}}}
        with patch.object(D, 'fetch_json', return_value=self._resp([w])):
            r = D.fetch_zamg()
        self.assertEqual(r['gewitter']['aktiv'], 0)
        self.assertEqual(r['max_stufe'], 0)


# ===========================================================================
# TEST: publish_all – alarm/zusammenfassung Gate (Issue #2 / v0.9.71)
# ===========================================================================
class TestZusammenfassungGate(unittest.TestCase):
    """alarm/zusammenfassung muss bei Alarm-Ende als Leerstring publiziert werden,
    sonst zeigt Loxone dauerhaft den letzten (retained) Alarmtext weiter an."""

    def _alarm(self, gesamt, zusammenfassung, entwarnung=0):
        return {'gesamt': gesamt, 'wind': 0, 'regen': 0, 'gewitter': 0, 'hagel': 0,
                'schnee': 0, 'stufe': gesamt, 'wind_quelle': '–', 'regen_quelle': '–',
                'konfidenz': 0, 'eta_min': -1, 'regen_trend': 'unbekannt',
                'entwarnung': entwarnung, 'zusammenfassung': zusammenfassung}

    def setUp(self):
        D._prev_alarm_gesamt       = -1
        D._prev_zusammenfassung    = ''
        D._prev_zusammenfassung_ts = 0.0
        D._prev_notif_alle         = ''
        D._prev_notif_alle_ts      = 0.0
        D._zero_since              = 0.0
        self._publish_patch = patch.object(D, 'publish', return_value=True)
        self.mock_publish = self._publish_patch.start()

    def tearDown(self):
        self._publish_patch.stop()
        D._zero_since              = 0.0
        D._prev_alarm_gesamt       = -1
        D._prev_zusammenfassung    = ''
        D._prev_zusammenfassung_ts = 0.0

    def _zusf_calls(self):
        return [c.args[1] for c in self.mock_publish.call_args_list if c.args[0] == 'alarm/zusammenfassung']

    def test_kein_alarm_publiziert_leerstring_beim_start(self):
        D.publish_all('OK', alarm=self._alarm(0, ''), first=True)
        self.assertEqual(self._zusf_calls(), [''])

    def test_alarm_endet_publiziert_leerstring_statt_altem_text(self):
        D._prev_alarm_gesamt    = 1
        D._prev_zusammenfassung = '💨 Böen erwartet (Warnstufe 1/3)'
        D._zero_since           = time.time() - (D._CLEAR_HOLD_S + 1)   # Haltefrist abgelaufen
        D.publish_all('OK', alarm=self._alarm(0, ''), first=False)
        self.assertEqual(self._zusf_calls(), [''])
        self.assertEqual(D._prev_zusammenfassung, '')

    def test_aufhebung_wird_waehrend_haltefrist_gehalten(self):
        D._prev_alarm_gesamt    = 1
        D._prev_zusammenfassung = 'alter Text'
        D._prev_zusammenfassung_ts = time.time()
        D._zero_since           = 0.0
        D.publish_all('OK', alarm=self._alarm(0, ''), first=False)
        self.assertEqual(self._zusf_calls(), [])
        self.assertEqual(D._prev_alarm_gesamt, 1)

    def test_flackern_0_dann_1_erzeugt_keine_meldung(self):
        D._prev_alarm_gesamt    = 1
        D._prev_zusammenfassung = 'T'
        D._prev_zusammenfassung_ts = time.time()
        D._zero_since           = 0.0
        D.publish_all('OK', alarm=self._alarm(0, ''), first=False)   # kurz 0 (gehalten)
        D.publish_all('OK', alarm=self._alarm(1, 'T'), first=False)  # wieder 1, gleicher Text
        self.assertEqual(self._zusf_calls(), [])
        self.assertEqual(D._zero_since, 0.0)

    def test_kein_republish_wenn_unveraendert_und_kein_heartbeat(self):
        D._prev_alarm_gesamt       = 0
        D._prev_zusammenfassung    = ''
        D._prev_zusammenfassung_ts = time.time()
        D.publish_all('OK', alarm=self._alarm(0, ''), first=False)
        self.assertEqual(self._zusf_calls(), [])

    def test_heartbeat_republiziert_leerstring_nach_30min(self):
        D._prev_alarm_gesamt       = 0
        D._prev_zusammenfassung    = ''
        D._prev_zusammenfassung_ts = time.time() - (D._HEARTBEAT_S + 1)
        D.publish_all('OK', alarm=self._alarm(0, ''), first=False)
        self.assertEqual(self._zusf_calls(), [''])

    def test_gate_state_nicht_fortgeschrieben_bei_fehlgeschlagenem_publish(self):
        D._prev_alarm_gesamt    = 1
        D._prev_zusammenfassung = 'alter Text'
        self.mock_publish.return_value = False
        D.publish_all('OK', alarm=self._alarm(0, ''), first=False)
        self.assertEqual(D._prev_zusammenfassung, 'alter Text')


# ===========================================================================
# TEST: publish_all – während einer Wetterlage nur Verschärfungen melden (v0.9.85)
# ===========================================================================
class TestNurVerschaerfungen(unittest.TestCase):
    """Nacht 13./14.12.: Böen pendelten um Schwelle und Bandgrenze → 7 Lagewechsel in 3 Stunden."""

    def setUp(self):
        self._reset()
        self._publish_patch = patch.object(D, 'publish', return_value=True)
        self.mock_publish = self._publish_patch.start()

    def tearDown(self):
        self._publish_patch.stop()
        self._reset()

    def _reset(self):
        D._episode = {}
        D._prev_alarm_gesamt = 0
        D._prev_zusammenfassung = ''
        D._prev_zusammenfassung_ts = time.time()
        D._prev_notif_alle = ''
        D._prev_notif_alle_ts = time.time()
        D._prev_notif_alle_ges = 0
        D._zero_since = 0.0
        D._wind_band_idx = -1

    def _zyklus(self, wind, band, text, regen=0):
        D._wind_band_idx = band
        ges = max(wind, regen)
        D.publish_all('OK', alarm={'gesamt': ges, 'wind': wind, 'regen': regen, 'gewitter': 0, 'hagel': 0,
                                   'schnee': 0, 'stufe': 0, 'wind_quelle': '–', 'regen_quelle': '–',
                                   'konfidenz': 0, 'eta_min': -1, 'regen_trend': 'unbekannt',
                                   'entwarnung': 0, 'zusammenfassung': text})

    def _meldungen(self, topic='notification/alle'):
        return [c.args[1] for c in self.mock_publish.call_args_list if c.args[0] == topic]

    def test_pendeln_erzeugt_nur_verschaerfungen(self):
        self._zyklus(1, 1, 'Böen 30–60')
        self._zyklus(1, 2, 'Böen 60–90')
        self._zyklus(1, 1, 'Böen 30–60')            # Abschwächung
        self._zyklus(0, -1, '')                     # kurz ruhig (Haltefrist)
        self._zyklus(1, 1, 'Böen 30–60')            # wieder da
        self.assertEqual(self._meldungen(), ['Böen 30–60', 'Böen 60–90'])
        self.assertEqual(self._meldungen('alarm/zusammenfassung'), ['Böen 30–60', 'Böen 60–90'])

    def test_hoehere_stufe_und_neue_gefahr_werden_gemeldet(self):
        self._zyklus(1, 1, 'A')
        self._zyklus(2, 2, 'B')
        self._zyklus(1, 1, 'A')
        self._zyklus(2, 2, 'B')                     # bereits gemeldet
        self._zyklus(2, 2, 'B + Regen', regen=1)
        self.assertEqual(self._meldungen(), ['A', 'B', 'B + Regen'])

    def test_nach_entwarnung_beginnt_eine_neue_lage(self):
        self._zyklus(1, 1, 'A')
        self._zyklus(0, -1, '')
        D._zero_since = time.time() - (D._CLEAR_HOLD_S + 1)
        self._zyklus(0, -1, '')
        self._zyklus(1, 1, 'A')
        self.assertEqual(self._meldungen(), ['A', D.L['entwarnung'], 'A'])


# ===========================================================================
# TEST: publish_all – MIN_STUFE_PUSH Filter für notification/alle (v0.9.77)
# ===========================================================================
class TestMinStufePushGate(unittest.TestCase):
    """[NOTIFICATIONS] MIN_STUFE (Einstellungen-UI: 'Mindest-Alarmstufe für Notification')
    wurde geladen (MIN_STUFE_PUSH) aber nirgendwo im Code ausgewertet – die UI-Einstellung
    war komplett wirkungslos. Fix: notification/alle (das 'Push-Empfehlungs'-Topic) zeigt
    erst ab MIN_STUFE_PUSH Inhalt. alarm/zusammenfassung (Statustext für Loxone-Automatisierungen)
    bleibt bewusst unverändert – nur notification/alle wird gefiltert."""

    def _alarm(self, gesamt, zusammenfassung, entwarnung=0):
        return {'gesamt': gesamt, 'wind': 0, 'regen': 0, 'gewitter': 0, 'hagel': 0,
                'schnee': 0, 'stufe': gesamt, 'wind_quelle': '–', 'regen_quelle': '–',
                'konfidenz': 0, 'eta_min': -1, 'regen_trend': 'unbekannt',
                'entwarnung': entwarnung, 'zusammenfassung': zusammenfassung}

    def setUp(self):
        D.MIN_STUFE_PUSH           = 2
        D._prev_alarm_gesamt       = -1
        D._prev_zusammenfassung    = ''
        D._prev_zusammenfassung_ts = 0.0
        D._prev_notif_alle         = ''
        D._prev_notif_alle_ts      = 0.0
        D._prev_notif_alle_ges     = -1
        self._publish_patch = patch.object(D, 'publish', return_value=True)
        self.mock_publish = self._publish_patch.start()

    def tearDown(self):
        self._publish_patch.stop()
        D.MIN_STUFE_PUSH           = 1
        D._prev_alarm_gesamt       = -1
        D._prev_zusammenfassung    = ''
        D._prev_zusammenfassung_ts = 0.0
        D._prev_notif_alle_ges     = -1

    def _calls(self, topic):
        return [c.args[1] for c in self.mock_publish.call_args_list if c.args[0] == topic]

    def test_stufe_unter_schwelle_bleibt_notification_alle_leer(self):
        """MIN_STUFE_PUSH=2, Alarm auf Stufe 1 → notification/alle leer, aber
        alarm/zusammenfassung zeigt trotzdem den echten Text (Loxone-Automatisierung)."""
        D.publish_all('OK', alarm=self._alarm(1, '💨 Böen erwartet (Warnstufe 1/3)'), first=True)
        self.assertEqual(self._calls('notification/alle'), [''])
        self.assertEqual(self._calls('alarm/zusammenfassung'), ['💨 Böen erwartet (Warnstufe 1/3)'])

    def test_stufe_ab_schwelle_zeigt_notification_alle_inhalt(self):
        D.publish_all('OK', alarm=self._alarm(2, '⚡ Sturm erwartet (Warnstufe 2/3)'), first=True)
        self.assertEqual(self._calls('notification/alle'), ['⚡ Sturm erwartet (Warnstufe 2/3)'])

    def test_wechsel_von_unter_schwelle_zu_ueber_schwelle_publiziert(self):
        D._prev_notif_alle_ges = 0   # war zuvor Stufe 1 (gefiltert auf 0)
        D.publish_all('OK', alarm=self._alarm(2, '⚡ Sturm erwartet (Warnstufe 2/3)'), first=False)
        self.assertEqual(self._calls('notification/alle'), ['⚡ Sturm erwartet (Warnstufe 2/3)'])

    def test_kein_republish_bei_0_1_flip_unter_schwelle(self):
        """Stufe pendelt zwischen 0 und 1 (beides < MIN_STUFE_PUSH=2) – für notification/alle
        ändert sich der gefilterte Level nicht (bleibt 0), also kein erneuter Publish."""
        D._prev_notif_alle_ges     = 0
        D._prev_notif_alle_ts      = time.time()
        D.publish_all('OK', alarm=self._alarm(1, '💨 Böen erwartet (Warnstufe 1/3)'), first=False)
        self.assertEqual(self._calls('notification/alle'), [])

    def test_keine_entwarnung_wenn_nie_ueber_schwelle_gemeldet(self):
        """Alarm war nur auf Stufe 1 (nie an den User gemeldet) und fällt auf 0 →
        keine 'Entwarnung'-Meldung, da nie ein Alarm kommuniziert wurde."""
        D._prev_notif_alle_ges = 0   # letzter gemeldeter (gefilterter) Level war bereits 0
        D.publish_all('OK', alarm=self._alarm(0, '', entwarnung=1), first=False)
        self.assertEqual(self._calls('notification/alle'), [''])

    def test_entwarnung_wenn_vorher_ueber_schwelle_gemeldet(self):
        D._prev_notif_alle_ges = 2   # Stufe 2 wurde zuvor tatsächlich gemeldet
        D.publish_all('OK', alarm=self._alarm(0, '', entwarnung=1), first=False)
        self.assertEqual(self._calls('notification/alle'), [D.L['entwarnung']])

    def test_default_min_stufe_1_aendert_bestehendes_verhalten_nicht(self):
        """MIN_STUFE_PUSH=1 (Standard) muss exakt wie vor v0.9.77 jede Stufe >=1 durchreichen."""
        D.MIN_STUFE_PUSH = 1
        D.publish_all('OK', alarm=self._alarm(1, '💨 Böen erwartet (Warnstufe 1/3)'), first=True)
        self.assertEqual(self._calls('notification/alle'), ['💨 Böen erwartet (Warnstufe 1/3)'])


# ===========================================================================
# TEST: publish_all – notification/geosphere & notification/tageswarnung Gate (v0.9.75)
# ===========================================================================
class TestGeosphereTagesGate(unittest.TestCase):
    """Beide Topics wurden vorher JEDEN ZAMG-Zyklus bedingungslos publiziert – bei einer
    dauerhaft aktiven Warnung ohne Textänderung führte das zu einer retained-Message-Flut
    (und, je nach Loxone-seitigem Trigger, zu wiederholten Push-Notifications). Ab v0.9.75
    gilt dasselbe Inhalts-Gate + 30-Min-Heartbeat-Muster wie bei alarm/zusammenfassung."""

    def _zamg(self, geo='', tages=''):
        return {'max_stufe': 0, 'irgendwas_aktiv': 0, 'akutwarnung': 0, 'letzter_abruf': '',
                'notification_geosphere': geo, 'notification_tageswarnung': tages}

    def setUp(self):
        D._prev_notif_geosphere    = ''
        D._prev_notif_geosphere_ts = 0.0
        D._prev_notif_tages        = ''
        D._prev_notif_tages_ts     = 0.0
        self._publish_patch = patch.object(D, 'publish', return_value=True)
        self.mock_publish = self._publish_patch.start()

    def tearDown(self):
        self._publish_patch.stop()
        D._prev_notif_geosphere    = ''
        D._prev_notif_geosphere_ts = 0.0
        D._prev_notif_tages        = ''
        D._prev_notif_tages_ts     = 0.0

    def _calls(self, topic):
        return [c.args[1] for c in self.mock_publish.call_args_list if c.args[0] == topic]

    def test_erstpublish_beim_start(self):
        D.publish_all('OK', zamg=self._zamg('GELB – Gewitter', 'heute 18:00 GELB Starkregen'), first=True)
        self.assertEqual(self._calls('notification/geosphere'), ['GELB – Gewitter'])
        self.assertEqual(self._calls('notification/tageswarnung'), ['heute 18:00 GELB Starkregen'])

    def test_kein_republish_wenn_unveraendert_und_kein_heartbeat(self):
        D._prev_notif_geosphere    = 'GELB – Gewitter'
        D._prev_notif_geosphere_ts = time.time()
        D._prev_notif_tages        = 'heute 18:00 GELB Starkregen'
        D._prev_notif_tages_ts     = time.time()
        D.publish_all('OK', zamg=self._zamg('GELB – Gewitter', 'heute 18:00 GELB Starkregen'), first=False)
        self.assertEqual(self._calls('notification/geosphere'), [])
        self.assertEqual(self._calls('notification/tageswarnung'), [])

    def test_aenderung_publiziert_sofort(self):
        D._prev_notif_geosphere    = 'GELB – Gewitter'
        D._prev_notif_geosphere_ts = time.time()
        D._prev_notif_tages        = 'heute 18:00 GELB Starkregen'
        D._prev_notif_tages_ts     = time.time()
        D.publish_all('OK', zamg=self._zamg('ORANGE – Gewitter', 'heute 18:00 ORANGE Starkregen'), first=False)
        self.assertEqual(self._calls('notification/geosphere'), ['ORANGE – Gewitter'])
        self.assertEqual(self._calls('notification/tageswarnung'), ['heute 18:00 ORANGE Starkregen'])

    def test_heartbeat_republiziert_nach_30min(self):
        D._prev_notif_geosphere    = 'GELB – Gewitter'
        D._prev_notif_geosphere_ts = time.time() - (D._HEARTBEAT_S + 1)
        D._prev_notif_tages        = 'heute 18:00 GELB Starkregen'
        D._prev_notif_tages_ts     = time.time() - (D._HEARTBEAT_S + 1)
        D.publish_all('OK', zamg=self._zamg('GELB – Gewitter', 'heute 18:00 GELB Starkregen'), first=False)
        self.assertEqual(self._calls('notification/geosphere'), ['GELB – Gewitter'])
        self.assertEqual(self._calls('notification/tageswarnung'), ['heute 18:00 GELB Starkregen'])

    def test_gate_state_nicht_fortgeschrieben_bei_fehlgeschlagenem_publish(self):
        D._prev_notif_geosphere = 'alter Text'
        D._prev_notif_tages     = 'alter Text'
        self.mock_publish.return_value = False
        D.publish_all('OK', zamg=self._zamg('neuer Text', 'neuer Text'), first=False)
        self.assertEqual(D._prev_notif_geosphere, 'alter Text')
        self.assertEqual(D._prev_notif_tages, 'alter Text')


# ===========================================================================
# TEST: fetch_inca() Timeout-Resilienz (Issue #3 / v0.9.72, Kombi-Abruf v0.9.74)
# ===========================================================================
class TestIncaTimeoutResilienz(unittest.TestCase):
    """v0.9.74: fetch_inca() macht EINEN kombinierten Abruf (parameters=ff,fx,rr,pt).
    Fehlt ein Parameter in der Antwort, darf fetch_inca() dessen Felder NICHT auf
    0.0/255 zurücksetzen – das würde reale Messwerte (z.B. aktueller Wind) verfälschen.
    Stattdessen muss der zuletzt erfolgreich abgerufene Wert erhalten bleiben
    (`_inca_last_good`-Cache)."""

    def setUp(self):
        D.REGEN_ALARM = 10.0
        D.BOEN_ALARM  = 60.0
        D._inca_last_good = dict(
            ff_jetzt=0.0, fx_jetzt=0.0, fx_max_30min=0.0, fx_max_60min=0.0,
            rr_jetzt=0.0, rr_max_30min=0.0, rr_max_60min=0.0,
            pt_jetzt=255, pt_name=D.L['pt_none'],
            pt_bald=255, pt_bald_name='',
            bald_regen=0, bald_hagel=0, bald_graupel=0,
            bald_sturm_30=0, bald_sturm_60=0, minuten_bis_regen=-1, regen_alarm=0,
            fx_alarm_persist=0,
        )

    def tearDown(self):
        D._inca_last_good = dict(
            ff_jetzt=0.0, fx_jetzt=0.0, fx_max_30min=0.0, fx_max_60min=0.0,
            rr_jetzt=0.0, rr_max_30min=0.0, rr_max_60min=0.0,
            pt_jetzt=255, pt_name=D.L['pt_none'],
            pt_bald=255, pt_bald_name='',
            bald_regen=0, bald_hagel=0, bald_graupel=0,
            bald_sturm_30=0, bald_sturm_60=0, minuten_bis_regen=-1, regen_alarm=0,
            fx_alarm_persist=0,
        )

    @staticmethod
    def _combined(params, ts=None):
        """Kombinierte INCA-Antwort (v0.9.74): parameters=ff,fx,rr,pt in EINER Response.
        `params` = {'ff': [...], 'fx': [...], ...}; fehlt ein Key, fehlt der Parameter
        in der Antwort (simuliert einen von der API nicht gelieferten Parameter)."""
        n = max((len(v) for v in params.values()), default=1)
        ts = ts or ['2026-09-06T12:00:00Z'] * n
        return {'timestamps': ts,
                'features': [{'properties': {'parameters': {
                    k: {'data': v} for k, v in params.items()}}}]}

    def test_ein_kombinierter_call_mit_timeout_25_retries_2(self):
        """v0.9.74: statt 4 paralleler Einzel-Calls ein kombinierter Abruf
        parameters=ff,fx,rr,pt mit 25s Timeout und 2 Retries."""
        calls = []
        def _fake(url, provider, retries=2, timeout=15):
            calls.append((url, retries, timeout))
            return self._combined({'ff': [1.0], 'fx': [1.0], 'rr': [0.0], 'pt': [1]})
        with patch.object(D, 'fetch_json', side_effect=_fake):
            D.fetch_inca()
        self.assertEqual(len(calls), 1, "INCA muss EINEN kombinierten API-Call machen")
        url, retries, timeout = calls[0]
        self.assertIn('parameters=ff,fx,rr,pt', url)
        self.assertEqual(retries, 2)
        self.assertEqual(timeout, 25)

    def test_fehlender_parameter_behaelt_letzten_guten_wert(self):
        """Zyklus 1 liefert ff; Zyklus 2 enthält ff NICHT in der Antwort → ff bleibt
        beim letzten guten Wert statt auf 0.0 zu fallen."""
        with patch.object(D, 'fetch_json', return_value=self._combined(
                {'ff': [10.0], 'fx': [20.0], 'rr': [5.0], 'pt': [1]})):
            r1 = D.fetch_inca()
        self.assertEqual(r1['ff_jetzt'], 36.0)

        with patch.object(D, 'fetch_json', return_value=self._combined(
                {'fx': [25.0], 'rr': [6.0], 'pt': [1]})):   # ff fehlt in der Antwort
            r2 = D.fetch_inca()
        self.assertEqual(r2['ff_jetzt'], 36.0)              # letzter guter Wert
        self.assertEqual(r2['fx_jetzt'], 25.0 * 3.6)
        self.assertEqual(r2['rr_jetzt'], 6.0)

    def test_erfolgreicher_abruf_setzt_regen_eta_korrekt_zurueck(self):
        """Ein erfolgreicher rr-Abruf ohne Regensignal muss eine ältere Regen-ETA
        löschen - der Fallback-Cache darf nur bei FEHLEN des Parameters greifen, nicht
        bei einem echten neuen (negativen) Messergebnis."""
        with patch.object(D, 'fetch_json', return_value=self._combined(
                {'ff': [1.0], 'fx': [5.0], 'rr': [5.0], 'pt': [1]})):
            r1 = D.fetch_inca()
        self.assertNotEqual(r1['minuten_bis_regen'], -1)

        with patch.object(D, 'fetch_json', return_value=self._combined(
                {'ff': [1.0], 'fx': [5.0], 'rr': [0.0], 'pt': [1]})):
            r2 = D.fetch_inca()
        self.assertEqual(r2['minuten_bis_regen'], -1)
        self.assertEqual(r2['bald_regen'], 0)

    def test_komplett_leere_antwort_gibt_none(self):
        with patch.object(D, 'fetch_json', return_value=None):
            self.assertIsNone(D.fetch_inca())


# ===========================================================================
# TEST: fetch_tawes_data() Mehrslot-Merge im 'current'-Endpoint (v0.9.74)
# ===========================================================================
class TestTawesMehrslotMerge(unittest.TestCase):
    """Der GeoSphere-'current'-Endpoint liefert die letzten ZWEI 10-Minuten-Slots.
    Stationen melden zeitversetzt – die Hälfte hat nur im ersten, der Rest nur im
    zweiten Slot Werte. fetch_tawes_data() muss beide Slots je Station+Parameter zum
    jüngsten Nicht-None-Wert zusammenführen (vorher: starr p[-1] → ~50 % der Stationen
    fielen als 'keine Daten' heraus → leerer Windkegel)."""

    def _iso(self, minutes_ago):
        from datetime import datetime, timezone, timedelta
        return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime('%Y-%m-%dT%H:%MZ')

    def _resp(self, ts):
        return {
            'timestamps': ts,
            'features': [
                {'properties': {'station': '11254', 'parameters': {
                    'RR':  {'data': [0.0, None]},  'FF':  {'data': [4.3, None]},
                    'FFX': {'data': [6.9, None]},  'DD':  {'data': [180, None]},
                    'P':   {'data': [960, None]},  'RF':  {'data': [80, None]}}}},
                {'properties': {'station': '11010', 'parameters': {
                    'RR':  {'data': [None, 0.0]},  'FF':  {'data': [None, 2.6]},
                    'FFX': {'data': [None, 3.6]},  'DD':  {'data': [None, 90]},
                    'P':   {'data': [None, 961]},  'RF':  {'data': [None, 75]}}}},
                {'properties': {'station': '11355', 'parameters': {
                    'RR':  {'data': [None, None]}, 'FF':  {'data': [None, None]},
                    'FFX': {'data': [None, None]}, 'DD':  {'data': [None, None]},
                    'P':   {'data': [None, None]}, 'RF':  {'data': [None, None]}}}},
            ],
        }

    def test_station_nur_in_slot0_wird_nicht_verworfen(self):
        with patch.object(D, 'fetch_json', return_value=self._resp([self._iso(18), self._iso(8)])):
            out = D.fetch_tawes_data(['11254', '11010', '11355'])
        self.assertIn('11254', out, "Station mit Werten nur im ersten Slot fehlt (p[-1]-Bug)")
        self.assertIn('11010', out, "Station mit Werten nur im zweiten Slot fehlt")
        self.assertEqual(out['11254']['FFX'], 6.9)
        self.assertEqual(out['11010']['FFX'], 3.6)

    def test_komplett_leere_station_faellt_raus(self):
        with patch.object(D, 'fetch_json', return_value=self._resp([self._iso(18), self._iso(8)])):
            out = D.fetch_tawes_data(['11254', '11010', '11355'])
        self.assertNotIn('11355', out)

    def test_beide_slots_veraltet_verworfen(self):
        with patch.object(D, 'fetch_json', return_value=self._resp([self._iso(90), self._iso(70)])):
            out = D.fetch_tawes_data(['11254', '11010', '11355'])
        self.assertEqual(out, {}, "Datenpunkte älter als 30 Min müssen verworfen werden")


# ===========================================================================
# TEST: correlate_tawes() Regen-Physik-ETA Sanity-Gate (v0.9.76)
# ===========================================================================
class TestRegenPhysikEtaGate(unittest.TestCase):
    """Physik-ETA = Distanz Upstream-Station / Windgeschwindigkeit. Bei einer weit
    entfernten Station (bis MAX_DISTANCE_KM=120km) und schwachem Wind (Gate ab 5 km/h)
    lieferte die lineare Extrapolation absurde Werte (mehrere hundert Minuten) – live
    beobachtet als 'Ankunft in ca. 675 Minuten' in einer aktiven Warnung. Werte über
    REGEN_ETA_MAX_MIN (Default 180) müssen verworfen werden (-1) statt durchgereicht
    zu werden."""

    def _station(self, sid, dist_deg_lat, ff_ms, rr_mm10min, name='Teststation'):
        return {'id': sid, 'name': name, 'lat': round(D.LAT + dist_deg_lat, 4), 'lon': D.LON, 'alt': 0.0}

    def _raw(self, sid, ff_ms, rr_mm10min, ffx_ms=None):
        return {sid: {'RR': rr_mm10min, 'FF': ff_ms, 'FFX': ffx_ms if ffx_ms is not None else ff_ms,
                       'DD': 0, 'P': 960, 'RF': 80, 'ts': int(time.time())}}

    def setUp(self):
        D.TAWES_BUFFER = {}
        D.BOEN_ALARM = 60.0
        D.REGEN_ALARM = 10.0

    def tearDown(self):
        D.TAWES_BUFFER = {}

    def test_weit_entfernt_und_schwacher_wind_wird_verworfen(self):
        # ~100km nördlich (bearing 0°), Wind aus Norden (DD=0) mit nur 5.4 km/h (1.5 m/s)
        # → naive Formel: 100km / (5.4km/h) = ~1111 Minuten. Muss auf -1 gekappt werden.
        station = self._station('99001', 0.9, ff_ms=1.5, rr_mm10min=0.5, name='Fernstation')
        with patch.object(D, 'load_tawes_stations', return_value=[station]), \
             patch.object(D, 'fetch_tawes_data', return_value=self._raw('99001', ff_ms=1.5, rr_mm10min=0.5)):
            r = D.correlate_tawes()
        self.assertTrue(r.get('regen_upstream'), "Testaufbau muss regen_upstream=1 auslösen")
        self.assertEqual(r['eta_physik_min'], -1,
                          f"Unrealistische Physik-ETA ({r['eta_physik_min']} Min) wurde nicht verworfen")
        self.assertEqual(r['eta_physik_station'], '')
        self.assertEqual(r['regen_eta_min'], -1, "tawes/regen_eta_min-Alias muss denselben Gate-Wert zeigen")

    def test_nah_und_schneller_wind_bleibt_erhalten(self):
        # ~20km nördlich, Wind 21.6 km/h (6 m/s) → 20km / (21.6km/h) = ~56 Minuten. Plausibel, bleibt erhalten.
        station = self._station('99002', 0.18, ff_ms=6.0, rr_mm10min=0.5, name='Nahstation')
        with patch.object(D, 'load_tawes_stations', return_value=[station]), \
             patch.object(D, 'fetch_tawes_data', return_value=self._raw('99002', ff_ms=6.0, rr_mm10min=0.5)):
            r = D.correlate_tawes()
        self.assertGreater(r['eta_physik_min'], 0)
        self.assertLessEqual(r['eta_physik_min'], D.TAWES_REGEN_ETA_MAX_MIN)
        self.assertNotEqual(r['eta_physik_station'], '')


class TestNiederschlagsart(unittest.TestCase):
    """v0.9.84: INCA-pt-Code 5 ist Schnee (kein Hagel) – darf keine Hagelwarnung auslösen."""

    def test_namen(self):
        self.assertIn(D.PT_NAME[5], ('Schnee', 'Snow'))
        self.assertIn(D.PT_NAME[7], ('Schneeregen', 'Sleet'))
        self.assertFalse({'Hagel', 'Hail'} & set(D.PT_NAME.values()))

    def test_schnee_loest_keinen_hagel_alarm_aus(self):
        import inspect
        src = inspect.getsource(D.build_alarm)
        self.assertNotIn("i.get('bald_hagel',0) or i.get('bald_graupel',0)", src)
        self.assertIn("in (3,8)", src)


class TestStabilePushTexte(unittest.TestCase):
    """v0.9.79: grobe Wind-Bänder mit Hysterese + ETA-Fenster statt exakter Werte."""

    def test_gueltigkeitszeit_nicht_im_push_text(self):
        """v0.9.83: ZAMG-Gültigkeit (ab/bis) nur in alarm/details, nicht in der Zusammenfassung."""
        import inspect
        src = inspect.getsource(D.build_alarm)
        self.assertNotIn("+= f' | Warnung gültig", src)
        self.assertIn('-Warnung gültig', src)

    def setUp(self):
        D._wind_band_idx = -1

    def test_30_bis_59_gleiches_band(self):
        self.assertEqual(len({D._wind_band_label(v) for v in (30, 40, 50, 59)}), 1)

    def test_sprung_nach_oben_sofort(self):
        a = D._wind_band_label(40)
        self.assertNotEqual(a, D._wind_band_label(70))

    def test_hysterese_nach_unten(self):
        D._wind_band_label(70)
        b = D._wind_band_label(55)            # 55 >= 50 -> Band bleibt
        self.assertEqual(b, D._wind_band_label(65))
        self.assertNotEqual(D._wind_band_label(45), b)  # deutlich darunter -> wechselt

    def test_eta_fenster(self):
        self.assertEqual(D._eta_band_label(10), D._eta_band_label(15))
        self.assertNotEqual(D._eta_band_label(15), D._eta_band_label(20))
        self.assertEqual(D._eta_band_label(31), D._eta_band_label(60))


# ===========================================================================
if __name__ == '__main__':
    unittest.main(verbosity=2)
