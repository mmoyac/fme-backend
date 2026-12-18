# Design

## Context

- `pedidos` ya tiene cliente, local, `local_despacho_id`, `medio_pago_id`, `es_pagado`, `modalidad_entrega`, comuna, costo de delivery, `fecha_entrega` (momento real de la entrega, junto a `entregado_por_id` y `retirado_por_*`) e `inventario_descontado`. No existe una fecha comprometida ni registro de pagos parciales: solo `es_pagado` y, para medios diferidos, `cobros_pendientes`.
- `estados_pedido` es una tabla global con `PENDIENTE`, `CONFIRMADO`, `EN_PREPARACION`, `EN_RUTA`, `ENTREGADO`, `CANCELADO` y `PREVENTA` (este último lo usa la pre-venta de carnes, `routers/preventa.py`, tipo de pedido `CAJAS_VARIABLES`, módulo `preventa`).
- Producción: `ordenes_produccion` (estado string `PLANIFICADA`/`FINALIZADA`, `local_id`, `fecha_programada`) y `detalle_orden_produccion`. Finalizar (`POST /api/produccion/ordenes/{id}/finalizar`) descuenta insumos y suma producto terminado en el local de la OP. Las OP no se cancelan; se eliminan (`DELETE /ordenes/{id}`).
- Recetas: la cantidad del ingrediente es un factor por unidad producida; los productos cuyo tipo tiene `afecta_inventario = false` (operacionales) se costean pero no manejan stock.
- Entrega existente: `POST /api/pedidos/{id}/retiro` (retiro en local) y el flujo de despacho (`EN_RUTA`). Descuento de inventario centralizado en `routers/pedidos.py` según el tipo de pedido (`PRODUCTOS` o `CAJAS_VARIABLES`).
- Caja: `operaciones_caja` admite `pedido_id` y `medio_pago_id` asociados a un `turno_caja`.

## Goals / Non-Goals

**Goals:**
- Reutilizar `pedidos` y su flujo de entrega: la pre-venta es un pedido en otro estado, no una entidad paralela.
- Mantener intacta la pre-venta de carnes.
- Calcular el plan siempre en vivo (sin tablas de plan persistidas) para que refleje los cambios del administrador.

**Non-Goals:**
- Pronóstico de demanda, stock objetivo por local o reposición de mostrador.
- Generar órdenes de compra desde el faltante de insumos (solo se informa).
- Pre-venta desde la tienda online y notificaciones por email (n8n).

## Decisions

### D1. Pre-venta = `Pedido` con `tipo_pedido = PRODUCTOS` en estado `PREVENTA` + `fecha_compromiso`
Se agrega `pedidos.fecha_compromiso` (timestamptz, nullable, indexado). Una pre-venta a cliente es un pedido de tipo `PRODUCTOS` con `fecha_compromiso` no nula. La pre-venta de carnes se distingue por el tipo `CAJAS_VARIABLES`, y ambos módulos filtran siempre por tenant y tipo.
- *Alternativa descartada:* una tabla `preventas` que se copia a `pedidos` al entregar. Duplica cliente, ítems y pagos, y obliga a sincronizar.
- *Alternativa descartada:* un estado nuevo `PREVENTA_CLIENTE`. Los estados son globales, y `PREVENTA` ya significa "aún no es venta".

### D2. Estado nuevo `LISTO`
Se inserta `LISTO` ("Listo para retiro", `es_final = false`) en `estados_pedido` vía migración. `EN_PREPARACION` se reutiliza para "en una OP".

### D3. Tabla `pagos_pedido`
`id, tenant_id, pedido_id, tipo (ABONO|SALDO|DEVOLUCION), monto (Numeric, negativo en DEVOLUCION), medio_pago_id, turno_caja_id (nullable), usuario_id, fecha, observaciones`. El saldo se calcula como `monto_total + costo_delivery (si aplica) − Σ pagos`. `es_pagado` se sincroniza (true cuando el saldo es 0) para no romper reportes existentes, y `medio_pago_id` del pedido toma el del último pago. Si el usuario tiene turno de caja abierto en el local, se crea además una `operaciones_caja` con el mismo monto y medio de pago.
- *Alternativa descartada:* usar `cobros_pendientes`. Modela deudas a plazo, no abonos, y no registra el medio de pago de cada cobro.

### D4. Hora de corte y local de producción en `tenants`
Columnas `tenants.preventa_hora_corte` (Time, default `14:00`) y `tenants.preventa_local_produccion_id` (FK a locales, nullable). Se editan desde la configuración del tenant en el backoffice. La comparación usa la zona horaria `America/Santiago`. La regla: una pre-venta con compromiso en la fecha F está cerrada si `ahora ≥ (F − 1 día) a la hora de corte`. Así cubre también pre-ventas para el mismo día.
- *Alternativa descartada:* `configuracion_landing`. Es configuración de la tienda pública.

### D5. Vínculo pre-venta ↔ OP: tabla `preventa_orden_produccion`
`(pedido_id, orden_produccion_id)`, con PK compuesta. Una pre-venta puede quedar en varias OP (OP adicional), y una OP cubre muchas pre-ventas. Al finalizar una OP, el hook en `finalizar_orden` busca las pre-ventas vinculadas y pasa a `LISTO` las que tengan todas sus OP finalizadas. Al eliminar una OP, sus vínculos se borran y las pre-ventas en `EN_PREPARACION` sin otras OP vuelven a `PREVENTA`. El hook vive en un servicio `services/preventa_clientes.py`, llamado desde `produccion.py` solo si el tenant tiene el módulo.

### D6. Plan calculado en vivo
`GET /api/plan-produccion?fecha=YYYY-MM-DD` agrega en SQL (`GROUP BY producto_id`, con desglose por local) las pre-ventas en `PREVENTA` de la fecha, cruza con `inventario` del local de producción y explota recetas activas (excluyendo ingredientes con tipo `afecta_inventario = false`) para los insumos. `POST /api/plan-produccion/generar` recibe `fecha` y `[{producto_id, cantidad}]`, crea la OP y los vínculos en una transacción, y pasa a `EN_PREPARACION` las pre-ventas consideradas (las que estaban en `PREVENTA` al consultar, enviadas como `pedido_ids` para evitar carreras). Todas las consultas en una o pocas queries: no repetir N+1.

### D7. Entrega reutiliza el flujo existente
`POST /api/preventa-clientes/{id}/entregar` acepta el pago del saldo opcional y los datos de retiro. En una transacción: registra el pago, valida saldo 0, llama a la misma función de descuento de inventario que usan los pedidos (`PRODUCTOS`) con `local_despacho_id` = local de producción y aplica la lógica de `marcar_pedido_retirado` (o deja `EN_RUTA` si es despacho, para que siga el flujo de despacho). La lógica de retiro se extrae a un servicio compartido en vez de duplicarla.

### D8. Exclusión en reportes de ventas
Las ventas se filtran por estado: se revisan dashboard, reportes, comisiones y listados de pedidos para excluir `PREVENTA`, `EN_PREPARACION` (con `fecha_compromiso`) y `LISTO`. En el listado general de pedidos se agrega un filtro "Pre-ventas" y por defecto se ocultan las no entregadas. Para la fecha de venta de una pre-venta entregada se usa `fecha_entrega`.

### D9. Módulo `preventa_clientes`
Se registra en `utils/modulos.py` como "Pre-venta a clientes", con `REQUIERE = {ventas, produccion}` y las rutas del menú `/admin/preventas` y `/admin/produccion/plan`. Los routers nuevos se montan con `require_modulo("preventa_clientes")`. Todos los endpoints son `def` síncronos (BD síncrona; ver incidente del event loop).

### D10. Backoffice
- `/admin/preventas`: lista con filtros (fecha, local, estado), formulario de creación (cliente con búsqueda existente, ítems con precio del local, fecha y hora, modalidad, abono inicial opcional), detalle con pagos, botones Registrar pago, Entregar, Cancelar e Imprimir comprobante. El bloqueo por hora de corte se muestra en pantalla; la validación real vive en el backend.
- `/admin/produccion/plan`: selector de fecha (por defecto mañana), tabla de productos (demanda, stock, sugerido editable), tabla de insumos con faltantes resaltados, desglose por local y botón "Generar OP".
- El comprobante es una vista imprimible HTML, con el mismo patrón que las etiquetas y las boletas existentes.

## Risks / Trade-offs

- [Reportes que hoy cuentan todos los pedidos no cancelados incluirían pre-ventas] → D8 con revisión explícita de cada consulta de ventas (tarea dedicada) y prueba con datos de pre-venta en local.
- [Confusión con la pre-venta de carnes por compartir `PREVENTA`] → Filtrar siempre por tipo de pedido; el router de carnes ya opera solo sobre `CAJAS_VARIABLES`. Verificar que su listado no traiga pre-ventas de `PRODUCTOS`.
- [Carrera entre crear pre-venta y generar OP] → La generación recibe la lista explícita de `pedido_ids`; las que no estaban siguen en `PREVENTA` y aparecen como demanda pendiente.
- [El producto se produce en la central pero se retira en otro local] → Lo producido para pre-ventas nunca entra al stock del local de retiro: al entregar se descuenta del local de producción (`local_despacho_id`). Así no hace falta una transferencia por cada pre-venta y el stock de mostrador del local no se mezcla. El traslado físico va con el despacho diario a los locales. Se documenta en la capacitación.
- [Abonos en efectivo sin turno de caja abierto] → El pago se registra igual en `pagos_pedido` sin `turno_caja_id`; el backoffice advierte que no queda en caja.

## Migration Plan

1. Migración Alembic (depende del head actual): `pedidos.fecha_compromiso` + índice, tabla `pagos_pedido`, tabla `preventa_orden_produccion`, columnas en `tenants`, insert idempotente del estado `LISTO`. El downgrade revierte todo (borra `LISTO` solo si no hay pedidos que lo usen).
2. Deploy normal (push a main → entrypoint corre migraciones). El módulo queda inactivo hasta activarlo para el tenant 1 desde la consola y configurar el local de producción.
3. Rollback: desactivar el módulo. Los datos quedan, pero no son accesibles.

## Open Questions

- Texto y formato del comprobante (logo, datos legales): se ajusta al implementar con el usuario, sin cambiar las specs.
