# Tasks: add-medios-pago-por-local

## 1. Modelo y migración (fme-backend)

- [x] 1.1 Agregar la tabla de unión `locales_medios_pago` y la relación `Local.medios_pago_permitidos` en `database/models.py`
- [x] 1.2 Crear la migración Alembic dentro del contenedor `fme-backend` (`alembic revision`, con `upgrade` y `downgrade`) y aplicarla en local (verificar: `alembic upgrade head` y luego `downgrade -1` y `upgrade head` sin errores)

## 2. Regla de dominio y API (fme-backend)

- [x] 2.1 Crear `services/medios_pago_local.py` con `medios_pago_efectivos(db, local)` y `medio_permitido(db, local, medio_pago_id)` (verificar con un script o prueba: local sin filas → todos los activos; con filas → intersección con activos)
- [x] 2.2 Agregar `medios_pago_ids` a `LocalResponse`, `LocalCreate` y `LocalUpdate`, y aplicarlo en `routers/locales.py` (campo ausente = no tocar; `null` = todos; lista vacía, ids inexistentes o inactivos = 422) (verificar con curl en local: PUT con cada variante)
- [x] 2.3 Agregar `GET /api/locales/{local_id}/medios-pago` con aislamiento por tenant (verificar: un local de otro tenant → 404; un local restringido → solo los permitidos)
- [x] 2.4 Validar el medio en `crear_pedido_backoffice` después de la idempotencia, con un 422 que nombre el medio y el local (verificar: venta con medio no permitido → 422 sin pedido ni movimientos; reenviar un `client_uuid` existente → devuelve el pedido)

## 3. Backoffice: mantenedor de Locales (fme-backoffice)

- [x] 3.1 Agregar `medios_pago_ids` al tipo `Local` y a las funciones de locales en `lib/api`, y una función `getMediosPagoLocal(localId)`
- [x] 3.2 Agregar a `LocalesList.tsx` el control "Medios de pago aceptados" (Todos / Solo los seleccionados con checkboxes; no se guarda sin ninguno marcado; ayuda: "un medio nuevo no se agrega a los locales restringidos") (verificar en local: restringir, recargar y ver la selección persistida; volver a Todos)

## 4. Backoffice: POS (fme-backoffice)

- [x] 4.1 En `app/admin/pedidos/pos/page.tsx`, cargar los medios con `getMediosPagoLocal(localId)` al definir o cambiar el local, y limpiar `medioPagoId` si ya no está permitido (verificar: un local sin efectivo no muestra Efectivo en la finalización; al cambiar de local se limpia la selección)
- [x] 4.2 Quitar el fallback `|| 'Efectivo'` de `EtapaFinalizacion.tsx` (datos del pedido y comprobante) para que no se imprima un medio que el local no acepta (verificar: la boleta muestra el medio realmente elegido)
- [x] 4.3 Mostrar el mensaje del 422 de la API si la venta se rechaza por medio no permitido (verificar: restringir el local con el POS abierto, intentar cobrar con el medio quitado y ver el mensaje)

## 5. Verificación integral

- [ ] 5.1 Regresión: con ningún local configurado, el POS, la caja, las cotizaciones y el checkout web ofrecen los mismos medios que antes
- [ ] 5.2 `npm run build` en fme-backoffice sin errores

## Workflow follow-up

- El usuario prueba en local y da el OK antes de hacer push a `main` (= producción) en los dos repos.
- Archivar el change solo con el OK del usuario.
