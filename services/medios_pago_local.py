"""
Medios de pago aceptados por local (change add-medios-pago-por-local).

Regla: un local SIN configuración acepta todos los medios activos (comportamiento histórico);
un local configurado acepta solo los medios de su lista que además estén activos.
"""
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from database.models import Local, MedioPago


def medios_pago_efectivos(db: Session, local: Local) -> List[MedioPago]:
    activos = db.query(MedioPago).filter(MedioPago.activo == True).order_by(MedioPago.nombre).all()  # noqa: E712
    permitidos = {m.id for m in local.medios_pago_permitidos}
    if not permitidos:
        return activos
    return [m for m in activos if m.id in permitidos]


def medio_permitido(db: Session, local: Local, medio_pago_id: int) -> bool:
    return any(m.id == medio_pago_id for m in medios_pago_efectivos(db, local))


def aplicar_medios_pago(db: Session, local: Local, medios_pago_ids: Optional[List[int]]) -> None:
    """
    Fija la configuración del local. `None` = sin restricción (todos los activos).
    Lista vacía, ids inexistentes o inactivos → 422.
    """
    if medios_pago_ids is None:
        local.medios_pago_permitidos = []
        return
    ids = sorted(set(medios_pago_ids))
    if not ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Debe aceptar al menos un medio de pago (o 'Todos')."
        )
    medios = db.query(MedioPago).filter(MedioPago.id.in_(ids), MedioPago.activo == True).all()  # noqa: E712
    encontrados = {m.id for m in medios}
    faltantes = [i for i in ids if i not in encontrados]
    if faltantes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Medios de pago inexistentes o inactivos: {faltantes}"
        )
    local.medios_pago_permitidos = medios


def medio_pago_dict(m: MedioPago) -> dict:
    """Mismo formato que GET /api/config/medios-pago."""
    return {
        "id": m.id,
        "codigo": m.codigo,
        "nombre": m.nombre,
        "descripcion": m.descripcion,
        "permite_cheque": m.permite_cheque,
        "es_contado": m.es_contado,
        "plazo_dias": m.plazo_dias,
        "activo": m.activo,
    }
