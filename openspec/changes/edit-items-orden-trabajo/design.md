# Design

## Context

- `OrdenTrabajo` tiene `items` (`ot_items`) y, si es tipo OP, `op_id` → `OrdenProduccion` con `detalles` (`detalles_orden_produccion`), creados juntos en `crear_orden_trabajo`.
- `PUT /ordenes-trabajo/{id}` solo edita `local_id`, `fecha_programada`, `notas`.
- Estados OT: PENDIENTE, EN_PROCESO, CERRADA, CANCELADA (`es_final`). Estados OP: PLANIFICADA, FINALIZADA, CANCELADA.
- La OP descuenta insumos solo al finalizar, así que mientras está PLANIFICADA cambiar sus detalles no tiene efecto en inventario.

## Goals / Non-Goals

**Goals**: agregar, cambiar cantidad y quitar ítems de una OT editable; mantener la OP vinculada alineada; dejar rastro en `ot_log`.

**Non-Goals**: modificar la cotización o pedido de origen; editar ítems de OP sueltas (sin OT); cambiar el producto de un ítem (se hace quitando y agregando); migraciones de BD.

## Decisions

1. **Endpoints por ítem** (en vez de reemplazar la lista completa): cada acción genera un log claro y es fácil de autorizar.
   - `POST /ordenes-trabajo/{ot_id}/items` → body `{producto_id, cantidad, unidad_medida_id?, notas?}`
   - `PUT /ordenes-trabajo/{ot_id}/items/{item_id}` → body `{cantidad, notas?}`
   - `DELETE /ordenes-trabajo/{ot_id}/items/{item_id}`
   - Todos devuelven `OrdenTrabajoResponse` (la OT completa) para que el frontend refresque con una sola respuesta.
2. **Helper `_ot_editable(db, ot_id, user)`**: carga la OT del tenant, aplica `bloquear_roles`, exige `ROLES_ADMIN` si el tipo es OP, valida estado no final y OP vinculada `PLANIFICADA`. Devuelve `(ot, op)`.
3. **Emparejar ítem OT ↔ detalle OP por `producto_id`**: no existe FK entre `ot_items` y `detalles_orden_produccion`. Al crear la OT se generan 1:1 por producto. Para el alta, si el producto ya existe en la OT se rechaza con 400 ("ya está en la OT, edite su cantidad"), lo que mantiene la correspondencia 1:1. Si el detalle OP no se encuentra (datos antiguos), al editar/quitar se ignora la parte OP y se deja nota en el log.
4. **Unidad de medida del detalle OP**: igual que en la creación: la del ítem o la primera unidad activa.
5. **Validación de producto al agregar**: producto activo del mismo tenant.
6. **Log**: nuevas acciones `ITEM_AGREGADO`, `ITEM_MODIFICADO`, `ITEM_QUITADO` en `ot_log.accion` (String(50), sin cambio de esquema). Cantidades formateadas sin ceros sobrantes (20.000 → 20).
7. **Frontend**: en la card "Ítems" del detalle de OT, si la OT es editable (estado no final y OP PLANIFICADA o sin OP) se muestran: ✏️ editar cantidad (inline), 🗑️ quitar (con confirmación; deshabilitado si es el único ítem, con tooltip "cancele la OT") y "+ Agregar producto" (reutiliza el patrón de selector de productos de la pantalla `nueva`). El backend sigue siendo la fuente de verdad de la regla.

## Risks / Trade-offs

- **OT divergente de su cotización**: aceptado; el log deja constancia.
- **Carrera con finalización de la OP**: la validación y el cambio ocurren en la misma transacción; si la OP se finaliza justo después, el cambio ya quedó aplicado antes. Riesgo bajo dado el flujo manual.
- **Emparejamiento por producto**: frágil si existieran ítems duplicados del mismo producto en OT antiguas; en ese caso se toma el primero y se deja nota en el log.
