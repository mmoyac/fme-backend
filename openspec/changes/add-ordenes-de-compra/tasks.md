# Tasks

## 1. Exportar compras a Excel (backend + backoffice)

- [x] 1.1 Agregar `generar_xlsx_hojas` en `utils/excel.py` y hacer que `generar_xlsx` la use; verificar que las exportaciones de clientes y precios siguen descargando igual (test unitario de `utils/excel` con 1 y 2 hojas)
- [x] 1.2 `POST /api/compras/excel` con los ids visibles, hojas "Compras" y "Detalle" (`services/exportar_compras.py`), formato CLP; verificado con `tests/test_exportar_compras.py` y llamada contra la BD local (filtro por ids y aislamiento por tenant)
- [x] 1.3 Backoffice: botón "Exportar a Excel" en `app/admin/compras/page.tsx` + función en `lib/api/compras.ts` (patrón de `precios.ts`); verificar descargando en local con un filtro aplicado

## 2. Modelo de datos y migración

- [x] 2.1 Modelos `OrdenCompra`, `DetalleOrdenCompra`, `RecepcionOC`, `DetalleRecepcionOC` y columnas nuevas de `Compra` (D1); restricciones únicas `(tenant_id, numero)` y `(orden_compra_id, producto_id)`
- [x] 2.2 Migración Alembic aditiva; verificar `alembic upgrade head` y `downgrade -1` dentro del contenedor `fme-backend`
- [x] 2.3 Esquemas Pydantic: `OrdenCompraCreate/Read`, `RecepcionOCVista` (sin cantidades pedidas ni precios), `RecepcionOCCreate/Confirmar`, `InformeDiferenciasOC`; test que verifica que `RecepcionOCVista` no tiene campos de cantidad pedida, saldo, precio ni monto

## 3. Servicio de ingreso a stock

- [x] 3.1 Extraer la lógica de `recibir_compra` a `services/ingreso_compra.py::ingresar_compra` (D4) y usarla desde `/recibir`; verificar con test que recibir una compra `PENDIENTE` produce el mismo stock, costo promedio y `precio_compra` que antes (incluido factor de conversión)

## 4. Órdenes de compra (backend)

- [x] 4.1 Router `routers/ordenes_compra.py` registrado en `main.py`: crear/editar en `BORRADOR`, listar con filtros, detalle; todo con `require_roles(ROLES_ADMIN)` y aislamiento por tenant; tests: 403 para vendedor, 404 entre tenants, 400 por producto repetido y por editar OC emitida
- [x] 4.2 Correlativo por tenant con reintento ante `IntegrityError` (D6); test que crea OC en dos tenants y verifica `OC-000001` en ambos
- [x] 4.3 Acciones emitir, cerrar con saldo (motivo) y anular (motivo, sin recepciones); tests de cada transición válida e inválida
- [x] 4.4 `GET /api/ordenes-compra/{id}/pdf` con reportlab (D7); verificar que responde `application/pdf` con nombre `OC-000001.pdf` y abrir el PDF generado en local
- [x] 4.5 Informe de diferencias en el detalle de la OC (pedido, recibido, rechazado, aceptado, diferencia, fuera de OC con motivo); test con una OC con faltante, sobrante, rechazo y producto fuera de OC
- [x] 4.6 `POST /api/ordenes-compra/excel` con ids visibles (hojas cabecera y detalle); test de filas y de aislamiento por tenant

## 5. Recepción de mercadería (backend)

- [x] 5.1 `GET /api/recepciones-oc/pendientes` (OC `EMITIDA`/`RECIBIDA_PARCIAL` del local según `local_de_alcance`) y `GET /api/ordenes-compra/{id}/recepcion` con `RecepcionOCVista`; tests: vendedora solo ve su local, 403 en otro local, respuesta sin cantidades ni precios
- [x] 5.2 `POST /api/ordenes-compra/{id}/recepciones` (conteo → `EN_REVISION`, responde productos que no cuadran contra el saldo, 409 si ya hay una en revisión); validaciones de rechazo con motivo y fuera de OC con motivo; tests de cada 400
- [x] 5.3 `POST /api/recepciones-oc/{id}/confirmar`: aplica reconteo único, crea la `Compra` `RECIBIDA` con `orden_compra_id` (precio OC o último `precio_compra` si es fuera de OC), llama a `ingresar_compra` y actualiza el estado de la OC en una sola transacción; tests: stock con rechazo y factor, sobrante, parcial → `RECIBIDA_PARCIAL`, completa → `RECIBIDA`, doble confirmación → 400 sin doble stock

## 6. Cambios en compras (backend)

- [x] 6.1 Validación de D5 en `create_compra` y `update_compra` (una consulta de productos con su tipo); tests: 400 con producto inventariable y mensaje con su nombre, OK con solo operacionales, `/recibir` de una `PENDIENTE` heredada sigue funcionando
- [x] 6.2 Agregar columnas "OC de origen" y "Diferencia OC" al Excel de compras; exponer `orden_compra_numero`, `diferencia_oc` y `conciliada` en `CompraRead` y en `/por-pagar` sin N+1 (verificar cantidad de consultas en el test, como en `fix-n1-listados`)
- [x] 6.3 `PATCH /api/compras/{id}/factura` y `POST /api/compras/{id}/conciliar` (admin, D9); tests: diferencia +10.000 calculada con 1,19, conciliar guarda nota/usuario/fecha

## 7. Backoffice: órdenes de compra (admin)

- [x] 7.1 `lib/api/ordenesCompra.ts` con tipos y llamadas (incluye descarga de PDF y Excel)
- [ ] 7.2 Listado `app/admin/compras/ordenes/page.tsx` con filtros, estado con color y "Exportar a Excel"; verificar en local en ancho de celular y escritorio
- [ ] 7.3 Formulario de OC (crear/editar borrador) reutilizando el buscador de productos de compras y mostrando la unidad de compra; verificar crear, editar y emitir en local
- [ ] 7.4 Detalle de OC: acciones emitir / PDF / "Enviar por WhatsApp" (Web Share con archivo y respaldo `wa.me`, D7) / cerrar / anular, e informe de diferencias destacando líneas con diferencia; verificar compartir desde un celular Android contra el backend local
- [ ] 7.5 Compras: el formulario "Nueva compra" solo ofrece productos operacionales y enlaza a "Nueva orden de compra"; el listado muestra OC de origen y marca "con diferencia"; acción "Registrar factura" y "Conciliar" en compras con OC; verificar flujo completo en local

## 8. Backoffice: recepción de mercadería (vendedoras)

- [ ] 8.1 `app/admin/compras/recepcion/page.tsx`: OC pendientes del local (número, proveedor, fecha esperada)
- [ ] 8.2 Pantalla de conteo para celular: cantidad por producto, rechazo con motivo, "Agregar producto no pedido" con motivo obligatorio, tipo y número de documento; paso de reconteo con la lista de productos a revisar; confirmación; verificar en local con usuario vendedor que nunca se muestran cantidades pedidas ni precios (revisar también la respuesta de red)
- [x] 8.3 Menús: "Órdenes de compra" (admin) y "Recibir mercadería" (admin, vendedor) con la migración `e7c1a9b4d2f6` (los scripts `sync_menus_*`/`seed_menu_prod.py` están en desuso); hrefs en `utils/modulos.py`; resaltado del Sidebar por coincidencia más específica

## 9. Actualizar capacitación

- [ ] 9.1 Crear `capacitacion/compras/` a partir de `_plantilla.html` con lecciones: "Crear y enviar una orden de compra", "Recibir mercadería contra una OC" (para vendedoras), "Diferencias y conciliación de la factura", "Exportar compras a Excel"; con fecha de última revisión; verificar que aparecen en el visor del backoffice
- [ ] 9.2 Revisar `capacitacion/inventario/06-historial-de-movimientos.html` (y otras que mencionen el ingreso por compras) y actualizar la referencia al nuevo flujo y la fecha de revisión; verificar en el visor
- [ ] 9.3 Correr `tests/test_capacitacion.py`

Notas de implementación:
- Verificación de backend (grupos 2-6): `tests/test_ordenes_compra_reglas.py`, `tests/test_exportar_compras.py` y `scripts/verificar_ordenes_compra.py` (punta a punta contra la BD local en una transacción que se deshace). Los tests con TestClient del repo están rotos (Starlette), por eso los endpoints se prueban llamando a las funciones.
- La recepción quedó en `/admin/compras/recepcion` porque `/admin/recepcion` ya es el módulo WMS de enrolamientos.
- Se agregó `compras.factura_registrada_at` para distinguir "falta factura" de "con diferencia"; registrar una factura que cuadra concilia automáticamente.

## 10. Verificación integrada

- [ ] 10.1 Prueba de punta a punta en local: admin crea y emite OC → comparte PDF → vendedora recibe con un faltante, un rechazo y un producto fuera de OC → reconteo → stock y costo correctos → admin ve diferencias → registra factura con diferencia → concilia → exporta compras y OC a Excel
- [ ] 10.2 Entregar al usuario para su prueba en local; no hacer push a main sin su OK

## Workflow follow-up

- Tras el OK del usuario y el deploy: sincronizar menús en prod.
- Archivar el change solo con OK del usuario.
