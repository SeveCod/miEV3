"""Hallazgos de la auditoría del 2026-11-14: cada test reproduce un fallo real antes del arreglo."""
import json
import pytest

AUTH = {"Authorization": "Basic YWRtaW46dGVzdC1wYXNz"}  # admin:test-pass
TOKEN = "t" * 24


@pytest.fixture
def client(tmp_path, monkeypatch):
    import config, db
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(config, "DASH_USER", "admin")
    monkeypatch.setattr(config, "DASH_PASS", "test-pass")
    monkeypatch.setattr(config, "INGEST_TOKEN", TOKEN)
    db.init()
    import api
    from fastapi.testclient import TestClient
    return TestClient(api.app, headers=AUTH, raise_server_exceptions=False)


# --- Credenciales de ejemplo y endpoint de ingesta (sin contraseña del panel)

@pytest.mark.parametrize("pw", ["cambia_esto", "corta", "", "contraseña-larga"])
def test_contrasena_de_ejemplo_o_corta_no_entra(client, monkeypatch, pw):
    import base64, config
    monkeypatch.setattr(config, "DASH_PASS", pw)
    hdr = {"Authorization": "Basic " + base64.b64encode(f"admin:{pw}".encode()).decode()}
    assert client.get("/api/status", headers=hdr).status_code == 401


def test_contrasena_no_ascii_se_rechaza_al_validar():
    """HTTP Basic de FastAPI solo decodifica ASCII: una DASH_PASS con ñ dejaría fuera al usuario
    sin explicación; se rechaza al arrancar con un mensaje en el log."""
    import config
    assert not config.secret_ok("contraseña-larga", 8) and config.secret_ok("password-larga", 8)


@pytest.mark.parametrize("tok", ["pon_un_token_largo_aleatorio", "corto"])
def test_token_de_ejemplo_o_corto_no_vale(client, monkeypatch, tok):
    import config
    monkeypatch.setattr(config, "INGEST_TOKEN", tok)
    assert client.post("/ingest/v2c", headers={"X-Token": tok}, json={}).status_code == 403


def test_token_no_ascii_403(client):
    r = client.post("/ingest/v2c", headers={"X-Token": "tökén".encode()}, json={})
    assert r.status_code == 403


@pytest.mark.parametrize("body", [{"ts": "basura"}, {"ts": "2026-11-14T10:00:00"}, [1, 2],
                                  {"ChargePower": "mucho"}, {"ChargePower": "nan"}])
def test_ingesta_rechaza_lo_ilegible_y_la_app_sigue_arrancando(client, body):
    import db
    r = client.post("/ingest/v2c", headers={"X-Token": TOKEN}, content=json.dumps(body))
    assert r.status_code == 422
    db.init()   # antes: ValueError al migrar un ts ilegible → ni la API ni el colector arrancaban


def test_ingesta_valida_guarda_en_utc(client):
    import db
    r = client.post("/ingest/v2c", headers={"X-Token": TOKEN},
                    json={"ts": "2026-11-14T10:00:00+01:00", "ChargePower": 7200})
    assert r.status_code == 200
    with db.conn() as c:
        assert c.execute("SELECT ts, charge_power_w FROM v2c_readings").fetchone()[:] == \
            ("2026-11-14T09:00:00+00:00", 7200.0)


def test_init_tolera_marcas_ilegibles_ya_guardadas(client):
    import db
    with db.conn() as c:
        c.execute("INSERT INTO v2c_readings (ts) VALUES ('basura')")
    db.init()


# --- Datos incompletos de Kia: NULL o 0 no deben tumbar el panel

def test_datos_nulos_o_cero_no_dan_500(client):
    import db
    with db.conn() as c:
        c.execute("INSERT INTO kia_snapshots (ts,soc,charging,odometer,total_consumed_wh) "
                  "VALUES ('2026-10-01T10:00:00+00:00',80,0,1000,100000)")
        c.execute("INSERT INTO kia_snapshots (ts,soc,charging,odometer,total_consumed_wh) "
                  "VALUES ('2026-10-02T10:00:00+00:00',NULL,0,1100,115000)")
        c.execute("INSERT INTO daily_stats VALUES ('20261001',NULL,0,0,0,0,0,40)")
        c.execute("INSERT INTO daily_stats VALUES ('20261002',0,0,0,0,0,0,30)")
        c.execute("INSERT INTO trips VALUES ('20261001','080000',40,30,1,60,90)")
    for u in ["/api/status", "/api/efficiency", "/api/history?group=month", "/api/history?group=day",
              "/api/report?period=all", "/api/report?period=month&key=2026-10", "/api/insights"]:
        assert client.get(u).status_code == 200, u
    assert client.get("/api/efficiency").json()["last_day"] is None   # ningún día con consumo


@pytest.mark.parametrize("u", ["/api/report?period=month&key=9999-12", "/api/snapshots?days=999999999",
                               "/api/trips?days=0"])
def test_parametros_desbordados_422(client, u):
    assert client.get(u).status_code == 422


def test_status_sin_soc_inicial(client):
    import db
    with db.conn() as c:
        c.execute("INSERT INTO kia_snapshots (ts,soc,charging) VALUES ('2026-10-01T10:00:00+00:00',50,1)")
    db.set_state("session_start_ts", "2026-10-01T09:00:00+00:00")
    db.set_state("session_start_soc", "")
    assert client.get("/api/status").json()["charging_since"]["soc"] is None


# --- .env mal escrito: arranca igual, con aviso y valor razonable

@pytest.mark.parametrize("raw,expected", [("0,15", 0.15), ("abc", 0.15), ("nan", 0.15), ("inf", 0.15),
                                          (" 0.2 ", 0.2)])
def test_numeros_de_env(monkeypatch, raw, expected):
    import config
    monkeypatch.setenv("X_TEST", raw)
    assert config._f("X_TEST", "0.15") == pytest.approx(expected)


def test_entero_con_decimales_en_env(monkeypatch):
    import config
    monkeypatch.setenv("X_TEST", "30.0")
    assert config._f("X_TEST", "30", int) == 30


def test_casa_ilegible_en_env_se_ignora(client, monkeypatch):
    import config, settings
    monkeypatch.setattr(config, "HOME_LAT", "abc")
    monkeypatch.setattr(config, "CAR_NAME", "")
    settings.load()
    assert config.HOME_LAT == "" and config.CAR_NAME == "Mi EV3"


# --- Cierre de carga: una sola fila aunque falle el aviso o la casa esté mal

def _carga_pendiente():
    import db
    for k, v in {"session_start_ts": "2026-10-10T20:00:00+00:00", "session_pause_ts": "2026-10-10T22:00:00+00:00",
                 "session_start_soc": 50, "session_end_soc": 70, "session_lat": "40.0", "session_lon": "-3.0"}.items():
        db.set_state(k, v)


def _filas():
    import db
    with db.conn() as c:
        return c.execute("SELECT COUNT(*) FROM charge_sessions").fetchone()[0]


def test_casa_mal_configurada_no_duplica_cargas(client, monkeypatch):
    import config, sessions
    monkeypatch.setattr(config, "HOME_LAT", "abc"); monkeypatch.setattr(config, "HOME_LON", "-3")
    avisos = []
    monkeypatch.setattr(sessions, "notify", lambda t, *a, **k: avisos.append(t))
    _carga_pendiente()
    sessions._cerrar_sesion()
    assert _filas() == 1 and "40.0000, -3.0000" in avisos[0]


def test_aviso_fallido_no_duplica_la_carga(client, monkeypatch):
    import db, sessions
    def boom(*a, **k):
        raise RuntimeError("Telegram caído")
    monkeypatch.setattr(sessions, "notify", boom)
    _carga_pendiente()
    with pytest.raises(RuntimeError):
        sessions._cerrar_sesion()
    assert _filas() == 1 and db.get_state("session_start_ts") == ""
    # La vuelta siguiente del colector ya no encuentra nada que cerrar
    sessions.process({"ts": "2026-10-11T00:00:00+00:00", "soc": 70, "charging": 0, "plugged": 0, "range_km": 300})
    assert _filas() == 1


# --- Colector: un fallo nuestro al procesar no es «coche sin datos»

def test_fallo_al_procesar_no_cuenta_como_coche_caido(client, monkeypatch):
    import main
    salud = []
    monkeypatch.setattr(main, "kia_health", lambda ok, err=None: salud.append(ok))
    monkeypatch.setattr(main.kia, "read", lambda: object())
    monkeypatch.setattr(main.kia, "snapshot", lambda v: {"ts": "2026-10-11T00:00:00+00:00", "soc": 70})
    monkeypatch.setattr(main, "save_snapshot", lambda s: (_ for _ in ()).throw(RuntimeError("BD bloqueada")))
    main.kia_tick()
    assert salud == [True]
    monkeypatch.setattr(main.kia, "read", lambda: (_ for _ in ()).throw(ConnectionError("Kia caído")))
    main.kia_tick()
    assert salud == [True, False]


# --- Endurecimiento web

def test_cabeceras_de_seguridad_y_sin_docs(client):
    r = client.get("/")
    csp = r.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp and "script-src 'self' https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js;" in csp
    assert r.headers["X-Frame-Options"] == "DENY" and r.headers["X-Content-Type-Options"] == "nosniff"
    for u in ["/docs", "/redoc", "/openapi.json"]:
        assert client.get(u).status_code == 404, u


def test_estaticos_con_contrasena(client):
    from fastapi.testclient import TestClient
    import api
    anon = TestClient(api.app)
    for u in ["/app.js", "/img/icon-car.png", "/"]:
        assert anon.get(u).status_code == 401, u
        assert client.get(u).status_code == 200, u
    assert client.get("/app.js").headers["content-type"].startswith("text/javascript")
    for u in ["/img/..%2F..%2Fapi.py", "/img/no-existe.png", "/img/.env"]:
        assert client.get(u).status_code == 404, u


def test_sin_scripts_en_linea(client):
    """La CSP no permite JS en línea: todo el código del panel tiene que estar en /app.js."""
    import re
    html = client.get("/").text
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)
    assert not re.search(r"\son[a-z]+=", html)
    assert 'integrity="sha512-' in html   # Chart.js con SRI


def test_resumen_semanal_con_las_cifras_del_informe(client, monkeypatch):
    """El aviso semanal y el informe de esos 7 días dan las mismas cifras (antes: fórmulas aparte)."""
    import db, main, stats
    from datetime import datetime, timedelta
    import config
    hoy = datetime.now(config.LOCAL_TZ).date()
    with db.conn() as c:
        for n, km in ((0, 40), (3, 60), (10, 500)):   # el de hace 10 días no cuenta
            d = (hoy - timedelta(days=n)).strftime("%Y%m%d")
            c.execute("INSERT INTO trips (day,start_time,distance_km,drive_min) VALUES (?,?,?,30)", (d, "080000", km))
            c.execute("INSERT INTO daily_stats (day,total_wh,distance_km) VALUES (?,?,?)", (d, km * 150, km))
    textos = []
    monkeypatch.setattr(main, "notify", lambda t, *a, **k: textos.append(t) or True)
    assert main.weekly_summary() is True
    _, t, _ = stats.period_totals("day", hoy - timedelta(days=6), hoy)
    assert t["km"] == 100 and "100 km · 2 viajes" in textos[0]
    assert f"{t['kwh_100']:.1f} kWh/100 km".replace(".", ",") in textos[0] and "frente a diésel" in textos[0]


def test_resumen_semanal_solo_se_marca_si_llega(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "notify", lambda *a, **k: False)
    assert main.weekly_summary() is False
    monkeypatch.setattr(main, "notify", lambda *a, **k: True)
    assert main.weekly_summary() is True


# --- Gate de release 0.3.1

def test_env_sin_interpolacion(tmp_path):
    """Una contraseña con ${...} o $ se lee tal cual (antes python-dotenv la expandía)."""
    import subprocess, sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    (tmp_path / ".env").write_text('DASH_PASS="ab${HOME}cd$x"\nCAR_REGION=uno\n')
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(root)!r}); "
                          "import config; print(config.DASH_PASS, config.CAR_REGION)"],
                         cwd=tmp_path, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert out.stdout.strip() == "ab${HOME}cd$x 1", out.stderr


def test_ingesta_grande_o_desbordada(client):
    hdr = {"X-Token": TOKEN}
    assert client.post("/ingest/v2c", headers=hdr, content=b"{" + b" " * 70_000 + b"}").status_code == 413
    assert client.post("/ingest/v2c", headers=hdr, content=json.dumps({"ChargePower": 10 ** 400})).status_code == 422


def test_limite_de_cargas_acotado(client):
    assert client.get("/api/sessions?limit=999999999").status_code == 422


def test_hay_canal_de_avisos(monkeypatch):
    import config, notify
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "NOTIFY_URL"):
        monkeypatch.setattr(config, k, "")
    assert not notify.has_channel()
    monkeypatch.setattr(config, "NOTIFY_URL", "https://example.invalid/hook")
    assert notify.has_channel()


def test_contrasena_equivocada_espera(tmp_path, monkeypatch):
    """Un intento fallido por segundo como mucho (fuerza bruta inviable); sin credenciales, sin espera."""
    import config, db
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(config, "DASH_USER", "admin")
    monkeypatch.setattr(config, "DASH_PASS", "test-pass")
    db.init()
    import api
    from fastapi.testclient import TestClient
    esperas = []
    monkeypatch.setattr(api.time, "sleep", esperas.append)
    c = TestClient(api.app)
    assert c.get("/api/status").status_code == 401 and esperas == []
    assert c.get("/api/status", auth=("admin", "mala")).status_code == 401
    assert esperas == [api.FAIL_DELAY_S]
    assert c.get("/api/status", auth=("admin", "test-pass")).status_code == 200 and len(esperas) == 1


def test_borra_ubicaciones_antiguas(tmp_path, monkeypatch):
    import config, db, main
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))
    db.init()
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat(timespec="seconds")
    new = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat(timespec="seconds")
    with db.conn() as c:
        c.executemany("INSERT INTO kia_snapshots (ts,soc,lat,lon) VALUES (?,?,?,?)",
                      [(old, 50, 40.1, -3.1), (new, 60, 40.2, -3.2)])
    monkeypatch.setattr(config, "LOCATION_RETENTION_DAYS", 0)
    assert main.purge_locations() == 0                      # 0 = no borrar nunca
    monkeypatch.setattr(config, "LOCATION_RETENTION_DAYS", 30)
    assert main.purge_locations() == 1
    assert main.purge_locations() == 0                      # una vez al día
    with db.conn() as c:
        rows = c.execute("SELECT soc, lat, lon FROM kia_snapshots ORDER BY ts").fetchall()
    assert [tuple(r) for r in rows] == [(50, None, None), (60, 40.2, -3.2)]   # el SoC se queda


def test_ingesta_rechaza_marcas_del_futuro(client):
    """Una lectura de 2099 dejaba «Trydan ahora» congelado para siempre."""
    r = client.post("/ingest/v2c", headers={"X-Token": TOKEN}, json={"ts": "2099-01-01T00:00:00+00:00"})
    assert r.status_code == 422
