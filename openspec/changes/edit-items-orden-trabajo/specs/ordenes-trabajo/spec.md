## ADDED Requirements

### Requirement: Edición de ítems de una OT existente
El sistema SHALL permitir agregar un producto, cambiar la cantidad de un ítem y quitar un ítem de una Orden de Trabajo ya creada, siempre que la OT sea editable.

Una OT es editable cuando su estado no es final y, si tiene una Orden de Producción vinculada, esa OP está en estado `PLANIFICADA`.

#### Scenario: Quitar un ítem de una OT pendiente
- **WHEN** un administrador quita uno de los 2 ítems de una OT en estado PENDIENTE cuya OP vinculada está PLANIFICADA
- **THEN** el ítem se elimina de la OT y la OT queda con 1 ítem

#### Scenario: Cambiar la cantidad de un ítem
- **WHEN** un administrador cambia la cantidad de un ítem editable a un valor mayor que 0
- **THEN** el ítem queda con la nueva cantidad

#### Scenario: Agregar un producto
- **WHEN** un administrador agrega un producto activo del tenant con cantidad mayor que 0 a una OT editable
- **THEN** la OT incluye un nuevo ítem con ese producto y cantidad

#### Scenario: Cantidad inválida
- **WHEN** se envía una cantidad menor o igual a 0 al agregar o editar un ítem
- **THEN** el sistema rechaza la operación con error 400 y no modifica la OT

#### Scenario: OT en estado final
- **WHEN** se intenta editar los ítems de una OT CERRADA o CANCELADA
- **THEN** el sistema rechaza la operación con error 400

#### Scenario: OP vinculada ya no planificada
- **WHEN** se intenta editar los ítems de una OT cuya OP vinculada está FINALIZADA o CANCELADA
- **THEN** el sistema rechaza la operación con error 400 indicando que la producción ya no se puede modificar

### Requirement: No dejar una OT sin ítems
El sistema SHALL impedir quitar el último ítem de una OT; para descartarla por completo se debe cancelar la OT.

#### Scenario: Quitar el único ítem
- **WHEN** se intenta quitar el único ítem de una OT
- **THEN** el sistema rechaza la operación con error 400 indicando que se debe cancelar la OT

### Requirement: Sincronización con la OP vinculada
Cuando una OT tiene una OP vinculada, el sistema SHALL reflejar cada alta, cambio de cantidad o baja de ítem en los detalles de esa OP, en la misma transacción.

#### Scenario: Quitar ítem sincroniza la OP
- **WHEN** se quita de la OT el ítem del producto X
- **THEN** el detalle del producto X se elimina de la OP vinculada

#### Scenario: Cambiar cantidad sincroniza la OP
- **WHEN** se cambia la cantidad del ítem del producto X a 15
- **THEN** la cantidad programada del detalle del producto X en la OP vinculada queda en 15

#### Scenario: Agregar ítem sincroniza la OP
- **WHEN** se agrega el producto Y a la OT
- **THEN** la OP vinculada incluye un detalle del producto Y con la misma cantidad programada

### Requirement: Trazabilidad de cambios de ítems
El sistema SHALL registrar en el historial de la OT cada cambio de ítems, con el usuario que lo hizo y un detalle legible que incluya producto y cantidades.

#### Scenario: Registro de un ítem quitado
- **WHEN** un usuario quita el ítem "12 congeladas" con cantidad 20
- **THEN** el historial de la OT incluye una entrada con acción ITEM_QUITADO, el usuario y el detalle "Se quitó 12 congeladas (×20)"

#### Scenario: Registro de un cambio de cantidad
- **WHEN** un usuario cambia la cantidad de "12 congeladas" de 20 a 15
- **THEN** el historial incluye una entrada ITEM_MODIFICADO con el detalle "12 congeladas: 20 → 15"

### Requirement: Permisos de edición de ítems
La edición de ítems de una OT SHALL seguir los mismos permisos que su creación: el rol `produccion` no puede editar ítems y una OT de tipo OP solo puede ser editada por un administrador.

#### Scenario: Rol producción intenta editar
- **WHEN** un usuario con rol produccion intenta quitar un ítem
- **THEN** el sistema rechaza la operación con error 403
