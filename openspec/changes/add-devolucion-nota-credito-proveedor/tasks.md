# Tasks

## 1. Movimiento de inventario por compra (ya implementado en local)

- [x] 1.1 `ingresar_compra` deja un movimiento `COMPRA` por detalle (cantidad × factor, local destino, `referencia_id` = compra, usuario, nota con documento y conversión) y recibe `user` desde recepción de OC, `/recibir` y compra con boleta; verificado en el contenedor con una compra de prueba en rollback (5 kg queso y 2 sacos × 25 = 50 kg) y `pytest -k "compra or ingreso or caja"` (18 ok)
- [x] 1.2 Backoffice: etiqueta y filtro "Compra" en `HistorialTab.tsx`; verificado con `tsc --noEmit` sin errores en el archivo
- [x] 1.3 Movimiento `COMPRA` por detalle con cantidad convertida y referencia: cubierto en `scripts/verificar_devolucion_nota_credito.py` (paso 2: queso 35 kg, harina 4 sacos → 100 kg), porque `ingresar_compra` necesita BD
- [x] 1.4 Script `scripts/rellenar_movimientos_compra.py` (D8), simulación por defecto y `--aplicar`; simulación en local: 6 compras recibidas sin movimiento, incluida la #59 (+40 kg). Aplicarlo queda para el usuario (local y prod)

## 2. Modelo de datos y migración

- [x] 2.1 Modelos `NotaCreditoProveedor`, `DevolucionProveedor`, `DetalleDevolucionProveedor` (D1, D5) y relaciones `Compra.notas_credito_proveedor` / `Compra.devoluciones_proveedor`; índice único parcial del número de NC registrada por proveedor
- [x] 2.2 Migración Alembic aditiva sobre la head vigente; verificar `alembic upgrade head` y `downgrade -1` dentro del contenedor `fme-backend`
- [x] 2.3 Esquemas Pydantic de NC (crear manual, registrar pendiente, descartar, lectura) y de devolución (crear, anular, lectura); `CompraRead` con `notas_credito`, `devoluciones` y `cantidad_devuelta` por línea; verificar con test de serialización

## 3. Deuda y conciliación netas de NC (backend)

- [x] 3.1 `cuentas_por_pagar`: `total_deuda` resta NC `REGISTRADA`; `resumen_pago` agrega `total_factura`, `total_nc`, `saldo_a_favor` (D2); tests de los escenarios "Factura con NC registrada", "NC pendiente no descuenta" y "NC después de pagar la factura completa"
- [x] 3.2 Validaciones de total: corregir `total_documento` no puede quedar bajo `Σ NC registradas`; "total ≥ pagado" compara la deuda neta; tests 400 de ambos casos
- [x] 3.3 `ordenes_compra`: extraer `con_iva(neto)` y usarlo en `total_esperado`; `diferencia_oc` resta NC registradas (D3); test del escenario 40 kg facturados / 5 kg rechazados con diferencia 0
- [x] 3.4 Listado y Excel de cuentas por pagar: columnas `total_factura`, `total_nc`, `nc_pendientes`, filtro `con_nc_pendiente`, NC cargadas con `selectinload`; test del filtro y medir el tiempo del listado en local antes y después (sin N+1)

## 4. Notas de crédito de proveedor (backend)

- [x] 4.1 Servicio y endpoints (D7): crear NC manual, registrar pendiente, descartar/anular con motivo; solo admin y por tenant; tests: 403 vendedor, 404 otro tenant, 400 compra sin deuda, 400 monto que supera la factura, 400 número repetido, 400 descarte sin motivo
- [x] 4.2 Conciliación automática al registrar o anular una NC (D3), sin tocar compras conciliadas a mano; tests de "NC que cierra la diferencia" y "NC que no la cierra"
- [x] 4.3 `GET /api/compras/notas-credito` con filtros estado, proveedor y fechas; test de filtros y aislamiento por tenant
- [x] 4.4 `confirmar_recepcion` crea la NC `PENDIENTE` por rechazos (D4); tests: rechazo de 5 kg → NC $33.260; sin rechazos → sin NC; todo rechazado → sin compra ni NC; rechazo de producto fuera de OC → sin NC

## 5. Devolución a proveedor (backend)

- [x] 5.1 Servicio y endpoint de registrar devolución (D5): validaciones (compra `RECIBIDA`, no caja chica, productos de la compra, acumulado ≤ comprado, stock suficiente con bloqueo de fila), salida de stock con factor, movimiento `DEVOLUCION_PROVEEDOR`, NC pendiente si genera deuda; tests de cada escenario de la spec `devolucion-proveedor`
- [x] 5.2 Anular devolución: movimiento inverso, NC pendiente → `DESCARTADA`, 400 si la NC está `REGISTRADA`; tests
- [x] 5.3 Verificar en local con la compra #59: devolver 5 kg, ver stock 35, movimiento en el historial y NC pendiente $33.260; luego anular y ver el stock de vuelta en 40

## 6. Backoffice

- [x] 6.1 `lib/api/compras.ts`: tipos y funciones de NC y devoluciones; `tsc --noEmit` sin errores
- [x] 6.2 Detalle de compra (`app/admin/compras/[id]/detalle`): columna "Devuelto" por línea, sección "Notas de crédito" (pendientes con botón Registrar/Descartar, registradas con Anular, botón "Agregar NC"), totales factura − NC = deuda; verificar en local con la compra #59
- [x] 6.3 Modal "Devolver al proveedor" desde el detalle: cantidad por producto en unidad de compra con la conversión "= X kg salen del stock", motivo obligatorio y aviso de la NC que quedará pendiente; verificar en local
- [x] 6.4 Cuentas por pagar: columnas NC y saldo a favor, filtro "con NC pendiente", Excel actualizado; verificar en local
- [x] 6.5 `HistorialTab.tsx`: etiquetas "Devolución a proveedor" y "Anulación de devolución", y filtro; verificar en el historial del queso

## 7. Actualizar capacitación

- [x] 7.1 Crear `capacitacion/compras/02-devolucion-y-nota-credito.html` (rechazo en recepción → NC pendiente; devolución después de recibir; registrar/descartar NC; efecto en cuentas por pagar) y agregarla a `capacitacion/compras/manifest.json`; verificar en el visor del backoffice
- [x] 7.2 Revisar las lecciones de `capacitacion/inventario/` que listan tipos de movimiento del historial y agregar "Compra" y "Devolución a proveedor"; actualizar su fecha de última revisión y verificar en el visor

> Grupo 6 y 7: implementado con `tsc --noEmit` sin errores y `tests/test_capacitacion.py` en verde; la revisión en pantalla (detalle de compra, modal, cuentas por pagar, historial y visor de capacitación) queda dentro de 8.1.

## 8. Integración

- [ ] 8.1 Recorrido completo en local de los dos casos (rechazo en recepción y devolución posterior) hasta conciliar y pagar, con la suite `pytest` del contenedor en verde; OK del usuario antes de push

## Workflow follow-up

- Deploy (push a main) junto con los cambios de conversión a kg en OC y recepción, tras el OK del usuario.
- Ejecutar `rellenar_movimientos_compra.py --dry-run` y `--aplicar` en producción.
- Archivar el change solo con OK del usuario (después de `add-cuentas-por-pagar-compras` y `add-ordenes-de-compra`).
