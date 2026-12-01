# Proposal: add-cuentas-por-pagar-compras

## Why

Cuando se compra con factura, la empresa le queda debiendo al proveedor, pero el sistema
no lo registra. Una compra solo tiene estado de recepción (PENDIENTE / RECIBIDA), sin
monto adeudado, vencimiento ni pagos. Hoy no se puede saber qué facturas de compra
están pendientes de pago ni cuáles están vencidas. La pantalla `/admin/facturas` controla
solo las facturas de **venta**, y su cobro se lleva en Cobranza.

## What Changes

- **Proveedor**: nuevo campo `plazo_pago_dias` (por defecto 30).
- **Compra**:
  - `total_documento`: total de la factura, con IVA. El backoffice propone neto + 19 %
    y el usuario lo puede corregir para que calce con el documento.
  - `fecha_vencimiento`: por defecto la fecha del documento (`fecha_compra`) más el
    plazo del proveedor. Es editable.
- **Pagos de compra**: nueva entidad `pagos_compra` (fecha, monto, medio de pago,
  referencia y notas). Admite abonos parciales, y se puede anular un pago mal ingresado.
- **Estado de pago** de la compra, calculado y no editable a mano:
  - `PENDIENTE`, `PARCIAL` o `PAGADA` según lo abonado frente a `total_documento`.
  - `VENCIDA` si pasó `fecha_vencimiento` y falta pagar.
  - `PAGADA_HISTORICA` para las compras anteriores a este change.
  - `NO_APLICA` para documentos que no generan deuda.
- **Qué genera deuda**: solo los documentos **Factura** (`FAC`) y **Nota de débito**
  (`ND`). La boleta se considera pagada al contado y la guía no genera deuda.
- **Migración**: las facturas de compra existentes quedan como `PAGADA_HISTORICA`. Si
  alguna en realidad está impaga, se puede **reabrir** para registrar sus pagos.
- **API**:
  - `GET /api/compras/por-pagar`: listado filtrable con totales (adeudado, vencido y
    por vencer en 7 días).
  - `POST /api/compras/{id}/pagos`, `DELETE /api/compras/{id}/pagos/{pago_id}` (anular
    un pago), `POST /api/compras/{id}/reabrir-pago` y
    `PATCH /api/compras/{id}/cuenta-por-pagar` (corregir el total o el vencimiento,
    también en compras ya recibidas).
  - `CompraRead` incluye `total_documento`, `fecha_vencimiento`, `estado_pago`,
    `monto_pagado`, `saldo` y `pagos`.
  - Una compra con pagos registrados no se puede eliminar, ni siquiera con `force`.
- **Backoffice**:
  - `/admin/facturas` pasa a tener las pestañas **Ventas** (lo actual, sin cambios) y
    **Compras por pagar** (nuevo listado).
  - El detalle de la compra muestra el estado de pago, los pagos y el botón "Registrar
    pago".
  - Los formularios de compra incluyen total factura y vencimiento.
  - El mantenedor de proveedores incluye el plazo de pago.
- Los pagos a proveedores **no** generan movimientos de caja.

## Capabilities

### New Capabilities
- `cuentas-por-pagar`: deuda con proveedores por facturas de compra (monto, vencimiento,
  pagos, estado de pago y listado de pendientes).

### Modified Capabilities
- `compras`:
  - **Gestión de proveedores**: agrega el plazo de pago.
  - **Eliminar compra**: bloquea la eliminación de compras con pagos registrados.

## Impact

- **fme-backend**:
  - `database/models.py`: `Proveedor`, `Compra` y el nuevo `PagoCompra`.
  - Migración Alembic, con el backfill de las compras históricas.
  - `schemas/compras.py`, `routers/compras.py` y un nuevo `services/cuentas_por_pagar.py`.
- **fme-backoffice**:
  - `app/admin/facturas/page.tsx`: pestañas.
  - Nuevo componente de listado de compras por pagar.
  - `app/admin/compras/nuevo`, `[id]` y `[id]/detalle`.
  - Mantenedor de proveedores y `lib/api` de compras.
- **Sin cambios**: facturas de venta, Cobranza y caja.
- **Capacitación**: no hay lecciones de Compras ni de Facturas en `capacitacion/`; no
  aplica.
