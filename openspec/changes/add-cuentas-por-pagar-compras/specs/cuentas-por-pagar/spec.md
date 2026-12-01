# Spec Delta: cuentas-por-pagar

## Purpose

Registrar y controlar la deuda con proveedores originada por facturas de compra (monto
del documento, vencimiento, pagos y estado de pago), para saber qué facturas están por
pagar y cuáles están vencidas.

## ADDED Requirements

### Requirement: Documentos que generan deuda
Una compra SHALL generar una cuenta por pagar solo si su tipo de documento es Factura
(`FAC`) o Nota de débito (`ND`). Las compras con otro tipo de documento SHALL tener
estado de pago `NO_APLICA` y no SHALL aparecer en el listado de compras por pagar.

#### Scenario: Compra con factura
- **WHEN** se registra una compra con tipo de documento Factura
- **THEN** la compra queda con estado de pago `PENDIENTE` y saldo igual a su total de factura

#### Scenario: Compra con boleta
- **WHEN** se registra una compra con tipo de documento Boleta
- **THEN** la compra queda con estado de pago `NO_APLICA` y no aparece entre las compras por pagar

#### Scenario: Cambio de tipo de documento
- **WHEN** una compra pendiente sin pagos cambia de Boleta a Factura
- **THEN** pasa a generar deuda con estado `PENDIENTE`

### Requirement: Total de la factura y vencimiento
Toda compra que genera deuda SHALL tener un `total_documento` mayor que 0 (el total de la
factura, IVA incluido) y una `fecha_vencimiento`. Si no se informa `total_documento`, el
sistema SHALL usar el monto de la compra. Si no se informa `fecha_vencimiento`, el sistema
SHALL calcularla como la fecha de la compra más el plazo de pago del proveedor. Ambos
valores SHALL poder editarse mientras la compra exista.

#### Scenario: Vencimiento por defecto
- **WHEN** se registra una factura del 2026-12-01 de un proveedor con plazo de 30 días, sin informar vencimiento
- **THEN** la fecha de vencimiento es 2026-12-31

#### Scenario: Total de factura informado
- **WHEN** se registra una factura cuyo detalle suma $100.000 y se informa `total_documento` $119.000
- **THEN** la deuda con el proveedor es $119.000

#### Scenario: Total de factura no informado
- **WHEN** se registra una factura sin `total_documento` cuyo detalle suma $50.000
- **THEN** el `total_documento` es $50.000

### Requirement: Registrar pagos a proveedor
El sistema SHALL permitir registrar uno o más pagos a una compra que genera deuda, con
fecha, monto mayor que 0, medio de pago y, opcionalmente, referencia y notas. La suma de
los pagos vigentes no SHALL superar el `total_documento`. Los pagos no SHALL generar
movimientos de caja.

#### Scenario: Abono parcial
- **WHEN** a una factura de $119.000 se le registra un pago de $50.000 por transferencia
- **THEN** la compra queda con estado `PARCIAL`, monto pagado $50.000 y saldo $69.000

#### Scenario: Pago total
- **WHEN** se registra un segundo pago de $69.000 a esa factura
- **THEN** la compra queda con estado `PAGADA` y saldo $0

#### Scenario: Pago mayor al saldo
- **WHEN** se intenta registrar un pago mayor que el saldo pendiente
- **THEN** la API responde 400 indicando el saldo y no registra el pago

#### Scenario: Pago a compra sin deuda
- **WHEN** se intenta registrar un pago a una compra con boleta
- **THEN** la API responde 400 y no registra el pago

#### Scenario: Pago no afecta caja
- **WHEN** se registra un pago en efectivo a un proveedor
- **THEN** no se crea ninguna operación en los turnos de caja

### Requirement: Anular un pago
El sistema SHALL permitir anular un pago registrado por error. Un pago anulado no SHALL
contar para el monto pagado, y SHALL conservarse con la marca de anulado, la fecha de
anulación y el usuario que lo anuló.

#### Scenario: Anular pago
- **WHEN** se anula el pago de $69.000 de una factura que estaba `PAGADA`
- **THEN** la factura vuelve a `PARCIAL` con saldo $69.000 y el pago aparece como anulado en su historial

### Requirement: Estado de pago calculado
El estado de pago de una compra que genera deuda SHALL calcularse a partir de sus pagos
vigentes, su total y su vencimiento:
- `PAGADA` si el saldo es 0.
- `VENCIDA` si queda saldo y la fecha de vencimiento ya pasó.
- `PARCIAL` si hay pagos y queda saldo.
- `PENDIENTE` si no hay pagos.

El estado no SHALL poder editarse directamente.

#### Scenario: Factura vencida
- **WHEN** hoy es 2027-01-05 y una factura con vencimiento 2026-12-31 tiene saldo
- **THEN** su estado de pago es `VENCIDA`

#### Scenario: Cambio de total recalcula
- **WHEN** a una factura `PAGADA` por $100.000 se le corrige el `total_documento` a $119.000
- **THEN** su estado pasa a `PARCIAL` con saldo $19.000

#### Scenario: Total menor que lo pagado
- **WHEN** se intenta fijar un `total_documento` menor que la suma de pagos vigentes
- **THEN** la API responde 400 y no modifica la compra

### Requirement: Compras históricas
Las compras con documentos que generan deuda registradas antes de este cambio SHALL quedar
con estado `PAGADA_HISTORICA`, saldo 0 y sin pagos, y no SHALL aparecer como pendientes.
El sistema SHALL permitir **reabrir** una compra `PAGADA_HISTORICA` para que vuelva a
calcular su estado con sus pagos (inicialmente ninguno).

#### Scenario: Migración
- **WHEN** se aplica el cambio con facturas de compra existentes
- **THEN** quedan como `PAGADA_HISTORICA` y el listado de compras por pagar no las muestra

#### Scenario: Reabrir una factura histórica impaga
- **WHEN** se reabre una factura `PAGADA_HISTORICA` de $80.000 con vencimiento pasado
- **THEN** queda `VENCIDA` con saldo $80.000 y se le pueden registrar pagos

### Requirement: Listado de compras por pagar
El sistema SHALL listar, para el tenant del usuario, las compras que generan deuda con
saldo pendiente, ordenadas por fecha de vencimiento ascendente. Cada fila SHALL mostrar
proveedor, documento, fechas, total, pagado, saldo y estado. El listado SHALL poder
filtrarse por proveedor y por estado (incluidas las pagadas, a pedido), y SHALL entregar
totales del saldo adeudado, del saldo vencido y del saldo que vence en los próximos 7
días.

#### Scenario: Ver pendientes
- **WHEN** el usuario abre la pestaña "Compras por pagar" en Facturas
- **THEN** ve las facturas de compra con saldo, la más próxima a vencer primero, y los totales adeudado, vencido y por vencer en 7 días

#### Scenario: Filtrar por proveedor
- **WHEN** filtra por el proveedor "Lácteos Sur"
- **THEN** ve solo las facturas por pagar de ese proveedor y los totales se recalculan

#### Scenario: Aislamiento por tenant
- **WHEN** un usuario consulta las compras por pagar o registra un pago sobre una compra de otro tenant
- **THEN** no la ve en el listado y la API responde 404 al intentar operar sobre ella
