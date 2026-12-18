# Proposal

## Why

Masas Estación produce de forma centralizada para el día siguiente, pero hoy no tiene cómo tomar ventas anticipadas a clientes ni cómo saber, a partir de ellas, qué debe producir. La pre-venta de carnes (cajas de peso variable) resuelve otro problema —reservar producto que ya existe— y no sirve para planificar producción. Se necesita una pre-venta orientada al cliente que, al consolidarse, entregue el plan de producción del día y que después se convierta en pedido sin volver a digitar nada.

## What Changes

- Nueva **pre-venta a cliente** (módulo contratable `preventa_clientes`): se registra en el local como un `Pedido` en estado `PREVENTA`, con cliente, local de retiro, modalidad (retiro o despacho), **fecha y hora comprometida** (nuevo campo `fecha_compromiso`), ítems y forma de pago.
- **Pago flexible**, cubriendo las tres prácticas habituales: pago total al reservar, abono parcial con saldo al retirar, o todo al retirar. Se registran los pagos del pedido (abonos y saldo) y se calcula el saldo pendiente.
- La pre-venta **no descuenta stock** mientras no se entrega.
- **Hora de corte por tenant** (por ejemplo, 14:00): pasada la hora, las pre-ventas con compromiso al día siguiente quedan cerradas para el local; solo un administrador puede modificarlas.
- Nueva pantalla **Plan de producción**: para una fecha de compromiso, consolida las pre-ventas por producto, resta el stock disponible en el local de producción, muestra la cantidad a producir y el faltante de insumos según recetas, y **genera las órdenes de producción** (OP).
- **Ciclo de vida**: `PREVENTA` → `EN_PREPARACION` (OP generada) → `LISTO` (nuevo estado, producto disponible) → `ENTREGADO`; o `CANCELADO`, con registro de la devolución del abono si corresponde.
- **Conversión en pedido** al entregar: se descuenta stock, se cobra el saldo y se usa el flujo de entrega existente (`EN_RUTA` para despacho).
- **Comprobante de pre-venta** para el cliente (impreso), con número, fecha y hora de retiro, total, abonado y saldo.
- Fuera de alcance: reposición de stock de los locales (se sigue haciendo con solicitudes de transferencia), personalización de productos, pre-venta desde la tienda online y notificaciones por email.

## Capabilities

### New Capabilities
- `preventa-clientes`: venta anticipada a clientes con fecha comprometida, pagos parciales, hora de corte, ciclo de estados y conversión en pedido al entregar.
- `plan-produccion`: consolidación de la demanda comprometida por fecha y producto, cálculo de lo que hay que producir y del faltante de insumos, y generación de órdenes de producción.

### Modified Capabilities
<!-- Ninguna: `recetas` se consume sin cambiar sus requisitos. -->

## Impact

- **fme-backend**: migración (columna `pedidos.fecha_compromiso`, tabla `pagos_pedido`, estado `LISTO` en `estados_pedido`, columnas `tenants.preventa_hora_corte` y `tenants.preventa_local_produccion_id`, tabla de vínculo pre-venta–OP); nuevo módulo `preventa_clientes` en `utils/modulos.py` (requiere `ventas` y `produccion`); nuevos routers `preventa_clientes` y `plan_produccion`; ajuste en la finalización de OP para pasar a `LISTO` las pre-ventas vinculadas; los reportes y dashboards de ventas deben excluir los pedidos en `PREVENTA`, `EN_PREPARACION` y `LISTO` que provienen de pre-venta y aún no se entregan.
- **fme-backoffice**: pantallas "Pre-ventas" (crear, listar, registrar pagos, cancelar y entregar) y "Plan de producción"; comprobante imprimible; ítems de menú bajo el nuevo módulo.
- **Pre-venta de carnes** (`routers/preventa.py`, módulo `preventa`): no se modifica; comparte el estado `PREVENTA`, pero se distingue por tipo de pedido y módulo.
- **Capacitación**: no hay lecciones de ventas ni de producción todavía; al implementar, crear la lección de pre-venta y plan de producción (regla del centro de capacitación).
