"""Viajes del día: como mucho TRIPS_MAX_TRIES intentos a partir de las 23:45, separados 5 min.
Caso real: con el login caído se reintentaba cada minuto (15 logins fallidos por noche)."""
from datetime import datetime

import pytest


@pytest.fixture
def env(tmp_path, monkeypatch):
    import config, db, main
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))
    db.init()
    llamadas = []
    return main, db, llamadas, monkeypatch


def _noche(main, dia="2026-10-24"):
    for m in range(40, 60):
        main.trips_tick(datetime.fromisoformat(f"{dia}T23:{m:02d}:00"))


def test_login_caido_tres_intentos_espaciados(env):
    main, db, llamadas, mp = env
    def falla(day):
        llamadas.append(day)
        raise RuntimeError("Authentication failed — returned to login page.")
    mp.setattr(main, "save_trips", falla)
    _noche(main)
    assert len(llamadas) == 3


def test_intenta_en_los_minutos_45_50_55(env):
    main, db, llamadas, mp = env
    minutos = []
    def falla(day):
        raise RuntimeError("x")
    mp.setattr(main, "save_trips", falla)
    for m in range(40, 60):
        now = datetime.fromisoformat(f"2026-10-24T23:{m:02d}:00")
        antes = db.get_state("trips_try")
        main.trips_tick(now)
        if db.get_state("trips_try") != antes:
            minutos.append(m)
    assert minutos == [45, 50, 55]


def test_exito_a_la_primera_no_repite(env):
    main, db, llamadas, mp = env
    mp.setattr(main, "save_trips", lambda day: llamadas.append(day))
    _noche(main)
    assert llamadas == ["20261024"] and db.get_state("trips_day") == "20261024"


def test_el_dia_siguiente_vuelve_a_tener_intentos(env):
    main, db, llamadas, mp = env
    def falla(day):
        llamadas.append(day)
        raise RuntimeError("x")
    mp.setattr(main, "save_trips", falla)
    _noche(main, "2026-10-24")
    _noche(main, "2026-10-25")
    assert llamadas == ["20261024"] * 3 + ["20261025"] * 3


def test_repaso_del_dia_anterior_a_las_0015(env):
    """Anoche Kia falló tres veces: a las 00:15 se repasa el día anterior (y recoge también los
    viajes de después de las 23:45)."""
    main, db, llamadas, mp = env
    estado = {"cae": True}
    def save(day):
        llamadas.append(day)
        if estado["cae"]:
            raise RuntimeError("x")
    mp.setattr(main, "save_trips", save)
    _noche(main, "2026-10-24")
    estado["cae"] = False
    for m in range(0, 40):
        main.trips_tick(datetime.fromisoformat(f"2026-10-25T00:{m:02d}:00"))
    assert llamadas == ["20261024"] * 4 and db.get_state("trips_prev_day") == "20261024"


def test_el_repaso_se_hace_aunque_anoche_fuera_bien(env):
    main, db, llamadas, mp = env
    mp.setattr(main, "save_trips", lambda day: llamadas.append(day))
    _noche(main, "2026-10-24")
    for m in range(0, 40):
        main.trips_tick(datetime.fromisoformat(f"2026-10-25T00:{m:02d}:00"))
    assert llamadas == ["20261024", "20261024"]


def test_un_fallo_de_kia_en_viajes_no_se_traga(monkeypatch):
    """Antes day_trips devolvía [] y el día quedaba marcado como hecho y vacío."""
    from collectors import kia
    class VM:
        def update_day_trip_info(self, vid, day):
            raise RuntimeError("Kia 503")
    class V:
        id = "x"
    monkeypatch.setattr(kia, "_manager", lambda: VM())
    monkeypatch.setattr(kia, "_vehicle", lambda vm: V())
    with pytest.raises(RuntimeError):
        kia.day_trips("20261024")
