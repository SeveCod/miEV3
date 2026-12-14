"""Comandos de Telegram: solo contesta al dueño, lee la base de datos y no repite mensajes."""
import pytest


@pytest.fixture
def bot(tmp_path, monkeypatch):
    import config, db, bot
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "42")
    monkeypatch.setattr(config, "TELEGRAM_COMMANDS", "1")
    monkeypatch.setattr(config, "CAR_NAME", "Rayo")
    db.init()
    return bot


def msg(text, chat=42, uid=1):
    return {"update_id": uid, "message": {"chat": {"id": chat}, "text": text}}


def test_activo_solo_con_token_chat_y_permiso(bot, monkeypatch):
    import config
    assert bot.activo()
    monkeypatch.setattr(config, "TELEGRAM_COMMANDS", "0")
    assert not bot.activo()


def test_ignora_otros_chats_y_texto_libre(bot):
    assert bot.handle(msg("/estado", chat=666)) is None
    assert bot.handle(msg("hola")) is None
    assert bot.handle({"update_id": 3}) is None


def test_estado(bot):
    import db
    assert "Todavía no hay" in bot.handle(msg("/estado"))
    with db.conn() as c:
        c.execute("INSERT INTO kia_snapshots (ts,soc,charging,plugged,range_km,charge_power_kw,charge_limit_ac,battery_12v) "
                  "VALUES ('2026-12-14T21:00:00+00:00',63,1,1,310,4.3,80,88)")
    t = bot.handle(msg("/estado@MiBot extra"))
    assert "Rayo: 63 % · 310 km" in t and "Cargando a 4,3 kW" in t and "Límite de carga: 80 %" in t
    assert "22:00 del 14/12" in t   # hora local (Europe/Madrid)


def test_cargas_y_viajes(bot):
    import db
    from datetime import datetime
    import config
    today = datetime.now(config.LOCAL_TZ).strftime("%Y%m%d")
    with db.conn() as c:
        c.execute("INSERT INTO charge_sessions (start_ts,end_ts,soc_start,soc_end,kwh_est,cost_eur,source,end_reason) "
                  "VALUES ('2026-12-13T22:03:00+00:00','2026-12-14T04:10:00+00:00',38,80,27.2,3.48,'kia_soc','stopped')")
        c.executemany("INSERT INTO trips (day,start_time,distance_km) VALUES (?,?,?)",
                      [(today, "080000", 12.5), (today, "180000", 10), ("20200101", "080000", 99)])
    t = bot.handle(msg("/cargas"))
    assert "13/12 23:03–14/12 05:10 · 38 → 80 % ⚠️ · 27,2 kWh · 3,48 €" in t   # cruza medianoche
    v = bot.handle(msg("/viajes"))
    assert "22,5 km · 2 viajes" in v and "Total: 22,5 km" in v and "99" not in v


def test_comando_desconocido_da_la_ayuda(bot):
    assert "/cargas" in bot.handle(msg("/foo"))


def test_poll_salta_lo_pendiente_y_guarda_offset(bot, monkeypatch):
    import db
    calls, sent = [], []
    queue = [[msg("/estado", uid=7)], [msg("/ayuda", uid=8), msg("/x", chat=1, uid=9)]]
    monkeypatch.setattr(bot, "_api", lambda m, **p: calls.append(p) or queue.pop(0))
    monkeypatch.setattr(bot, "notify", lambda t, *a, **k: sent.append(t))
    bot.poll_once()                      # primera vez: se salta el /estado pendiente
    assert db.get_state("tg_offset:123") == "8" and sent == []
    bot.poll_once()
    assert calls[1]["offset"] == 8 and db.get_state("tg_offset:123") == "10"
    assert len(sent) == 1 and "Comandos de MiEV3" in sent[0]   # el del otro chat, ignorado


def test_un_comando_que_falla_no_se_repite(bot, monkeypatch):
    import db
    db.set_state("tg_offset:123", 5)
    sent = []
    monkeypatch.setattr(bot, "_api", lambda m, **p: [msg("/estado", uid=5)])
    monkeypatch.setitem(bot.HANDLERS, "estado", lambda: 1 / 0)
    monkeypatch.setattr(bot, "notify", lambda t, *a, **k: sent.append(t))
    bot.poll_once()
    assert db.get_state("tg_offset:123") == "6" and "No he podido" in sent[0]


def test_409_es_conflicto(bot, monkeypatch):
    class R:
        status_code = 409
    monkeypatch.setattr(bot.requests, "post", lambda *a, **k: R())
    with pytest.raises(bot.Conflict):
        bot._api("getUpdates")


def test_en_un_grupo_no_contesta(bot, monkeypatch):
    """Con el chat de un grupo, cualquiera de sus miembros podría pedir el estado: solo privado."""
    import config
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "-100123")
    grupo = {"update_id": 1, "message": {"chat": {"id": -100123, "type": "group"}, "text": "/estado"}}
    assert bot.handle(grupo) is None


def test_token_que_telegram_no_reconoce(bot, monkeypatch):
    class R:
        status_code = 401
    monkeypatch.setattr(bot.requests, "post", lambda *a, **k: R())
    with pytest.raises(bot.BadToken):
        bot._api("getUpdates")
