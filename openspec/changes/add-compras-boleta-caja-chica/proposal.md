# Proposal

## Why

No todo lo que entra al inventario se compra con orden de compra: cuando falta algo con
urgencia, alguien va al supermercado, paga con la caja chica del local y trae una boleta.
Hoy FME no puede registrar esa compra: desde `add-ordenes-de-compra` (D5) una compra
directa con productos de inventario se rechaza, y aunque se permitiera, el sistema trata
todos los precios de compra como **netos**, mientras que la boleta trae precios con IVA
incluido. Tampoco existe la caja chica: no hay dónde ver cuánto queda en el fondo ni qué
se gastó para rendirlo y reponerlo.

## What Changes

- **Compra con boleta pagada con caja chica**: un registro nuevo, en un solo paso, que
  crea la compra ya **RECIBIDA** (suma al stock al instante) y descuenta el monto de la
  caja chica del local. Se permite con productos de inventario sin orden de compra: es
  la excepción explícita a la regla D5, acotada a boletas pagadas con caja chica.
- **Precios con IVA incluido**: en estas compras el usuario digita el precio tal como
  aparece en la boleta. Ese monto **con IVA es el costo** del producto (el IVA de una
  boleta no da crédito fiscal), y así entra al costo promedio ponderado. La compra queda
  marcada como "precios con IVA" para mostrarla y exportarla correctamente.
- La compra con boleta **no actualiza el `precio_compra`** de referencia del producto (el
  precio neto del proveedor habitual, que usan las OC y el costeo de recetas): solo
  afecta el costo promedio.
- **Caja chica por local**: el admin crea la caja chica de un local, registra **cargas**
  (fondo inicial y reposiciones) y **ajustes**; cada compra con boleta la descuenta. El
  sistema muestra el **saldo** y permite que quede negativo (la plata ya se gastó),
  mostrando una alerta.
- **Rendición**: listado de movimientos de la caja chica por período (saldo inicial,
  cargas, compras con su boleta y detalle, saldo final) en pantalla y en Excel, para
  rendir el gasto y reponer el fondo.
- Una compra con boleta **no genera cuenta por pagar** (ya está pagada) y no se puede
  eliminar; se corrige editándola, y el movimiento de caja chica sigue el nuevo total.

## Capabilities

### New Capabilities

- `caja-chica`: fondo de caja chica por local: creación, cargas/reposiciones, ajustes,
  saldo calculado, descuento por compras con boleta y rendición por período (pantalla y
  Excel).

### Modified Capabilities

- `compras`: nueva requisito "Compra con boleta pagada con caja chica" (precios con IVA
  como costo, ingreso inmediato a stock, sin cuenta por pagar, sin actualizar
  `precio_compra`, no eliminable); se modifica "Productos que afectan inventario solo
  ingresan por orden de compra" para declarar la excepción. Ese requisito lo agrega
  `add-ordenes-de-compra`, que debe archivarse antes que este change.

## Impact

- **Backend (`fme-backend`)**: modelos y migración nuevos (`cajas_chicas`,
  `movimientos_caja_chica`, columna `compras.precios_con_iva`); router nuevo
  `cajas_chicas` bajo el módulo `compras`; endpoint `POST /api/compras/boleta`;
  `ingreso_compra.ingresar_compra` acepta no actualizar `precio_compra`; `update_compra`
  y `delete_compra` consideran el movimiento de caja chica; el Excel de compras distingue
  precios con IVA.
- **Backoffice (`fme-backoffice`)**: pantalla "Compra con boleta (caja chica)" en
  Compras; pantalla "Caja chica" (saldo, cargas, ajustes, rendición y Excel); el detalle
  y el listado de compras rotulan "precios con IVA" en estas compras.
- **Costeo**: el costo promedio de un producto comprado con boleta sube el 19% respecto
  de una compra con factura al mismo precio neto; es el comportamiento buscado. La
  valorización de inventario sigue llamándose "neta" porque el IVA de boleta no es
  recuperable; se aclara en su nota.
- **Datos**: sin cambios sobre compras existentes (`precios_con_iva = false`).
- **Capacitación**: no hay lecciones de Compras todavía; se agrega
  `capacitacion/compras/01-compra-con-boleta-y-caja-chica.html`. Se ajusta la nota de
  costos en `capacitacion/inventario/07-valorizacion.html`.
- **Dependencia**: archivar `add-ordenes-de-compra` antes que este change (el delta de
  `compras` modifica un requisito que ese change agrega).
