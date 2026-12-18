"""Reglas de NC de proveedor y deuda neta (add-devolucion-nota-credito-proveedor), sin BD.

La prueba de punta a punta contra la BD (en una transacción que se deshace) está en
scripts/verificar_devolucion_nota_credito.py.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as NS

from services import cuentas_por_pagar as cxp
from services import ordenes_compra as oc_svc
from services import devoluciones_proveedor as dev_svc


def _nc(estado, monto=None, esperado=None, numero=None):
    return NS(estado=estado, monto_total=monto, monto_esperado=esperado, numero_documento=numero)


def _compra(total_documento=266084, monto_total=195650, pagos=(), ncs=(), oc=True, factura=True,
            conciliada=False, nota=None, vence=date(2027, 1, 16)):
    return NS(
        total_documento=total_documento, monto_total=monto_total, pago_historico=False,
        tipo_documento_rel=NS(codigo="FAC"), fecha_vencimiento=vence,
        pagos=[NS(monto=m, anulado=False) for m in pagos], notas_credito_proveedor=list(ncs),
        orden_compra_id=15 if oc else None,
        factura_registrada_at=datetime.now(timezone.utc) if factura else None,
        conciliada=conciliada, conciliacion_nota=nota, conciliada_por_id=None, conciliada_at=None,
    )


HOY = date(2026, 12, 17)


def test_con_iva_redondea_igual_que_la_conciliacion():
    assert oc_svc.con_iva(Decimal("27950")) == Decimal("33260")  # 33.260,5 → mitad al par
    assert oc_svc.con_iva(Decimal("195650")) == Decimal("232824")  # 232.823,5 → mitad al par


def test_factura_con_nc_registrada_descuenta_la_deuda():
    r = cxp.resumen_pago(_compra(ncs=[_nc("REGISTRADA", 33260, numero="881")]), HOY)
    assert (r.total_factura, r.total_nc, r.total, r.saldo) == (266084, 33260, 232824, 232824)
    assert r.estado == cxp.PENDIENTE


def test_nc_pendiente_o_descartada_no_descuenta():
    r = cxp.resumen_pago(_compra(ncs=[_nc("PENDIENTE", esperado=33260), _nc("DESCARTADA", 10000)]), HOY)
    assert r.total == 266084 and r.total_nc == 0


def test_nc_despues_de_pagar_todo_deja_saldo_a_favor():
    r = cxp.resumen_pago(_compra(pagos=[266084], ncs=[_nc("REGISTRADA", 33260)]), HOY)
    assert r.estado == cxp.PAGADA and r.saldo == 0 and r.saldo_a_favor == 33260


def test_diferencia_oc_resta_las_nc_registradas():
    # Factura por 40 kg ($266.084), aceptados 35 kg (neto $195.650 → esperado $232.824)
    sin_nc = _compra()
    assert oc_svc.diferencia_oc(sin_nc) == 33260
    con_nc = _compra(ncs=[_nc("REGISTRADA", 33260, numero="881")])
    assert oc_svc.diferencia_oc(con_nc) == 0


def test_reconciliar_concilia_sola_si_queda_en_cero():
    c = _compra(ncs=[_nc("REGISTRADA", 33260, numero="881")])
    oc_svc.reconciliar_por_nc(c, NS(id=7))
    assert c.conciliada and c.conciliacion_nota == "Cuadra con la OC y NC n.º 881" and c.conciliada_por_id == 7


def test_reconciliar_no_toca_si_no_cierra_la_diferencia():
    c = _compra(ncs=[_nc("REGISTRADA", 30000, numero="881")])
    oc_svc.reconciliar_por_nc(c, NS(id=7))
    assert not c.conciliada and oc_svc.diferencia_oc(c) == 3260


def test_reconciliar_respeta_conciliacion_manual():
    c = _compra(conciliada=True, nota="Proveedor emitirá NC")
    oc_svc.reconciliar_por_nc(c, NS(id=7))
    assert c.conciliada and c.conciliacion_nota == "Proveedor emitirá NC"


def test_reconciliar_deshace_la_automatica_al_anular_la_nc():
    c = _compra(conciliada=True, nota="Cuadra con la OC y NC n.º 881",
                ncs=[_nc("DESCARTADA", 33260, numero="881")])
    oc_svc.reconciliar_por_nc(c, NS(id=7))
    assert not c.conciliada and c.conciliacion_nota is None


def test_devuelto_por_producto_ignora_anuladas():
    compra = NS(devoluciones_proveedor=[
        NS(estado="REGISTRADA", detalles=[NS(producto_id=1, cantidad=5), NS(producto_id=2, cantidad=1)]),
        NS(estado="ANULADA", detalles=[NS(producto_id=1, cantidad=10)]),
        NS(estado="REGISTRADA", detalles=[NS(producto_id=1, cantidad=2.5)]),
    ])
    assert dev_svc.devuelto_por_producto(compra) == {1: Decimal("7.5"), 2: Decimal("1")}


def test_esperado_descuenta_lo_devuelto():
    c = _compra(ncs=[_nc("REGISTRADA", 33260, numero="881"), _nc("REGISTRADA", 13304, numero="882")])
    c.devoluciones_proveedor = [
        NS(estado="REGISTRADA", detalles=[NS(cantidad=2, precio_unitario=5590)]),
        NS(estado="ANULADA", detalles=[NS(cantidad=5, precio_unitario=5590)]),
    ]
    assert oc_svc.total_esperado(c) == Decimal("232824") - Decimal("13304")
    assert oc_svc.diferencia_oc(c) == 0
