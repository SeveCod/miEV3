"""Colector: coche cada N minutos (único login de Kia), control de carga opcional, viajes del día
(23:45 y repaso a las 00:15), borrado de ubicaciones antiguas, resumen semanal y el hilo de los
comandos de Telegram."""
import logging, threading, time
from datetime import datetime, timedelta, timezone
import bot, config, control, db, sessions, settings, stats
from collectors import kia
from notify import has_channel, notify

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

def _insert(table, cols, rows):
    with db.conn() as c:
        c.executemany(f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) "
                      f"VALUES ({','.join(':' + k for k in cols)})", rows)

def save_snapshot(s):
    # Solo columnas conocidas: una clave nueva sin columna avisa en vez de perder el snapshot
    unknown = set(s) - set(db.SNAPSHOT_COLUMNS)
    if unknown:
        logging.warning("Claves de snapshot sin columna (añadir a db.SNAPSHOT_EXTRA): %s", sorted(unknown))
    _insert("kia_snapshots", [k for k in db.SNAPSHOT_COLUMNS if k in s], [s])

def save_daily_stats(rows):
    _insert("daily_stats", db.DAILY_COLUMNS, rows)

def save_trips(day):
    rows = kia.day_trips(day)
    _insert("trips", db.TRIP_COLUMNS, rows)
    logging.info("Viajes %s: %d", day, len(rows))

def kia_health(ok, err=None, now=None):
    """Aviso level-triggered de Kia caído: a los KIA_DOWN_ALERT_MIN del primer fallo y después
    cada KIA_DOWN_REPEAT_H mientras siga; al volver, un aviso. Caso real: 23→25/10/2026, 2,7 días a ciegas."""
    now = now or db.utcnow()
    since = db.get_state("kia_fail_since") or ""
    sent = int(db.get_state("kia_fail_alerts") or 0)
    if ok:
        if sent:
            notify(f"✅ {config.CAR_NAME}: vuelve a responder tras {_horas(since, now)} sin datos",
                   "TODAY", event_id=f"miev3:kia-ok:{since}")
        if since:
            db.set_state("kia_fail_since", "")
            db.set_state("kia_fail_alerts", 0)
        return
    if not since:
        db.set_state("kia_fail_since", now)
        since = now
    caido_min = (datetime.fromisoformat(now) - datetime.fromisoformat(since)).total_seconds() / 60
    if caido_min >= config.KIA_DOWN_ALERT_MIN + sent * config.KIA_DOWN_REPEAT_H * 60:
        notify(f"⚠️ {config.CAR_NAME}: sin datos desde hace {_horas(since, now)} · {str(err)[:200]}\n"
               "Si es de login, mirar releases de hyundai_kia_connect_api antes de tocar credenciales.",
               "TODAY", event_id=f"miev3:kia-caido:{since}:{sent}")
        db.set_state("kia_fail_alerts", sent + 1)

def _horas(desde, hasta):
    return f"{(datetime.fromisoformat(hasta) - datetime.fromisoformat(desde)).total_seconds() / 3600:.0f} h"

TRIPS_MAX_TRIES = 3

def _trips_pass(now, day, done_key, try_key, minute0):
    """Una pasada de viajes de `day`: como mucho TRIPS_MAX_TRIES intentos desde el minuto
    minute0, uno cada 5 min. Con el login caído se reintentaba cada minuto (15 logins fallidos por
    noche, riesgo de bloqueo)."""
    if db.get_state(done_key) == day:
        return
    d, _, n = (db.get_state(try_key) or "").partition(":")
    n = int(n) if d == day else 0
    if n >= TRIPS_MAX_TRIES or now.minute < minute0 + 5 * n:
        return
    db.set_state(try_key, f"{day}:{n + 1}")
    try:
        save_trips(day)
        db.set_state(done_key, day)
    except Exception as e:
        logging.error("Error viajes %s (intento %d/%d): %s", day, n + 1, TRIPS_MAX_TRIES, e)

def purge_locations(now=None) -> int:
    """Borra lat/lon de las lecturas más viejas que LOCATION_RETENTION_DAYS (0 = nunca). Una vez
    al día. Devuelve las lecturas tocadas."""
    days = config.LOCATION_RETENTION_DAYS
    today = (now or datetime.now(config.LOCAL_TZ)).strftime("%Y%m%d")
    if days <= 0 or db.get_state("purge_day") == today:
        return 0
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    with db.conn() as c:
        n = c.execute("UPDATE kia_snapshots SET lat=NULL, lon=NULL WHERE ts < ? "
                      "AND (lat IS NOT NULL OR lon IS NOT NULL)", (cutoff,)).rowcount
    db.set_state("purge_day", today)
    if n:
        logging.info("Ubicaciones borradas de %d lecturas de más de %d días", n, days)
    return n

def trips_tick(now):
    """Viajes del día a las 23:45 y repaso del día anterior a las 00:15: recoge los viajes de
    después de las 23:45 y los de una noche en que Kia falló (los viajes se guardan con REPLACE)."""
    if now.hour == 23:
        _trips_pass(now, now.strftime("%Y%m%d"), "trips_day", "trips_try", 45)
    elif now.hour == 0:
        _trips_pass(now, (now - timedelta(days=1)).strftime("%Y%m%d"), "trips_prev_day", "trips_prev_try", 15)

def weekly_summary():
    """Resumen de la semana con las mismas fórmulas que el panel y los informes. Devuelve si el aviso llegó."""
    return notify(stats.week_text(), "INFO", event_id=f"miev3:semana:{datetime.now(config.LOCAL_TZ).strftime('%G-%V')}")

def kia_tick():
    """Lee el coche y procesa la lectura. Solo un fallo al LEER cuenta para el aviso de «coche sin
    datos»; si falla guardar o procesar (fallo nuestro), se registra sin culpar al coche."""
    try:
        v = kia.read()
        snap = kia.snapshot(v)
    except Exception as e:
        logging.error("Error Kia: %s", e)
        kia_health(False, e)
        return
    kia_health(True)
    try:
        save_snapshot(snap)
        sessions.process(snap)
        logging.info("Kia SoC %s%% cargando=%s", snap["soc"], snap["charging"])
    except Exception:
        logging.exception("Error procesando la lectura del coche")
    try:   # aparte: un fallo aquí no debe saltarse las cargas de esta lectura
        save_daily_stats(kia.daily_stats(v))
    except Exception:
        logging.exception("Error guardando el consumo diario")

def run():
    db.init()
    last_kia = 0
    # Comandos de Telegram: hilo aparte para contestar sin esperar a la vuelta; espera dormido
    # mientras no haya token y chat (se pueden poner después en ⚙ Ajustes)
    threading.Thread(target=bot.run, name="telegram", daemon=True).start()

    def refrescar():
        """Lectura extra que pide el control de carga: también cuenta como lectura programada."""
        nonlocal last_kia
        last_kia = time.time()
        kia_tick()

    while True:
        try:
            settings.load()  # ajustes cambiados en el panel, sin reiniciar
        except Exception as e:
            logging.error("Error leyendo ajustes: %s", e)
        now = datetime.now(config.LOCAL_TZ)   # hora del coche (TZ), no la del sistema
        if time.time() - last_kia >= config.KIA_INTERVAL_MIN * 60:
            last_kia = time.time()
            try:
                kia_tick()
            except Exception:
                logging.exception("Error en la lectura del coche")

        if control.activo() or control.en_pausa():   # una pausa en curso siempre tiene dueño
            try:
                control.tick(refrescar=refrescar)
            except Exception:
                logging.exception("Error en el control de carga")

        try:
            trips_tick(now)
        except Exception:   # p. ej. «database is locked»: que no tumbe el colector (reinicio = login)
            logging.exception("Error en los viajes del día")
        try:
            purge_locations(now)
        except Exception:
            logging.exception("Error borrando ubicaciones antiguas")

        week = now.strftime("%G-%V")
        try:
            if now.weekday() == 6 and now.hour == 20 and db.get_state("summary_week") != week:
                # Si el aviso no llega se reintenta en la vuelta siguiente; sin canal, no hay a quién
                if weekly_summary() or not has_channel():
                    db.set_state("summary_week", week)
        except Exception:
            logging.exception("Error en el resumen semanal")

        time.sleep(60)

if __name__ == "__main__":
    run()
