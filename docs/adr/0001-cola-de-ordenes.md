# 0001 · Las órdenes al coche pasan por una cola que ejecuta el colector

- **Estado:** aceptada, pendiente de implementar con los comandos remotos.
- **Fecha:** 2026-12-14 (auditoría de arquitectura, hallazgo A1).

## Contexto

Se quiere poder climatizar o iniciar/parar la carga desde el panel o desde Telegram. Hoy:

- El único login de la nube del coche vive en el colector (`collectors/kia.py`, `_manager()`).
  Cada login cuenta para el cupo de la cuenta y un exceso puede bloquearla.
- La API es otro proceso: si mandara órdenes, haría un segundo login.
- El bot corre en un hilo del colector: compartiría el `VehicleManager` con el bucle principal
  sin cerrojo. No está verificado que la librería sea segura entre hilos.
- El control de carga (`control.py`) ya manda órdenes, con un contador de fallos común a todas.

## Decisión

1. Tabla `commands` (migración nueva): `id`, `kind` (lista blanca: `climate_on`, `climate_off`,
   `charge_start`, `charge_stop`), `params` (JSON), `requested_at`, `requested_by` (`panel` o
   `telegram`), `expires_at`, `status` (`pending`, `running`, `done`, `failed`, `expired`),
   `result`.
2. La API y el bot **solo encolan**. Nunca hablan con la nube del coche.
3. El colector es el **único** que ejecuta, en su bucle, de una en una. Para no esperar al
   minuto, el bucle duerme con `threading.Event.wait(60)` y quien encola hace `set()` (el bot
   está en el mismo proceso; la API, por la tabla en la vuelta siguiente).
4. Límites: caducidad corta (p. ej. 5 min: una orden vieja no se ejecuta), cupo diario de órdenes
   y contador de fallos **por tipo** de orden.
5. Autorización: desde el panel, PIN de la app del coche además de la contraseña; desde
   Telegram, solo el chat privado del dueño. Abrir o cerrar el coche, solo por Telegram.
6. El control de carga pasa a encolar también, para tener un solo camino.

## Consecuencias

- Un solo login y un solo hilo tocando la librería.
- Una orden tarda como mucho una vuelta del colector si viene de la API.
- Queda un registro de quién pidió qué y qué contestó el coche.
- Antes de exponerlo: rotar `DASH_PASS` y probar cada orden en el coche (hoy solo están
  verificadas en la librería para CCS2).
