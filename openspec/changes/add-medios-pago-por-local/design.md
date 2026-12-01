# Design: add-medios-pago-por-local

## Context

- `medios_pago` es una tabla **global**: no tiene `tenant_id` y su `codigo` es único en
  todo el sistema. `locales` sí tiene `tenant_id`.
- El POS carga los medios con `getMediosPago()` (`/api/config/medios-pago?activo=true`)
  y los pasa a `EtapaFinalizacion`, que los lista todos.
- `crear_pedido_backoffice` (`routers/pedidos.py`) resuelve primero la idempotencia por
  `client_uuid`, valida el local por tenant y luego solo comprueba que el medio de pago
  exista.
- `routers/locales.py` expone el CRUD (`/api/locales`) con
  `get_current_active_user`, sin un guard de rol propio. Se mantiene igual.

## Goals / Non-Goals

**Goals:**
- Restringir medios por local sin cambiar el comportamiento de ningún local no
  configurado.
- Aplicar la regla en la UI del POS y también en la API.

**Non-Goals:**
- Medios de pago por tenant, o convertir `medios_pago` en una tabla por tenant.
- Restringir caja (operaciones manuales), cotizaciones, preventa o checkout web.
- Medios por canal de venta.

## Decisions

### D1. Tabla de unión `locales_medios_pago` con semántica "vacío = todos"
`locales_medios_pago(local_id FK locales ON DELETE CASCADE, medio_pago_id FK
medios_pago ON DELETE CASCADE, PK(local_id, medio_pago_id))`. Si un local no tiene filas,
no tiene restricción.

*Alternativas descartadas:*
- Una columna `acepta_efectivo` en `locales`: no sirve para otros casos (por ejemplo, un
  local sin cheques).
- Sembrar todas las combinaciones (local × medio) en la migración: cambia el
  comportamiento cuando se crea un medio nuevo (no aparecería en ningún local) y obliga
  a mantener los datos sincronizados.

Consecuencia: un medio nuevo aparece automáticamente en los locales sin restricción y
**no** en los restringidos. Es el comportamiento esperado: quien restringió, eligió.

### D2. Contrato API: `medios_pago_ids: list[int] | None`
- `LocalResponse.medios_pago_ids`: `None` = todos; lista = restringido.
- `LocalUpdate.medios_pago_ids`: si el campo no viene, no se toca la configuración.
  `null` limpia la restricción. Una lista no vacía reemplaza las filas. Una lista vacía
  responde **422**, porque "ningún medio" no es un estado válido. Los ids inexistentes o
  inactivos responden 422.
- En pydantic se distingue "no enviado" de `null` con `model_fields_set` (o
  `__fields_set__`).
- `LocalCreate` acepta el mismo campo opcional.
- Nuevo `GET /api/locales/{local_id}/medios-pago` con la lista efectiva (activos ∩
  permitidos), con el mismo formato que `/api/config/medios-pago`. Responde 404 si el
  local no es del tenant del usuario.

### D3. Una única función de dominio `medios_pago_efectivos(db, local)`
En un módulo de servicio (`services/medios_pago_local.py`) se define
`medios_pago_efectivos(db, local) -> list[MedioPago]` y `medio_permitido(db, local,
medio_pago_id) -> bool`. Los usan el endpoint GET y `crear_pedido_backoffice`, para que
la regla esté en un solo lugar.

### D4. Validación en `crear_pedido_backoffice` después de la idempotencia
Se agrega tras la validación actual de existencia del medio (paso 3) y, por lo tanto,
después del corte por `client_uuid`. Así una venta offline ya registrada que se reenvía
no se rechaza por una restricción posterior. Error: 422 con
`detail="El medio de pago '<nombre>' no está habilitado en el local '<nombre>'"`.

*Nota para `add-ventas-offline-backoffice`:* una venta offline **nueva** cuyo medio fue
restringido mientras la caja estaba sin conexión sería rechazada al sincronizar. Ese
change ya define el manejo de rechazos 422 en la cola. Se deja registrado como riesgo.

### D5. POS: pedir los medios del local, no filtrar en cliente
Al cambiar `localId`, el POS llama a `GET /api/locales/{id}/medios-pago` y reemplaza
`mediosPago`. Si `medioPagoId` no está en la nueva lista, se pone en `null`. Se prefiere
esto a traer la configuración de todos los locales y filtrar en el cliente porque la
regla queda en el backend (D3). Para el modo offline, esta respuesta es otro recurso
cacheable por local.

### D6. Mantenedor de Locales
En el formulario de `LocalesList.tsx` se agrega un control "Medios de pago aceptados"
con dos opciones: **Todos** (por defecto) o **Solo los seleccionados**, que abre una
lista de checkboxes con los medios activos. Con "Solo los seleccionados" no se puede
guardar si no hay ninguno marcado. Se envía `medios_pago_ids: null` o una lista.

## Risks / Trade-offs

- [Restringir un local mientras tiene una caja abierta y una venta en curso] → La venta
  se rechaza con 422 y un mensaje claro, y la vendedora elige otro medio. Es aceptable.
- [Venta offline rechazada al sincronizar (ver D4)] → La cubre la cola de
  `add-ventas-offline-backoffice`.
- [Medio nuevo no aparece en locales restringidos] → Es intencional (D1). Se indica en
  la ayuda del mantenedor.

## Migration Plan

1. Migración Alembic que crea `locales_medios_pago`, sin datos. Se aplica sola en el
   deploy (entrypoint).
2. Deploy del backend y luego del backoffice. Como el backend es compatible hacia
   atrás, el orden no rompe nada.
3. Rollback: revertir los deploys. El `downgrade` elimina la tabla. Sin filas, el
   comportamiento es idéntico al actual.
