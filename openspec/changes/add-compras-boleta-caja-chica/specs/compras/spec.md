# Spec Delta: compras

## ADDED Requirements

### Requirement: Compra con boleta pagada con caja chica

El sistema SHALL permitir registrar en un solo paso una compra con boleta pagada con la
caja chica activa del local: indica proveedor, local, fecha, número de boleta opcional y
productos con cantidad y precio unitario **con IVA incluido**. La compra queda
`RECIBIDA`, suma al stock del local y se descuenta de la caja chica en la misma operación.

#### Scenario: Registrar compra de supermercado

- **WHEN** un usuario registra una boleta del local Lampa con 2 kg de mantequilla a $9.995 c/u (precio con IVA)
- **THEN** existe una compra `RECIBIDA` con tipo de documento boleta, total $19.990, el stock de mantequilla en Lampa sube 2 kg y el saldo de la caja chica de Lampa baja $19.990

#### Scenario: Local sin caja chica activa

- **WHEN** se registra una compra con boleta para un local sin caja chica activa
- **THEN** el sistema responde `400` "El local no tiene una caja chica activa" y no crea nada

#### Scenario: Productos de inventario sin orden de compra

- **WHEN** la compra con boleta incluye harina (tipo que afecta inventario)
- **THEN** el sistema la acepta sin exigir orden de compra

#### Scenario: Falla en el ingreso a stock

- **WHEN** falla cualquier parte del registro (stock, costo o caja chica)
- **THEN** no queda ni la compra, ni el movimiento de stock, ni el descuento de caja chica

### Requirement: Costo con IVA en compras con boleta

En una compra con boleta pagada con caja chica, el precio unitario ingresado (con IVA)
SHALL ser el costo del producto: entra tal cual al costo promedio ponderado, dividido
por el factor de conversión de compra cuando corresponde. La compra SHALL quedar marcada
como "precios con IVA" y exponerlo al consultarla, listarla y exportarla.

#### Scenario: Costo promedio con IVA

- **WHEN** se compra con boleta 1 kg de mantequilla a $9.995 (con IVA) y no había stock
- **THEN** el costo promedio de la mantequilla queda en $9.995 por kg

#### Scenario: Excel distingue precios con IVA

- **WHEN** se exportan compras que incluyen una compra con boleta
- **THEN** su fila indica "Precios con IVA: Sí" y su detalle muestra el precio unitario con IVA rotulado como tal

### Requirement: La compra con boleta no cambia el precio de compra de referencia

Una compra con boleta pagada con caja chica SHALL NOT actualizar el precio de compra de
referencia del producto (precio neto del proveedor habitual usado en órdenes de compra y
costeo de recetas); solo afecta stock y costo promedio.

#### Scenario: Precio de referencia intacto

- **WHEN** la harina tiene precio de compra $18.000 por saco y se compra un saco con boleta a $24.990
- **THEN** el precio de compra de la harina sigue en $18.000 y su costo promedio incorpora los $24.990

### Requirement: Compra con boleta no genera deuda ni se elimina

Una compra con boleta pagada con caja chica SHALL NOT aparecer en cuentas por pagar ni
aceptar pagos a proveedor, y SHALL NOT poder eliminarse, ni siquiera forzando. Se
corrige editándola: el total de su movimiento de caja chica sigue el total corregido.

#### Scenario: No aparece por pagar

- **WHEN** se consulta el listado de compras por pagar
- **THEN** no incluye compras con boleta pagadas con caja chica

#### Scenario: Intento de eliminar

- **WHEN** un usuario hace `DELETE` de una compra con boleta pagada con caja chica, con o sin `force`
- **THEN** el sistema responde `400` "No se puede eliminar una compra pagada con caja chica; corrígela" y no elimina nada

#### Scenario: Corregir cantidad

- **WHEN** se corrige la cantidad de una línea de una compra con boleta de 2 a 1 unidad de $9.995
- **THEN** el stock se ajusta en -1 unidad, el total de la compra queda en $9.995 y el descuento en la caja chica también

## MODIFIED Requirements

### Requirement: Productos que afectan inventario solo ingresan por orden de compra

El sistema SHALL rechazar la creación o edición directa de una compra (`POST` o `PUT`
`/api/compras/`) que incluya algún producto cuyo tipo de producto afecta inventario. Esas
compras solo se originan al confirmar la recepción de una orden de compra, o al registrar
una compra con boleta pagada con caja chica. Las compras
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

#### Scenario: Edición de una compra con boleta de caja chica

- **WHEN** se edita una compra con boleta pagada con caja chica que incluye harina
- **THEN** el sistema acepta la edición sin exigir orden de compra
