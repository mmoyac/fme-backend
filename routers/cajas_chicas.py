"""Caja chica por local (add-compras-boleta-caja-chica, D6).

- Gestión de cajas, cargas, ajustes, anulaciones y rendición: solo administradores.
- `GET /cajas-chicas/por-local/{local_id}`: cualquier usuario del módulo compras con acceso
  al local (el formulario de compra con boleta muestra el saldo).

Las compras con boleta se registran en `POST /api/compras/boleta` y descuentan la caja por
`compras.caja_chica_id`; aquí no hay movimientos de compra.

Endpoints `def` síncronos a propósito (BD síncrona; ver incidente event loop).
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from database import models
from database.database import get_db
from database.models import TipoMovimientoCajaChica as TMC
from routers.auth import get_current_active_user
from schemas import caja_chica as schemas
from services import caja_chica as svc
from services.exportar_caja_chica import generar_excel_rendicion
from utils.alcance_local import exigir_local
from utils.permisos import ROLES_ADMIN, require_roles

router = APIRouter(prefix="/cajas-chicas", tags=["Caja chica"])
solo_admin = require_roles(ROLES_ADMIN)


def _caja_del_tenant(db: Session, caja_id: int, tenant_id: int) -> models.CajaChica:
    caja = db.query(models.CajaChica).options(joinedload(models.CajaChica.local)).filter(
        models.CajaChica.id == caja_id, models.CajaChica.tenant_id == tenant_id,
    ).first()
    if not caja:
        raise HTTPException(status_code=404, detail="Caja chica no encontrada")
    return caja


def _leer(caja: models.CajaChica, saldo: Decimal) -> schemas.CajaChicaRead:
    fondo = Decimal(str(caja.fondo_asignado or 0))
    return schemas.CajaChicaRead(
        id=caja.id, local_id=caja.local_id, local_nombre=caja.local_nombre, nombre=caja.nombre,
        fondo_asignado=float(fondo), activa=caja.activa, saldo=float(saldo),
        por_reponer=float(max(fondo - saldo, Decimal("0"))), saldo_negativo=saldo < 0,
    )


def _exigir_activa(caja: models.CajaChica) -> None:
    if not caja.activa:
        raise HTTPException(status_code=400, detail="La caja chica está desactivada")


@router.get("/", response_model=List[schemas.CajaChicaRead])
def listar_cajas_chicas(db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    """Cajas chicas del tenant con su saldo (dos consultas agregadas, sin N+1)."""
    cajas = db.query(models.CajaChica).options(joinedload(models.CajaChica.local)).filter(
        models.CajaChica.tenant_id == current_user.tenant_id,
    ).order_by(models.CajaChica.nombre).all()
    saldos = svc.saldos(db, [c.id for c in cajas])
    return [_leer(c, saldos[c.id]) for c in cajas]


@router.post("/", response_model=schemas.CajaChicaRead, status_code=201)
def crear_caja_chica(body: schemas.CajaChicaCreate, db: Session = Depends(get_db),
                     current_user=Depends(solo_admin)):
    """Crea la caja chica de un local (una por local)."""
    local = db.query(models.Local).filter(
        models.Local.id == body.local_id, models.Local.tenant_id == current_user.tenant_id,
    ).first()
    if not local:
        raise HTTPException(status_code=404, detail="Local no encontrado")
    if db.query(models.CajaChica).filter(models.CajaChica.local_id == body.local_id).first():
        raise HTTPException(status_code=400, detail="El local ya tiene una caja chica")
    caja = models.CajaChica(tenant_id=current_user.tenant_id, local_id=body.local_id,
                            nombre=body.nombre.strip(), fondo_asignado=body.fondo_asignado)
    try:
        db.add(caja)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="El local ya tiene una caja chica")
    caja = _caja_del_tenant(db, caja.id, current_user.tenant_id)
    return _leer(caja, Decimal("0"))


@router.put("/{caja_id}", response_model=schemas.CajaChicaRead)
def editar_caja_chica(caja_id: int, body: schemas.CajaChicaUpdate, db: Session = Depends(get_db),
                      current_user=Depends(solo_admin)):
    """Cambia nombre, fondo asignado o activa/desactiva la caja (conserva su historial)."""
    caja = _caja_del_tenant(db, caja_id, current_user.tenant_id)
    for campo, valor in body.model_dump(exclude_unset=True).items():
        if valor is not None:
            setattr(caja, campo, valor.strip() if isinstance(valor, str) else valor)
    db.commit()
    caja = _caja_del_tenant(db, caja_id, current_user.tenant_id)
    return _leer(caja, svc.saldo(db, caja.id))


@router.get("/por-local/{local_id}", response_model=Optional[schemas.CajaChicaRead])
def caja_chica_del_local(local_id: int, db: Session = Depends(get_db),
                         current_user=Depends(get_current_active_user)):
    """Caja chica activa del local con su saldo, o null si el local no tiene."""
    exigir_local(current_user, local_id)
    caja = svc.caja_activa_del_local(db, local_id, current_user.tenant_id)
    if not caja:
        return None
    return _leer(caja, svc.saldo(db, caja.id))


@router.get("/{caja_id}/movimientos", response_model=List[schemas.MovimientoCajaChicaRead])
def listar_movimientos(caja_id: int, db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    """Cargas y ajustes de la caja (incluye anulados), los más recientes primero."""
    _caja_del_tenant(db, caja_id, current_user.tenant_id)
    return db.query(models.MovimientoCajaChica).filter(
        models.MovimientoCajaChica.caja_chica_id == caja_id,
    ).order_by(models.MovimientoCajaChica.fecha.desc(), models.MovimientoCajaChica.id.desc()).all()


@router.post("/{caja_id}/movimientos", response_model=schemas.MovimientoCajaChicaRead, status_code=201)
def registrar_movimiento(caja_id: int, body: schemas.MovimientoCajaChicaCreate,
                         db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    """Registra una carga (fondo inicial o reposición, > 0) o un ajuste (≠ 0, con motivo)."""
    caja = _caja_del_tenant(db, caja_id, current_user.tenant_id)
    _exigir_activa(caja)
    descripcion = (body.descripcion or "").strip()
    if body.tipo == TMC.CARGA and body.monto <= 0:
        raise HTTPException(status_code=400, detail="Una carga debe ser mayor que cero")
    if body.tipo == TMC.AJUSTE:
        if body.monto == 0:
            raise HTTPException(status_code=400, detail="Un ajuste no puede ser cero")
        if not descripcion:
            raise HTTPException(status_code=400, detail="Indica el motivo del ajuste")
    mov = models.MovimientoCajaChica(
        caja_chica_id=caja.id, tipo=body.tipo, fecha=body.fecha, monto=body.monto,
        descripcion=descripcion or ("Carga de fondo" if body.tipo == TMC.CARGA else ""),
        creado_por_id=current_user.id,
    )
    db.add(mov)
    db.commit()
    db.refresh(mov)
    return mov


@router.post("/{caja_id}/movimientos/{mov_id}/anular", response_model=schemas.MovimientoCajaChicaRead)
def anular_movimiento(caja_id: int, mov_id: int, body: schemas.AnularMovimiento,
                      db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    """Anula una carga o ajuste con motivo: deja de contar en el saldo y sigue visible."""
    _caja_del_tenant(db, caja_id, current_user.tenant_id)
    mov = db.query(models.MovimientoCajaChica).filter(
        models.MovimientoCajaChica.id == mov_id, models.MovimientoCajaChica.caja_chica_id == caja_id,
    ).first()
    if not mov:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado")
    if mov.anulado:
        raise HTTPException(status_code=400, detail="El movimiento ya está anulado")
    motivo = (body.motivo or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="Indica el motivo de la anulación")
    mov.anulado, mov.anulado_motivo, mov.anulado_por_id = True, motivo, current_user.id
    mov.anulado_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(mov)
    return mov


def _validar_rango(desde: date, hasta: date) -> None:
    if desde > hasta:
        raise HTTPException(status_code=400, detail="La fecha 'desde' no puede ser posterior a 'hasta'")


@router.get("/{caja_id}/rendicion", response_model=schemas.RendicionRead)
def rendicion(caja_id: int, desde: date = Query(...), hasta: date = Query(...),
              db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    """Saldo inicial, movimientos y compras del período en orden cronológico, totales y saldo final."""
    _validar_rango(desde, hasta)
    caja = _caja_del_tenant(db, caja_id, current_user.tenant_id)
    r, _ = svc.rendicion(db, caja, desde, hasta)
    return schemas.RendicionRead(
        caja=_leer(caja, svc.saldo(db, caja.id)), desde=r.desde, hasta=r.hasta,
        saldo_inicial=float(r.saldo_inicial), total_cargas=float(r.total_cargas),
        total_ajustes=float(r.total_ajustes), total_compras=float(r.total_compras),
        saldo_final=float(r.saldo_final),
        lineas=[schemas.LineaRendicionRead(**{**l.__dict__, "monto": float(l.monto)}) for l in r.lineas],
    )


@router.get("/{caja_id}/rendicion/excel")
def rendicion_excel(caja_id: int, desde: date = Query(...), hasta: date = Query(...),
                    db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    """Rendición en .xlsx: hojas "Movimientos" y "Detalle compras"."""
    _validar_rango(desde, hasta)
    caja = _caja_del_tenant(db, caja_id, current_user.tenant_id)
    r, compras = svc.rendicion(db, caja, desde, hasta)
    contenido = generar_excel_rendicion(caja, r, compras)
    local = "".join(ch if ch.isalnum() else "_" for ch in (caja.local_nombre or str(caja.local_id)))
    nombre = f"rendicion_caja_chica_{local}_{desde.isoformat()}_{hasta.isoformat()}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )
