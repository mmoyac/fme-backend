# Spec Delta: medios-pago-local

## Purpose

Define qué medios de pago acepta cada local de un tenant y cómo se aplica esa
restricción al registrar ventas desde el punto de venta del backoffice.

## ADDED Requirements

### Requirement: Medios de pago aceptados por local
Cada local SHALL poder tener una lista de medios de pago permitidos. Un local sin lista
configurada SHALL aceptar todos los medios de pago activos. Los medios efectivos de un
local SHALL ser los medios activos que además estén en su lista, si la tiene.

#### Scenario: Local sin configuración acepta todo
- **WHEN** un local nunca fue configurado y se consultan sus medios de pago
- **THEN** se obtienen todos los medios de pago activos

#### Scenario: Local que no recibe efectivo
- **WHEN** un local está configurado con Débito, Crédito y Transferencia
- **THEN** sus medios efectivos son solo esos tres y Efectivo no aparece

#### Scenario: Medio desactivado globalmente
- **WHEN** un medio permitido en un local se desactiva en el mantenedor de medios de pago
- **THEN** deja de aparecer entre los medios efectivos del local

### Requirement: Configurar los medios de un local
Un usuario con acceso al mantenedor de Locales SHALL poder ver y modificar, al editar un local, si acepta
todos los medios o solo una selección. Una selección SHALL contener al menos un medio
activo. Volver a "Todos" SHALL eliminar la restricción.

#### Scenario: Restringir un local
- **WHEN** el administrador edita el local "Estación Centro", elige "Solo los seleccionados" y marca Débito y Crédito
- **THEN** al guardar, el POS de ese local ofrece solo Débito y Crédito

#### Scenario: Selección vacía
- **WHEN** el administrador elige "Solo los seleccionados" sin marcar ningún medio
- **THEN** no se permite guardar y se indica que debe elegir al menos uno

#### Scenario: Volver a todos
- **WHEN** el administrador cambia un local restringido a "Todos"
- **THEN** el local vuelve a aceptar todos los medios activos

#### Scenario: Aislamiento entre tenants
- **WHEN** un usuario intenta leer o modificar los medios de un local de otro tenant
- **THEN** la API responde 404

### Requirement: El POS ofrece solo los medios del local
El selector de método de pago del POS SHALL mostrar solo los medios efectivos del local
seleccionado. Si se cambia de local y el medio elegido no es aceptado en el nuevo, la
selección SHALL limpiarse.

#### Scenario: Venta en local sin efectivo
- **WHEN** la vendedora llega a la etapa de finalización en un local que no recibe efectivo
- **THEN** Efectivo no aparece en el selector de método de pago

#### Scenario: Cambio de local
- **WHEN** se eligió Efectivo y luego se cambia a un local que no lo acepta
- **THEN** el método de pago queda sin seleccionar y se debe elegir otro para finalizar

### Requirement: La API rechaza medios no permitidos en la venta del backoffice
`POST /api/pedidos/backoffice` SHALL rechazar con 422 una venta cuyo medio de pago no
esté entre los medios efectivos del local, con un mensaje que nombre el medio y el
local. La idempotencia por `client_uuid` SHALL evaluarse antes de esta validación, de
modo que reenviar una venta ya registrada siga devolviendo el pedido existente.

#### Scenario: Medio no permitido
- **WHEN** se envía una venta con medio Efectivo en un local que no lo acepta
- **THEN** la API responde 422 y no crea el pedido ni mueve inventario ni caja

#### Scenario: Medio permitido
- **WHEN** se envía una venta con un medio aceptado por el local
- **THEN** la venta se crea como hasta ahora

#### Scenario: Reenvío de una venta existente tras restringir el local
- **WHEN** una venta ya registrada con Efectivo se reenvía con el mismo `client_uuid` después de restringir el local
- **THEN** la API devuelve el pedido existente sin error
