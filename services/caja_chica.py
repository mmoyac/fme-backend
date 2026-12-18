"""Caja chica por local (add-compras-boleta-caja-chica).

Saldo = cargas y ajustes vigentes − monto_total de las compras pagadas con la caja (D1).
Las compras no son movimientos: si una compra se corrige, el saldo la sigue solo.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from database import models

TZ_CL = ZoneInfo("America/Santiago")
ESTADOS_COMPRA_EXCLUIDOS = ("ANULADA",)


def _dec(valor) -> Decimal:
    return Decimal(str(valor or 0))


def fecha_local(valor) -> Optional[date]:
    """Fecha calendario en Chile de un datetime (con o sin zona) o date."""
    if valor is None:
        return None
    if isinstance(valor, datetime):
        if valor.tzinfo:
            valor = valor.astimezone(TZ_CL)
        return valor.date()
    return valor


# --- Saldo ---------------------------------------------------------------------

def saldos(db: Session, caja_ids: Iterable[int]) -> Dict[int, Decimal]:
    """Saldo de varias cajas con dos consultas agregadas (sin N+1)."""
    ids = list(caja_ids)
    if not ids:
        return {}
    res = {i: Decimal("0") for i in ids}
    for caja_id, total in db.query(
        models.MovimientoCajaChica.caja_chica_id, func.coalesce(func.sum(models.MovimientoCajaChica.monto), 0)
    ).filter(
        models.MovimientoCajaChica.caja_chica_id.in_(ids),
        models.MovimientoCajaChica.anulado.is_(False),
    ).group_by(models.MovimientoCajaChica.caja_chica_id):
        res[caja_id] += _dec(total)
    for caja_id, total in db.query(
        models.Compra.caja_chica_id, func.coalesce(func.sum(models.Compra.monto_total), 0)
    ).filter(
        models.Compra.caja_chica_id.in_(ids),
        models.Compra.estado.notin_(ESTADOS_COMPRA_EXCLUIDOS),
    ).group_by(models.Compra.caja_chica_id):
        res[caja_id] -= _dec(total)
    return res


def saldo(db: Session, caja_id: int) -> Decimal:
    return saldos(db, [caja_id])[caja_id]


def caja_activa_del_local(db: Session, local_id: int, tenant_id: int) -> Optional[models.CajaChica]:
    return db.query(models.CajaChica).filter(
        models.CajaChica.local_id == local_id,
        models.CajaChica.tenant_id == tenant_id,
        models.CajaChica.activa.is_(True),
    ).first()


# --- Rendición -----------------------------------------------------------------

@dataclass
class LineaRendicion:
    fecha: date
    tipo: str  # CARGA | AJUSTE | COMPRA
    descripcion: str
    monto: Decimal  # con signo: las compras restan
    anulado: bool = False
    compra_id: Optional[int] = None
    movimiento_id: Optional[int] = None
    proveedor: Optional[str] = None
    numero_documento: Optional[str] = None


@dataclass
class Rendicion:
    desde: date
    hasta: date
    saldo_inicial: Decimal
    lineas: List[LineaRendicion] = field(default_factory=list)
    total_cargas: Decimal = Decimal("0")
    total_ajustes: Decimal = Decimal("0")
    total_compras: Decimal = Decimal("0")  # positivo: lo gastado
    saldo_final: Decimal = Decimal("0")


def armar_rendicion(movimientos, compras, desde: date, hasta: date) -> Rendicion:
    """Arma la rendición a partir de movimientos (fecha, tipo, monto, anulado, ...) y compras
    (fecha_compra, monto_total, ...). Sin BD, para poder probarla aislada."""
    saldo_inicial = Decimal("0")
    lineas: List[LineaRendicion] = []
    for m in movimientos:
        if m.fecha < desde:
            if not m.anulado:
                saldo_inicial += _dec(m.monto)
        elif m.fecha <= hasta:
            lineas.append(LineaRendicion(
                fecha=m.fecha, tipo=m.tipo, descripcion=m.descripcion, monto=_dec(m.monto),
                anulado=bool(m.anulado), movimiento_id=getattr(m, "id", None),
            ))
    for c in compras:
        f = fecha_local(c.fecha_compra)
        if f is None or f > hasta:
            continue
        if f < desde:
            saldo_inicial -= _dec(c.monto_total)
            continue
        proveedor = getattr(c, "proveedor_nombre", None)
        lineas.append(LineaRendicion(
            fecha=f, tipo="COMPRA", monto=-_dec(c.monto_total), compra_id=getattr(c, "id", None),
            proveedor=proveedor, numero_documento=getattr(c, "numero_documento", None),
            descripcion=f"Compra #{getattr(c, 'id', '')} {proveedor or ''}".strip(),
        ))
    orden = {"CARGA": 0, "AJUSTE": 1, "COMPRA": 2}
    lineas.sort(key=lambda l: (l.fecha, orden.get(l.tipo, 9), l.movimiento_id or l.compra_id or 0))

    r = Rendicion(desde=desde, hasta=hasta, saldo_inicial=saldo_inicial, lineas=lineas)
    for l in lineas:
        if l.anulado:
            continue
        if l.tipo == "CARGA":
            r.total_cargas += l.monto
        elif l.tipo == "AJUSTE":
            r.total_ajustes += l.monto
        else:
            r.total_compras -= l.monto
    r.saldo_final = r.saldo_inicial + r.total_cargas + r.total_ajustes - r.total_compras
    return r


def rendicion(db: Session, caja: models.CajaChica, desde: date, hasta: date):
    """Devuelve (Rendicion, compras de la caja con proveedor y detalle cargados)."""
    from sqlalchemy.orm import joinedload, selectinload
    movimientos = db.query(models.MovimientoCajaChica).filter(
        models.MovimientoCajaChica.caja_chica_id == caja.id,
        models.MovimientoCajaChica.fecha <= hasta,
    ).all()
    compras = db.query(models.Compra).options(
        joinedload(models.Compra.proveedor),
        selectinload(models.Compra.detalles).joinedload(models.DetalleCompra.producto),
    ).filter(
        models.Compra.caja_chica_id == caja.id,
        models.Compra.estado.notin_(ESTADOS_COMPRA_EXCLUIDOS),
    ).all()
    return armar_rendicion(movimientos, compras, desde, hasta), compras
