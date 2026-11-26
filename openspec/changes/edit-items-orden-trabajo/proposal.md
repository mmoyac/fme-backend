# Proposal

## Why

Una vez creada, una Orden de Trabajo (OT) no permite modificar sus ítems: solo local, fecha y notas. El cliente creó la OT `MASAS-ESTACION-OT-2026-00027` con 2 productos y necesita quitar uno; hoy la única salida es cancelar la OT y crear otra, lo que pierde trazabilidad y genera números de OT innecesarios.

## What Changes

- Nuevos endpoints para administrar los ítems de una OT existente: **agregar** un producto, **cambiar la cantidad** de un ítem y **quitar** un ítem.
- La edición solo se permite mientras la OT no esté en estado final (CERRADA/CANCELADA) y, si tiene una Orden de Producción (OP) vinculada, mientras esa OP siga `PLANIFICADA` (aún no se descuentan insumos ni se registra producción).
- Cada cambio se **sincroniza con la OP vinculada** (`detalles_orden_produccion`) para que OT y OP no queden desalineadas.
- No se permite quitar el último ítem: la OT debe cancelarse en ese caso.
- Cada cambio queda registrado en el historial de la OT (`ot_log`) con usuario y detalle legible (ej. "Se quitó 12 congeladas (×20)").
- Mismas reglas de permisos que crear una OT: el rol `produccion` no puede editar; una OT tipo OP requiere rol administrador.
- Backoffice: en el detalle de la OT, botones para quitar y editar cantidad por ítem, y para agregar un producto con autocompletado.

## Capabilities

### New Capabilities
- `ordenes-trabajo`: administración de Órdenes de Trabajo; este change introduce los requisitos de edición de ítems posterior a la creación y su sincronización con la OP vinculada.

### Modified Capabilities
<!-- ninguna -->

## Impact

- **Backend**: `routers/ordenes_trabajo.py` (3 endpoints nuevos), `schemas/orden_trabajo.py` (schemas de ítem para alta/edición). Sin migraciones: se reutilizan `ot_items`, `detalles_orden_produccion` y `ot_log`.
- **Backoffice**: `app/admin/produccion/ordenes-trabajo/[id]/page.tsx` y su cliente API.
- **Cotización / pedido de origen**: no se modifican; la OT puede quedar distinta a la cotización que la originó (queda explicado en el log).
- **Capacitación**: no hay lecciones del módulo de producción/OT en `fme-backend/capacitacion/`; sin lecciones afectadas.
