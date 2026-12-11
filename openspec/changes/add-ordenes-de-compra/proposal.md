# Proposal

## Why

Hoy una compra se registra a partir de la factura que llega, sin nada que diga qué se
pidió. Las vendedoras reciben lo que traiga el proveedor (cantidades distintas, productos
no pedidos, mercadería en mal estado) y las diferencias se descubren después, lo que
obliga a gestionar notas de crédito y trabajo administrativo. Se necesita que lo pedido
quede registrado en el sistema y que la recepción se controle contra eso **antes** de que
la mercadería entre al stock. Además, el cliente pidió poder exportar las compras a Excel.

## What Changes

- **Órdenes de compra (OC)**: el administrador crea una OC (proveedor, local de entrega,
  productos, cantidades en unidad de compra, precio acordado, fecha esperada). Estados:
  `BORRADOR → EMITIDA → RECIBIDA_PARCIAL → RECIBIDA / CERRADA`, más `ANULADA`. Correlativo
  por tenant (`OC-000001`).
- **PDF de la OC** para enviar al proveedor, con botón para compartir por **WhatsApp**
  (sin correo automático).
- **Recepción de mercadería a ciegas**: la vendedora del local abre la OC pendiente y
  registra, por producto, lo que llegó, **sin ver la cantidad pedida ni los precios**.
  Puede rechazar unidades en mal estado indicando el motivo. Si llega un producto que no
  está en la OC, puede recibirlo solo **con motivo obligatorio**.
- **Reconteo**: al enviar el conteo, el sistema indica qué productos no cuadran con la OC
  (sin revelar la cantidad pedida) y permite un único reconteo antes de confirmar, con el
  proveedor aún presente.
- **Ingreso a stock**: al confirmar la recepción se genera automáticamente una compra
  `RECIBIDA` con lo aceptado (a precio de la OC), que impacta inventario y costos igual
  que hoy. Lo rechazado no entra al stock. Se admiten recepciones parciales; el admin
  puede cerrar una OC con saldo pendiente.
- **Informe de diferencias** por OC para el administrador: faltantes, sobrantes,
  rechazados y productos fuera de la OC, con sus motivos.
- **Conciliación de factura**: el admin registra los datos de la factura del proveedor
  (número, total) en la compra generada; el sistema compara el total facturado con el
  valor de lo recibido a precio de OC y marca la diferencia antes de pagar.
- **BREAKING**: una compra que contenga productos cuyo tipo **afecta inventario** ya no
  se puede crear directamente; debe originarse en la recepción de una OC. Las compras de
  productos operacionales (arriendo, luz, HH) siguen pudiendo registrarse directamente.
  Las compras `PENDIENTE` existentes al momento del despliegue se pueden seguir recibiendo.
- **Exportar a Excel** el listado de compras y el de órdenes de compra, respetando los
  filtros (fechas, proveedor, local, estado), con hoja de cabeceras y hoja de detalle.

## Capabilities

### New Capabilities
- `ordenes-compra`: ciclo de vida de la orden de compra (creación por admin, estados,
  PDF y envío por WhatsApp, cierre con saldo, anulación, informe de diferencias,
  exportación a Excel).
- `recepcion-mercaderia`: recepción a ciegas contra una OC en el local (conteo, reconteo,
  rechazos y productos fuera de la OC con motivo), y su ingreso a inventario.

### Modified Capabilities
- `compras`: obligatoriedad de OC para productos que afectan inventario, compra generada
  desde la recepción, conciliación del total facturado contra la OC y exportación a Excel.

## Impact

- **fme-backend**: modelos y migración Alembic nuevos (`ordenes_compra`,
  `detalles_orden_compra`, `recepciones_oc`, `detalles_recepcion_oc`, columnas de
  vínculo y conciliación en `compras`); router nuevo `ordenes_compra`
  (`/api/ordenes-compra`); cambios en `routers/compras.py` (validación de OC,
  exportación); la lógica de "recibir compra" se extrae a un servicio reutilizable;
  PDF con `reportlab` y Excel con `utils/excel.py` (dependencias ya instaladas).
- **fme-backoffice**: pantallas nuevas "Órdenes de compra" (admin) y "Recepción de
  mercadería" (vendedoras, uso desde el celular); botón de exportar en Compras y OC;
  el formulario "Nueva compra" deja de ofrecer productos inventariables.
- **Menús/RBAC**: nuevas entradas de menú en los scripts de sincronización de menús.
- **Capacitación**: el módulo compras no tiene lecciones; se crean
  `capacitacion/compras/` (órdenes de compra, recepción de mercadería, conciliación).
  Revisar si `capacitacion/inventario/06-historial-de-movimientos.html` menciona el
  ingreso por compras y actualizarla.
- Coordinación con changes abiertos que tocan `compras` (`add-cuentas-por-pagar-compras`,
  `add-valorizacion-inventario`, `fix-compras-overflow-monto`, `ver-detalle-compra`):
  este change solo **agrega** requisitos a `compras` para no chocar con ellos.
