# Spec Delta

## Purpose

Permite a los locales tomar ventas anticipadas a clientes con una fecha y hora comprometida de retiro o despacho, registrar sus pagos (total, abono o al retirar) y convertirlas en pedido al entregarlas, sin volver a digitar datos.

## ADDED Requirements

### Requirement: Disponibilidad por módulo
Las operaciones de pre-venta a clientes SHALL estar disponibles solo para tenants que tengan contratado el módulo `preventa_clientes`, que requiere los módulos `ventas` y `produccion`. Requieren un usuario autenticado y activo del tenant.

#### Scenario: Tenant sin el módulo
- **WHEN** un usuario de un tenant sin `preventa_clientes` llama a un endpoint de pre-venta a clientes
- **THEN** el sistema rechaza la solicitud indicando que el módulo no está contratado

#### Scenario: Activar el módulo sin producción
- **WHEN** en la consola de plataforma se intenta activar `preventa_clientes` para un tenant sin `produccion`
- **THEN** el sistema rechaza la activación indicando que falta el módulo `produccion`

### Requirement: Crear pre-venta
El sistema SHALL permitir crear una pre-venta con cliente, local donde se toma, local de retiro, modalidad (`RETIRO` o `DESPACHO`), fecha y hora comprometida, al menos un ítem (producto y cantidad > 0, precio vigente del local) y notas opcionales. Queda en estado `PREVENTA` con número correlativo del tenant.

#### Scenario: Pre-venta válida
- **WHEN** el usuario envía cliente, local, modalidad `RETIRO`, fecha comprometida mañana a las 10:00 y dos ítems
- **THEN** el sistema crea la pre-venta en estado `PREVENTA`, con número, total calculado con los precios del local y saldo igual al total menos lo abonado

#### Scenario: Fecha comprometida en el pasado
- **WHEN** la fecha y hora comprometida es anterior al momento actual
- **THEN** el sistema rechaza la pre-venta con un mensaje claro

#### Scenario: Despacho sin dirección
- **WHEN** la modalidad es `DESPACHO` y no se indica la dirección de entrega
- **THEN** el sistema rechaza la pre-venta indicando que falta la dirección

#### Scenario: Despacho a comuna sin tarifa
- **WHEN** la modalidad es `DESPACHO` y la comuna no tiene una tarifa de delivery activa (o no se indica)
- **THEN** el sistema rechaza la pre-venta indicando que a esa comuna solo hay retiro en tienda, también para un administrador

#### Scenario: Dirección en otra comuna
- **WHEN** la modalidad es `DESPACHO` y la verificación de la dirección (Mapbox) la ubica en una comuna distinta a la indicada
- **THEN** el sistema rechaza la pre-venta indicando la comuna real de la dirección

#### Scenario: Dirección no verificable
- **WHEN** la modalidad es `DESPACHO`, la comuna tiene tarifa y la dirección no se puede verificar
- **THEN** el sistema exige que el usuario confirme que la dirección está en esa comuna; con la confirmación acepta la pre-venta

#### Scenario: Costo de despacho desde la tarifa
- **WHEN** se acepta una pre-venta con despacho
- **THEN** el costo de despacho es el de la tarifa de la comuna (o cero si el monto de productos alcanza el mínimo de despacho gratis), sin importar el costo enviado por el navegador, igual que en la tienda online

#### Scenario: Medio de pago obligatorio
- **WHEN** se crea una pre-venta sin medio de pago
- **THEN** el sistema la rechaza; el medio elegido queda como forma de pago acordada y los pagos posteriores no lo cambian

#### Scenario: Medio a crédito
- **WHEN** el medio de pago es a plazo (p. ej. "Transferencia a 30 días")
- **THEN** solo se acepta si el cliente tiene límite de crédito y crédito disponible para el total, la pre-venta no lleva abono ni pagos con ese medio, y al salir la mercadería el saldo ocupa crédito del cliente y queda como cobro pendiente con vencimiento según el plazo del medio

#### Scenario: Despacho por hoja de ruta
- **WHEN** una pre-venta con despacho queda `LISTO`
- **THEN** aparece en la bandeja de Despacho junto a los pedidos confirmados, con su fecha comprometida, la dirección de despacho del pedido y el monto que debe cobrar el chofer; no se puede despachar ni entregar desde la pantalla de pre-ventas

#### Scenario: Salida y entrega en la hoja de ruta
- **WHEN** la hoja de ruta que la lleva sale
- **THEN** se descuenta el stock del local de producción (y el crédito del cliente si es a crédito) y la pre-venta pasa a `EN_RUTA`; cuando el chofer la marca entregada pasa a `ENTREGADO` aunque quede saldo, que se cobra después desde la pre-venta (filtro "Entregadas con saldo")

#### Scenario: Cancelar una pre-venta en hoja de ruta
- **WHEN** se intenta cancelar una pre-venta asignada a una hoja de ruta
- **THEN** el sistema lo rechaza hasta que se quite de la hoja; al eliminar la hoja, la pre-venta vuelve a `LISTO`

#### Scenario: Sin comunas con despacho
- **WHEN** el tenant no tiene tarifas de delivery activas
- **THEN** el formulario de pre-venta solo ofrece retiro en tienda

### Requirement: Pre-venta no descuenta stock
Una pre-venta SHALL NOT descontar inventario mientras no se entregue. Tampoco exige stock disponible al crearla, porque el producto se fabrica para la fecha comprometida.

#### Scenario: Crear pre-venta sin stock
- **WHEN** se crea una pre-venta de un producto con stock 0 en el local de retiro
- **THEN** la pre-venta se crea y el inventario no cambia

### Requirement: Registro de pagos de la pre-venta
El sistema SHALL permitir registrar uno o más pagos sobre una pre-venta no cancelada, cada uno con monto > 0, medio de pago, tipo (`ABONO` o `SALDO`) y usuario. El saldo es el total menos la suma de pagos vigentes; un pago no puede dejar el saldo negativo.

#### Scenario: Abono parcial
- **WHEN** sobre una pre-venta de $20.000 se registra un abono de $10.000 en efectivo
- **THEN** la pre-venta queda con abonado $10.000 y saldo $10.000, y no se marca como pagada

#### Scenario: Pago total al reservar
- **WHEN** se registra un pago igual al total
- **THEN** el saldo queda en 0 y la pre-venta se marca como pagada

#### Scenario: Pago que excede el saldo
- **WHEN** se intenta registrar un pago mayor que el saldo pendiente
- **THEN** el sistema rechaza el pago

#### Scenario: Pago en efectivo con caja abierta
- **WHEN** se registra un pago y el usuario tiene un turno de caja abierto en el local
- **THEN** el pago queda asociado a ese turno y aparece en las operaciones de la caja

### Requirement: Hora de corte
Cada tenant SHALL tener una hora de corte configurable (por defecto 14:00). Pasada la hora de corte del día D, las pre-ventas con fecha comprometida D+1 quedan cerradas: no se crean, editan ítems ni cancelan, salvo un usuario administrador.

#### Scenario: Crear pre-venta para mañana después del corte
- **WHEN** a las 15:00 un usuario sin rol administrador crea una pre-venta con compromiso para mañana y el corte es 14:00
- **THEN** el sistema la rechaza indicando que el día está cerrado y sugiere la fecha más próxima disponible

#### Scenario: Pre-venta para pasado mañana después del corte
- **WHEN** a las 15:00 se crea una pre-venta con compromiso para pasado mañana
- **THEN** el sistema la acepta

#### Scenario: Administrador después del corte
- **WHEN** un administrador modifica los ítems de una pre-venta de mañana después del corte
- **THEN** el sistema acepta el cambio y el plan de producción de esa fecha lo refleja

### Requirement: Editar pre-venta abierta
El sistema SHALL permitir editar ítems, cantidades, fecha comprometida, modalidad y notas de una pre-venta en estado `PREVENTA`, respetando la hora de corte. Al editar se recalculan total y saldo; si el nuevo total es menor que lo abonado, el sistema rechaza el cambio.

#### Scenario: Agregar ítem
- **WHEN** se agrega un ítem a una pre-venta en `PREVENTA` antes del corte
- **THEN** el total y el saldo se recalculan

#### Scenario: Editar pre-venta ya en preparación
- **WHEN** se intenta editar una pre-venta en `EN_PREPARACION`
- **THEN** el sistema lo rechaza

### Requirement: Ciclo de estados de la pre-venta
Una pre-venta SHALL seguir el ciclo `PREVENTA` → `EN_PREPARACION` (su producción quedó en una OP) → `LISTO` (las OP vinculadas finalizaron) → `ENTREGADO`, o `EN_RUTA` → `ENTREGADO` si es despacho. Puede pasar a `CANCELADO` desde `PREVENTA`, `EN_PREPARACION` o `LISTO`.

#### Scenario: OP finalizada
- **WHEN** se finalizan todas las OP vinculadas a una pre-venta en `EN_PREPARACION`
- **THEN** la pre-venta pasa a `LISTO`

#### Scenario: Marcar lista manualmente
- **WHEN** un administrador marca como `LISTO` una pre-venta en `EN_PREPARACION`
- **THEN** el sistema acepta el cambio y deja registro del usuario

### Requirement: Entrega y conversión en pedido
Al entregar una pre-venta en `LISTO` (o `EN_RUTA`), el sistema SHALL exigir que el saldo quede en 0, registrando en el mismo acto el pago del saldo si corresponde, descontar el inventario del local de producción del tenant (donde quedó lo producido) y dejarla en `ENTREGADO` como un pedido más, con el registro de quién entregó y quién retiró.

#### Scenario: Retiro con saldo pendiente
- **WHEN** se entrega una pre-venta con saldo $10.000 y se registra el pago del saldo con tarjeta
- **THEN** la pre-venta queda `ENTREGADO`, pagada, con el stock descontado del local de producción

#### Scenario: Entrega sin pagar el saldo
- **WHEN** se intenta entregar una pre-venta con saldo > 0 sin registrar el pago
- **THEN** el sistema rechaza la entrega

#### Scenario: Stock insuficiente al entregar
- **WHEN** el local de producción no tiene stock suficiente de algún ítem al entregar
- **THEN** el sistema rechaza la entrega indicando los productos faltantes

### Requirement: Cancelación con devolución
El sistema SHALL permitir cancelar una pre-venta no entregada, con un motivo obligatorio. Si tiene pagos, el usuario indica si se devuelven; la devolución se registra como un pago negativo del mismo medio y queda en la caja si hay turno abierto.

#### Scenario: Cancelar con abono devuelto
- **WHEN** se cancela una pre-venta con abono de $10.000 indicando devolución
- **THEN** la pre-venta queda `CANCELADO`, se registra la devolución de $10.000 y no se descuenta stock

#### Scenario: Cancelar sin devolver abono
- **WHEN** se cancela indicando que el abono no se devuelve
- **THEN** la pre-venta queda `CANCELADO` y el abono se conserva con el motivo registrado

### Requirement: Listado de pre-ventas
El sistema SHALL listar las pre-ventas del tenant filtrables por fecha comprometida, local de retiro, estado y cliente, mostrando número, cliente, fecha y hora comprometida, total, abonado, saldo y estado.

#### Scenario: Pre-ventas para retirar hoy en un local
- **WHEN** el usuario filtra por fecha comprometida hoy y su local
- **THEN** el sistema devuelve solo esas pre-ventas, ordenadas por hora comprometida

### Requirement: Comprobante de pre-venta
El sistema SHALL generar un comprobante imprimible de la pre-venta con número, cliente, local y modalidad, fecha y hora comprometida, ítems, total, abonado y saldo.

#### Scenario: Imprimir comprobante tras abonar
- **WHEN** el usuario imprime el comprobante de una pre-venta con abono
- **THEN** el comprobante muestra total, abonado y saldo pendiente

### Requirement: Ventas no cuentan pre-ventas sin entregar
Los reportes y dashboards de ventas SHALL excluir las pre-ventas que no están en `ENTREGADO`. Al entregarse, cuentan como venta de la fecha de entrega.

#### Scenario: Dashboard del día con pre-ventas abiertas
- **WHEN** hoy se crearon pre-ventas por $50.000 que se retiran mañana
- **THEN** las ventas de hoy no incluyen esos $50.000
