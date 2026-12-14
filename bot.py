"""Comandos de Telegram para el dueño del bot: /estado, /cargas, /viajes, /semana y /ayuda.

Corre en un hilo del colector con sondeo largo de getUpdates y solo lee la base de datos (nunca
pide nada al coche). Contesta únicamente al chat de TELEGRAM_CHAT_ID; el resto se ignora.
Telegram admite un solo lector por bot: si otro programa ya lo usa, TELEGRAM_COMMANDS=0."""
import logging, time
from datetime import datetime, timedelta
import requests
import config, db, stats
from notify import notify, num

POLL_S = 50                 # espera de cada getUpdates (sondeo largo)
RETRY_S, CONFLICT_S = 30, 300

COMMANDS = {
    "estado": "Batería, autonomía y si está cargando",
    "cargas": "Últimas cargas",
    "viajes": "km de los últimos 7 días",
    "semana": "Resumen de la semana",
    "ayuda": "Lista de comandos",
}


class Conflict(Exception):
    """Otro programa lee este bot (HTTP 409)."""


class BadToken(Exception):
    """Telegram no reconoce el token (HTTP 401 o 404)."""


def activo() -> bool:
    return bool(config.TELEGRAM_COMMANDS == "1" and config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)


def _offset_key() -> str:
    """Offset de getUpdates por bot (el id es la parte pública del token): cambiar de bot en
    Ajustes no arrastra el del anterior."""
    return "tg_offset:" + config.TELEGRAM_BOT_TOKEN.partition(":")[0]


def _api(method: str, **params):
    r = requests.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{method}",
                      json=params, timeout=POLL_S + 15)
    if r.status_code == 409:
        raise Conflict()
    if r.status_code in (401, 404):
        raise BadToken()
    r.raise_for_status()
    return r.json().get("result", [])


def _local(ts: str) -> datetime:
    return datetime.fromisoformat(ts).astimezone(config.LOCAL_TZ)


_n = num


def estado() -> str:
    last = stats.rows("SELECT * FROM kia_snapshots ORDER BY ts DESC LIMIT 1")
    if not last:
        return "Todavía no hay ninguna lectura del coche."
    k = last[0]
    if k["charging"] == 1:
        como = f"⚡ Cargando a {_n(k['charge_power_kw'], 1)} kW" if k["charge_power_kw"] else "⚡ Cargando"
        if k["charge_remaining_min"]:
            como += f" · faltan ~{_n(k['charge_remaining_min'])} min"
    elif k["plugged"] == 1:
        como = "🔌 Enchufado, sin cargar"
    else:
        como = "Sin enchufar"
    lines = [f"🔋 {config.CAR_NAME}: {_n(k['soc'])} % · {_n(k['range_km'])} km de autonomía", como]
    if k["charge_limit_ac"]:
        lines.append(f"Límite de carga: {k['charge_limit_ac']} %")
    if k["battery_12v"] is not None:
        lines.append(f"Batería de 12 V: {_n(k['battery_12v'])} %")
    lines.append(f"Lectura de las {_local(k['ts']):%H:%M del %d/%m}")
    return "\n".join(lines)


def cargas(n: int = 5) -> str:
    rows = stats.rows("SELECT * FROM charge_sessions ORDER BY end_ts DESC LIMIT ?", n)
    if not rows:
        return "Todavía no hay cargas guardadas."
    out = [f"⚡ Últimas {len(rows)} cargas"]
    for c in rows:
        a, b = _local(c["start_ts"]), _local(c["end_ts"])
        why = {"unplugged": " 🔌", "stopped": " ⚠️"}.get(c["end_reason"], "")
        cuando = f"{a:%d/%m %H:%M}–{b:%H:%M}" if a.date() == b.date() else f"{a:%d/%m %H:%M}–{b:%d/%m %H:%M}"
        out.append(f"{cuando} · {_n(c['soc_start'])} → {_n(c['soc_end'])} %{why} · "
                   f"{_n(c['kwh_meter'] if c['kwh_meter'] is not None else c['kwh_est'], 1)} kWh · {_n(c['cost_eur'], 2)} €")
    if any(c["end_reason"] in ("unplugged", "stopped") for c in rows):
        out.append("🔌 desenchufado antes del límite · ⚠️ se paró enchufado antes del límite")
    return "\n".join(out)


DIAS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


def viajes(days: int = 7) -> str:
    today = datetime.now(config.LOCAL_TZ).date()
    first = (today - timedelta(days=days - 1)).strftime("%Y%m%d")
    rows = stats.rows("SELECT day, SUM(distance_km) km, COUNT(*) n FROM trips WHERE day >= ? AND distance_km > 0 "
                      "GROUP BY day ORDER BY day", first)
    if not rows:
        return f"Sin viajes guardados en los últimos {days} días (se guardan a las 23:45)."
    out = [f"🚗 Últimos {days} días"]
    for r in rows:
        d = stats.day(r["day"])
        out.append(f"{DIAS[d.weekday()]} {d:%d/%m} · {_n(r['km'], 1)} km · {r['n']} {'viaje' if r['n'] == 1 else 'viajes'}")
    out.append(f"Total: {_n(sum(r['km'] for r in rows), 1)} km")
    return "\n".join(out)


def ayuda() -> str:
    return "Comandos de MiEV3:\n" + "\n".join(f"/{c} · {d}" for c, d in COMMANDS.items())


HANDLERS = {"estado": estado, "cargas": cargas, "viajes": viajes, "semana": stats.week_text,
            "ayuda": ayuda, "start": ayuda, "help": ayuda}


def handle(update: dict) -> str | None:
    """Respuesta a un mensaje, o None si no es del dueño o no es un comando."""
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    # Solo el chat privado del dueño: en un grupo cualquiera de sus miembros podría usarlos
    if str(chat.get("id")) != str(config.TELEGRAM_CHAT_ID) or chat.get("type", "private") != "private":
        return None
    text = (msg.get("text") or "").strip()
    if not text.startswith("/"):
        return None
    cmd = text.split()[0][1:].split("@")[0].lower()
    return HANDLERS.get(cmd, ayuda)()


def poll_once():
    """Una vuelta de getUpdates. El offset se guarda antes de contestar: un comando que falla no
    se repite en bucle. La primera vez se salta lo pendiente (mensajes de antes de arrancar)."""
    key = _offset_key()
    offset = db.get_state(key)
    if offset is None:
        pend = _api("getUpdates", offset=-1, timeout=0)
        db.set_state(key, pend[-1]["update_id"] + 1 if pend else 0)
        return
    for u in _api("getUpdates", offset=int(offset), timeout=POLL_S, allowed_updates=["message"]):
        db.set_state(key, u["update_id"] + 1)
        try:
            reply = handle(u)
        except Exception:
            logging.exception("Error en un comando de Telegram")
            reply = "No he podido contestar a eso; mira el log del colector."
        if reply:
            notify(reply, "INFO")


def _menu():
    try:   # menú de comandos en Telegram (best-effort)
        _api("setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS.items()])
    except Exception as e:
        logging.warning("No se pudo publicar el menú de comandos de Telegram: %s", type(e).__name__)


def run():
    """Bucle del hilo. Se activa o se para solo cuando cambian los ajustes (el colector los
    recarga cada minuto), sin reiniciar."""
    bot_id = None
    while True:
        if not activo():
            bot_id = None
            time.sleep(60)
            continue
        if bot_id != _offset_key():
            bot_id = _offset_key()
            _menu()
            logging.info("Comandos de Telegram activos")
        try:
            poll_once()
        except BadToken:   # no se arregla solo: una línea y espera larga, no un aviso cada 30 s
            logging.warning("Telegram no reconoce el token del bot: revísalo en ⚙ Ajustes → Telegram")
            time.sleep(CONFLICT_S)
        except Conflict:
            logging.warning("Otro programa lee este bot de Telegram: sin comandos. Si es a propósito, "
                            "pon «Contestar a comandos: No» en ⚙ Ajustes → Telegram (los avisos "
                            "siguen llegando).")
            time.sleep(CONFLICT_S)
        except Exception as e:
            # Sin el texto de la excepción: la URL lleva el token
            logging.warning("Telegram (comandos): %s; reintento en %d s", type(e).__name__, RETRY_S)
            time.sleep(RETRY_S)
