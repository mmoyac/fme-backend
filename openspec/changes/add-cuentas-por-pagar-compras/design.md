# Design: add-cuentas-por-pagar-compras

## Context

- `Compra` (`database/models.py`) tiene `tipo_documento_id`, `numero_documento`,
  `fecha_compra`, `monto_total` (suma de cantidad × precio, sin manejo de IVA) y `estado`
  de recepción (`PENDIENTE` / `RECIBIDA`). No tiene `tenant_id`: el tenant se resuelve
  con `join(Local)`.
- `PUT /api/compras/{id}` solo se permite con la compra en `PENDIENTE` (spec `compras`).
- `tipos_documento_tributario` es una tabla global, con códigos `FAC`, `BOL`, `GUI`,
  `ND`, `NOTA_CREDITO_FACTURA` y `NOTA_CREDITO_BOLETA`.
- `medios_pago` es una tabla global y se reutiliza para los pagos.
- `/admin/facturas` lista pedidos de venta con factura y su estado SII. El cobro de
  ventas está en Cobranza y no se toca.
- Por ahora no hay notas de crédito de proveedor ligadas a compras. Quedan fuera de
  alcance.

## Goals / Non-Goals

**Goals:**
- Conocer en todo momento el saldo adeudado por factura y por proveedor, y lo vencido.
- Registrar abonos y corregir errores (anular pagos, corregir el total o el
  vencimiento) sin perder la trazabilidad.

**Non-Goals:**
- Integración con el SII (recepción de DTE de compra o libro de compras).
- Notas de crédito de proveedor que rebajen la deuda.
- Movimientos de caja o conciliación bancaria.
- Alertas por correo de vencimientos (posible change posterior vía n8n).

## Decisions

### D1. Estado de pago calculado, no persistido
Solo se persisten los insumos: `total_documento`, `fecha_vencimiento`, `pago_historico`
(bool) y los pagos. `estado_pago`, `monto_pagado` y `saldo` se calculan en
`services/cuentas_por_pagar.py` (`resumen_pago(compra, hoy)`), porque `VENCIDA` depende
de la fecha actual y un valor persistido quedaría desactualizado. Precedencia:
`NO_APLICA` (el documento no genera deuda) → `PAGADA_HISTORICA` (`pago_historico`) →
`PAGADA` (saldo ≤ 0) → `VENCIDA` (`hoy > fecha_vencimiento`) → `PARCIAL` (hay pagos) →
`PENDIENTE`.

*Alternativa descartada:* una columna `estado_pago` actualizada por un job diario. Es
más compleja y se desfasa.

### D2. Qué documentos generan deuda
Se usa una constante `CODIGOS_CON_DEUDA = {'FAC', 'ND'}` en el servicio. Se descarta un
flag en `tipos_documento_tributario` porque es una tabla global compartida con ventas y
la regla es solo de compras. Se puede extraer más adelante si algún tenant necesita otra
regla.

### D3. Modelo de datos
- `proveedores.plazo_pago_dias INTEGER NOT NULL DEFAULT 30`.
- `compras`:
  - `total_documento NUMERIC(12,2) NULL`.
  - `fecha_vencimiento DATE NULL`.
  - `pago_historico BOOLEAN NOT NULL DEFAULT false`.
- `pagos_compra`:
  - Datos del pago: `id`, `compra_id` (FK CASCADE), `fecha DATE`,
    `monto NUMERIC(12,2) > 0`, `medio_pago_id` (FK `medios_pago`, RESTRICT),
    `referencia`, `notas`.
  - Auditoría: `creado_por_id` (FK `users`), `created_at`.
  - Anulación: `anulado BOOL`, `anulado_at`, `anulado_por_id`.

Los montos se manejan con `Decimal` para evitar errores de redondeo en la comparación
con el saldo.

### D4. Endpoints
Todos bajo `/api/compras` con el mismo aislamiento por tenant (`join(Local)`). La ruta
`/por-pagar` se declara antes de `/{compra_id}` para evitar el choque de rutas.

| Método | Ruta | Uso |
|---|---|---|
| GET | `/por-pagar?proveedor_id=&estado=&incluir_pagadas=` | Listado y totales (`adeudado`, `vencido`, `por_vencer_7d`) |
| PATCH | `/{id}/cuenta-por-pagar` | Editar `total_documento` y `fecha_vencimiento` en cualquier estado de recepción |
| POST | `/{id}/pagos` | Registrar un pago |
| DELETE | `/{id}/pagos/{pago_id}` | Anular un pago (borrado lógico) |
| POST | `/{id}/reabrir-pago` | `pago_historico = false` |

Se crea un endpoint propio (`PATCH /cuenta-por-pagar`) porque `PUT /{id}` está
restringido a compras `PENDIENTE` y el total o el vencimiento deben poder corregirse
también en compras recibidas.

`POST /` y `PUT /{id}` aceptan opcionalmente `total_documento` y `fecha_vencimiento`, y
aplican los valores por defecto (D5). `CompraRead` agrega `total_documento`,
`fecha_vencimiento`, `estado_pago`, `monto_pagado`, `saldo`, `pagos` y
`proveedor_nombre`.

### D5. Valores por defecto y validaciones
- Si el documento genera deuda y no se informa `total_documento`, se usa `monto_total`.
- Si no se informa `fecha_vencimiento`, se usa la fecha de `fecha_compra` más
  `proveedor.plazo_pago_dias`.
- Al registrar un pago, `monto` debe ser mayor que 0 y no superar el saldo. Si no, la
  API responde 400 con el saldo actual. Registrar un pago en una compra `NO_APLICA` o
  `PAGADA_HISTORICA` responde 400 (primero hay que reabrirla).
- `PATCH` con `total_documento` menor que lo pagado responde 400.
- Cambiar el tipo de documento (vía `PUT`, solo en `PENDIENTE`) a uno sin deuda cuando
  la compra tiene pagos vigentes responde 400.
- Una compra con pagos (vigentes o anulados) no se puede eliminar, ni siquiera con
  `force`, para preservar la trazabilidad.

### D6. Backfill en la migración
Se aplica a todas las compras existentes:
- `total_documento = monto_total`.
- Si el tipo de documento es `FAC` o `ND`: `fecha_vencimiento = fecha_compra::date` y
  `pago_historico = true`.
- El resto queda con `fecha_vencimiento` en NULL.

El `downgrade` elimina `pagos_compra` y las columnas nuevas.

### D7. Backoffice
- **`/admin/facturas`**: pestañas **Ventas** y **Compras por pagar**, con
  `?tab=compras` para enlazar directo. La pestaña Ventas es el contenido actual, que se
  mueve sin cambios a un componente propio. La pestaña Compras por pagar
  (`components/facturas/ComprasPorPagar.tsx`) muestra:
  - Tarjetas con lo adeudado, lo vencido y lo que vence en 7 días.
  - Filtros por proveedor y estado, y la opción "incluir pagadas".
  - Una `DataList` con proveedor, documento, fecha, vencimiento (en rojo si está
    vencida), total, pagado, saldo y estado.
  - Una acción "Registrar pago" (modal) y un enlace al detalle de la compra.
- **Compra nueva / editar**: con documento Factura o ND aparecen los campos "Total
  factura (con IVA)", que propone `round(monto_total × 1,19)` mientras el usuario no lo
  edite, y "Vence", que propone la fecha más el plazo del proveedor.
- **Detalle de compra**: bloque "Pago" con estado, total, pagado y saldo; la lista de
  pagos (con los anulados tachados); los botones "Registrar pago" y "Anular" por pago; y
  "Reabrir" si la compra es histórica. También permite editar el total y el vencimiento
  (PATCH).
- **Mantenedor de proveedores**: campo "Plazo de pago (días)".
- El modal de pago se comparte entre la pestaña Compras por pagar y el detalle
  (`components/compras/RegistrarPagoModal.tsx`).

## Risks / Trade-offs

- [El 19 % propuesto no calza con facturas exentas o con impuestos adicionales] → Es
  solo una sugerencia editable, y el campo indica que debe coincidir con el documento.
- [Calcular el estado en Python al listar es más lento con muchas compras] → El volumen
  de compras por tenant es bajo (decenas o cientos). El listado filtra en SQL por tenant
  y tipo de documento y precarga los pagos con `selectinload`, para no caer en N+1.
- [Marcar las facturas históricas como pagadas puede ocultar deudas reales] → La acción
  "Reabrir" lo permite corregir. Las históricas se pueden ver con el filtro de estado
  `PAGADA_HISTORICA`.

## Migration Plan

1. Migración Alembic (columnas, tabla y backfill de D6), corrida en el contenedor
   `fme-backend`. En producción se aplica sola en el deploy (entrypoint).
2. Deploy del backend y luego del backoffice. La API nueva es aditiva, así que el
   backoffice anterior sigue funcionando.
3. Rollback: revertir los deploys y `alembic downgrade -1`. Se pierden los pagos
   registrados, por lo que hay que exportarlos antes si ya se usaron.
