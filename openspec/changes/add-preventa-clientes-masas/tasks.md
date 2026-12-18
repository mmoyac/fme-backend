# Tasks

## 1. Modelo de datos y migración (fme-backend)

- [x] 1.1 Agregar a `database/models.py`: `Pedido.fecha_compromiso` (indexado), modelos `PagoPedido` y `PreventaOrdenProduccion`, y en `Tenant` `preventa_hora_corte` y `preventa_local_produccion_id`. Verificar: la API levanta sin errores en el contenedor `fme-backend`
- [x] 1.2 Migración Alembic (sobre el head actual) con columnas, tablas, índice e insert idempotente del estado `LISTO`; downgrade completo. Verificar: `alembic upgrade head` y `alembic downgrade -1` + `upgrade head` en el contenedor sin errores
- [x] 1.3 Registrar el módulo `preventa_clientes` en `utils/modulos.py` (nombre, `REQUIERE = {ventas, produccion}`, hrefs `/admin/preventas` y `/admin/produccion/plan`). Verificar: activar el módulo sin `produccion` desde la consola es rechazado

## 2. Servicio y API de pre-venta (fme-backend)

- [x] 2.1 `services/preventa_clientes.py`: cálculo de saldo, regla de hora de corte (America/Santiago, bypass admin) y transiciones de estado. Verificar: pruebas unitarias de la regla de corte (antes/después, D+1, D+2, admin)
- [x] 2.2 Schemas y router `routers/preventa_clientes.py` (`def` síncronos, montado con `require_modulo("preventa_clientes")`): crear, listar con filtros, obtener y editar en `PREVENTA`. Verificar: crear/editar desde `/docs` y ver total y saldo correctos; fecha pasada, despacho sin dirección o a comuna sin tarifa son rechazados; el despacho valida comuna con Mapbox y toma el costo de la tarifa (mismas reglas que la tienda)
- [x] 2.3 Endpoint de registro de pagos (ABONO/SALDO) con operación de caja si hay turno abierto y sincronización de `es_pagado`/`medio_pago_id`. Verificar: un abono deja el saldo parcial y aparece en la caja; un pago mayor al saldo es rechazado
- [x] 2.4 Extraer la lógica de `marcar_pedido_retirado` a un servicio compartido sin cambiar su comportamiento. Verificar: el retiro de un pedido normal sigue funcionando igual
- [x] 2.5 Endpoint `entregar`: pago del saldo opcional, validación saldo 0, descuento de inventario desde el local de producción, `ENTREGADO` (retiro) o `EN_RUTA` (despacho). Verificar: entrega con saldo pagado descuenta stock de la central; sin pagar o sin stock es rechazada
- [x] 2.6 Endpoint `cancelar` con motivo y devolución opcional (pago `DEVOLUCION` negativo + caja). Verificar: cancelar con devolución deja el saldo devuelto registrado y no toca el stock
- [x] 2.7 Endpoint para marcar `LISTO` manualmente (solo admin). Verificar: un usuario no admin recibe 403

## 3. Plan de producción (fme-backend)

- [x] 3.1 Router `routers/plan_produccion.py`: `GET ?fecha=` con demanda por producto y por local, stock del local de producción, sugerido, advertencia sin receta e insumos (requerido/disponible/faltante, excluyendo los de tipo que no afecta inventario), en pocas queries. Verificar: con pre-ventas de prueba los números cuadran a mano y el log no muestra N+1
- [x] 3.2 `POST /generar` con cantidades y `pedido_ids`: crea la OP `PLANIFICADA` en el local de producción, vínculos y paso a `EN_PREPARACION`; si todo está cubierto, pasa a `LISTO` sin crear OP. Verificar: la OP aparece en Producción y las pre-ventas cambian de estado
- [x] 3.3 Hooks en `routers/produccion.py`: al finalizar una OP, pasar a `LISTO` las pre-ventas con todas sus OP finalizadas; al eliminarla, devolverlas a `PREVENTA`. Verificar: finalizar y eliminar una OP de prueba produce los cambios de estado esperados
- [x] 3.4 Configuración del tenant: exponer y editar `preventa_hora_corte` y `preventa_local_produccion_id` (solo admin). Verificar: el plan sin local configurado devuelve un error claro

## 4. Exclusión de pre-ventas en ventas (fme-backend)

- [x] 4.1 Revisar dashboard, reportes, comisiones, cobranza y listado de pedidos para excluir pre-ventas no entregadas, usando `fecha_entrega` como fecha de venta de las entregadas. Agregar el filtro "Pre-ventas" al listado de pedidos. Verificar: crear una pre-venta hoy no cambia las ventas del día; al entregarla sí suma
- [x] 4.2 Confirmar que la pre-venta de carnes (`routers/preventa.py`) solo lista `CAJAS_VARIABLES`. Verificar: una pre-venta de cliente no aparece en `/api/preventa/`

## 5. Backoffice (fme-backoffice)

- [x] 5.1 Ítems de menú "Pre-ventas" y "Plan de producción" bajo el módulo `preventa_clientes`. Verificar: solo se ven con el módulo activo
- [x] 5.2 Página `/admin/preventas`: listado con filtros, creación (cliente, ítems con precio del local, fecha y hora, modalidad, abono inicial) y aviso de día cerrado por corte. Verificar: crear una pre-venta con abono desde la UI
- [x] 5.3 Detalle de pre-venta: pagos, Registrar pago, Entregar, Cancelar (con devolución) e Imprimir comprobante (vista HTML imprimible). Verificar: ciclo completo en local, de pre-venta a entregado
- [x] 5.4 Página `/admin/produccion/plan`: fecha (por defecto mañana), tabla de productos con sugerido editable, insumos con faltantes resaltados, desglose por local y botón Generar OP. Verificar: generar la OP desde la UI y verla en Producción
- [x] 5.5 Configuración del tenant: hora de corte y local de producción. Verificar: el cambio se refleja en la validación del corte
- [x] 5.6 Responsive y tema: las pantallas nuevas funcionan en móvil y en tema claro/oscuro. Verificar: revisión visual en ancho de móvil

## 6. Capacitación

- [x] 6.1 Crear la lección de pre-venta y plan de producción en `capacitacion/` (desde `_plantilla.html`): tomar una pre-venta, abonos, hora de corte, plan, OP y entrega. Explicar que lo producido se descuenta de la central. Con fecha de última revisión. Verificar: se ve en el visor del backoffice

## 7. Verificación integral

- [ ] 7.1 Prueba local end-to-end con el tenant 1: activar el módulo, configurar el local de producción, crear 3 pre-ventas (total, abono, sin pago) para mañana, probar el corte, generar la OP, finalizarla, entregar las tres y cancelar una adicional con devolución. Verificar: estados, caja, stock y ventas del día correctos; el usuario da OK antes del push

## Workflow follow-up

- Push a main (deploy a prod) solo después del OK del usuario en local.
- Activar el módulo `preventa_clientes` para el tenant 1 en prod y configurar la hora de corte y el local de producción.
- Archivar el change solo con el OK del usuario.
