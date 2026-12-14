# 0002 · Los comandos de Telegram corren en un hilo del colector

- **Estado:** aceptada (0.5.0-beta).
- **Fecha:** 2026-12-14.

## Contexto

Los comandos (`/estado`, `/cargas`…) necesitan leer de Telegram con `getUpdates` en bucle. Un
proceso de pm2 aparte añadiría otra entrada en `ecosystem.config.js` y otra cosa que vigilar.

## Decisión

`bot.run()` corre en un hilo *daemon* del colector. Solo lee la base de datos y nunca habla con
el coche. Se activa o se para cuando cambian los ajustes (el colector los recarga cada minuto),
y guarda el `offset` de `getUpdates` por bot.

## Consecuencias

- Hay tres escritores en SQLite (colector, hilo y API): por eso la base va en modo WAL.
- Si un día el bot tiene que mandar órdenes, las encola (ADR 0001) y no toca la librería.
- Un bot de Telegram solo admite un lector: si otro programa usa el mismo, hay que desactivar los
  comandos (`TELEGRAM_COMMANDS=0`).
