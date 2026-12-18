"""
Cuentas por pagar de compras (change add-cuentas-por-pagar-compras).

El estado de pago se CALCULA (no se persiste) porque VENCIDA depende de la fecha actual.
Precedencia: NO_APLICA → PAGADA_HISTORICA → PAGADA → VENCIDA → PARCIAL → PENDIENTE.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional

# Documentos de compra que generan deuda con el proveedor
CODIGOS_CON_DEUDA = {"FAC", "ND"}

NO_APLICA = "NO_APLICA"
PAGADA_HISTORICA = "PAGADA_HISTORICA"
PAGADA = "PAGADA"
VENCIDA = "VENCIDA"
PARCIAL = "PARCIAL"
PENDIENTE = "PENDIENTE"
ESTADOS_PAGO = [PENDIENTE, PARCIAL, VENCIDA, PAGADA, PAGADA_HISTORICA, NO_APLICA]

CERO = Decimal("0")


@dataclass
class ResumenPago:
    estado: str
    total: Decimal  # deuda: total de la factura − NC registradas
    pagado: Decimal
    saldo: Decimal
    # add-devolucion-nota-credito-proveedor
    total_factura: Decimal = CERO
    total_nc: Decimal = CERO
    saldo_a_favor: Decimal = CERO  # pagado de más tras registrar una NC (solo informativo)


def _dec(valor) -> Decimal:
    if valor is None:
        return CERO
    return valor if isinstance(valor, Decimal) else Decimal(str(valor))


def genera_deuda(codigo_tipo_documento: Optional[str]) -> bool:
    return (codigo_tipo_documento or "").upper() in CODIGOS_CON_DEUDA


def pagado_vigente(compra) -> Decimal:
    return sum((_dec(p.monto) for p in (compra.pagos or []) if not p.anulado), CERO)


def total_factura(compra) -> Decimal:
    """Total de la factura: total_documento si existe, si no el monto de la compra."""
    if compra.total_documento is not None:
        return _dec(compra.total_documento)
    return _dec(compra.monto_total)


def total_nc_registradas(compra) -> Decimal:
    """Suma de las NC de proveedor REGISTRADA de la compra (add-devolucion-nota-credito-proveedor)."""
    return sum((_dec(nc.monto_total) for nc in (getattr(compra, "notas_credito_proveedor", None) or [])
                if nc.estado == "REGISTRADA"), CERO)


def total_deuda(compra) -> Decimal:
    """Total adeudado: total de la factura menos las NC registradas."""
    return total_factura(compra) - total_nc_registradas(compra)


def resumen_pago(compra, hoy: Optional[date] = None) -> ResumenPago:
    hoy = hoy or date.today()
    codigo = compra.tipo_documento_rel.codigo if compra.tipo_documento_rel else None
    if not genera_deuda(codigo):
        return ResumenPago(NO_APLICA, CERO, CERO, CERO)

    factura = total_factura(compra)
    nc = total_nc_registradas(compra)
    total = factura - nc
    pagado = pagado_vigente(compra)
    if compra.pago_historico:
        return ResumenPago(PAGADA_HISTORICA, total, pagado, CERO, factura, nc, CERO)

    saldo = max(total - pagado, CERO)
    a_favor = max(pagado - total, CERO)
    if saldo <= 0:
        estado = PAGADA
    elif compra.fecha_vencimiento and hoy > compra.fecha_vencimiento:
        estado = VENCIDA
    elif pagado > 0:
        estado = PARCIAL
    else:
        estado = PENDIENTE
    return ResumenPago(estado, total, pagado, saldo, factura, nc, a_favor)


def vencimiento_por_defecto(fecha_compra, plazo_pago_dias: Optional[int]) -> date:
    base = fecha_compra.date() if isinstance(fecha_compra, datetime) else (fecha_compra or date.today())
    return base + timedelta(days=plazo_pago_dias if plazo_pago_dias is not None else 30)


def aplicar_defectos(compra, codigo_tipo_documento: Optional[str], plazo_pago_dias: Optional[int]) -> None:
    """Completa total_documento y fecha_vencimiento si la compra genera deuda y no se informaron."""
    if not genera_deuda(codigo_tipo_documento):
        return
    if compra.total_documento is None:
        compra.total_documento = compra.monto_total
    if compra.fecha_vencimiento is None:
        compra.fecha_vencimiento = vencimiento_por_defecto(compra.fecha_compra, plazo_pago_dias)
