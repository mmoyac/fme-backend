# Proposal

## Why

Cuando una mercadería facturada viene mala, el proveedor debe emitir una **nota de crédito**
(NC) por lo que no se queda el local, y hoy el sistema no tiene dónde registrarla. Pasa en dos
momentos:

1. **Al recibir**: la vendedora rechaza en la recepción de la OC (ej. 5 de 40 kg de queso),
   pero el proveedor facturó los 40. La compra queda "con diferencia" y la NC solo puede
   anotarse como texto en la conciliación.
2. **Después de recibir**: la mercadería ya entró al stock y se descubre el problema. No hay
   flujo de devolución: el admin corrige la cantidad de la compra (40 → 35), lo que deja un
   movimiento "Ajuste" genérico, hace que la compra ya no coincida con la factura y pisa el
   total de la factura para bajar la deuda.

En ambos casos se pierde el total original de la factura, no queda registro del número ni del
monto de la NC y no hay forma de saber qué NC se están esperando del proveedor. Además, el
ingreso de compras al stock no dejaba movimiento en el historial de inventario, por lo que
las entradas por compra no aparecían en el kardex.

## What Changes

- **Nota de crédito de proveedor** como documento propio, ligado a la factura (compra) que
  corrige: número, fecha de emisión, monto total (IVA incluido), motivo y origen
  (rechazo en recepción, devolución, otro). Estados `PENDIENTE → REGISTRADA`, o `DESCARTADA`
  con motivo.
- **NC pendiente automática**: al confirmar una recepción de OC con unidades rechazadas, y al
  registrar una devolución a proveedor, el sistema crea una NC `PENDIENTE` con el monto
  esperado (cantidad × precio neto × 1,19). El admin la completa con los datos reales cuando
  llega el documento, o la descarta (ej. el proveedor facturó solo lo aceptado).
- **La NC registrada descuenta la deuda**: la deuda de la compra pasa a ser
  `total de la factura − Σ NC registradas`. El total de la factura **ya no se modifica** para
  reflejar una NC. La conciliación contra la OC considera las NC registradas.
- **Devolución a proveedor** de mercadería ya recibida: el admin elige la compra, los
  productos y las cantidades (en unidad de compra) y un motivo. El stock del local baja
  (convertido con el factor) con un movimiento de inventario `DEVOLUCION_PROVEEDOR`, y las
  cantidades de la compra quedan intactas (siguen coincidiendo con la factura).
- **Movimiento de inventario por compra**: todo ingreso de una compra al stock deja un
  movimiento `COMPRA` en el historial (ya implementado en local; se formaliza aquí). Incluye
  un script para generar los movimientos de las compras recibidas antes de este cambio.
- **Backoffice**: en el detalle de la compra, sección "Notas de crédito" y botón "Devolver al
  proveedor"; en cuentas por pagar, columna de NC y filtro "con NC pendiente"; en el historial
  de inventario, las etiquetas "Compra" y "Devolución a proveedor".

Fuera de alcance: emitir documentos tributarios (la NC la emite el proveedor; aquí solo se
registra), aplicar un saldo a favor a otras facturas del mismo proveedor, y devoluciones de
compras con boleta pagadas con caja chica.

## Capabilities

### New Capabilities
- `notas-credito-proveedor`: registro de las NC que emiten los proveedores sobre una factura de
  compra, NC pendientes generadas por rechazos y devoluciones, y su efecto en la deuda y la
  conciliación.
- `devolucion-proveedor`: devolución al proveedor de mercadería de una compra ya recibida, con
  su salida de stock y su NC pendiente.

### Modified Capabilities
- `compras`: se agrega el requisito "Movimiento de inventario por ingreso de compra": todo
  ingreso de una compra al stock deja un movimiento `COMPRA` por producto.

Depende de los changes `add-cuentas-por-pagar-compras` y `add-ordenes-de-compra` (en
producción, aún sin archivar): extiende sus capacidades `cuentas-por-pagar` y
`recepcion-mercaderia`. Los requisitos nuevos se escriben en las capacidades nuevas para no
depender del orden de archivo.

## Impact

- **fme-backend**: modelos y migración nuevos (`notas_credito_proveedor`,
  `devoluciones_proveedor`, `devoluciones_proveedor_detalle`); `services/cuentas_por_pagar.py`
  (deuda neta de NC); `services/ordenes_compra.py` (NC pendiente al confirmar con rechazo;
  `total_esperado` y conciliación con NC); `services/ingreso_compra.py` (movimiento `COMPRA`);
  router nuevo de NC y devoluciones; exportación Excel de cuentas por pagar; script de
  relleno de movimientos históricos.
- **fme-backoffice**: detalle de compra (`app/admin/compras/[id]/detalle`), cuentas por pagar,
  `lib/api` (compras), `HistorialTab` de inventario.
- **Datos existentes**: compras ya corregidas a mano por una devolución no se migran; las NC
  antiguas anotadas como texto en la conciliación quedan como estaban.
- **Capacitación**: lección nueva `capacitacion/compras/02-devolucion-y-nota-credito.html`
  (agregar al `manifest.json` de compras); revisar las lecciones de inventario que describen
  los tipos de movimiento del historial.
