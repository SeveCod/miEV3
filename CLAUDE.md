# CLAUDE.md — MiEV3

App en beta para dueños de un Kia EV3 (y otros eléctricos Kia, Hyundai o Genesis con app
conectada). Lee la nube del fabricante, estima el coste de las cargas, guarda viajes, compara con
gasóleo o gasolina, saca informes en PDF, avisa por Telegram o webhook y lo muestra en un panel
web con el color del coche. Uso: `README.md`. Conexión y API: `docs/conectar-api.md`. Cálculos:
`docs/como-funciona.md`. Ajustes: `docs/ajustes.md`.

## Arquitectura

```
main.py            colector: coche cada KIA_INTERVAL_MIN (≥ 30), viajes a las 23:45, resumen el domingo a las 20:00
api.py             FastAPI en 127.0.0.1:$API_PORT; panel y /api/* con HTTP Basic; /ingest/v2c con X-Token;
                   /api/report también con period=trip (ficha de viaje, fechas libres)
stats.py           cálculos sin HTTP (consumo calibrado, costes, aggregate, period_totals): panel,
                   informes y resumen semanal usan los mismos
settings.py        ajustes editables (tabla settings) superpuestos a config; load() en cada vuelta del colector;
                   FUELS (combustibles) y CAR_COLORS (paleta del tema)
config.py          valores de .env (secretos y valores iniciales)
sessions.py        cargas por transición de «cargando», unión de pausas, aviso de batería baja
control.py         opcional: pausa/reanuda la carga según el consumo de la casa en Home Assistant
                   (única excepción a «solo caché»: órdenes start/stop_charge, nunca en bucle)
collectors/kia.py  hyundai_kia_connect_api, solo estado en caché
notify.py          Telegram directo → webhook → solo log
bot.py             comandos de Telegram (/estado, /cargas, /viajes, /semana): hilo del colector con
                   getUpdates; solo el chat del dueño y solo lectura de la BD (TELEGRAM_COMMANDS=0 lo apaga)
db.py              esquema SQLite (WAL, timeout 15 s) y migraciones idempotentes; set_states = varias claves en una transacción
static/index.html  panel e informes (HTML + CSS); static/app.js su JS (sin compilación, Chart.js por CDN con SRI); PDF = imprimir del navegador
scripts/seed_demo.py  base de datos de demostración
scripts/lock.sh    regenera requirements.lock (hashes) desde requirements.txt
v2c_agent.py       agente del Trydan para la red de casa (https obligatorio hacia el VPS)
docs/adr/          decisiones de diseño (cola de órdenes antes de los comandos remotos: 0001)
```

## Reglas

- **API del coche:** solo `update_all_vehicles_with_cached_state()`. **Nunca** forzar el refresco
  (gasta la 12 V y el cupo diario); intervalo mínimo de 30 min, y el ajuste lo hace cumplir.
- **Ajustes:** un parámetro de negocio nuevo va en `config.py` (valor de .env) **y** en
  `settings.FIELDS` con su rango. Los secretos solo en `.env`, nunca en `FIELDS`; única excepción,
  el token de Telegram (`kind="secret"`: `describe()` nunca lo devuelve, vacío = no cambiar). El código lee
  siempre `config.X` en tiempo de llamada (no `from config import X`), para que la recarga funcione.
- **Panel:** cualquier texto que venga de ajustes o datos se pinta con `textContent`, no con
  `innerHTML`.
- **Tema:** los colores salen de `settings.CAR_COLORS` (`paint`, `accent`, `accent_dark`); un test
  exige contraste ≥ 4,5:1. En el CSS, nada de colores fijos de acento: usar `--charge`, `--fill`
  y `--paint`.
- **Sin marca:** nada de logos ni fotos del fabricante. La foto opcional del usuario va en
  `static/img/car.webp`, que no se versiona.
- **Robustez:** los fallos del coche o del aviso se registran y el colector sigue. Usar `getattr`
  defensivo, porque los atributos de la librería cambian entre versiones.
- **Login UE roto:** antes de tocar credenciales, mirar las releases e issues de la librería y
  subir la versión fijada en `requirements.txt` y regenerar `requirements.lock` con `scripts/lock.sh`
  (nueva versión de MiEV3: `VERSION` + `CHANGELOG.md`).
- **Dependencias:** `requirements.txt` dice qué rangos se aceptan; `requirements.lock` (hashes, lo usa
  `install.sh`) es lo que se instala. Cambiar uno sin regenerar el otro lo caza la CI.
- **Esquema:** un cambio de tablas es una migración nueva al final de `db.MIGRATIONS`; nunca
  editar las existentes. INSERT siempre con nombres de columna.
- **Web:** nada de JS en línea (la CSP lo bloquea): todo va en `static/app.js`.
- **Marcas de tiempo:** en UTC con `+00:00` (`db.utcnow()`). `trips.day` y `daily_stats.day` son
  días locales del coche.
- **Dependencias mínimas:** SQL plano y nada de ORMs ni frameworks de frontend.
- Lo que dependa de algo no verificado se marca `# TODO verificar` y se cuenta en la respuesta.

- **Verificación de UI:** `tests/test_e2e.py` (Playwright, se salta si no está instalado) corre
  en CI. La CSP bloquea `eval`: en Playwright usar localizadores, no `wait_for_function`.

## Comandos

```bash
./install.sh                                           # instalación guiada (venv, .env, prueba)
venv/bin/pip install -r requirements-dev.txt          # para los tests (CI: .github/workflows/tests.yml)
venv/bin/pytest                                        # sin red: coche simulado y BD temporal
DB_PATH=demo.db venv/bin/python scripts/seed_demo.py   # datos de demo
DB_PATH=demo.db DASH_PASS=demo-miev3 venv/bin/python api.py  # panel con la demo
```

Verificar la UI con la demo, a 390, 768 y 1440 px: sin scroll horizontal, sin textos cortados y
sin errores de consola. La cabecera `Authorization` va solo hacia 127.0.0.1; en global rompe las
fuentes de Google por CORS.

## Sin verificar

- `regenerated_energy` de `daily_stats`: no cuadra con el balance de batería.
- Unidad de `power_consumption_30d`.
- Modelos y regiones distintos de Kia UE (probado con EV3).
- Endpoint `/RealTimeData` del Trydan y sus campos.
