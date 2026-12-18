"""Exportación de compras a Excel (add-ordenes-de-compra, grupo 1).

Hoja "Compras" (una fila por compra) y hoja "Detalle" (una fila por producto comprado).
"""
from datetime import date, datetime
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from utils.excel import FORMATO_CANTIDAD, FORMATO_CLP, Hoja, generar_xlsx_hojas

_TZ_CL = ZoneInfo("America/Santiago")

ENCABEZADOS_COMPRAS = [
    "ID", "Fecha", "Proveedor", "RUT proveedor", "Local", "Tipo documento", "N° documento",
    "OC de origen", "Estado", "Monto compra", "Total documento", "Vencimiento", "Estado de pago",
    "Pagado", "Saldo", "Conciliación con OC", "Diferencia factura vs OC", "Notas",
    "Caja chica", "Precios con IVA",
]
# El precio es neto salvo en compras con boleta de caja chica (columna "Precio con IVA"),
# donde es el precio de la boleta con IVA y ese es su costo (add-compras-boleta-caja-chica).
ENCABEZADOS_DETALLE = [
    "ID compra", "Fecha", "Proveedor", "N° documento", "Producto", "SKU", "Unidad de compra",
    "Cantidad", "Precio unitario", "Subtotal", "Precio con IVA",
]


ETIQUETAS_ESTADO_PAGO = {
    "PENDIENTE": "Pendiente", "PARCIAL": "Parcial", "VENCIDA": "Vencida", "PAGADA": "Pagada",
    "PAGADA_HISTORICA": "Pagada (histórica)", "NO_APLICA": "No aplica",
}


ETIQUETAS_CONCILIACION = {
    "PENDIENTE_FACTURA": "Falta factura", "CON_DIFERENCIA": "Con diferencia", "CONCILIADA": "Conciliada",
}


def _fecha(valor) -> Optional[date]:
    """Fecha en hora de Chile; Excel no acepta datetimes con zona horaria."""
    if valor is None:
        return None
    if isinstance(valor, datetime):
        if valor.tzinfo is not None:
            valor = valor.astimezone(_TZ_CL)
        return valor.date()
    return valor


def _num(valor) -> Optional[float]:
    return float(valor) if valor is not None else None


def filas_compras(compras: Iterable) -> tuple[list, list]:
    """Devuelve (filas de la hoja Compras, filas de la hoja Detalle)."""
    cabeceras, detalle = [], []
    for c in compras:
        fecha = _fecha(c.fecha_compra)
        proveedor = c.proveedor.nombre if c.proveedor else None
        tipo_doc = c.tipo_documento_rel.nombre if c.tipo_documento_rel else None
        estado_pago = c.estado_pago
        aplica_pago = estado_pago != "NO_APLICA"
        con_iva = bool(getattr(c, "precios_con_iva", False))
        cabeceras.append([
            c.id, fecha, proveedor, c.proveedor.rut if c.proveedor else None,
            c.local.nombre if c.local else None, tipo_doc, c.numero_documento,
            getattr(c, "orden_compra_codigo", None),
            c.estado, _num(c.monto_total), _num(c.total_documento), c.fecha_vencimiento,
            ETIQUETAS_ESTADO_PAGO.get(estado_pago, estado_pago), c.monto_pagado if aplica_pago else None,
            c.saldo if aplica_pago else None,
            ETIQUETAS_CONCILIACION.get(getattr(c, "estado_conciliacion", None)),
            getattr(c, "diferencia_oc", None), c.notas,
            getattr(c, "caja_chica_nombre", None), "Sí" if con_iva else "No",
        ])
        for d in c.detalles:
            producto = d.producto
            cantidad, precio = float(d.cantidad), float(d.precio_unitario)
            detalle.append([
                c.id, fecha, proveedor, c.numero_documento,
                producto.nombre if producto else f"Producto #{d.producto_id}",
                producto.sku if producto else None,
                (producto.unidad_compra_descripcion if producto else None) or None,
                cantidad, precio, round(cantidad * precio), "Sí" if con_iva else "No",
            ])
    return cabeceras, detalle


def generar_excel_compras(compras: Iterable) -> bytes:
    cabeceras, detalle = filas_compras(compras)
    return generar_xlsx_hojas([
        Hoja(
            "Compras", ENCABEZADOS_COMPRAS, cabeceras,
            anchos=[7, 11, 28, 13, 16, 16, 13, 12, 11, 13, 14, 12, 16, 12, 12, 17, 16, 30, 18, 10],
            formatos={1: "DD-MM-YYYY", 9: FORMATO_CLP, 10: FORMATO_CLP, 11: "DD-MM-YYYY",
                      13: FORMATO_CLP, 14: FORMATO_CLP, 16: FORMATO_CLP},
        ),
        Hoja(
            "Detalle", ENCABEZADOS_DETALLE, detalle,
            anchos=[10, 11, 28, 13, 32, 12, 18, 10, 16, 14, 10],
            formatos={1: "DD-MM-YYYY", 7: FORMATO_CANTIDAD, 8: FORMATO_CLP, 9: FORMATO_CLP},
        ),
    ])


# --- Órdenes de compra ---

ETIQUETAS_ESTADO_OC = {
    "BORRADOR": "Borrador", "EMITIDA": "Emitida", "RECIBIDA_PARCIAL": "Recibida parcial",
    "RECIBIDA": "Recibida", "CERRADA": "Cerrada con saldo", "ANULADA": "Anulada",
}
ENCABEZADOS_OC = [
    "N° OC", "Creada", "Emitida", "Proveedor", "Local", "Entrega esperada", "Estado",
    "Monto neto", "Con diferencias", "Notas",
]
ENCABEZADOS_OC_DETALLE = [
    "N° OC", "Proveedor", "Producto", "SKU", "Unidad de compra", "Pedido", "Recibido",
    "Rechazado", "Aceptado", "Diferencia", "Precio neto", "Subtotal neto", "Observación",
]


def filas_ordenes_compra(ocs: Iterable) -> tuple[list, list]:
    """`ocs`: objetos `OrdenCompraRead` (con líneas y productos fuera de la OC)."""
    cabeceras, detalle = [], []
    for oc in ocs:
        cabeceras.append([
            oc.codigo, _fecha(oc.created_at), _fecha(oc.emitida_at), oc.proveedor_nombre,
            oc.local_nombre, oc.fecha_entrega_esperada, ETIQUETAS_ESTADO_OC.get(oc.estado, oc.estado),
            oc.monto_total, "Sí" if oc.con_diferencias else "No", oc.notas,
        ])
        for l in oc.lineas:
            obs = "; ".join(f"Rechazo: {m}" for m in l.motivos_rechazo) or None
            detalle.append([
                oc.codigo, oc.proveedor_nombre, l.producto_nombre, l.producto_sku, l.unidad_compra,
                l.cantidad, l.recibido, l.rechazado, l.aceptado, l.diferencia,
                l.precio_unitario, round(l.subtotal), obs,
            ])
        for f in oc.fuera_de_oc:
            obs = f"No estaba en la orden: {f.motivo}" + (f"; Rechazo: {f.motivo_rechazo}" if f.motivo_rechazo else "")
            detalle.append([
                oc.codigo, oc.proveedor_nombre, f.producto_nombre, f.producto_sku, None,
                0, f.recibido, f.rechazado, f.aceptado, f.aceptado, None, None, obs,
            ])
    return cabeceras, detalle


def generar_excel_ordenes_compra(ocs: Iterable) -> bytes:
    cabeceras, detalle = filas_ordenes_compra(ocs)
    return generar_xlsx_hojas([
        Hoja("Órdenes de compra", ENCABEZADOS_OC, cabeceras,
             anchos=[11, 11, 11, 28, 16, 15, 17, 13, 14, 30],
             formatos={1: "DD-MM-YYYY", 2: "DD-MM-YYYY", 5: "DD-MM-YYYY", 7: FORMATO_CLP}),
        Hoja("Detalle", ENCABEZADOS_OC_DETALLE, detalle,
             anchos=[11, 26, 32, 12, 18, 10, 10, 10, 10, 11, 13, 14, 40],
             formatos={5: FORMATO_CANTIDAD, 6: FORMATO_CANTIDAD, 7: FORMATO_CANTIDAD,
                       8: FORMATO_CANTIDAD, 9: FORMATO_CANTIDAD, 10: FORMATO_CLP, 11: FORMATO_CLP}),
    ])
