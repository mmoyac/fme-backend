# Spec Delta: ordenes-compra

## Purpose

Registra en el sistema lo que el negocio le pide a cada proveedor, para que la recepción
de mercadería y la factura se controlen contra lo solicitado y no contra lo que llegue.

## ADDED Requirements

### Requirement: Solo el administrador gestiona órdenes de compra

El sistema SHALL permitir crear, editar, emitir, cerrar y anular órdenes de compra solo
a usuarios con rol administrador (o superadmin). Las OC SHALL estar aisladas por tenant.

#### Scenario: Vendedora intenta crear una OC

- **WHEN** un usuario con rol distinto de administrador hace `POST /api/ordenes-compra/`
- **THEN** el sistema responde `403` y no crea nada

#### Scenario: OC de otro tenant

- **WHEN** un usuario consulta una OC que pertenece a otro tenant
- **THEN** el sistema responde `404` "Orden de compra no encontrada"

### Requirement: Crear y editar orden de compra en borrador

El sistema SHALL permitir crear una OC con `proveedor_id`, `local_id` (local de entrega),
`fecha_entrega_esperada` opcional, `notas` opcional y al menos una línea con
`producto_id`, `cantidad` (en unidad de compra del producto, > 0) y `precio_unitario`
acordado (≥ 0). La OC nace en estado `BORRADOR` con un número correlativo único por
tenant con formato `OC-000001`. Una OC en `BORRADOR` se puede editar por completo. Un
producto no puede repetirse en la misma OC.

#### Scenario: Crear OC

- **WHEN** el admin crea una OC válida
- **THEN** el sistema la guarda en `BORRADOR`, le asigna el siguiente correlativo del
  tenant y calcula `monto_total` = suma de `cantidad × precio_unitario`

#### Scenario: Producto repetido

- **WHEN** el admin envía dos líneas con el mismo `producto_id`
- **THEN** el sistema responde `400` indicando el producto repetido

#### Scenario: Editar OC emitida

- **WHEN** el admin intenta editar las líneas de una OC que no está en `BORRADOR`
- **THEN** el sistema responde `400` "Solo se puede editar una orden de compra en borrador"

### Requirement: Emitir orden de compra

El sistema SHALL permitir pasar una OC de `BORRADOR` a `EMITIDA`. Solo las OC emitidas
(o recibidas parcialmente) quedan disponibles para recepción en el local de entrega.

#### Scenario: Emitir OC

- **WHEN** el admin emite una OC en `BORRADOR`
- **THEN** la OC queda `EMITIDA` con fecha de emisión y aparece como pendiente de
  recepción en su local

### Requirement: PDF de la orden de compra y envío por WhatsApp

El sistema SHALL generar un PDF de una OC emitida con los datos del negocio, del
proveedor, el número de OC, fecha, local de entrega, fecha esperada, líneas (producto,
unidad de compra, cantidad, precio, subtotal), total y notas. El backoffice SHALL
ofrecer descargar el PDF y compartirlo por WhatsApp; el sistema no envía correos.

#### Scenario: Descargar PDF

- **WHEN** el admin solicita `GET /api/ordenes-compra/{id}/pdf` de una OC no anulada
- **THEN** el sistema responde un PDF con nombre `OC-000001.pdf`

#### Scenario: Compartir por WhatsApp desde el celular

- **WHEN** el admin pulsa "Enviar por WhatsApp" en un dispositivo que permite compartir archivos
- **THEN** el backoffice abre el menú de compartir del dispositivo con el PDF adjunto

#### Scenario: Compartir por WhatsApp sin soporte para adjuntar

- **WHEN** el dispositivo no permite compartir archivos
- **THEN** el backoffice descarga el PDF y abre WhatsApp con un mensaje para el teléfono
  del proveedor (si lo tiene) que indica el número de OC, para que el admin adjunte el PDF

### Requirement: Estados de recepción de la orden de compra

El sistema SHALL actualizar el estado de la OC según lo recibido: `RECIBIDA_PARCIAL`
si al menos una línea tiene cantidad aceptada menor que la pedida, y `RECIBIDA` si
todas las líneas tienen cantidad aceptada mayor o igual a la pedida. Las cantidades se
comparan en unidad de compra.

#### Scenario: Recepción completa

- **WHEN** se confirma una recepción y todas las líneas quedan cubiertas
- **THEN** la OC pasa a `RECIBIDA`

#### Scenario: Recepción incompleta

- **WHEN** se confirma una recepción y al menos una línea queda con saldo
- **THEN** la OC pasa a `RECIBIDA_PARCIAL` y sigue disponible para otra recepción

### Requirement: Cerrar con saldo y anular

El sistema SHALL permitir al admin cerrar una OC `RECIBIDA_PARCIAL` (estado `CERRADA`,
con motivo) para dar por terminado el saldo pendiente, y anular una OC en `BORRADOR` o
`EMITIDA` sin recepciones (estado `ANULADA`, con motivo). Una OC con recepciones no se
puede anular.

#### Scenario: Cerrar OC con saldo

- **WHEN** el admin cierra una OC `RECIBIDA_PARCIAL` indicando motivo
- **THEN** la OC queda `CERRADA` y deja de aparecer como pendiente de recepción

#### Scenario: Anular OC con recepciones

- **WHEN** el admin intenta anular una OC que ya tiene una recepción confirmada
- **THEN** el sistema responde `400` y no cambia nada

### Requirement: Informe de diferencias de la orden de compra

El sistema SHALL mostrar al admin, por cada línea de la OC: cantidad pedida, recibida,
rechazada (con motivos), aceptada y diferencia (faltante o sobrante); y aparte, los
productos recibidos fuera de la OC con su motivo y quién los recibió. Este informe SHALL
estar disponible solo para administradores.

#### Scenario: Ver diferencias

- **WHEN** el admin abre una OC con recepciones
- **THEN** ve cada línea con pedido, recibido, rechazado, aceptado y diferencia, las
  líneas con diferencia destacadas, y la lista de productos fuera de la OC

### Requirement: Listar y exportar órdenes de compra

El sistema SHALL listar las OC del tenant filtrables por estado, proveedor, local y
rango de fechas, y SHALL exportar a Excel las OC que se ven con los filtros aplicados (`.xlsx`) con una hoja de
cabeceras (número, fecha, proveedor, local, estado, total) y una hoja de detalle
(número de OC, producto, pedido, aceptado, rechazado, diferencia, precio, subtotal).

#### Scenario: Exportar OC

- **WHEN** el admin pulsa "Exportar a Excel" en el listado de OC con filtros aplicados
- **THEN** descarga un archivo `ordenes_compra_AAAA-MM-DD.xlsx` con solo las OC que
  cumplen los filtros
