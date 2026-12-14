"""Endpoints de eficiencia e histórico con una base de datos sembrada."""
import pytest


@pytest.fixture
def client(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(config, "DASH_USER", "admin")
    monkeypatch.setattr(config, "DASH_PASS", "test-pass")
    monkeypatch.setattr(config, "FUEL_TYPE", "diesel")
    monkeypatch.setattr(config, "WLTP_KWH_100", 14.9)
    import db
    db.init()
    with db.conn() as c:
        c.executemany("INSERT INTO daily_stats VALUES (?,?,?,?,?,?,?,?)", [
            ("20261009", 6000, 5000, 200, 700, 100, 4000, 50),
            ("20261010", 7200, 6000, 400, 800, 0, 6000, 60),
        ])
        c.executemany("INSERT INTO trips VALUES (?,?,?,?,?,?,?)", [
            ("20260930", "080000", 100, 60, 5, 90, 120),
            ("20261009", "080000", 30, 30, 2, 50, 90),
            ("20261009", "180000", 20, 25, 1, 40, 80),
            ("20261010", "120000", 60, 50, 3, 60, 130),
        ])
        c.execute("INSERT INTO kia_snapshots (ts,soc,odometer,total_consumed_wh) "
                  "VALUES ('2026-10-10T21:00:00+00:00',50,1000,120000)")
        c.execute("INSERT INTO charge_sessions (start_ts,end_ts,soc_start,soc_end,kwh_est,cost_eur,source) "
                  "VALUES ('2026-10-10T21:00:00+00:00','2026-10-11T03:00:00+00:00',47,80,21.4,2.74,'kia_soc')")
    import api
    from fastapi.testclient import TestClient
    return TestClient(api.app, headers={"Authorization": "Basic YWRtaW46dGVzdC1wYXNz"})  # admin:test-pass


def test_eficiencia(client):
    e = client.get("/api/efficiency").json()
    assert e["last_day"]["day"] == "20261010" and e["last_day"]["kwh_100"] == pytest.approx(12.0)
    # 30 días: (6000+7200) Wh / (50+60) km
    assert e["d30"]["kwh_100"] == pytest.approx(13200 / 110 / 10)
    assert e["lifetime"]["kwh_100"] == pytest.approx(12.0)  # 120000 Wh / 1000 km
    assert e["last_day"]["l_100"] == pytest.approx(1.2)    # 12 kWh/100 / 10 kWh por litro
    assert e["wltp_kwh_100"] == 14.9
    b = e["breakdown_30d"]
    assert (b["engine_wh"], b["climate_wh"], b["electronics_wh"], b["regen_wh"]) == (11000, 600, 1500, 10000)


def test_historico_por_mes(client):
    h = {r["period"]: r for r in client.get("/api/history?group=month").json()}
    assert h["2026-09"]["km"] == 100 and h["2026-09"]["kwh_100"] is None  # sin daily_stats ese mes
    assert h["2026-10"]["km"] == 110 and h["2026-10"]["trips"] == 3
    assert h["2026-10"]["kwh_100"] == pytest.approx(12.0)
    assert h["2026-10"]["charged_kwh"] == pytest.approx(21.4) and h["2026-10"]["cost_eur"] == pytest.approx(2.74)


def test_historico_por_dia_y_semana(client):
    d = {r["period"]: r for r in client.get("/api/history?group=day").json()}
    assert d["2026-10-09"]["km"] == 50 and d["2026-10-09"]["drive_min"] == 55
    w = client.get("/api/history?group=week").json()
    assert [r["period"] for r in w] == ["2026-W40", "2026-W41"]  # 30/09 y 09-10/10
    assert client.get("/api/history?group=year").status_code == 422


def test_sin_credenciales_401(client):
    from fastapi.testclient import TestClient
    import api
    assert TestClient(api.app).get("/api/efficiency").status_code == 401


def test_solo_se_sirve_img(client):
    assert client.get("/img/icon-car.png").status_code == 200
    assert client.get("/img/../catalogo.pdf").status_code == 404
    assert client.get("/static/catalogo.pdf").status_code == 404


def test_coste_y_autonomia_propia(client, monkeypatch):
    import config
    monkeypatch.setattr(config, "PRICE_EUR_KWH", 0.128)
    monkeypatch.setattr(config, "CHARGE_EFFICIENCY", 0.9)
    monkeypatch.setattr(config, "BATTERY_KWH", 58.3)
    e = client.get("/api/efficiency").json()
    k30 = 13200 / 110 / 10
    assert e["d30"]["eur_100"] == pytest.approx(k30 / 0.9 * 0.128)
    assert e["d30"]["range_full_km"] == pytest.approx(58.3 / k30 * 100)
    m = {r["period"]: r for r in client.get("/api/history?group=month").json()}
    assert m["2026-10"]["cost_est_eur"] == pytest.approx(13.2 / 0.9 * 0.128)
    assert m["2026-09"]["cost_est_eur"] is None


def test_insights(client):
    i = client.get("/api/insights").json()
    assert i["records"]["longest_trip"]["distance_km"] == 100
    assert i["records"]["top_day"] == {"day": "20260930", "km": 100}
    assert i["records"]["max_speed"]["max_speed"] == 130
    assert i["records"]["best_day"]["day"] == "20261009"   # 12,0 vs 12,0 → empate; gana el primero
    # 210 km entre el 30/09 y el 10/10 (11 días) → proyección anual
    assert i["projection"]["km_per_day"] == pytest.approx(210 / 11)
    assert i["projection"]["km_year"] == pytest.approx(210 / 11 * 365)
    h = i["habits"]  # 7 días (lunes=0) × 24 horas, km
    assert len(h) == 7 and len(h[0]) == 24
    assert h[2][8] == 100          # 30/09/2026 es miércoles, 08 h
    assert h[4][8] == 30 and h[4][18] == 20   # 09/10/2026 es viernes


def test_status_incluye_carga_en_curso(client):
    import db
    with db.conn() as c:
        c.execute("UPDATE kia_snapshots SET charging=1")
    db.set_state("session_start_ts", "2026-10-10T22:46:57")
    db.set_state("session_start_soc", "46.5")
    s = client.get("/api/status").json()
    assert s["charging_since"] == {"ts": "2026-10-10T22:46:57", "soc": 46.5}
    with db.conn() as c:
        c.execute("UPDATE kia_snapshots SET charging=0")
    assert client.get("/api/status").json()["charging_since"] is None


def test_informe_semanal(client, monkeypatch):
    import config
    monkeypatch.setattr(config, "FUEL_L_100", 6.0)
    monkeypatch.setattr(config, "FUEL_PRICE_EUR_L", 1.5)
    r = client.get("/api/report?period=week&key=2026-W41").json()   # lunes 05/10 a domingo 11/10
    assert (r["first"], r["last"]) == ("20261005", "20261011")
    assert [x["period"] for x in r["rows"]] == ["2026-10-09", "2026-10-10", "2026-10-11"]
    t = r["totals"]
    assert t["km"] == 110 and t["trips"] == 3 and t["drive_min"] == 105
    assert t["kwh"] == pytest.approx(13.2) and t["kwh_100"] == pytest.approx(12.0)
    assert t["charges"] == 1 and t["charged_kwh"] == pytest.approx(21.4)   # termina el 11/10 en Madrid
    # Combustión: 6 L × 1,5 € = 9 €/100 km sobre los 110 km con consumo conocido
    assert t["fuel_eur"] == pytest.approx(9.9)
    assert t["saving_eur"] == pytest.approx(t["fuel_eur"] - t["cost_est_eur"])
    assert [x["day"] for x in r["trips"]] == ["20261009", "20261009", "20261010"]
    assert r["odometer"] == {"start": 1000, "end": 1000}


def test_informe_mensual_e_historico(client):
    m = client.get("/api/report?period=month&key=2026-09").json()
    assert (m["first"], m["last"]) == ("20260901", "20260930")
    assert m["totals"]["km"] == 100 and m["totals"]["kwh"] == 0 and m["totals"]["saving_eur"] is None
    a = client.get("/api/report?period=all").json()
    assert a["first"] == "20260930" and a["trips"] == []
    assert [x["period"] for x in a["rows"]] == ["2026-09", "2026-10"]
    assert a["totals"]["km"] == 210


def test_ficha_de_viaje(client, monkeypatch):
    import config
    monkeypatch.setattr(config, "FUEL_L_100", 6.0)
    monkeypatch.setattr(config, "FUEL_PRICE_EUR_L", 1.5)
    r = client.get("/api/report?period=trip&key=2026-10-09_2026-10-10").json()
    assert (r["first"], r["last"]) == ("20261009", "20261010")
    t = r["totals"]
    assert t["km"] == 110 and t["trips"] == 3
    assert t["charges"] == 0   # la carga termina el 11/10: no es de este viaje
    assert t["fuel_eur"] == pytest.approx(9.9) and t["saving_eur"] == pytest.approx(t["fuel_eur"] - t["cost_est_eur"])
    uno = client.get("/api/report?period=trip&key=2026-10-10").json()   # un solo día
    assert (uno["first"], uno["last"]) == ("20261010", "20261010") and uno["totals"]["km"] == 60


def test_carga_que_cruza_medianoche_cuenta_el_dia_de_fin(client):
    """Empieza el 10/10 a las 23:00 en Madrid y termina el 11/10: un solo día, el mismo en el
    histórico y en /api/sessions (el panel usa ese campo)."""
    s = client.get("/api/sessions").json()[0]
    assert s["day"] == "20261011"
    d = {r["period"]: r for r in client.get("/api/history?group=day").json()}
    assert d["2026-10-11"]["charges"] == 1 and d.get("2026-10-10", {}).get("charges", 0) == 0


@pytest.mark.parametrize("q", ["period=week&key=2026-11", "period=month&key=noviembre",
                               "period=month&key=", "period=year&key=2026",
                               "period=trip&key=", "period=trip&key=2026-10-10_2026-10-09",
                               "period=trip&key=2026-01-01_2026-12-31"])
def test_informe_periodo_no_valido_422(client, q):
    assert client.get("/api/report?" + q).status_code == 422


def test_gasolina_cambia_equivalencia(client, monkeypatch):
    import config
    monkeypatch.setattr(config, "FUEL_TYPE", "gasolina")
    e = client.get("/api/efficiency").json()
    assert e["fuel"]["label"] == "Gasolina"
    assert e["last_day"]["l_100"] == pytest.approx(12.0 / 8.9)


PORTAL = "p" * 40


@pytest.fixture
def anon(client):
    """Mismo servidor, pero sin credenciales Basic."""
    from fastapi.testclient import TestClient
    import api
    return TestClient(api.app)


def test_token_del_portal_entra_sin_contrasena(anon, monkeypatch):
    """El proxy (p. ej. con Cloudflare Access) reenvía X-Portal-Token solo si ya autenticó."""
    import config
    monkeypatch.setattr(config, "PORTAL_TOKEN", PORTAL)
    assert anon.get("/api/status", headers={"X-Portal-Token": PORTAL}).status_code == 200
    assert anon.get("/", headers={"X-Portal-Token": PORTAL}).status_code == 200


@pytest.mark.parametrize("configurado,recibido", [
    (PORTAL, "x" * 40),      # token falso
    (PORTAL, ""),            # sin cabecera
    ("", ""),                # sin token configurado: nunca abre
    ("corto", "corto"),      # token corto (< 32): no abre
])
def test_token_del_portal_invalido_pide_contrasena(anon, monkeypatch, configurado, recibido):
    import config
    monkeypatch.setattr(config, "PORTAL_TOKEN", configurado)
    h = {"X-Portal-Token": recibido} if recibido else {}
    r = anon.get("/api/status", headers=h)
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == "Basic"


def test_contrasena_sigue_valiendo_con_portal_configurado(client, monkeypatch):
    import config
    monkeypatch.setattr(config, "PORTAL_TOKEN", PORTAL)
    assert client.get("/api/status").status_code == 200


def test_ficha_con_el_ano_1_no_es_todo_el_historico(client):
    """date.min se usaba como «sin límites»: pedir el año 1 devolvía toda la historia."""
    r = client.get("/api/report?period=trip&key=0001-01-01_0001-01-02").json()
    assert r["totals"]["km"] == 0 and r["rows"] == []


def test_carga_que_acaba_tras_medianoche_local_pero_no_utc(client):
    """23:30 UTC del 11/10 = 01:30 del 12/10 en Madrid: cuenta el 12 (día local), no el 11 (UTC)."""
    import db
    with db.conn() as c:
        c.execute("INSERT INTO charge_sessions (start_ts,end_ts,soc_start,soc_end,kwh_est,cost_eur,source) "
                  "VALUES ('2026-10-11T21:00:00+00:00','2026-10-11T23:30:00+00:00',50,60,6.5,0.8,'kia_soc')")
    assert client.get("/api/sessions?limit=1").json()[0]["day"] == "20261012"
    d = {r["period"]: r for r in client.get("/api/history?group=day").json()}
    assert d["2026-10-12"]["charges"] == 1


def test_trydan_viejo_no_es_ahora(client):
    import db
    from datetime import datetime, timedelta, timezone
    viejo = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(timespec="seconds")
    with db.conn() as c:
        c.execute("INSERT INTO v2c_readings (ts, charge_power_w) VALUES (?, 3000)", (viejo,))
    assert client.get("/api/status").json()["v2c"] is None
    with db.conn() as c:
        c.execute("INSERT INTO v2c_readings (ts, charge_power_w) VALUES (?, 3500)", (db.utcnow(),))
    assert client.get("/api/status").json()["v2c"]["charge_power_w"] == 3500


def test_calibracion_se_recalcula_con_lecturas_nuevas(client):
    import db, stats
    a = stats.soc_factor()
    assert stats.soc_factor() == a                     # en caché
    with db.conn() as c:                               # 2 tramos de 200 km sin cargar: calibra
        for i, (ts, soc, odo, tc) in enumerate([("2026-10-12T07:00:00+00:00", 90, 2000, 200000),
                                                ("2026-10-12T08:00:00+00:00", 90, 2000, 200000),
                                                ("2026-10-12T20:00:00+00:00", 50, 2200, 222000),
                                                ("2026-10-13T08:00:00+00:00", 90, 2200, 222000),
                                                ("2026-10-13T20:00:00+00:00", 50, 2400, 244000)]):
            c.execute("INSERT INTO kia_snapshots (ts,soc,charging,odometer,total_consumed_wh) VALUES (?,?,?,?,?)",
                      (ts, soc, 1 if i in (0, 3) else 0, odo, tc))
    assert stats.soc_factor()["soc_segments"] != a["soc_segments"]
