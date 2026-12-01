# Proposal: add-medios-pago-por-local

## Why

No todos los locales reciben los mismos medios de pago (por ejemplo, hay locales donde
no se recibe efectivo), pero hoy la tabla `medios_pago` es global y el POS ofrece todos
los medios activos en cualquier local. La vendedora puede registrar una venta con un
medio que el local no acepta, y eso descuadra la caja y la conciliación.

## What Changes

- **Configuración por local**: cada local puede restringir los medios de pago que
  acepta. Un local **sin configuración** acepta todos los medios activos, igual que hoy,
  así que nada cambia hasta que alguien configure un local.
- **API**:
  - `GET/PUT` de locales incluye `medios_pago_ids` (lista de ids permitidos, o `null`
    para "todos los activos").
  - Nuevo `GET /api/locales/{local_id}/medios-pago`: medios efectivos del local (los
    activos y permitidos).
  - `POST /api/pedidos/backoffice` rechaza con **422** una venta cuyo medio de pago no
    está permitido en el local.
- **Backoffice**:
  - En el mantenedor de Locales, sección "Medios de pago aceptados", con la opción
    "Todos" (por defecto) o una selección de medios.
  - En el POS (`/admin/pedidos/pos`), el selector de método de pago muestra solo los
    medios del local elegido. Al cambiar de local se limpia el medio seleccionado si el
    nuevo local no lo acepta.

## Capabilities

### New Capabilities
- `medios-pago-local`: qué medios de pago acepta cada local y cómo se aplica esa
  restricción en la venta del backoffice.

### Modified Capabilities
<!-- No existen specs principales de locales ni de ventas en openspec/specs/. -->

## Impact

- **fme-backend**:
  - Nueva tabla `locales_medios_pago` (`local_id`, `medio_pago_id`) con migración
    Alembic.
  - Modelo `Local` con relación a `MedioPago`; `schemas/local.py`; `routers/locales.py`.
  - Validación en `routers/pedidos.py` (`crear_pedido_backoffice`).
- **fme-backoffice**:
  - `app/admin/mantenedores/components/LocalesList.tsx`.
  - `app/admin/pedidos/pos/page.tsx` y `components/pos/EtapaFinalizacion.tsx`.
  - `lib/api` (locales).
- **Sin cambios**:
  - Las operaciones manuales de caja, las cotizaciones, la preventa y el checkout web
    siguen ofreciendo todos los medios. Restringirlos queda para un change posterior si
    se necesita.
  - La tabla `medios_pago` sigue siendo global.
- **Relación con `add-ventas-offline-backoffice`**: la lista de medios por local forma
  parte de los datos que el POS guarda en la caché offline. La regla de "medios
  habilitados offline" de ese change se aplica sobre esta lista ya filtrada.
- **Capacitación**: no hay lecciones del POS ni de locales en `capacitacion/`; no aplica.
