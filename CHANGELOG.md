# Cambios

## 0.5.2-beta (2026-12-14)

Arreglos de la auditoría del 14-12.

- **Viajes:** ya no se pierde un día si la nube del coche falla a las 23:45 (antes el día quedaba
  marcado como hecho y vacío). Además, a las 00:15 se repasa el día anterior: recoge los viajes
  de después de las 23:45.
- **Control de carga:** si quitas la casa o Home Assistant en Ajustes con la carga en pausa, se
  reanuda (antes se quedaba en pausa y la carga no se cerraba nunca).
- **Base de datos en modo WAL** y 15 s de espera: colector, bot y panel escriben a la vez sin
  «database is locked». Un fallo en los viajes ya no tumba el colector (cada reinicio es un login).
- La carga en curso se guarda de una vez: un corte en mal momento no la deja sin poder cerrarse.
- **Seguridad:** tras una contraseña equivocada el panel espera 1 s (como mucho un intento
  fallido por segundo en total; sin bloqueo, que tras un proxy dejaría fuera al dueño).
- **Privacidad:** nuevo ajuste **Guardar ubicaciones** (días; 0 = siempre, por defecto): pasado
  ese tiempo se borra dónde estaba el coche, una vez al día.
- CI: `pip-audit` de las dependencias en cada cambio.
- **Dependencias con hashes:** `install.sh` instala `requirements.lock` (versiones exactas y
  hashes: lo que se instala es lo que se probó). La CI comprueba que el lock corresponde a
  `requirements.txt`. Para mantenedores: `scripts/lock.sh`.
- **Telegram:** los avisos y comandos usan coma decimal (antes mezclaban punto y coma); los
  comandos solo contestan en el chat privado con el bot (en un grupo, solo avisos); un token que
  Telegram no reconoce deja una línea en el log, no una cada 30 s; `/cargas` y el resumen igual.
- **Hora del coche:** el colector usa la zona `TZ` del `.env` aunque el sistema tenga otra.
- **Panel:** el Trydan «ahora» solo con una lectura de los últimos 15 min; la ficha de viaje avisa
  si las fechas no valen; un fallo de red ya no deja el histórico roto hasta recargar; sin la
  librería de gráficas (CDN caído) ya no dice que faltan datos; el coste por km de cada día usa
  los km con consumo conocido.
- Batería baja ya no avisa si no se sabe si está enchufado; un fallo guardando el consumo diario
  ya no se salta las cargas de esa lectura; la ficha del año 1 ya no devuelve todo el histórico.
- **Seguridad:** la ingesta rechaza lecturas con fecha futura; el agente del Trydan exige https
  hacia el servidor y avisa si el envío se rechaza; el log no guarda coordenadas de avisos sin
  canal; valores del coche forzados a número en el panel.
- Docs: sección «Qué no hace», estados del control de carga, ADR en `docs/adr/` (cola de órdenes
  para los comandos remotos), textos y comandos corregidos.

## 0.5.1-beta (2026-12-14)

- **Telegram desde ⚙ Ajustes:** token del bot, tu chat_id y «Contestar a comandos», sin tocar
  `.env` ni reiniciar. El token no se vuelve a mostrar (vacío = conservarlo, «-» = borrarlo) y se
  valida su forma. Botón **Enviar mensaje de prueba**. Los comandos se activan o se paran solos
  al cambiar estos ajustes.
- Esta versión incluye todo lo de la 0.5.0-beta, que no llegó a publicarse como release.
- `/cargas`: una carga que cruza medianoche muestra la fecha de inicio y la de fin.
- Docs: Telegram en el panel (lo guardado manda sobre `.env`; «-» también anula el de `.env`;
  un bot por programa), formato completo del webhook (incluida la urgencia `CRITICAL`) y
  `PORTAL_TOKEN` para quien ponga el panel detrás de un proxy que ya autentica.

## 0.5.0-beta (2026-12-14)

- **Comandos de Telegram:** el bot contesta a `/estado`, `/cargas`, `/viajes`, `/semana` y
  `/ayuda`. Solo al chat de `TELEGRAM_CHAT_ID` y solo con lo guardado (nunca despierta el coche).
  Corre dentro del colector; `TELEGRAM_COMMANDS=0` lo apaga si otro programa ya lee el bot.
- **Ficha de viaje:** nueva pestaña **Viaje** en los informes, con las fechas que elijas y un
  nombre opcional («Valencia–Sevilla»): km, consumo, coste en luz, lo que habría costado en
  gasóleo o gasolina y el ahorro. Botón **Ficha** en cada día del panel. Sale en PDF como el resto.
- **Cargas que cruzan medianoche:** cuentan en un solo día (el de fin) también en el recorrido
  diario; antes el panel sumaba la carga en los dos días. `/api/sessions` trae ese `day`.

## 0.4.7-beta (2026-11-23)

- **Cómo terminó cada carga** (idea de un usuario de la beta): el aviso de «Carga terminada» y
  el panel dicen si llegó al límite del coche, si se desenchufó antes o si **se paró con el coche
  enchufado por debajo del límite** (corte de luz, cargador, horario…), con lo que faltaba.
  Se guarda en `charge_sessions.end_reason` (migración 2; las cargas anteriores quedan sin
  motivo). La nube del coche no dice quién la paró: ver `docs/como-funciona.md`.

## 0.4.6-beta (2026-11-21)

- **Control de carga:** la pausa ahora se comprueba. La API del coche puede aceptar el «stop» y
  el coche seguir cargando (caso real: 4,3 kW media hora después y saltó el limitador). A los 5 min
  de pausar se mira la lectura (o una lectura extra en caché, con su cupo): si sigue cargando,
  reintenta una vez y avisa al momento; si tampoco obedece, avisa para pararlo a mano.
- **Home Assistant:** nuevo `HA_CAR_POWER_ENTITY` (opcional): MiEV3 publica en ese `input_number`
  la potencia de carga del coche en casa (0 si no carga), para que HA sume casa + coche y reparta
  (por ejemplo, pausar el termo mientras carga).

## 0.4.5-beta (2026-11-15)

- **Control de carga:** pausar y reanudar por el consumo de la casa ya no manda aviso: era ruido
  (por webhook, además, llegaba horas después en el resumen del día). Lo cuenta el aviso de
  «Carga terminada». Siguen avisando el tope de pausas, las órdenes que fallan y la
  reanudación por pausa máxima, ahora con texto más corto.

## 0.4.4-beta (2026-11-15)

- **Cargas:** si el control reanuda y el coche ya no vuelve a cargar (desenchufado), la carga se
  cierra al pasar el hueco; antes podía quedar abierta y unirse a la siguiente.
- **Control de carga:** tras reanudar ya no da por hecho que el coche carga; si la casa vuelve a
  subir, lo confirma con la lectura extra (con su cupo) antes de pausar.
- La lectura extra también cuenta como lectura programada (no se repite a los pocos minutos) y
  el cupo se mira antes de preguntar a Home Assistant. Código más simple.

## 0.4.3-beta (2026-11-15)

- **Control de carga probado:** en un Kia EV3 de Europa el coche obedece las órdenes de parar y
  reanudar la carga. Deja de marcarse como experimental (otros modelos, sin comprobar).
- **Control de carga, arranque vigilado:** si la casa está alta, el coche en casa por debajo de
  su límite y la última lectura tiene más de 10 min, el colector lee el coche en caché (no lo
  despierta) y pausa si ya carga. Antes, una carga empezada con el termo encendido pasaba hasta
  30 min sin vigilar, y el limitador salta a los 15–20 min. Como mucho una lectura cada 15 min y
  12 al día.

## 0.4.2-beta (2026-11-15)

- **Control de carga:** a la pausa máxima ya no reanuda si la casa sigue alta (horno, estufa):
  alarga la pausa y avisa una vez. Reanuda si la casa bajó o Home Assistant no responde.
- `LOAD_MAX_PAUSES` pasa de 4 a 8 por defecto: una carga nocturna de 6–7 h puede coincidir con
  varios picos.

## 0.4.1-beta (2026-11-15)

- **Control de carga más simple y con menos llamadas:** decide con la última lectura guardada
  (sin pedir lecturas extra al coche: menos cupo de API y menos batería de 12 V) y solo pregunta
  a Home Assistant cuando el coche carga en casa por debajo de su límite o hay una pausa en curso.
  Con la batería en su límite, sin cargar o fuera de casa: ni llamadas ni avisos.
- **Solo el cargador de casa:** hace falta la casa configurada y la carga no puede pasar de
  `LOAD_CHARGER_MAX_KW` (7,4 kW por defecto): nunca actúa en un cargador público.
- Una pausa del control ya no parte la carga en dos. Quitado `LOAD_REQ_MAX_AGE_MIN`.

## 0.4.0-beta (2026-11-15)

- **Control de carga por consumo de la casa (opcional, experimental):** con Home Assistant
  (`HA_URL`, `HA_TOKEN`, `HA_POWER_ENTITY`), pausa la carga cuando la casa consume mucho y la
  reanuda cuando baja, para que no salte el limitador. Solo actúa con el coche en casa,
  enchufado, cargando y por debajo de su límite; tope de pausas por carga con aviso; el aviso de
  «Carga terminada» resume las pausas. Umbrales en ⚙ Ajustes. Guía: `docs/control-carga.md`.
  Parar y reanudar solo se ha probado en un Kia EV3 de Europa.

## 0.3.1-beta (2026-11-14)

Condiciones de la revisión final antes de publicar.

- **Contraseñas con `$`:** el `.env` se lee sin interpolar `${...}`; antes, una contraseña con
  `$` podía cambiar sin avisar.
- **CSP:** solo admite el fichero exacto de Chart.js. La ingesta del Trydan rechaza envíos de
  más de 64 KB y números desbordados. Las cargas por página tienen un límite.
- **Colector:** un fallo en una vuelta (lectura o resumen semanal) ya no lo detiene. Sin canal de
  avisos, el resumen no se reintenta cada minuto.
- **Configuración:** `CAR_REGION`, `CAR_BRAND` y `API_PORT` ilegibles en `.env` ya no impiden
  arrancar.
- **CI:** acciones fijadas por SHA.
- **Documentación:** `SECURITY.md` con aviso privado de vulnerabilidades. El README explica los
  permisos de la instalación manual y de la copia de la BD, y el límite de intentos.

## 0.3.0-beta (2026-11-14)

- **Resumen semanal con las cifras del panel:** km, viajes, cargas, kWh/100 km, coste en luz y
  ahorro frente a tu combustible, calculados igual que los informes (módulo `stats.py`).
- **Cuentas con varios coches:** `CAR_VIN` en `.env` elige cuál se lee; sin él, el log avisa y
  lista los VIN.
- **Pruebas del panel en un navegador real** (Playwright) en cada push.

## 0.2.1-beta (2026-11-14)

- **Requisito corregido:** hace falta Python **3.12** o superior (la librería del coche no instala en 3.11; lo detectó la CI).

## 0.2.0-beta (2026-11-14)

Endurecimiento tras la auditoría de la primera beta.

- **Seguridad:**
  - Las contraseñas y tokens de ejemplo ya no dan acceso. `DASH_PASS` necesita 8 caracteres o más, sin ñ ni tildes.
  - CSP y cabeceras de seguridad; el JavaScript sale a `/app.js` y Chart.js va con SRI.
  - Fuera `/docs`; las imágenes van con contraseña; la BD se crea con permisos 0600.
- **Robustez:**
  - La ingesta del Trydan valida lo que recibe.
  - Los datos incompletos del coche ya no tumban el panel, que además pinta cada sección por separado.
  - Un `.env` mal escrito no impide arrancar.
  - Una carga ya no se guarda dos veces.
- **Base de datos:** esquema versionado (`PRAGMA user_version`) con migraciones numeradas y arranque simultáneo seguro.
- **Accesibilidad:** contraste ≥ 4,5:1 en los textos de color, foco visible, textos alternativos en gráficas y mapa, y bienvenida para usuarios nuevos.
- **Instalación:** `TZ` se lee del `.env`; dependencias con versión máxima; licencia MIT; tests en GitHub Actions.

## 0.1.0-beta (2026-11-14)

Primera beta pública: panel con el color del coche, comparación con gasóleo o gasolina, informes en PDF, guía de conexión e instalador guiado.
