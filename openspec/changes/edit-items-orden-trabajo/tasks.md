## 1. Backend — schemas

- [x] 1.1 En `schemas/orden_trabajo.py`: reutilizar `OtItemCreate` para el alta, agregar `OtItemCantidadUpdate` (cantidad > 0, notas?) y `op_estado` en `OrdenTrabajoResponse` (property en el modelo)

## 2. Backend — reglas y endpoints

- [x] 2.1 En `routers/ordenes_trabajo.py` crear helper `_ot_editable(db, ot_id, user)`: OT del tenant (404), `bloquear_roles`, `ROLES_ADMIN` si tipo OP, estado no final (400), OP vinculada `PLANIFICADA` (400). Devuelve `(ot, op)`
- [x] 2.2 Helper `_fmt_cant(valor)` para mostrar cantidades sin ceros sobrantes en el log
- [x] 2.3 `POST /{ot_id}/items`: validar producto activo del tenant, rechazar producto ya presente (400), crear `OtItem`, crear `DetalleOrdenProduccion` en la OP si existe, log `ITEM_AGREGADO`
- [x] 2.4 `PUT /{ot_id}/items/{item_id}`: actualizar cantidad/notas del ítem y `cantidad_programada` del detalle OP del mismo producto, log `ITEM_MODIFICADO` ("Producto: antes → después")
- [x] 2.5 `DELETE /{ot_id}/items/{item_id}`: rechazar si es el único ítem (400, "cancele la OT"), borrar ítem y detalle OP del mismo producto, log `ITEM_QUITADO` ("Se quitó Producto (×N)")
- [x] 2.6 Todos en una sola transacción y devolviendo `OrdenTrabajoResponse`; registrar las rutas antes de rutas genéricas que pudieran chocar

## 3. Backoffice

- [x] 3.1 Funciones API para agregar/editar/quitar ítems de OT
- [x] 3.2 En `app/admin/produccion/ordenes-trabajo/[id]/page.tsx` calcular `editable` (estado no final y OP PLANIFICADA o sin OP)
- [x] 3.3 Por ítem: editar cantidad inline y quitar con confirmación (deshabilitado si es el único, con tooltip "cancele la OT")
- [x] 3.4 Botón "+ Agregar producto" con selector de producto y cantidad
- [x] 3.5 Mostrar errores del backend y refrescar la OT con la respuesta

## 4. Verificación (local)

- [x] 4.1 Probar en local: quitar un ítem de una OT tipo OP con 2 productos y verificar que la OP vinculada también lo pierde y la hoja de producción imprime solo 1 producto
- [x] 4.2 Probar cambio de cantidad y alta de producto, y su reflejo en la OP
- [ ] 4.3 Probar rechazos: último ítem, OT cerrada/cancelada, OP finalizada, cantidad 0, producto repetido, rol produccion (último ítem, OT cancelada, cantidad 0 y producto repetido ya verificados vía API)
- [x] 4.4 Revisar el historial de la OT con las nuevas entradas
