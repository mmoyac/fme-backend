"""Rendición de caja chica a Excel (add-compras-boleta-caja-chica).

Hoja "Movimientos": saldo inicial, una fila por carga/ajuste/compra del período y saldo final.
Hoja "Detalle compras": una fila por producto de las compras del período (precios con IVA).
"""
from services.caja_chica import fecha_local
from utils.excel import FORMATO_CANTIDAD, FORMATO_CLP, Hoja, generar_xlsx_hojas

ETIQUETAS_TIPO = {"CARGA": "Carga", "AJUSTE": "Ajuste", "COMPRA": "Compra"}
ENCABEZADOS_MOVIMIENTOS = ["Fecha", "Tipo", "Descripción", "Proveedor", "N° boleta", "Monto", "Anulado", "Saldo"]
ENCABEZADOS_DETALLE = [
    "ID compra", "Fecha", "Proveedor", "N° boleta", "Producto", "SKU", "Unidad de compra",
    "Cantidad", "Precio unitario c/IVA", "Subtotal c/IVA",
]


def filas_rendicion(r, compras) -> tuple[list, list]:
    movimientos = [[r.desde, "Saldo inicial", None, None, None, None, None, float(r.saldo_inicial)]]
    saldo = r.saldo_inicial
    for l in r.lineas:
        if not l.anulado:
            saldo += l.monto
        movimientos.append([
            l.fecha, ETIQUETAS_TIPO.get(l.tipo, l.tipo), l.descripcion, l.proveedor, l.numero_documento,
            float(l.monto), "Sí" if l.anulado else None, float(saldo),
        ])
    movimientos += [
        [None, "Total cargas", None, None, None, float(r.total_cargas), None, None],
        [None, "Total ajustes", None, None, None, float(r.total_ajustes), None, None],
        [None, "Total compras", None, None, None, -float(r.total_compras), None, None],
        [r.hasta, "Saldo final", None, None, None, None, None, float(r.saldo_final)],
    ]

    detalle = []
    for c in sorted(compras, key=lambda c: (fecha_local(c.fecha_compra), c.id)):
        f = fecha_local(c.fecha_compra)
        if f is None or f < r.desde or f > r.hasta:
            continue
        proveedor = c.proveedor.nombre if c.proveedor else None
        for d in c.detalles:
            p = d.producto
            cantidad, precio = float(d.cantidad), float(d.precio_unitario)
            detalle.append([
                c.id, f, proveedor, c.numero_documento,
                p.nombre if p else f"Producto #{d.producto_id}", p.sku if p else None,
                (p.unidad_compra_descripcion if p else None) or None,
                cantidad, precio, round(cantidad * precio),
            ])
    return movimientos, detalle


def generar_excel_rendicion(caja, r, compras) -> bytes:
    movimientos, detalle = filas_rendicion(r, compras)
    return generar_xlsx_hojas([
        Hoja("Movimientos", ENCABEZADOS_MOVIMIENTOS, movimientos,
             anchos=[11, 14, 36, 24, 12, 13, 9, 13],
             formatos={0: "DD-MM-YYYY", 5: FORMATO_CLP, 7: FORMATO_CLP}),
        Hoja("Detalle compras", ENCABEZADOS_DETALLE, detalle,
             anchos=[10, 11, 24, 12, 32, 12, 18, 10, 18, 14],
             formatos={1: "DD-MM-YYYY", 7: FORMATO_CANTIDAD, 8: FORMATO_CLP, 9: FORMATO_CLP}),
    ])
