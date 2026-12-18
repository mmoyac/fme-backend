"""Notas de crédito de proveedor (add-devolucion-nota-credito-proveedor).

La NC la emite el proveedor; aquí solo se registra. Solo las REGISTRADA descuentan la deuda
(services/cuentas_por_pagar.py). El total de la factura (Compra.total_documento) no se toca.
Las funciones no hacen commit: lo decide quien llama.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from database import models
from database.models import EstadoNCProveedor as ENC
from services import cuentas_por_pagar as cxp
from services import ordenes_compra as oc_svc


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _fmt(valor) -> str:
    return f"${int(round(float(valor))):,}".replace(",", ".")


def _exigir_compra_con_deuda(compra: models.Compra) -> None:
    if not cxp.genera_deuda(compra.tipo_documento_codigo):
        raise HTTPException(status_code=400,
                            detail="Solo las facturas y notas de débito admiten notas de crédito.")


def _validar_datos(db: Session, compra: models.Compra, numero: str, monto: Decimal,
                   excluir_nc_id: Optional[int] = None) -> str:
    numero = (numero or "").strip()
    if not numero:
        raise HTTPException(status_code=400, detail="Indica el número de la nota de crédito.")
    if monto <= 0:
        raise HTTPException(status_code=400, detail="El monto de la nota de crédito debe ser mayor que 0.")
    otras = sum((Decimal(str(nc.monto_total or 0)) for nc in compra.notas_credito_proveedor
                 if nc.estado == ENC.REGISTRADA and nc.id != excluir_nc_id), Decimal("0"))
    factura = cxp.total_factura(compra)
    if otras + monto > factura:
        raise HTTPException(
            status_code=400,
            detail=f"Las notas de crédito ({_fmt(otras + monto)}) superarían el total de la factura ({_fmt(factura)})."
        )
    repetida = db.query(models.NotaCreditoProveedor.id).filter(
        models.NotaCreditoProveedor.tenant_id == compra.local.tenant_id,
        models.NotaCreditoProveedor.proveedor_id == compra.proveedor_id,
        models.NotaCreditoProveedor.numero_documento == numero,
        models.NotaCreditoProveedor.estado == ENC.REGISTRADA,
        models.NotaCreditoProveedor.id != (excluir_nc_id or 0),
    ).first()
    if repetida:
        raise HTTPException(status_code=400,
                            detail=f"El proveedor ya tiene registrada la nota de crédito n.º {numero}.")
    return numero


def _marcar_registrada(nc, numero, fecha_emision, monto, user) -> None:
    nc.numero_documento = numero
    nc.fecha_emision = fecha_emision or date.today()
    nc.monto_total = monto
    nc.estado = ENC.REGISTRADA
    nc.registrada_por_id = getattr(user, "id", None)
    nc.registrada_at = _ahora()


def crear_registrada(db: Session, compra: models.Compra, numero: str, fecha_emision: Optional[date],
                     monto, motivo: Optional[str], user) -> models.NotaCreditoProveedor:
    """NC manual (origen OTRO) que queda REGISTRADA de inmediato."""
    _exigir_compra_con_deuda(compra)
    monto = Decimal(str(monto))
    numero = _validar_datos(db, compra, numero, monto)
    nc = models.NotaCreditoProveedor(
        tenant_id=compra.local.tenant_id, compra_id=compra.id, proveedor_id=compra.proveedor_id,
        origen=models.OrigenNCProveedor.OTRO, motivo=(motivo or "").strip() or None,
        creado_por_id=getattr(user, "id", None),
    )
    _marcar_registrada(nc, numero, fecha_emision, monto, user)
    compra.notas_credito_proveedor.append(nc)
    db.flush()
    oc_svc.reconciliar_por_nc(compra, user)
    return nc


def registrar_pendiente(db: Session, nc: models.NotaCreditoProveedor, numero: str,
                        fecha_emision: Optional[date], monto, user) -> None:
    """Completa una NC PENDIENTE con los datos reales del documento del proveedor."""
    if nc.estado != ENC.PENDIENTE:
        raise HTTPException(status_code=400, detail="Solo se puede registrar una nota de crédito pendiente.")
    compra = nc.compra
    # La recepción pudo hacerse con guía: el tipo de documento se valida al registrar (D4)
    _exigir_compra_con_deuda(compra)
    monto = Decimal(str(monto))
    numero = _validar_datos(db, compra, numero, monto, excluir_nc_id=nc.id)
    _marcar_registrada(nc, numero, fecha_emision, monto, user)
    db.flush()
    oc_svc.reconciliar_por_nc(compra, user)


def descartar(db: Session, nc: models.NotaCreditoProveedor, motivo: str, user) -> None:
    """Descarta una NC pendiente o anula una registrada (deja de descontar la deuda)."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="Indica el motivo.")
    if nc.estado == ENC.DESCARTADA:
        raise HTTPException(status_code=400, detail="La nota de crédito ya está descartada.")
    compra = nc.compra
    # Anular una REGISTRADA sube la deuda, así que no hay validación contra lo pagado
    nc.estado = ENC.DESCARTADA
    nc.motivo_descarte = motivo
    nc.descartada_por_id = getattr(user, "id", None)
    nc.descartada_at = _ahora()
    db.flush()
    oc_svc.reconciliar_por_nc(compra, user)


def crear_pendiente_por_devolucion(compra: models.Compra, devolucion, neto: Decimal, user) -> Optional[models.NotaCreditoProveedor]:
    """NC PENDIENTE por una devolución, solo si el documento de la compra genera deuda."""
    if not cxp.genera_deuda(compra.tipo_documento_codigo):
        return None
    nc = models.NotaCreditoProveedor(
        tenant_id=devolucion.tenant_id, compra_id=compra.id, proveedor_id=compra.proveedor_id,
        origen=models.OrigenNCProveedor.DEVOLUCION, estado=ENC.PENDIENTE,
        monto_esperado=oc_svc.con_iva(neto),
        motivo=f"Devolución a proveedor: {devolucion.motivo}",
        creado_por_id=getattr(user, "id", None),
    )
    nc.devolucion = devolucion
    compra.notas_credito_proveedor.append(nc)
    return nc
