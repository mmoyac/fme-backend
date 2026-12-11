# Design

## Context

- `Compra` + `DetalleCompra` hoy representan a la vez el documento del proveedor y el
  ingreso a stock. `POST /api/compras/{id}/recibir` suma stock (con
  `factor_conversion_compra`), registra costo promedio (`registrar_entrada_costo`) y
  actualiza `precio_compra`. `DetalleCompra.precio_unitario` es **neto y por unidad de
  compra**.
- `TipoProducto.afecta_inventario` ya distingue insumos físicos de operacionales
  (arriendo, luz, HH); es la regla para la obligatoriedad de OC.
- Roles: `utils/permisos.require_roles(ROLES_ADMIN)`; alcance por local:
  `utils/alcance_local.exigir_local / local_de_alcance`.
- Ya instalados: `reportlab` (PDF, usado en `preventa.py`) y `openpyxl` vía
  `utils/excel.generar_xlsx` (una sola hoja).
- Regla del proyecto: endpoints `def` síncronos (nunca `async def` con BD síncrona).
- Cuatro changes abiertos modifican requisitos de `compras`; este solo agrega.

## Goals / Non-Goals

**Goals:**
- Una OC es la única puerta de entrada al stock de productos inventariables.
- La vendedora nunca recibe del backend cantidades pedidas ni precios en el flujo de recepción.
- Reutilizar exactamente la lógica actual de ingreso a stock y costeo.

**Non-Goals:**
- Aprobación de OC en varios niveles, pedidos sugeridos por stock mínimo, envío de
  correo o integración con el SII/DTE del proveedor.
- Devoluciones a proveedor o notas de crédito como documento (solo se registra la
  observación en la conciliación).
- Modo offline de la recepción (se puede agregar después, siguiendo el patrón de ventas offline).

## Decisions

### D1. Modelo de datos: OC y recepción separadas de la compra

Tablas nuevas:

- `ordenes_compra`: `tenant_id`, `numero` (int, único por tenant), `proveedor_id`,
  `local_id`, `estado`, `fecha_entrega_esperada`, `notas`, `creado_por_id`,
  `emitida_at`, `cerrada_at`, `motivo_cierre`, `monto_total`.
- `detalles_orden_compra`: `orden_compra_id`, `producto_id` (único por OC),
  `cantidad` (unidad de compra), `precio_unitario` (neto).
- `recepciones_oc`: `orden_compra_id`, `local_id`, `recibido_por_id`, `estado`
  (`EN_REVISION`, `CONFIRMADA`), `reconteo_usado` bool, `tipo_documento_id`,
  `numero_documento`, `notas`, `confirmada_at`, `compra_id` (FK a la compra generada).
- `detalles_recepcion_oc`: `recepcion_id`, `producto_id`, `detalle_oc_id` (null si fuera
  de OC), `cantidad_recibida`, `cantidad_rechazada`, `motivo_rechazo`, `motivo_fuera_oc`,
  `marcado_reconteo` bool.

Columnas nuevas en `compras`: `orden_compra_id` (nullable), `conciliada` bool,
`conciliacion_nota`, `conciliada_por_id`, `conciliada_at`.

*Por qué:* la compra sigue siendo el registro contable que ya consumen cuentas por
pagar, valorización y dashboard; la OC y la recepción son el control previo. *Alternativa
descartada:* agregar estados a `Compra` (`SOLICITADA` → `RECIBIDA`). Mezcla lo pedido con
lo recibido en las mismas filas, pierde la diferencia línea a línea y rompe los
consumidores que suponen que una compra es un documento de proveedor.

### D2. Recepción en dos pasos con reconteo único

1. `POST /api/ordenes-compra/{id}/recepciones` crea la recepción en `EN_REVISION` con el
   conteo. El backend compara cada línea contra el **saldo pendiente** (pedido − aceptado
   en recepciones anteriores) y responde solo la lista de productos que no cuadran
   (ids y nombres), nunca cantidades.
2. `POST /api/recepciones-oc/{id}/confirmar` con las cantidades corregidas de esos
   productos (si no había diferencias, se confirma sin cambios). Tras el reconteo ya no
   se piden más correcciones.

Ambos pasos guardan en BD, así que si se cae el celular la recepción en revisión se
retoma. Una OC solo admite una recepción `EN_REVISION` a la vez (409 si hay otra).

*Alternativa descartada:* un solo paso sin aviso. Se pierde la oportunidad de devolver
la mercadería al chofer mientras sigue en el local, que es el objetivo del cambio.

### D3. Respuestas "a ciegas" por esquema, no por rol

La vista de recepción usa un esquema Pydantic propio (`RecepcionOCVista`) que no tiene
campos de cantidad pedida, saldo ni precio. El detalle completo de la OC
(`OrdenCompraRead`) está protegido con `require_roles(ROLES_ADMIN)`. Así el ocultamiento
no depende de que el frontend no muestre un campo.

### D4. Servicio único de ingreso a stock

Extraer el cuerpo de `recibir_compra` a `services/ingreso_compra.py::ingresar_compra(db,
compra)` (stock + factor + costo promedio + `precio_compra`). Lo usan el endpoint actual
`/recibir` (compras `PENDIENTE` heredadas) y la confirmación de recepción, que crea la
`Compra` (`RECIBIDA`, `orden_compra_id`, líneas aceptadas > 0) y llama al servicio en la
misma transacción que actualiza el estado de la OC. Así no se duplica la regla del factor
ni la del costo promedio.

### D5. Obligatoriedad de OC

En `create_compra` y `update_compra` se cargan los productos de los detalles con su
`tipo_producto` (una consulta, sin N+1) y se responde 400 si alguno tiene
`afecta_inventario = True`, salvo que la compra ya exista con `orden_compra_id`
(las generadas por recepción no pasan por estos endpoints). El formulario "Nueva compra"
del backoffice filtra esos productos y muestra un enlace a "Nueva orden de compra".
`/recibir` no cambia, así las `PENDIENTE` heredadas siguen funcionando.

La corrección de cantidades en compras recibidas por admin (ya existente) se mantiene
para compras con OC, pero se registra en el informe de diferencias como ajuste.

### D6. Correlativo por tenant

`numero = max(numero) + 1` del tenant dentro de la transacción, con restricción única
`(tenant_id, numero)` y reintento ante `IntegrityError`. Se muestra como `OC-%06d`.

### D7. PDF y WhatsApp

PDF en backend con `reportlab.platypus` (mismo estilo que `preventa.py`), datos del
negocio desde la configuración del tenant. En el backoffice: `navigator.canShare({files})`
→ `navigator.share` con el PDF (en Android/iOS abre el selector y se elige WhatsApp).
Si no está disponible (escritorio): descargar el PDF y abrir
`https://wa.me/<telefono normalizado 56…>?text=…` (o `wa.me/?text=` sin teléfono).
`wa.me` no admite adjuntos, por eso el texto pide adjuntar el PDF descargado.

### D8. Excel con varias hojas

Agregar `generar_xlsx_hojas([(titulo, encabezados, filas, anchos, formatos), …])` en
`utils/excel.py`; `generar_xlsx` pasa a llamarla con una hoja (sin cambio para quienes
la usan). Endpoints `POST /api/compras/excel` y `POST /api/ordenes-compra/excel` con
`{ids: [...]}`: el backoffice filtra en el cliente y envía los ids visibles (mismo patrón
que clientes y compras por pagar), así el archivo coincide con la pantalla, incluida la
búsqueda libre. Ids de otro tenant se ignoran.

### D9. Conciliación

`PATCH /api/compras/{id}/factura` (admin): `numero_documento`, `total_documento`. La
diferencia se **calcula** (no se persiste): `total_documento − round(Σ aceptado × precio
OC × 1,19)`. `POST /api/compras/{id}/conciliar` guarda nota, usuario y fecha. Se expone
`diferencia_oc` y `conciliada` en `CompraRead` y en el listado de cuentas por pagar.

### D10. Pantallas del backoffice

- `admin/compras/ordenes`: listado con filtros y exportar; formulario de OC
  (reutiliza el buscador de productos de compras, mostrando unidad de compra); detalle
  con acciones (emitir, PDF, WhatsApp, cerrar, anular) e informe de diferencias.
- `admin/recepcion`: lista de OC pendientes del local y pantalla de conteo pensada para
  celular (un producto por fila, teclado numérico, "Rechazar" y "Agregar producto no
  pedido" con motivo obligatorio).
- Menús: "Órdenes de compra" para admin; "Recepción de mercadería" para admin y vendedor.

## Risks / Trade-offs

- [Compras urgentes fuera de horario sin admin disponible] → el admin puede crear y
  emitir la OC desde el celular en un minuto; documentado en la capacitación. Si resulta
  insuficiente, se evalúa un rol que pueda emitir OC.
- [La vendedora cuenta mal también en el reconteo] → la diferencia queda registrada y
  visible al admin; el admin puede corregir cantidades de la compra como hoy.
- [El precio de un producto fuera de OC es el último conocido y puede no ser el real] →
  la línea queda marcada y la conciliación de la factura expone la diferencia.
- [Cambio de hábito: las compras de insumos dejan de registrarse directamente] →
  mensaje de error explícito con enlace a crear OC y lección de capacitación.
- [Conflicto de merge con changes abiertos en `compras`] → solo se agregan requisitos;
  el código toca `create_compra`/`update_compra`/`recibir_compra`, que hay que revisar
  contra lo que ya esté en main al implementar.

## Migration Plan

1. Migración Alembic aditiva (tablas nuevas y columnas nullable o con default en
   `compras`). No requiere backfill: las compras existentes quedan con
   `orden_compra_id = NULL` y sin marca de diferencia.
2. Deploy backend (las migraciones corren en el entrypoint) y luego backoffice.
3. Sincronizar menús en prod con el script de menús.
4. Rollback: revertir el deploy; las tablas nuevas quedan sin uso. Revertir la
   validación de D5 basta para volver a permitir compras directas.

## Open Questions

- Texto exacto del encabezado del PDF (logo, RUT y dirección del negocio): se toma de la
  configuración del tenant; si falta algún dato, se omite esa línea.
