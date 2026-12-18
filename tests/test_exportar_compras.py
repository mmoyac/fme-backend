"""Tests de la exportación de compras a Excel (add-ordenes-de-compra, grupo 1)."""
from datetime import date, datetime, timezone
from io import BytesIO
from types import SimpleNamespace

from openpyxl import load_workbook

from services.exportar_compras import (
    ENCABEZADOS_COMPRAS, ENCABEZADOS_DETALLE, filas_compras, generar_excel_compras,
)
from utils.excel import Hoja, generar_xlsx, generar_xlsx_hojas


def _compra(**kw):
    harina = SimpleNamespace(nombre="Harina", sku="HAR-01", unidad_compra_descripcion="Saco 25 kg")
    base = dict(
        id=7,
        # 02:30 UTC del 1-dic = 23:30 del 30-nov en Chile
        fecha_compra=datetime(2026, 12, 1, 2, 30, tzinfo=timezone.utc),
        proveedor=SimpleNamespace(nombre="Molino Sur", rut="76.123.456-7"),
        tipo_documento_rel=SimpleNamespace(nombre="Factura"),
        local=SimpleNamespace(nombre="Centro"),
        numero_documento="1234", estado="RECIBIDA", monto_total=50000, total_documento=59500,
        fecha_vencimiento=date(2026, 12, 31), estado_pago="PARCIAL", monto_pagado=20000.0,
        saldo=39500.0, notas=None, orden_compra_codigo="OC-000003",
        estado_conciliacion="CON_DIFERENCIA", diferencia_oc=1000.0,
        detalles=[SimpleNamespace(producto_id=1, producto=harina, cantidad=2, precio_unitario=25000)],
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_filas_compras_cabecera_y_detalle():
    cab, det = filas_compras([_compra()])
    assert len(cab[0]) == len(ENCABEZADOS_COMPRAS)
    assert cab[0][:10] == [7, date(2026, 11, 30), "Molino Sur", "76.123.456-7", "Centro",
                           "Factura", "1234", "OC-000003", "RECIBIDA", 50000.0]
    assert cab[0][12:17] == ["Parcial", 20000.0, 39500.0, "Con diferencia", 1000.0]
    assert det == [[7, date(2026, 11, 30), "Molino Sur", "1234", "Harina", "HAR-01",
                    "Saco 25 kg", 2.0, 25000.0, 50000, "No"]]
    assert len(det[0]) == len(ENCABEZADOS_DETALLE)
    assert cab[0][-2:] == [None, "No"]


def test_compra_con_boleta_de_caja_chica_se_rotula_con_iva():
    cab, det = filas_compras([_compra(caja_chica_nombre="Caja chica Lampa", precios_con_iva=True,
                                      orden_compra_codigo=None)])
    assert cab[0][-2:] == ["Caja chica Lampa", "Sí"]
    assert det[0][-1] == "Sí"


def test_compra_sin_cuenta_por_pagar_no_muestra_pagado_ni_saldo():
    cab, _ = filas_compras([_compra(estado_pago="NO_APLICA", monto_pagado=0.0, saldo=0.0)])
    assert cab[0][12:15] == ["No aplica", None, None]


def test_excel_compras_tiene_dos_hojas():
    wb = load_workbook(BytesIO(generar_excel_compras([_compra(), _compra(id=8, detalles=[])])))
    assert wb.sheetnames == ["Compras", "Detalle"]
    assert wb["Compras"].max_row == 3  # encabezado + 2 compras
    assert wb["Detalle"].max_row == 2  # encabezado + 1 producto
    assert wb["Compras"]["A1"].value == "ID"


def test_generar_xlsx_una_hoja_sigue_igual():
    wb = load_workbook(BytesIO(generar_xlsx("Clientes", ["A", "B"], [[1, 2]])))
    assert wb.sheetnames == ["Clientes"]
    assert [c.value for c in wb.active[2]] == [1, 2]


def test_generar_xlsx_hojas_varias():
    wb = load_workbook(BytesIO(generar_xlsx_hojas([Hoja("Uno", ["x"], [[1]]), Hoja("Dos", ["y"], [])])))
    assert wb.sheetnames == ["Uno", "Dos"]
