# Tasks: add-cuentas-por-pagar-compras

## 1. Modelo y migración (fme-backend)

- [x] 1.1 Agregar `Proveedor.plazo_pago_dias`, `Compra.total_documento`, `Compra.fecha_vencimiento`, `Compra.pago_historico` y el modelo `PagoCompra` (con relación `Compra.pagos`) en `database/models.py`
- [x] 1.2 Crear la migración Alembic con el backfill de D6, dentro del contenedor `fme-backend` (verificar: `alembic upgrade head`, luego `downgrade -1` y `upgrade head` sin errores; las compras FAC existentes quedan con `pago_historico = true`)

## 2. Servicio y API (fme-backend)

- [x] 2.1 Crear `services/cuentas_por_pagar.py`: `genera_deuda`, `resumen_pago(compra, hoy)` con la precedencia de D1, y los valores por defecto de D5 (verificar con un script en el contenedor: los 6 estados y vencido el día siguiente al vencimiento)
- [x] 2.2 Schemas: `plazo_pago_dias` en proveedor (≥ 0); `total_documento` y `fecha_vencimiento` opcionales en `CompraCreate`; campos calculados y `pagos` en `CompraRead`; `PagoCompraCreate` y `PagoCompraRead`; `CuentaPorPagarUpdate`
- [x] 2.3 `POST /` y `PUT /{id}` aplican los valores por defecto, y `PUT` valida el cambio de tipo de documento con pagos (verificar con curl: factura sin total ni vencimiento → toma los valores por defecto)
- [x] 2.4 `GET /por-pagar` con filtros, orden por vencimiento, totales y `selectinload` de pagos, declarado antes de `/{compra_id}` (verificar: solo trae compras del tenant con saldo; los totales calzan)
- [x] 2.5 `POST /{id}/pagos`, `DELETE /{id}/pagos/{pago_id}` (anulación lógica con usuario y fecha), `POST /{id}/reabrir-pago` y `PATCH /{id}/cuenta-por-pagar`, con sus validaciones de D5 (verificar con curl los escenarios de la spec: parcial, total, mayor al saldo, compra con boleta, anular, total menor que lo pagado, reabrir histórica)
- [x] 2.6 `DELETE /{id}` bloquea las compras con pagos, incluso con `force` (verificar: 400)
- [x] 2.7 Verificar que registrar un pago no crea `operaciones_caja` (consultar la tabla antes y después)

## 3. Backoffice: API y proveedores (fme-backoffice)

- [x] 3.1 Agregar en `lib/api` los tipos y funciones: `getComprasPorPagar`, `registrarPagoCompra`, `anularPagoCompra`, `reabrirPagoCompra` y `actualizarCuentaPorPagar`
- [x] 3.2 Mantenedor de proveedores: campo "Plazo de pago (días)" (verificar: guardar y recargar)

## 4. Backoffice: compra nueva, edición y detalle

- [x] 4.1 En compra nueva y edición, con documento FAC o ND: campos "Total factura (con IVA)", que propone neto × 1,19 hasta que el usuario lo edite, y "Vence", que propone fecha + plazo del proveedor (verificar: crear una factura y ver los valores guardados)
- [x] 4.2 Crear `components/compras/RegistrarPagoModal.tsx` (fecha, monto con el saldo como sugerencia, medio de pago, referencia, notas; muestra el error de la API)
- [x] 4.3 Detalle de compra: bloque "Pago" (estado, total, pagado, saldo, pagos con anulados tachados, Registrar pago, Anular, Reabrir, editar total y vencimiento) (verificar en el navegador el flujo parcial → total → anular)

## 5. Backoffice: Facturas con pestañas

- [x] 5.1 Mover el contenido actual de `/admin/facturas` a una pestaña "Ventas" sin cambios de comportamiento, con `?tab=` (verificar: la pestaña Ventas se ve y funciona igual que antes)
- [x] 5.2 Crear `components/facturas/ComprasPorPagar.tsx`: tarjetas de totales, filtros por proveedor, estado e "incluir pagadas", `DataList` con vencidas destacadas, acción Registrar pago y enlace al detalle (verificar en escritorio y a 390 px, sin scroll horizontal)
- [x] 5.3 Agregar "Facturas · Compras por pagar" (`/admin/facturas?tab=compras`) a las pantallas de `e2e/ancho.spec.ts` (verificar: `npm run test:ancho` pasa para esa pantalla)

## 6. Verificación integral

- [x] 6.1 Flujo completo en local: proveedor con plazo 15 → compra con factura → aparece por pagar → abono parcial → pago total → desaparece del listado → anular pago → reaparece
- [ ] 6.2 Regresión: compras con boleta, recepción de compra, pestaña Ventas de Facturas y Cobranza sin cambios

## Workflow follow-up

- El usuario prueba en local y da el OK antes de hacer push a `main` (= producción) en ambos repos.
- Antes del deploy: confirmar que el backfill histórico es lo deseado en producción.
- Archivar el change solo con el OK del usuario.
