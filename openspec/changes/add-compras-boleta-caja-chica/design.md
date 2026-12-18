# Design

## Context

- `POST /api/compras/` crea compras `PENDIENTE` y rechaza productos que afectan
  inventario (`_exigir_sin_productos_de_inventario`, D5 de `add-ordenes-de-compra`).
  El stock entra solo por `services/ingreso_compra.ingresar_compra`, que suma al
  inventario, registra el costo promedio (`registrar_entrada_costo`, precio ÷ factor) y
  pisa `producto.precio_compra` con el precio de la línea.
- Una compra `RECIBIDA` solo la corrige un admin, y solo en cantidades
  (`_corregir_cantidades_compra_recibida`): ajusta stock, deja movimiento `AJUSTE` y
  recalcula `monto_total`.
- Cuentas por pagar solo considera documentos `FAC`/`ND` (`cuentas_por_pagar.CODIGOS_CON_DEUDA`),
  así que una boleta (`BOL`) ya no genera deuda.
- No existe caja chica. `TurnoCaja`/`OperacionCaja` son los turnos del POS por vendedor y
  no sirven como fondo del local.
- Todos los precios de compra se tratan como netos en pantallas y Excel.

## Goals / Non-Goals

**Goals:**
- Registrar la compra de supermercado en un solo paso, con el precio que dice la boleta.
- Un saldo de caja chica que nunca se desincroniza de las compras.
- Reutilizar el ingreso a stock y la corrección de compras recibidas existentes.

**Non-Goals:**
- Gastos de caja chica que no son productos (taxi, estacionamiento): por ahora se
  registran como compra de un producto operacional, igual que hoy.
- Arqueo o conteo físico del efectivo de la caja chica.
- Más de una caja chica por local, o una caja chica de la empresa sin local.
- Lectura automática de la boleta con IA (existe `gemini_vision`; queda para después).
- Desglose de IVA de la boleta para fines tributarios.

## Decisions

### D1. Compra y caja chica: `compras.caja_chica_id`, no un movimiento por compra

La compra guarda `caja_chica_id` (FK nullable) y `precios_con_iva` (bool, default
false). La tabla `movimientos_caja_chica` guarda solo **cargas y ajustes**. El saldo se
calcula: `Σ movimientos vigentes − Σ compras.monto_total con ese caja_chica_id`.

- Por qué: al corregir una compra (`monto_total` cambia) el saldo se ajusta solo; no hay
  dos montos que mantener sincronizados.
- Alternativa descartada: un movimiento `COMPRA` con monto copiado; obliga a tocar cada
  camino que cambia `monto_total` y puede desincronizarse.

Modelo:
- `cajas_chicas`: `id`, `tenant_id`, `local_id` (unique), `nombre`, `fondo_asignado`
  (Numeric, referencia para saber cuánto reponer), `activa`, `created_at`.
- `movimientos_caja_chica`: `id`, `caja_chica_id`, `tipo` (`CARGA`|`AJUSTE`), `fecha`
  (Date), `monto` (Numeric 12,2; `CARGA` > 0, `AJUSTE` ≠ 0), `descripcion`,
  `creado_por_id`, `created_at`, `anulado`, `anulado_motivo`, `anulado_por_id`,
  `anulado_at` (mismo patrón que `PagoCompra`).

### D2. Endpoint dedicado `POST /api/compras/boleta`

Recibe `proveedor_id`, `local_id`, `fecha_compra`, `numero_documento` (opcional),
`notas` y `detalles` (`producto_id`, `cantidad`, `precio_unitario` con IVA). En una
transacción: busca la caja chica activa del local (400 si no hay), crea la compra con
tipo de documento `BOL`, `precios_con_iva=True`, `caja_chica_id`, `total_documento =
monto_total`, y llama `ingresar_compra(db, compra, actualizar_precio_compra=False)`;
un solo `commit`.

- Por qué un endpoint aparte y no un flag en `POST /api/compras/`: la excepción a D5
  queda en un solo lugar y explícita; el endpoint genérico no cambia.
- Permiso: cualquier usuario activo con el módulo `compras` (quien va al supermercado
  suele no ser admin). La corrección posterior sigue siendo solo admin (regla existente).

### D3. El precio con IVA es el costo; no se convierte

`precio_unitario` guarda el precio de la boleta y entra así al costo promedio. No se
guarda un neto aparte. `precios_con_iva` existe para rotular pantallas y Excel
("Precio c/IVA") y para no sumarle IVA a esa compra en ningún total sugerido.
- Alternativa descartada: guardar neto (÷1,19) y sumar el IVA como costo aparte; más
  columnas sin beneficio, dado que el IVA de boleta es costo.

### D4. `ingresar_compra` con `actualizar_precio_compra`

Se agrega el parámetro (default `True`, para OC y `/recibir` sin cambios). La boleta
pasa `False`: `precio_compra` es el precio neto de referencia del proveedor habitual y
lo usan las OC y el costeo de recetas; una compra de urgencia al detalle y con IVA lo
distorsionaría.

### D5. Excepción a D5 en edición y eliminación

- `update_compra`: una compra con boleta está `RECIBIDA`, así que entra por
  `_corregir_cantidades_compra_recibida`, que no llama a `_exigir_sin_productos_de_inventario`;
  no hay que tocar la validación. Se agrega test que lo fija.
- `delete_compra`: si `caja_chica_id` no es nulo, 400 siempre (también con `force`),
  como ya se hace con compras con pagos.
- `registrar_pago_compra`: ya falla por documento `BOL`; se agrega test.

### D6. Router `cajas_chicas`

Prefijo `/api/cajas-chicas`, montado con `require_modulo("compras")`:
- `GET /` (cajas del tenant con saldo calculado en una consulta agregada, sin N+1),
  `POST /`, `PUT /{id}` (nombre, fondo, activa) — admin.
- `POST /{id}/movimientos` (carga/ajuste), `POST /{id}/movimientos/{mov_id}/anular` — admin.
- `GET /{id}/rendicion?desde&hasta` y `GET /{id}/rendicion/excel` — admin.
- `GET /por-local/{local_id}` (saldo y activa) — cualquier usuario del módulo, para el
  formulario de boleta.

Rendición: saldo inicial = movimientos vigentes con `fecha < desde` − compras con
`fecha_compra < desde`; luego lista unificada ordenada por fecha. Fechas de compra en
`America/Santiago` (igual que el resto de los reportes).

### D7. Backoffice

- Compras → botón "Compra con boleta (caja chica)": selector de local (muestra saldo y
  alerta si queda negativo tras la compra), proveedor con alta rápida solo con nombre,
  buscador de productos (incluye inventariables), columna "Precio c/IVA". Total = suma.
- Nueva pantalla Compras → "Caja chica": tarjetas por local con saldo, fondo asignado y
  "por reponer" (`fondo − saldo`); cargas/ajustes; rendición con filtro de fechas y
  "Exportar a Excel".
- Listado, detalle y Excel de compras: etiqueta "Caja chica" y "Precios con IVA".

## Risks / Trade-offs

- [El costo promedio sube con compras de supermercado] → es lo acordado (IVA de boleta
  es costo); se aclara en la lección de valorización.
- [Delta de `compras` modifica un requisito de un change sin archivar] → archivar
  `add-ordenes-de-compra` antes; si no, el archive de este change falla.
- [Usuario no admin registra una boleta con error] → solo el admin corrige; la compra
  queda con el usuario y la fecha en notas/movimientos para trazabilidad.
- [Saldo negativo permitido] → alerta visible en el formulario y en la pantalla de caja
  chica; bloquear impediría registrar un gasto que ya ocurrió.
- [Proveedores duplicados por alta rápida ("Lider", "Líder")] → el alta rápida busca
  coincidencias por nombre antes de crear.

## Migration Plan

1. Migración Alembic: tablas `cajas_chicas`, `movimientos_caja_chica`; columnas
   `compras.caja_chica_id` (FK `SET NULL`, index) y `compras.precios_con_iva`
   (default `false`). Corre sola en el entrypoint del contenedor.
2. Verificar que existe el tipo de documento `BOL` en el tenant; la migración no crea datos.
3. Deploy backend y backoffice juntos (push a `main`), después de la prueba local y OK.
4. Rollback: `downgrade` elimina columnas y tablas; las compras con boleta quedan como
   compras `RECIBIDA` normales (el stock ya ingresado no se revierte).
