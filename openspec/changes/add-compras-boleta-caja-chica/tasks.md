# Tasks

## 1. Modelo y migración

- [x] 1.1 Modelos `CajaChica` y `MovimientoCajaChica` (D1) y columnas `Compra.caja_chica_id` y `Compra.precios_con_iva`; verificar que el modelo importa sin errores en el contenedor `fme-backend`
- [x] 1.2 Migración Alembic (tablas, FK `SET NULL` con índice, `unique(local_id)` en `cajas_chicas`, default `false`); verificar `upgrade` y `downgrade` en el contenedor y que las compras existentes quedan con `precios_con_iva = false`

## 2. Ingreso a stock sin tocar el precio de referencia

- [x] 2.1 Parámetro `actualizar_precio_compra` (default `True`) en `ingresar_compra` (D4); test: con `False` el `precio_compra` no cambia y el costo promedio sí incorpora el precio; con el default, recepción de OC y `/recibir` siguen igual

## 3. Caja chica (backend)

- [x] 3.1 Servicio de saldo: movimientos vigentes − `monto_total` de compras de la caja; consulta agregada para el listado sin N+1; tests: saldo tras carga, compra, ajuste negativo, carga anulada y saldo negativo
- [x] 3.2 Router `/api/cajas-chicas` (D6) montado con `require_modulo("compras")`: crear/editar/desactivar (admin), `por-local/{local_id}`; tests: segunda caja del mismo local → 400, otro tenant → 404, no admin → 403
- [x] 3.3 Cargas, ajustes y anulación (admin); tests: ajuste sin motivo → 400, caja desactivada → 400, anulada deja de sumar y conserva motivo/usuario/fecha
- [x] 3.4 Rendición `GET /{id}/rendicion?desde&hasta` (saldo inicial, movimientos unificados por fecha en `America/Santiago`, totales, saldo final) y `GET /{id}/rendicion/excel` (hojas "Movimientos" y "Detalle compras", formato CLP); test con datos antes, dentro y después del período, y abrir el `.xlsx` generado en local

## 4. Compra con boleta (backend)

- [x] 4.1 `POST /api/compras/boleta` (D2): caja activa del local, tipo `BOL`, `precios_con_iva`, `caja_chica_id`, `total_documento = monto_total`, `ingresar_compra(..., actualizar_precio_compra=False)`, un solo commit; tests: compra con harina queda `RECIBIDA`, stock sube con factor de conversión, costo promedio con el precio con IVA, saldo baja; local sin caja → 400; error a mitad no deja nada
- [x] 4.2 `delete_compra` rechaza compras con `caja_chica_id` aun con `force`; test
- [x] 4.3 Tests de borde de la excepción a D5: corrección de cantidades de una compra con boleta (admin) ajusta stock y saldo; `POST /api/compras/` con harina sigue respondiendo 400; la compra no aparece en `/por-pagar` y `registrar_pago_compra` la rechaza
- [x] 4.4 Exponer `precios_con_iva`, `caja_chica_id` y nombre de la caja en `CompraRead`; Excel de compras con columna "Precios con IVA" y rótulo "Precio unitario c/IVA" en el detalle de esas compras; verificar abriendo el Excel en local
- [x] 4.5 Documentar los endpoints nuevos (docstrings de `compras` y `cajas_chicas`) y verificar que aparecen descritos en `/docs` del backend local

## 5. Backoffice

- [x] 5.1 `lib/api/cajasChicas.ts` y `registrarCompraBoleta` en `lib/api/compras.ts` con tipos; verificar con `npm run build` sin errores de tipos
- [ ] 5.2 Pantalla "Compra con boleta (caja chica)" (D7): local con saldo y alerta de saldo negativo, proveedor con alta rápida que busca coincidencias, productos inventariables, "Precio c/IVA"; verificar en local en ancho de celular y escritorio registrando una boleta y viendo el stock y el saldo — implementado; falta la verificación visual del usuario
- [ ] 5.3 Pantalla "Caja chica": tarjetas por local (saldo, fondo, por reponer), crear/editar caja, cargas/ajustes/anulación y rendición con Excel; verificar en local el flujo completo carga → compra → rendición — implementado; falta la verificación visual del usuario
- [ ] 5.4 Listado y detalle de compras con etiquetas "Caja chica" y "Precios con IVA", sin botón eliminar en esas compras; verificar en local — implementado; falta la verificación visual del usuario

## 6. Actualizar capacitación

- [ ] 6.1 Crear `capacitacion/compras/01-compra-con-boleta-y-caja-chica.html` desde `_plantilla.html` (registrar boleta, precios con IVA, saldo negativo, rendición y reposición) con fecha de última revisión; verificar en el visor del backoffice — implementado; falta la verificación visual del usuario
- [ ] 6.2 Ajustar la nota de costos en `capacitacion/inventario/07-valorizacion.html` (el costo de compras con boleta incluye IVA porque no es recuperable) y su fecha de revisión; verificar en el visor — implementado; falta la verificación visual del usuario

## 7. Verificación integrada

- [x] 7.1 En local con datos de Masas Estación: crear caja chica de un local, cargar $100.000, registrar dos boletas (una con producto inventariable con factor de conversión), corregir una cantidad, exportar rendición; revisar que stock, costo promedio, `precio_compra`, saldo y Excel cuadran
- [x] 7.2 `openspec validate add-compras-boleta-caja-chica` sin errores

## Workflow follow-up

- Prueba local del usuario y OK antes de push a `main` (= producción).
- Archivar `add-ordenes-de-compra` antes de archivar este change (el delta de `compras` modifica un requisito que ese change agrega).
- Archivar este change solo con OK del usuario.
