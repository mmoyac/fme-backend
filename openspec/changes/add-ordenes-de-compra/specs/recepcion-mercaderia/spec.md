# Spec Delta: recepcion-mercaderia

## Purpose

Controla en el local la mercadería que entrega un proveedor contra la orden de compra,
contando a ciegas, para que solo entre al stock lo realmente recibido y aceptado y las
diferencias se detecten en el momento de la entrega.

## ADDED Requirements

### Requirement: OC pendientes de recepción por local

El sistema SHALL mostrar a los usuarios con acceso a un local las OC `EMITIDA` y
`RECIBIDA_PARCIAL` cuyo local de entrega es ese local. Un usuario sin acceso al local de
entrega no puede ver ni recibir la OC. Los administradores ven todos los locales.

#### Scenario: Vendedora ve sus OC pendientes

- **WHEN** una vendedora del local Centro abre "Recepción de mercadería"
- **THEN** ve las OC pendientes con entrega en Centro (número, proveedor, fecha
  esperada) y no las de otros locales

#### Scenario: Recibir OC de otro local

- **WHEN** un usuario intenta recibir una OC cuyo local de entrega no tiene asignado
- **THEN** el sistema responde `403`

### Requirement: Recepción a ciegas sin precios

La vista de recepción SHALL mostrar los productos de la OC (nombre, SKU y unidad de
compra) **sin** cantidades pedidas, saldos ni precios para quien no es administrador.
Cuando quien recibe es administrador, la vista SHALL incluir además la cantidad pedida y
la pendiente de cada producto (nunca precios).

#### Scenario: Datos que ve la vendedora

- **WHEN** una vendedora abre la recepción de una OC
- **THEN** ve la lista de productos con un campo para la cantidad recibida y la respuesta
  del sistema no contiene cantidades pedidas, precios ni montos

#### Scenario: Datos que ve el administrador al recibir

- **WHEN** un administrador abre la recepción de una OC
- **THEN** además de los productos ve, por cada uno, la cantidad pedida y la que falta
  recibir, sin precios

### Requirement: Registrar conteo, rechazos y productos fuera de la OC

El sistema SHALL aceptar en una recepción, por cada producto de la OC, la `cantidad
recibida` (≥ 0, en unidad de compra) y opcionalmente la `cantidad rechazada` (≤ recibida)
con `motivo de rechazo` obligatorio si es mayor que 0. También SHALL aceptar productos que
no están en la OC solo si se informa un `motivo` (texto no vacío). La recepción guarda el
tipo y número del documento que acompaña la entrega (guía o factura), el usuario y la
fecha.

#### Scenario: Rechazo sin motivo

- **WHEN** se informa cantidad rechazada mayor que 0 sin motivo
- **THEN** el sistema responde `400` indicando el producto y no guarda la recepción

#### Scenario: Producto fuera de la OC sin motivo

- **WHEN** se agrega un producto que no está en la OC sin motivo
- **THEN** el sistema responde `400` "Indica el motivo para recibir un producto que no está en la orden"

#### Scenario: Producto fuera de la OC con motivo

- **WHEN** se agrega un producto que no está en la OC con motivo
- **THEN** el sistema lo acepta, lo marca como "fuera de OC" y lo incluye en el informe
  de diferencias del administrador

### Requirement: Revisión y reconteo antes de confirmar

Al enviar el conteo, el sistema SHALL indicar qué productos de la OC no cuadran con el
saldo pendiente (sin revelar la cantidad pedida ni si sobra o falta) y SHALL permitir
**un** reconteo de esos productos. Tras el reconteo, o si no hay diferencias, la
recepción se confirma con las cantidades finales.

#### Scenario: Conteo con diferencias

- **WHEN** la vendedora envía un conteo donde 2 productos no cuadran
- **THEN** el sistema le indica "Revisa nuevamente: Harina, Azúcar" sin mostrar
  cantidades esperadas, y le permite corregir solo esos productos

#### Scenario: Reconteo sigue sin cuadrar

- **WHEN** después del reconteo los productos siguen sin cuadrar
- **THEN** la recepción se confirma con lo contado y las diferencias quedan registradas
  para el administrador

#### Scenario: Conteo sin diferencias

- **WHEN** todos los productos cuadran
- **THEN** la recepción se confirma directamente

### Requirement: Ingreso a inventario al confirmar la recepción

Al confirmar una recepción, el sistema SHALL ingresar al inventario del local de entrega
la cantidad **aceptada** (recibida − rechazada) de cada producto, con las mismas reglas
de factor de conversión y costeo que al recibir una compra. Lo rechazado no ingresa al
stock. Los productos fuera de la OC se valorizan al último precio de compra del producto.
Una recepción confirmada es inmutable para la vendedora.

#### Scenario: Ingreso con rechazo

- **WHEN** se confirma la recepción de 10 sacos de harina con 1 rechazado (factor 25 kg)
- **THEN** el inventario del local aumenta 225 kg y el saco rechazado queda registrado
  con su motivo

#### Scenario: Sobrante recibido

- **WHEN** se reciben más unidades que el saldo pendiente de una línea
- **THEN** todas las unidades aceptadas ingresan al stock y el excedente queda informado
  como sobrante al administrador

#### Scenario: Doble confirmación

- **WHEN** se intenta confirmar dos veces la misma recepción
- **THEN** el sistema responde `400` y el inventario solo se impacta una vez
