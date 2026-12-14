# Decisiones de diseño (ADR)

Una decisión por fichero: contexto, decisión y consecuencias. Una decisión no se edita: si cambia,
se escribe otra que la sustituye.

| # | Decisión | Estado |
|---|---|---|
| [0001](0001-cola-de-ordenes.md) | Las órdenes al coche pasan por una cola que ejecuta el colector | Aceptada (antes de los comandos remotos) |
| [0002](0002-bot-hilo-del-colector.md) | Los comandos de Telegram corren en un hilo del colector | Aceptada (0.5) |
| [0003](0003-dia-de-una-carga.md) | Una carga cuenta en el día local en que termina | Aceptada (0.5) |
