# Design

## Context

Ver proposal.md (Why). Estado actual relevante:

- La deuda de una compra sale de `cuentas_por_pagar.total_deuda(compra)` (= `total_documento`
  o `monto_total`) y `resumen_pago()` calcula saldo y estado. La usan el listado de cuentas por
  pagar, su Excel y el registro de pagos.
- La conciliación de compras con OC usa `ordenes_compra.total_esperado()` (lo aceptado × 1,19,
  redondeo mitad al par) y `diferencia_oc()` (= `total_documento − total_esperado`).
  `registrar_factura_compra` concilia sola si la diferencia es 0.
- Al confirmar una recepción, `confirmar_recepcion()` crea la compra solo con lo aceptado y
  fija un `total_documento` provisorio = `total_esperado`; el admin lo reemplaza después con
  la factura real.
- `NotaCredito` / `Devolucion` ya existen pero son de **ventas a clientes** (ligadas a
  `Pedido`). No se reutilizan.
- `ingreso_compra.ingresar_compra()` es la única vía de ingreso de compras al stock; en este
  change (ya en local) registra el movimiento `COMPRA`.
- `MovimientoInventario.tipo_movimiento` es texto libre; el historial del backoffice mapea
  etiquetas por tipo.

## Goals / Non-Goals

**Goals:**
- Un único lugar que calcule la deuda neta de NC, para que pagos, listados y Excel cuadren.
- Que la compra (y su factura) nunca se reescriba para reflejar una NC o una devolución.
- Cada salida/entrada de stock por devolución queda en el historial con referencia.

**Non-Goals:**
- Aplicar saldo a favor a otras facturas del proveedor, ni pagos negativos/reembolsos.
- Integración con SII o lectura de DTE: la NC se digita.
- Devolución parcial "en tránsito" (la salida de stock es inmediata al registrar).

## Decisions

### D1. Tabla propia `notas_credito_proveedor`, no reutilizar `notas_credito`
Campos: `tenant_id`, `compra_id` (factura corregida), `proveedor_id`, `devolucion_id` (nullable),
`recepcion_oc_id` (nullable), `origen` (`RECHAZO_RECEPCION|DEVOLUCION|OTRO`), `estado`
(`PENDIENTE|REGISTRADA|DESCARTADA`), `monto_esperado`, `monto_total` (real, IVA incl., nullable
mientras pendiente), `numero_documento`, `fecha_emision`, `motivo`, `motivo_descarte`, y
auditoría (`creado_por_id`, `registrada_por_id`/`_at`, `descartada_por_id`/`_at`).
Índice único parcial `(tenant_id, proveedor_id, numero_documento) WHERE estado='REGISTRADA'`.
*Alternativa*: extender `notas_credito` (clientes) con `compra_id` nullable → mezcla dos
dominios con reglas distintas (esa tabla nace de pedidos cancelados y mapea tipos de documento
de venta). Se descarta.

### D2. Deuda neta calculada, `total_documento` intacto
`total_deuda(compra) = total_documento (o monto_total) − Σ monto_total de NC REGISTRADA`, y
`resumen_pago` expone además `total_factura`, `total_nc` y `saldo_a_favor = max(pagado − deuda, 0)`.
Validaciones: al fijar `total_documento` (corregir factura) no puede quedar menor que
`Σ NC registradas`; la regla existente "total ≥ pagado" pasa a comparar la deuda neta.
Las NC se cargan con `selectinload` en los listados para no reintroducir N+1
(ver incidente/medición de rendimiento).
*Alternativa*: restar la NC de `total_documento` al registrarla → es lo que se hace a mano
hoy y pierde el total de la factura. Se descarta.

### D3. Conciliación: `diferencia_oc = total_documento − Σ NC REGISTRADA − total_esperado`
`total_esperado = con_iva(monto_total) − Σ con_iva(neto de cada devolución no anulada)` (mismo
redondeo que la NC esperada de cada devolución, para cuadrar al peso): lo devuelto después de recibir se
descuenta del esperado; si no, una devolución con su NC registrada dejaría la compra "con
diferencia" para siempre (detectado al verificar). Mientras la NC de la devolución está
pendiente, la diferencia es positiva (la factura cobra lo devuelto), que es lo correcto.
Al registrar o anular una NC se reevalúa: si la diferencia queda en 0 y la compra no estaba
conciliada, se concilia sola con la observación "Cuadra con la OC y NC n.º X". Si estaba
conciliada a mano (con observación del admin), no se toca.

### D4. NC pendiente al confirmar la recepción con rechazos
En `confirmar_recepcion()`, si hay `cantidad_rechazada > 0` en líneas de la OC y se creó
compra, se crea una NC `PENDIENTE` (origen `RECHAZO_RECEPCION`, `recepcion_oc_id`) con
`monto_esperado = round(Σ rechazada × precio OC × 1,19)` usando el mismo helper de redondeo
que `total_esperado` (se extrae `con_iva(neto)`). Productos fuera de OC rechazados no generan
NC (no hay precio pactado). Si todo se rechazó no hay compra y no se crea NC: la factura,
si llega, se registra como compra aparte (sin cambios en este change).
La NC se crea aunque el documento de la recepción sea guía: la factura llega después y la NC
se valida contra el tipo de documento recién al **registrarla** (no al crearla pendiente).

### D5. Devolución: tablas `devoluciones_proveedor` y `devoluciones_proveedor_detalle`
Cabecera: `tenant_id`, `compra_id`, `local_id`, `motivo`, `estado` (`REGISTRADA|ANULADA`),
`motivo_anulacion`, auditoría. Detalle: `producto_id`, `detalle_compra_id`, `cantidad`
(unidad de compra), `precio_unitario` (copiado de la línea), `cantidad_inventario` (× factor).
En una sola transacción: valida (compra `RECIBIDA`, no caja chica, productos de la compra,
acumulado ≤ comprado, stock suficiente con `SELECT … FOR UPDATE` sobre `inventario`), descuenta
stock, crea movimientos `DEVOLUCION_PROVEEDOR` (`local_origen_id` = local, `referencia_id` =
id de la devolución) y la NC pendiente si el documento genera deuda.
Anular: movimiento inverso `ANULACION_DEVOLUCION_PROVEEDOR` (entrada al local) y NC → `DESCARTADA`.
*Alternativa*: reutilizar la "corrección de compra recibida" (40 → 35) → cambia la compra y
deja de coincidir con la factura; sigue existiendo solo para errores de digitación.

### D6. Costo promedio en la devolución
La salida no recalcula el costo promedio (igual que cualquier salida). Precio de la NC esperada
= precio neto de la línea de compra, no el costo promedio.

### D7. API
- `GET /api/compras/notas-credito?estado&proveedor_id&desde&hasta`
- `POST /api/compras/{compra_id}/notas-credito` (manual, queda `REGISTRADA`)
- `POST /api/compras/notas-credito/{id}/registrar` (completar pendiente)
- `POST /api/compras/notas-credito/{id}/descartar` (pendiente o anular registrada, con motivo)
- `POST /api/compras/{compra_id}/devoluciones`, `POST /api/compras/devoluciones/{id}/anular`
- `GET /api/compras/{id}` incluye `notas_credito`, `devoluciones` y por línea `cantidad_devuelta`.
- `GET /api/compras/por-pagar` agrega `total_factura`, `total_nc`, `nc_pendientes`,
  `saldo_a_favor` y filtro `con_nc_pendiente`.
Todo con `verificar_rol(ROLES_ADMIN)` y filtro por tenant. Endpoints `def` síncronos
(regla del incidente del event loop).

### D8. Relleno de movimientos `COMPRA` históricos
Script `scripts/rellenar_movimientos_compra.py` idempotente: por cada compra `RECIBIDA` sin
movimiento `COMPRA` con `referencia_id = compra.id`, crea uno por detalle con
`fecha_movimiento = fecha de la compra`, usuario "sistema" y nota "(relleno histórico)".
Modo `--dry-run` por defecto; `--aplicar` para escribir. No toca el stock.

## Risks / Trade-offs

- [Compras corregidas a mano antes (40 → 35, total de factura pisado)] → quedan como están; el
  script de relleno usa la cantidad actual del detalle, por lo que el kardex reflejará 35. Se
  documenta en la capacitación.
- [`referencia_id` de `COMPRA` y `DEVOLUCION_PROVEEDOR` apuntan a tablas distintas] → el tipo
  de movimiento desambigua; el historial enlaza según tipo.
- [Saldo a favor sin aplicación] → se muestra para que el admin lo gestione fuera del sistema;
  aplicarlo a otras facturas queda para un change posterior.
- [NC pendiente creada sobre recepción con guía y la factura nunca llega] → visible en el
  filtro "con NC pendiente"; el admin la descarta con motivo.
- [Rendimiento de cuentas por pagar] → cargar NC con `selectinload`; medir el listado antes y
  después.

## Migration Plan

1. Migración Alembic (sobre la head vigente): crea las tres tablas e índices. Sin cambios en
   tablas existentes. Se aplica sola en el entrypoint del contenedor.
2. Deploy backend + backoffice juntos (push a main), previa prueba local y OK del usuario.
3. Ejecutar `rellenar_movimientos_compra.py --dry-run` y luego `--aplicar` en local y en prod.
4. Rollback: revertir el commit y `alembic downgrade -1`; las NC registradas se pierden, pero
   `total_documento` nunca se modificó, así que la deuda vuelve al total de la factura.

## Open Questions

- Texto exacto y ubicación del aviso de "saldo a favor" en cuentas por pagar (no cambia la API).
