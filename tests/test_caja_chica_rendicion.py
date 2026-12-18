"""Rendición de caja chica (add-compras-boleta-caja-chica), sin BD.

La prueba de punta a punta contra la BD (transacción que se deshace) está en
scripts/verificar_compras_boleta_caja_chica.py.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as NS

from services.caja_chica import armar_rendicion, fecha_local


def _mov(id, fecha, tipo, monto, anulado=False):
    return NS(id=id, fecha=fecha, tipo=tipo, monto=monto, anulado=anulado, descripcion=f"{tipo} {id}")


def _compra(id, fecha_compra, total, proveedor="Lider", numero="123"):
    return NS(id=id, fecha_compra=fecha_compra, monto_total=total, proveedor_nombre=proveedor, numero_documento=numero)


DESDE, HASTA = date(2026, 12, 1), date(2026, 12, 15)


def test_saldo_inicial_considera_lo_anterior_al_periodo():
    movs = [_mov(1, date(2026, 11, 20), "CARGA", 100000), _mov(2, date(2026, 11, 25), "CARGA", 50000, anulado=True)]
    compras = [_compra(10, datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc), 23990)]
    r = armar_rendicion(movs, compras, DESDE, HASTA)
    assert r.saldo_inicial == Decimal("76010")
    assert r.lineas == []
    assert r.saldo_final == Decimal("76010")


def test_movimientos_del_periodo_y_saldo_final():
    movs = [
        _mov(1, date(2026, 11, 20), "CARGA", 100000),
        _mov(2, date(2026, 12, 3), "AJUSTE", -1500),
        _mov(3, date(2026, 12, 10), "CARGA", 80000),
        _mov(4, date(2026, 12, 11), "CARGA", 80000, anulado=True),  # digitada dos veces
        _mov(5, date(2026, 12, 20), "CARGA", 999),  # fuera del período
    ]
    compras = [
        _compra(10, datetime(2026, 12, 2, 14, 0, tzinfo=timezone.utc), 23990),
        _compra(11, datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc), 5000),  # fuera
    ]
    r = armar_rendicion(movs, compras, DESDE, HASTA)
    assert [l.tipo for l in r.lineas] == ["COMPRA", "AJUSTE", "CARGA", "CARGA"]
    assert r.lineas[-1].anulado is True
    assert r.total_cargas == Decimal("80000")
    assert r.total_ajustes == Decimal("-1500")
    assert r.total_compras == Decimal("23990")
    assert r.saldo_final == Decimal("100000") - 1500 + 80000 - 23990


def test_saldo_puede_quedar_negativo():
    r = armar_rendicion([_mov(1, DESDE, "CARGA", 10000)],
                        [_compra(10, datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc), 15000)], DESDE, HASTA)
    assert r.saldo_final == Decimal("-5000")


def test_compra_de_madrugada_utc_cae_en_el_dia_chileno_anterior():
    # 2026-12-16 02:00 UTC = 2026-12-15 23:00 en Chile (verano, UTC-3): entra al período
    compra = _compra(10, datetime(2026, 12, 16, 2, 0, tzinfo=timezone.utc), 1000)
    assert fecha_local(compra.fecha_compra) == date(2026, 12, 15)
    r = armar_rendicion([], [compra], DESDE, HASTA)
    assert r.total_compras == Decimal("1000")
