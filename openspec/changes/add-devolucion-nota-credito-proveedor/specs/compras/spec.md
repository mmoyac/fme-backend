# Spec Delta

## ADDED Requirements

### Requirement: Movimiento de inventario por ingreso de compra

Toda compra que ingresa al stock (al recibirla, al confirmar la recepción de una OC o al
registrar una compra con boleta) SHALL dejar, por cada producto, un movimiento de inventario
`COMPRA` con la cantidad en unidad de inventario, el local de destino, la referencia a la
compra, el usuario y una nota con el número de compra, el documento y la conversión aplicada.

#### Scenario: Movimiento de inventario por compra

- **WHEN** una compra ingresa al stock 2 sacos de un producto con factor 25 kg en el local Lampa
- **THEN** queda un movimiento `COMPRA` de 50 kg con destino Lampa, referencia a la compra,
  el usuario que la recibió y una nota con el número de compra, el documento y la conversión "2 × 25"

#### Scenario: Compras recibidas antes de este cambio

- **WHEN** se ejecuta el script de relleno sobre compras `RECIBIDA` que no tienen movimiento `COMPRA`
- **THEN** se crea su movimiento con la fecha de la compra, y ejecutarlo de nuevo no duplica movimientos
