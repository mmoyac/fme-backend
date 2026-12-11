# Spec Delta: compras

## ADDED Requirements

### Requirement: Productos que afectan inventario solo ingresan por orden de compra

El sistema SHALL rechazar la creación o edición directa de una compra (`POST` o `PUT`
`/api/compras/`) que incluya algún producto cuyo tipo de producto afecta inventario. Esas
compras solo se originan al confirmar la recepción de una orden de compra. Las compras
cuyos productos son todos operacionales (no afectan inventario) se siguen registrando
directamente. Las compras `PENDIENTE` creadas antes de este cambio se pueden seguir
recibiendo.

#### Scenario: Compra directa con producto inventariable

- **WHEN** un usuario crea una compra directa que incluye harina (tipo que afecta inventario)
- **THEN** el sistema responde `400` "Los productos de inventario se compran con una orden de compra: Harina" y no crea nada

#### Scenario: Compra directa de operacionales

- **WHEN** un usuario crea una compra directa solo con "Arriendo" (tipo operacional)
- **THEN** el sistema la crea como hasta ahora

#### Scenario: Compra pendiente anterior al cambio

- **WHEN** se recibe una compra `PENDIENTE` creada antes del despliegue
- **THEN** el sistema la recibe e impacta el inventario como hasta ahora

### Requirement: Compra generada desde la recepción de una OC

Al confirmar una recepción de OC, el sistema SHALL crear una compra en estado `RECIBIDA`
vinculada a la OC y a la recepción, con el proveedor y local de la OC, el tipo y número
de documento informados en la recepción y una línea por producto aceptado (cantidad
aceptada en unidad de compra, precio según la regla de la recepción). La consulta de la
compra SHALL exponer el número de OC de origen.

#### Scenario: Compra creada por recepción

- **WHEN** se confirma la recepción de la OC-000012
- **THEN** existe una compra `RECIBIDA` del mismo proveedor y local, con referencia a
  OC-000012 y con las cantidades aceptadas

### Requirement: Conciliación del total facturado contra la OC

El sistema SHALL permitir al administrador registrar en una compra originada por OC el
número de factura y el `total_documento` facturado, y SHALL calcular la diferencia entre
ese total y el valor esperado: `round(Σ cantidad aceptada × precio neto de la OC × 1,19)`
(los precios de compra son netos, igual que el total sugerido de cuentas por pagar). Una compra con diferencia distinta de 0 SHALL quedar marcada
"con diferencia" hasta que el admin la marque como conciliada con una observación.

#### Scenario: Factura cobra de más

- **WHEN** el admin registra una factura de $120.000 y lo esperado según la OC es $110.000
- **THEN** la compra queda marcada "con diferencia: +$10.000" en el listado de compras y
  de cuentas por pagar

#### Scenario: Conciliar con observación

- **WHEN** el admin marca la compra como conciliada indicando "Proveedor emitirá nota de crédito"
- **THEN** la marca de diferencia queda resuelta y se guarda la observación, el usuario y la fecha

### Requirement: Exportar compras a Excel

El sistema SHALL exportar a un archivo `.xlsx` exactamente las compras que el usuario ve
en el listado con los filtros aplicados, con una hoja "Compras" (una fila por compra:
documento, proveedor, local, montos, estado de pago y OC de origen) y una hoja "Detalle"
(una fila por producto comprado). Los montos usan formato de pesos chilenos.

#### Scenario: Columnas de la hoja Compras

- **WHEN** se exporta una compra
- **THEN** su fila tiene id, fecha, proveedor y RUT, local, tipo y número de documento,
  estado, monto neto, total del documento, vencimiento, estado de pago en texto legible,
  pagado, saldo y notas; y, cuando existan las órdenes de compra, OC de origen y
  diferencia contra la OC

#### Scenario: Columnas de la hoja Detalle

- **WHEN** se exporta una compra con productos
- **THEN** cada producto tiene compra, fecha, proveedor, documento, producto, SKU, unidad
  de compra, cantidad, precio unitario neto y subtotal

#### Scenario: Exportar compras filtradas

- **WHEN** un usuario pulsa "Exportar a Excel" en Compras con el filtro de noviembre 2026
- **THEN** descarga `compras_AAAA-MM-DD.xlsx` solo con las compras de noviembre 2026 y su detalle

#### Scenario: Exportar compras de otro tenant

- **WHEN** se piden ids de compras que pertenecen a otro tenant
- **THEN** el archivo no las incluye
