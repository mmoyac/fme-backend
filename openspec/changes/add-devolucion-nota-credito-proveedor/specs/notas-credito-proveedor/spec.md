# Spec Delta

## Purpose

Registrar las notas de crédito que emiten los proveedores sobre una factura de compra, saber
cuáles se están esperando y descontarlas de la deuda sin perder el total original de la factura.

## ADDED Requirements

### Requirement: Nota de crédito ligada a una factura de compra
El sistema SHALL permitir al administrador registrar una nota de crédito (NC) de proveedor
sobre una compra cuyo documento genera deuda (factura o nota de débito), con número, fecha de
emisión, monto total con IVA, motivo y origen (`RECHAZO_RECEPCION`, `DEVOLUCION` u `OTRO`).
La NC SHALL pertenecer al mismo tenant y proveedor que la compra.

#### Scenario: Registrar NC manual
- **WHEN** el admin registra en la compra #59 (factura $266.084) una NC n.º 881 de $33.260 por "descuento comercial", origen `OTRO`
- **THEN** la NC queda `REGISTRADA` ligada a la compra #59 y al proveedor de esa compra

#### Scenario: Compra que no genera deuda
- **WHEN** el admin intenta registrar una NC sobre una compra con boleta o guía de despacho
- **THEN** la API responde 400 indicando que solo las facturas y notas de débito admiten NC

#### Scenario: Compra de otro tenant
- **WHEN** un usuario intenta registrar una NC sobre una compra de otro tenant
- **THEN** la API responde 404

#### Scenario: Usuario no administrador
- **WHEN** un usuario sin rol administrador intenta registrar, completar o descartar una NC
- **THEN** la API responde 403

### Requirement: Monto de las NC acotado por la factura
La suma de los montos de las NC `REGISTRADA` de una compra SHALL ser mayor que 0 por cada NC
y no SHALL superar el total de la factura. El número de NC SHALL ser obligatorio para
registrarla y único por proveedor entre las NC registradas.

#### Scenario: NC mayor que la factura
- **WHEN** la factura es de $266.084, ya tiene una NC registrada de $200.000 y se intenta registrar otra de $100.000
- **THEN** la API responde 400 y no registra la NC

#### Scenario: Número repetido
- **WHEN** se intenta registrar una NC n.º 881 de un proveedor que ya tiene registrada la NC n.º 881
- **THEN** la API responde 400 indicando que el número ya existe

### Requirement: NC pendiente por rechazo en la recepción
Al confirmar una recepción de OC con unidades rechazadas, el sistema SHALL crear en la compra
generada una NC `PENDIENTE` de origen `RECHAZO_RECEPCION`, con monto esperado
`round(Σ cantidad rechazada × precio neto de la OC × 1,19)`, con el mismo redondeo que el total esperado de la conciliación, y los motivos de rechazo.

#### Scenario: Rechazo de 5 kg de queso
- **WHEN** se confirma una recepción con 40 kg de queso recibidos y 5 kg rechazados por "mal estado", a $5.590 neto en la OC
- **THEN** la compra generada tiene 35 kg y una NC `PENDIENTE` con monto esperado $33.260 y motivo "mal estado"

#### Scenario: Recepción sin rechazos
- **WHEN** se confirma una recepción sin unidades rechazadas
- **THEN** no se crea ninguna NC

#### Scenario: Todo rechazado
- **WHEN** se confirma una recepción en que todas las unidades se rechazan
- **THEN** no se genera compra ni NC pendiente, igual que hoy

### Requirement: Completar o descartar una NC pendiente
El administrador SHALL poder completar una NC `PENDIENTE` con número, fecha y monto real, que
puede diferir del esperado, y pasa a `REGISTRADA`; o descartarla con motivo obligatorio,
que la deja `DESCARTADA` sin efecto en la deuda. Una NC registrada SHALL poder anularse con
motivo, quedando `DESCARTADA`.

#### Scenario: Completar con el monto real
- **WHEN** el admin completa la NC pendiente de $33.260 con número 881 y monto real $33.261
- **THEN** la NC queda `REGISTRADA` por $33.261 y la deuda baja en $33.261

#### Scenario: Proveedor facturó solo lo aceptado
- **WHEN** el admin descarta la NC pendiente con motivo "la factura ya viene por 35 kg"
- **THEN** la NC queda `DESCARTADA` con el motivo, el usuario y la fecha, y no afecta la deuda

#### Scenario: Descartar sin motivo
- **WHEN** el admin intenta descartar una NC sin indicar motivo
- **THEN** la API responde 400

### Requirement: La deuda descuenta las NC registradas
La deuda de una compra que genera deuda SHALL ser `total de la factura − Σ NC REGISTRADA`, y
el saldo, el estado de pago y los listados de cuentas por pagar SHALL calcularse sobre esa
deuda. El total de la factura SHALL conservarse sin cambios al registrar una NC.

#### Scenario: Factura con NC registrada
- **WHEN** la factura es de $266.084, sin pagos, y se registra una NC de $33.260
- **THEN** la deuda es $232.824, el saldo $232.824 y el total de la factura sigue siendo $266.084

#### Scenario: NC pendiente no descuenta
- **WHEN** una compra tiene solo una NC `PENDIENTE`
- **THEN** la deuda sigue siendo el total de la factura

#### Scenario: NC después de pagar la factura completa
- **WHEN** la factura de $266.084 ya está pagada completa y se registra una NC de $33.260
- **THEN** la compra queda `PAGADA` con saldo 0 y muestra un saldo a favor de $33.260

### Requirement: Conciliación considera las NC registradas
La diferencia de conciliación de una compra originada por OC SHALL calcularse como
`total de la factura − Σ NC REGISTRADA − total esperado`, donde el esperado es lo aceptado
a precio de la OC menos lo devuelto (devoluciones no anuladas), con IVA. Si al registrar una
NC la diferencia queda en 0, la compra SHALL quedar conciliada automáticamente.

#### Scenario: Factura por 40 kg y rechazo de 5 kg
- **WHEN** la factura es de $266.084 por 40 kg, lo esperado según lo aceptado es $232.824 y se registra la NC por $33.260
- **THEN** la diferencia es 0 y la compra queda conciliada con la observación "Cuadra con la OC y NC n.º 881"

#### Scenario: Devolución posterior con su NC
- **WHEN** una compra conciliada devuelve 2 kg de queso a $5.590 neto y se registra la NC por $13.304
- **THEN** el esperado baja en $13.304 y la compra sigue conciliada

#### Scenario: NC que no cierra la diferencia
- **WHEN** después de registrar la NC la diferencia sigue distinta de 0
- **THEN** la compra sigue "con diferencia" mostrando el monto restante

### Requirement: Seguimiento de NC pendientes
El sistema SHALL listar las NC por tenant, filtrables por estado, proveedor y rango de fechas,
y SHALL indicar en el listado de cuentas por pagar qué compras tienen NC pendientes y el monto
total de NC registradas de cada una, también en su exportación a Excel.

#### Scenario: Filtro de compras con NC pendiente
- **WHEN** el admin filtra cuentas por pagar por "con NC pendiente"
- **THEN** solo aparecen compras con al menos una NC `PENDIENTE`, con el monto esperado

#### Scenario: Listado de NC por proveedor
- **WHEN** el admin lista las NC del proveedor X en estado `PENDIENTE`
- **THEN** obtiene cada NC con su compra, factura, origen, monto esperado y antigüedad
