# Spec Delta: compras

## MODIFIED Requirements

### Requirement: Gestión de proveedores

El sistema SHALL permitir listar, crear y actualizar proveedores. Un proveedor tiene
`nombre` (requerido), y opcionalmente `rut`, `contacto`, `email`, `telefono`,
`direccion`, `tipo_proveedor_id`, `activo` y `plazo_pago_dias` (entero ≥ 0, por defecto
30, usado para calcular el vencimiento de sus facturas). El `rut` SHALL ser único por
tenant.

#### Scenario: Listar proveedores

- **WHEN** un usuario hace `GET /api/compras/proveedores`
- **THEN** el sistema responde la lista de proveedores del tenant ordenada por `nombre`,
  cada uno con su `tipo_proveedor` asociado y su `plazo_pago_dias`

#### Scenario: Crear proveedor

- **WHEN** un usuario hace `POST /api/compras/proveedores` con al menos `nombre`
- **THEN** el sistema crea el proveedor en el tenant del usuario y responde con el proveedor creado; si no se informa `plazo_pago_dias` queda en 30

#### Scenario: RUT duplicado en el tenant

- **WHEN** se intenta crear un proveedor con un `rut` ya registrado en el mismo tenant
- **THEN** el sistema responde `400` con detalle indicando que el RUT ya está registrado y no crea nada

#### Scenario: Actualizar proveedor

- **WHEN** un usuario hace `PUT /api/compras/proveedores/{proveedor_id}` con campos a modificar
- **THEN** el sistema actualiza solo los campos enviados; si el proveedor no existe en el tenant responde `404` "Proveedor no encontrado"

#### Scenario: Plazo de pago negativo

- **WHEN** se intenta guardar un proveedor con `plazo_pago_dias` negativo
- **THEN** el sistema responde `422` y no guarda

### Requirement: Eliminar compra

El sistema SHALL permitir eliminar una compra. Por defecto **no permite eliminar
compras RECIBIDAS** (que ya afectaron stock); puede forzarse con `force=true` para
resets completos. Al eliminar una compra se eliminan sus detalles en cascada. Una compra
con **pagos registrados** (vigentes o anulados) SHALL no poder eliminarse, ni siquiera con
`force=true`.

#### Scenario: Eliminar compra pendiente

- **WHEN** un usuario hace `DELETE /api/compras/{compra_id}` sobre una compra `PENDIENTE`
- **THEN** el sistema elimina la compra y sus detalles y responde `204 No Content`

#### Scenario: Eliminar compra recibida sin forzar

- **WHEN** un usuario hace `DELETE /api/compras/{compra_id}` sobre una compra `RECIBIDA` sin `force`
- **THEN** el sistema responde `400` indicando que no se puede eliminar una compra ya recibida y no elimina nada

#### Scenario: Eliminar compra recibida forzando

- **WHEN** un usuario hace `DELETE /api/compras/{compra_id}?force=true` sobre una compra `RECIBIDA`
- **THEN** el sistema elimina la compra y sus detalles y responde `204 No Content`. La eliminación
  no revierte el stock previamente sumado

#### Scenario: Eliminar compra con pagos

- **WHEN** un usuario hace `DELETE /api/compras/{compra_id}` (con o sin `force`) sobre una compra con pagos registrados
- **THEN** el sistema responde `400` indicando que la compra tiene pagos y no elimina nada
