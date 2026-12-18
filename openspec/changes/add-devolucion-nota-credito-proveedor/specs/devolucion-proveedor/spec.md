# Spec Delta

## Purpose

Devolver al proveedor mercadería de una compra ya recibida (por ejemplo, producto en mal
estado detectado después de la recepción), sacándola del stock con trazabilidad y dejando
esperando la nota de crédito correspondiente.

## ADDED Requirements

### Requirement: Registrar una devolución a proveedor
El administrador SHALL poder registrar una devolución sobre una compra `RECIBIDA`, indicando
por producto la cantidad devuelta en la unidad de compra y un motivo obligatorio. Solo SHALL
poder devolver productos que están en la compra. Las compras con boleta pagadas con caja chica
no SHALL admitir devolución.

#### Scenario: Devolver 5 kg de queso
- **WHEN** el admin registra en la compra #59 (40 kg de queso) una devolución de 5 kg con motivo "mal estado"
- **THEN** la devolución queda registrada con la compra, el local, el producto, 5 kg, el motivo, el usuario y la fecha

#### Scenario: Compra no recibida
- **WHEN** el admin intenta registrar una devolución sobre una compra `PENDIENTE`
- **THEN** la API responde 400

#### Scenario: Producto que no está en la compra
- **WHEN** la devolución incluye un producto que no está en el detalle de la compra
- **THEN** la API responde 400 y no registra nada

#### Scenario: Compra pagada con caja chica
- **WHEN** el admin intenta registrar una devolución sobre una compra con boleta de caja chica
- **THEN** la API responde 400 indicando que esas compras se corrigen y no se devuelven

#### Scenario: Usuario no administrador
- **WHEN** un usuario sin rol administrador intenta registrar una devolución
- **THEN** la API responde 403

### Requirement: Cantidad devuelta acotada por lo comprado
La cantidad devuelta de cada producto, sumando las devoluciones anteriores de la misma compra,
no SHALL superar la cantidad de ese producto en la compra, y cada cantidad SHALL ser mayor
que 0.

#### Scenario: Segunda devolución que excede lo comprado
- **WHEN** de 40 kg comprados ya se devolvieron 30 kg y se intenta devolver 15 kg más
- **THEN** la API responde 400 indicando que se pueden devolver como máximo 10 kg

### Requirement: La devolución saca la mercadería del stock
Al registrar la devolución, el sistema SHALL descontar del stock del local de la compra la
cantidad devuelta multiplicada por el factor de conversión del producto, y SHALL dejar un
movimiento de inventario `DEVOLUCION_PROVEEDOR` por producto, con el local como origen y una
nota con la compra, el documento y el motivo. El stock no SHALL quedar negativo.

#### Scenario: Producto comprado en sacos
- **WHEN** se devuelve 1 saco de un producto con factor de conversión 25 kg
- **THEN** el stock del local baja 25 kg y queda un movimiento `DEVOLUCION_PROVEEDOR` de 25 kg

#### Scenario: Stock insuficiente
- **WHEN** se intenta devolver 5 kg y el local tiene 3 kg del producto
- **THEN** la API responde 400 indicando el stock disponible y no registra nada

#### Scenario: Costo promedio
- **WHEN** se registra una devolución
- **THEN** el costo promedio del producto no cambia, igual que en cualquier salida de stock

### Requirement: La compra conserva sus cantidades facturadas
Una devolución no SHALL modificar las cantidades, los precios ni el total de la factura de la
compra. El detalle de la compra SHALL mostrar, por producto, la cantidad devuelta acumulada.

#### Scenario: Detalle después de la devolución
- **WHEN** se consulta la compra #59 después de devolver 5 kg
- **THEN** el detalle sigue mostrando 40 kg comprados y además 5 kg devueltos

### Requirement: La devolución deja una NC pendiente
Si el documento de la compra genera deuda, al registrar la devolución el sistema SHALL crear
una NC `PENDIENTE` de origen `DEVOLUCION`, ligada a la devolución, con monto esperado
`round(Σ cantidad devuelta × precio neto de la línea × 1,19)`.

#### Scenario: Devolución sobre una factura
- **WHEN** se devuelven 5 kg de queso de una compra con factura a $5.590 neto el kg
- **THEN** la compra queda con una NC `PENDIENTE` de origen `DEVOLUCION` por $33.260

#### Scenario: Devolución sobre una compra sin deuda
- **WHEN** se devuelve mercadería de una compra cuyo documento no genera deuda
- **THEN** se registra la devolución y la salida de stock, pero no se crea NC

### Requirement: Anular una devolución
El administrador SHALL poder anular una devolución con motivo obligatorio, siempre que su NC
no esté `REGISTRADA`. Al anular, el sistema SHALL devolver la cantidad al stock del local con
un movimiento de inventario y SHALL descartar la NC pendiente asociada.

#### Scenario: Anular por error de registro
- **WHEN** el admin anula la devolución de 5 kg con motivo "se registró en la compra equivocada"
- **THEN** el stock del local sube 5 kg con un movimiento, la NC pendiente queda `DESCARTADA` y la devolución queda anulada

#### Scenario: NC ya registrada
- **WHEN** el admin intenta anular una devolución cuya NC ya está `REGISTRADA`
- **THEN** la API responde 400 indicando que primero debe anularse la NC
