# 0003 · Una carga cuenta en el día local en que termina

- **Estado:** aceptada (0.5.0-beta).
- **Fecha:** 2026-12-14.

## Contexto

Las cargas nocturnas cruzan la medianoche. El histórico las sumaba al día en que terminaban y el
panel las repartía entre los dos días, así que la misma carga contaba distinto según dónde se
mirara.

## Decisión

Una carga cuenta (número, kWh y €) en el **día local** (zona `TZ`) de su `end_ts`.
`stats.charge_day()` lo calcula en el servidor y `/api/sessions` lo devuelve como `day`. El panel
puede dibujarla en los dos días, pero solo la suma en ese.

## Consecuencias

- Histórico, informes, ficha de viaje y panel dan las mismas cifras.
- El navegador no decide el día: si está en otra zona horaria, el panel cuenta la carga en su
  último tramo.
