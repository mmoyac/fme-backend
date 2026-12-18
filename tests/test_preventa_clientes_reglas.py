"""Reglas puras de pre-venta a clientes (add-preventa-clientes-masas): hora de corte y saldo."""
from datetime import date, datetime, time
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from services import preventa_clientes as pc

TENANT = SimpleNamespace(preventa_hora_corte=time(14, 0))
ADMIN = SimpleNamespace(is_superadmin=False, role=SimpleNamespace(nombre="admin"))
VENDEDOR = SimpleNamespace(is_superadmin=False, role=SimpleNamespace(nombre="vendedor"))


def _cl(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=pc.TZ)


def test_manana_abierta_antes_del_corte():
    assert not pc.fecha_cerrada(TENANT, date(2026, 12, 16), _cl(2026, 12, 15, 13, 59))


def test_manana_cerrada_en_el_corte_y_despues():
    assert pc.fecha_cerrada(TENANT, date(2026, 12, 16), _cl(2026, 12, 15, 14, 0))
    assert pc.fecha_cerrada(TENANT, date(2026, 12, 16), _cl(2026, 12, 15, 15, 0))


def test_pasado_manana_abierta_despues_del_corte():
    assert not pc.fecha_cerrada(TENANT, date(2026, 12, 17), _cl(2026, 12, 15, 15, 0))


def test_hoy_siempre_cerrada():
    assert pc.fecha_cerrada(TENANT, date(2026, 12, 15), _cl(2026, 12, 15, 8, 0))


def test_primera_fecha_abierta():
    assert pc.primera_fecha_abierta(TENANT, _cl(2026, 12, 15, 10, 0)) == date(2026, 12, 16)
    assert pc.primera_fecha_abierta(TENANT, _cl(2026, 12, 15, 15, 0)) == date(2026, 12, 17)


def test_validar_corte_vendedor_rechazado_admin_permitido(monkeypatch):
    monkeypatch.setattr(pc, "ahora", lambda: _cl(2026, 12, 15, 15, 0))
    manana = _cl(2026, 12, 16, 10, 0)
    with pytest.raises(HTTPException) as e:
        pc.validar_corte(TENANT, manana, VENDEDOR)
    assert e.value.status_code == 403
    assert e.value.detail["fecha_sugerida"] == "2026-12-17"
    pc.validar_corte(TENANT, manana, ADMIN)  # no lanza


def test_saldo_con_abono_y_delivery():
    pedido = SimpleNamespace(
        monto_total=20000, costo_delivery=Decimal("3000"), modalidad_entrega="DESPACHO",
        pagos=[SimpleNamespace(monto=Decimal("10000"), medio_pago_id=1)],
    )
    assert pc.total_a_pagar(pedido) == Decimal("23000")
    assert pc.saldo(pedido) == Decimal("13000")


def test_saldo_retiro_ignora_delivery_y_devolucion_resta():
    pedido = SimpleNamespace(
        monto_total=20000, costo_delivery=Decimal("3000"), modalidad_entrega="RETIRO",
        pagos=[SimpleNamespace(monto=Decimal("20000"), medio_pago_id=1),
               SimpleNamespace(monto=Decimal("-5000"), medio_pago_id=1)],
    )
    assert pc.saldo(pedido) == Decimal("5000")
