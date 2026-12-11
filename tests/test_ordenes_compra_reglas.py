"""Reglas de órdenes de compra y recepción a ciegas (add-ordenes-de-compra), sin BD.

La prueba de punta a punta contra la BD (en una transacción que se deshace) está en
scripts/verificar_ordenes_compra.py.
"""
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from schemas.ordenes_compra import RecepcionVista, ResultadoConteo, ProductoRecepcion
from services import ordenes_compra as svc


def _oc(lineas, recepciones=()):
    return NS(detalles=[NS(id=i, producto_id=pid, cantidad=c) for i, (pid, c) in enumerate(lineas, start=1)],
              recepciones=list(recepciones))


def _rec(estado, detalles):
    return NS(estado=estado, detalles=[
        NS(detalle_oc_id=d, cantidad_recibida=r, cantidad_rechazada=x, motivo_rechazo="roto" if x else None)
        for d, r, x in detalles
    ])


def test_productos_a_revisar_compara_lo_que_llego_contra_el_saldo():
    oc = _oc([(10, 10), (20, 5), (30, 2)])
    conteo = _rec("EN_REVISION", [(1, 9, 1), (2, 5, 0), (3, 0, 0)])
    # Harina: llegaron 9 de 10 → revisar. Queso: 5 de 5 → OK. Producto 30: llegó 0 de 2 → revisar
    assert svc.productos_a_revisar(oc, conteo) == [10, 30]


def test_saldo_descuenta_recepciones_confirmadas_y_no_las_en_revision():
    oc = _oc([(10, 10)], [_rec("CONFIRMADA", [(1, 6, 1)]), _rec("EN_REVISION", [(1, 4, 0)])])
    assert svc.saldo_por_linea(oc) == {1: 5.0}  # 10 − (6 − 1)
    conteo = _rec("EN_REVISION", [(1, 5, 0)])
    assert svc.productos_a_revisar(oc, conteo) == []


def test_linea_completa_no_contada_no_se_revisa():
    oc = _oc([(10, 2), (20, 3)], [_rec("CONFIRMADA", [(1, 2, 0), (2, 1, 0)])])
    conteo = _rec("EN_REVISION", [(2, 2, 0)])
    assert svc.productos_a_revisar(oc, conteo) == []


def test_estado_por_recepcion_y_diferencias():
    oc = _oc([(10, 10), (20, 5)], [_rec("CONFIRMADA", [(1, 9, 1), (2, 6, 0)])])
    assert svc.estado_por_recepcion(oc) == "RECIBIDA_PARCIAL"  # harina 8 de 10
    assert svc.tiene_diferencias(oc)
    completa = _oc([(10, 2)], [_rec("CONFIRMADA", [(1, 2, 0)])])
    assert svc.estado_por_recepcion(completa) == "RECIBIDA"
    assert not svc.tiene_diferencias(completa)
    sin_recepcion = _oc([(10, 2)])
    assert not svc.tiene_diferencias(sin_recepcion)


def test_producto_fuera_de_oc_cuenta_como_diferencia():
    oc = _oc([(10, 2)], [_rec("CONFIRMADA", [(1, 2, 0), (None, 3, 0)])])
    assert svc.tiene_diferencias(oc)
    assert svc.estado_por_recepcion(oc) == "RECIBIDA"


def _compra(**kw):
    base = dict(orden_compra_id=1, monto_total=100000, total_documento=119000, conciliada=False,
                factura_registrada_at=datetime.now(timezone.utc))
    base.update(kw)
    return NS(**base)


def test_conciliacion():
    assert svc.estado_conciliacion(_compra(orden_compra_id=None)) is None
    assert svc.estado_conciliacion(_compra(factura_registrada_at=None)) == "PENDIENTE_FACTURA"
    assert svc.diferencia_oc(_compra(factura_registrada_at=None)) is None
    assert svc.diferencia_oc(_compra()) == 0
    con_dif = _compra(total_documento=129000)
    assert svc.diferencia_oc(con_dif) == 10000
    assert svc.estado_conciliacion(con_dif) == "CON_DIFERENCIA"
    assert svc.estado_conciliacion(_compra(total_documento=129000, conciliada=True)) == "CONCILIADA"
    assert int(svc.total_esperado(_compra(monto_total=1233540))) == 1467913


def test_esquemas_de_recepcion_no_exponen_cantidades_pedidas_ni_precios():
    prohibidos = ("cantidad", "precio", "monto", "saldo", "subtotal", "pedido")

    def campos(modelo, vistos=None):
        vistos = vistos or set()
        nombres = set()
        for nombre, f in modelo.model_fields.items():
            if nombre == "pedidos_admin":  # Solo se llena para administradores (se verifica en el script e2e)
                continue
            nombres.add(nombre)
            sub = getattr(f.annotation, "__args__", (f.annotation,))
            for t in sub:
                for tt in getattr(t, "__args__", (t,)):
                    if hasattr(tt, "model_fields") and tt not in vistos:
                        vistos.add(tt)
                        nombres |= campos(tt, vistos)
        return nombres

    expuestos = campos(RecepcionVista) | campos(ResultadoConteo) | campos(ProductoRecepcion)
    # La vista sí incluye lo que la propia vendedora contó (cantidad_recibida/rechazada), nada más
    sospechosos = {n for n in expuestos if any(p in n for p in prohibidos)}
    assert sospechosos == {"cantidad_recibida", "cantidad_rechazada"}, sospechosos
