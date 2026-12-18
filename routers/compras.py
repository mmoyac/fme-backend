from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.exc import IntegrityError, DataError
from contextlib import contextmanager
from decimal import Decimal
from typing import List, Optional
from datetime import datetime, date, timedelta, timezone

from database.database import get_db
from database import models
from schemas import compras as schemas
from routers.auth import get_current_active_user
from services.costo_promedio import registrar_entrada_costo
from services import cuentas_por_pagar as cxp
from services.exportar_compras import generar_excel_compras
from services.ingreso_compra import ingresar_compra
from services import ordenes_compra as oc_svc
from schemas import ordenes_compra as oc_schemas
from utils.permisos import ROLES_ADMIN, verificar_rol
from utils.alcance_local import es_admin, exigir_local
from services import caja_chica as caja_chica_svc
from services import notas_credito_proveedor as nc_svc
from services import devoluciones_proveedor as dev_svc

router = APIRouter(
    prefix="/compras",
    tags=["Compras"]
)


@contextmanager
def _errores_bd_a_400(db: Session, accion: str):
    """Traduce errores de BD (flush/commit) a un 400 legible en vez de un 500 opaco."""
    try:
        yield
    except DataError:
        db.rollback()
        # Típico: overflow numérico (monto/cantidad demasiado grande para la columna)
        raise HTTPException(
            status_code=400,
            detail=f"No se pudo {accion}: algún monto o cantidad excede el máximo permitido."
        )
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"No se pudo {accion}: datos inválidos o referencia inexistente (proveedor, local, tipo de documento o producto)."
        )

# -----------------------------------------------------------------------------
# Proveedores
# -----------------------------------------------------------------------------

@router.get("/proveedores", response_model=List[schemas.ProveedorRead])
def get_proveedores(db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    return db.query(models.Proveedor).options(
        joinedload(models.Proveedor.tipo_proveedor)
    ).filter(
        models.Proveedor.tenant_id == current_user.tenant_id
    ).order_by(models.Proveedor.nombre).all()

@router.post("/proveedores", response_model=schemas.ProveedorRead)
def create_proveedor(proveedor: schemas.ProveedorCreate, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    try:
        db_prov = models.Proveedor(**proveedor.model_dump(), tenant_id=current_user.tenant_id)
        db.add(db_prov)
        db.commit()
        db.refresh(db_prov)
        return db_prov
    except IntegrityError as e:
        db.rollback()
        error_message = str(e.orig)
        
        # Detectar error de RUT duplicado (único por tenant)
        if 'uix_proveedor_tenant_rut' in error_message or 'ix_proveedores_rut' in error_message or 'duplicate key' in error_message.lower():
            raise HTTPException(
                status_code=400,
                detail=f"El RUT '{proveedor.rut}' ya está registrado para este tenant"
            )
        
        # Detectar error de email duplicado
        if 'ix_proveedores_email' in error_message or 'email' in error_message.lower():
            raise HTTPException(
                status_code=400,
                detail=f"El email '{proveedor.email}' ya está registrado"
            )
        
        # Error genérico de integridad
        raise HTTPException(status_code=400, detail="Error de integridad en los datos")

@router.put("/proveedores/{proveedor_id}", response_model=schemas.ProveedorRead)
def update_proveedor(proveedor_id: int, proveedor: schemas.ProveedorUpdate, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    db_prov = db.query(models.Proveedor).filter(
        models.Proveedor.id == proveedor_id,
        models.Proveedor.tenant_id == current_user.tenant_id
    ).first()
    if not db_prov:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    
    for key, value in proveedor.model_dump(exclude_unset=True).items():
        setattr(db_prov, key, value)
    
    db.commit()
    db.refresh(db_prov)
    return db_prov

# -----------------------------------------------------------------------------
# Compras
# -----------------------------------------------------------------------------

def _opciones_compra():
    """Precarga lo que usan los campos calculados de CompraRead (evita N+1)."""
    return (
        joinedload(models.Compra.proveedor),
        joinedload(models.Compra.tipo_documento_rel),
        selectinload(models.Compra.pagos).joinedload(models.PagoCompra.medio_pago),
        selectinload(models.Compra.detalles),
        joinedload(models.Compra.orden_compra),
        joinedload(models.Compra.caja_chica),
        # add-devolucion-nota-credito-proveedor
        selectinload(models.Compra.notas_credito_proveedor).joinedload(models.NotaCreditoProveedor.proveedor),
        selectinload(models.Compra.devoluciones_proveedor).selectinload(models.DevolucionProveedor.detalles)
            .joinedload(models.DetalleDevolucionProveedor.producto),
        selectinload(models.Compra.devoluciones_proveedor).joinedload(models.DevolucionProveedor.creado_por),
    )


def _compra_del_tenant(db: Session, compra_id: int, tenant_id: int) -> models.Compra:
    compra = db.query(models.Compra).join(models.Local).options(*_opciones_compra()).filter(
        models.Compra.id == compra_id,
        models.Local.tenant_id == tenant_id
    ).first()
    if not compra:
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    return compra


def _codigo_tipo_documento(db: Session, tipo_documento_id: int) -> Optional[str]:
    tipo = db.query(models.TipoDocumento).filter(models.TipoDocumento.id == tipo_documento_id).first()
    return tipo.codigo if tipo else None


def _plazo_proveedor(db: Session, proveedor_id: int) -> Optional[int]:
    prov = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    return prov.plazo_pago_dias if prov else None


def _fmt_monto(valor) -> str:
    return f"${int(round(float(valor))):,}".replace(",", ".")


def _validar_total_factura(compra: models.Compra, nuevo_total: Decimal) -> None:
    """El total de la factura no puede quedar bajo sus NC registradas, y la deuda neta
    (factura − NC) no puede quedar bajo lo ya pagado (add-devolucion-nota-credito-proveedor)."""
    nc = cxp.total_nc_registradas(compra)
    if nuevo_total < nc:
        raise HTTPException(
            status_code=400,
            detail=f"El total ({_fmt_monto(nuevo_total)}) no puede ser menor que las notas de crédito registradas ({_fmt_monto(nc)})."
        )
    pagado = cxp.pagado_vigente(compra)
    if nuevo_total - nc < pagado:
        raise HTTPException(
            status_code=400,
            detail=f"El total menos las notas de crédito ({_fmt_monto(nuevo_total - nc)}) no puede ser menor que lo ya pagado ({_fmt_monto(pagado)})."
        )


@router.get("/", response_model=List[schemas.CompraRead])
def get_compras(db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    return db.query(models.Compra).join(models.Local).options(*_opciones_compra()).filter(
        models.Local.tenant_id == current_user.tenant_id
    ).order_by(models.Compra.id.desc()).all()


class _ExportarComprasRequest(BaseModel):
    ids: List[int] = []  # vacío = todas las compras del tenant


@router.post("/excel")
def exportar_compras_excel(
    body: _ExportarComprasRequest,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """
    Exporta a Excel las compras que se ven en la pantalla de Compras (el backoffice envía
    los ids ya filtrados): hoja "Compras" con cabeceras y estado de pago, hoja "Detalle"
    con los productos.
    """
    q = db.query(models.Compra).join(models.Local).options(
        *_opciones_compra(),
        joinedload(models.Compra.local),
        selectinload(models.Compra.detalles).joinedload(models.DetalleCompra.producto),
    ).filter(models.Local.tenant_id == current_user.tenant_id)
    if body.ids:
        q = q.filter(models.Compra.id.in_(body.ids))
    compras = q.order_by(models.Compra.fecha_compra.desc(), models.Compra.id.desc()).all()

    contenido = generar_excel_compras(compras)
    nombre = f"compras_{date.today().isoformat()}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


# -----------------------------------------------------------------------------
# Cuentas por pagar (add-cuentas-por-pagar-compras)
# -----------------------------------------------------------------------------

@router.get("/por-pagar", response_model=schemas.ComprasPorPagarResponse)
def get_compras_por_pagar(
    proveedor_id: Optional[int] = None,
    estado: Optional[str] = None,
    incluir_pagadas: bool = False,
    con_nc_pendiente: bool = False,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Facturas de compra con su saldo, ordenadas por vencimiento, y totales.
    `con_nc_pendiente`: solo las que esperan una NC del proveedor (incluye pagadas)."""
    q = db.query(models.Compra).join(models.Local).join(
        models.TipoDocumento, models.TipoDocumento.id == models.Compra.tipo_documento_id
    ).options(*_opciones_compra()).filter(
        models.Local.tenant_id == current_user.tenant_id,
        models.TipoDocumento.codigo.in_(cxp.CODIGOS_CON_DEUDA),
    )
    if proveedor_id:
        q = q.filter(models.Compra.proveedor_id == proveedor_id)

    hoy = date.today()
    en_7_dias = hoy + timedelta(days=7)
    items = []
    adeudado = vencido = por_vencer = Decimal("0")
    for compra in q.all():
        r = cxp.resumen_pago(compra, hoy)
        if con_nc_pendiente and not compra.nc_pendientes:
            continue
        if estado:
            if r.estado != estado:
                continue
        elif r.estado in (cxp.PAGADA, cxp.PAGADA_HISTORICA) and not (incluir_pagadas or con_nc_pendiente):
            continue
        adeudado += r.saldo
        if r.estado == cxp.VENCIDA:
            vencido += r.saldo
        elif r.saldo > 0 and compra.fecha_vencimiento and compra.fecha_vencimiento <= en_7_dias:
            por_vencer += r.saldo
        items.append(schemas.CompraPorPagar(
            id=compra.id,
            proveedor_id=compra.proveedor_id,
            proveedor_nombre=compra.proveedor_nombre,
            local_id=compra.local_id,
            tipo_documento_codigo=compra.tipo_documento_codigo,
            numero_documento=compra.numero_documento,
            fecha_compra=compra.fecha_compra,
            fecha_vencimiento=compra.fecha_vencimiento,
            dias_para_vencer=(compra.fecha_vencimiento - hoy).days if compra.fecha_vencimiento else None,
            estado=compra.estado,
            estado_pago=r.estado,
            total_documento=float(r.total_factura),
            monto_pagado=float(r.pagado),
            saldo=float(r.saldo),
            orden_compra_codigo=compra.orden_compra_codigo,
            estado_conciliacion=compra.estado_conciliacion,
            diferencia_oc=compra.diferencia_oc,
            total_nc=float(r.total_nc),
            deuda=float(r.total),
            saldo_a_favor=float(r.saldo_a_favor),
            nc_pendientes=compra.nc_pendientes,
            monto_nc_pendiente=compra.monto_nc_pendiente,
        ))

    items.sort(key=lambda i: (i.fecha_vencimiento or date.max, i.id))
    return schemas.ComprasPorPagarResponse(
        items=items,
        totales=schemas.TotalesPorPagar(
            adeudado=float(adeudado), vencido=float(vencido),
            por_vencer_7d=float(por_vencer), cantidad=len(items),
        ),
    )


class _ExportarPorPagarRequest(BaseModel):
    ids: List[int] = []  # vacío = todas (incluidas las pagadas)


@router.post("/por-pagar/excel")
def exportar_compras_por_pagar_excel(
    body: _ExportarPorPagarRequest,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """
    Exporta a Excel las facturas de compra por pagar que se ven en pantalla (el
    backoffice envía los ids ya filtrados). Reutiliza el cálculo de /por-pagar para
    que saldos y estados coincidan con la pantalla.
    """
    from fastapi import Response
    from utils.excel import generar_xlsx, FORMATO_CLP

    datos = get_compras_por_pagar(
        proveedor_id=None, estado=None, incluir_pagadas=True, con_nc_pendiente=False,
        db=db, current_user=current_user,
    )
    items = datos.items
    if body.ids:
        ids = set(body.ids)
        items = [i for i in items if i.id in ids]

    locales = {
        l.id: l.nombre
        for l in db.query(models.Local).filter(models.Local.tenant_id == current_user.tenant_id).all()
    }
    etiqueta_estado = {
        cxp.PENDIENTE: "Pendiente", cxp.PARCIAL: "Parcial", cxp.VENCIDA: "Vencida",
        cxp.PAGADA: "Pagada", cxp.PAGADA_HISTORICA: "Pagada (histórica)",
    }

    def _solo_fecha(f):
        return f.date() if isinstance(f, datetime) else f

    filas = [[
        i.id, i.proveedor_nombre, locales.get(i.local_id),
        "Nota de débito" if i.tipo_documento_codigo == "ND" else "Factura",
        i.numero_documento, _solo_fecha(i.fecha_compra), i.fecha_vencimiento, i.dias_para_vencer,
        i.total_documento, i.total_nc, i.deuda, i.monto_pagado, i.saldo,
        etiqueta_estado.get(i.estado_pago, i.estado_pago),
        i.monto_nc_pendiente if i.nc_pendientes else None, i.saldo_a_favor or None,
    ] for i in items]

    contenido = generar_xlsx(
        "Compras por pagar",
        ["ID compra", "Proveedor", "Local", "Tipo documento", "N° documento", "Fecha compra",
         "Vencimiento", "Días para vencer", "Total factura", "Notas de crédito", "Deuda", "Pagado",
         "Saldo", "Estado pago", "NC pendiente (esperado)", "Saldo a favor"],
        filas,
        anchos=[10, 30, 18, 15, 14, 13, 13, 10, 13, 13, 13, 13, 13, 18, 16, 13],
        formatos={5: "dd-mm-yyyy", 6: "dd-mm-yyyy", 8: FORMATO_CLP, 9: FORMATO_CLP, 10: FORMATO_CLP,
                  11: FORMATO_CLP, 12: FORMATO_CLP, 14: FORMATO_CLP, 15: FORMATO_CLP},
    )
    nombre = f"compras_por_pagar_{date.today().isoformat()}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


# -----------------------------------------------------------------------------
# Notas de crédito y devoluciones a proveedor (add-devolucion-nota-credito-proveedor)
# -----------------------------------------------------------------------------

def _nc_del_tenant(db: Session, nc_id: int, current_user) -> models.NotaCreditoProveedor:
    verificar_rol(current_user, ROLES_ADMIN)
    nc = db.query(models.NotaCreditoProveedor).filter(
        models.NotaCreditoProveedor.id == nc_id,
        models.NotaCreditoProveedor.tenant_id == current_user.tenant_id,
    ).with_for_update().first()
    if not nc:
        raise HTTPException(status_code=404, detail="Nota de crédito no encontrada")
    return nc


@router.get("/notas-credito", response_model=List[schemas.NotaCreditoProveedorRead])
def listar_notas_credito_proveedor(
    estado: Optional[str] = None,
    proveedor_id: Optional[int] = None,
    desde: Optional[date] = None,
    hasta: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """NC de proveedor del tenant, filtrables por estado, proveedor y fecha de creación."""
    verificar_rol(current_user, ROLES_ADMIN)
    q = db.query(models.NotaCreditoProveedor).options(
        joinedload(models.NotaCreditoProveedor.proveedor),
        joinedload(models.NotaCreditoProveedor.compra),
    ).filter(models.NotaCreditoProveedor.tenant_id == current_user.tenant_id)
    if estado:
        q = q.filter(models.NotaCreditoProveedor.estado == estado)
    if proveedor_id:
        q = q.filter(models.NotaCreditoProveedor.proveedor_id == proveedor_id)
    if desde:
        q = q.filter(models.NotaCreditoProveedor.created_at >= datetime.combine(desde, datetime.min.time()))
    if hasta:
        q = q.filter(models.NotaCreditoProveedor.created_at < datetime.combine(hasta + timedelta(days=1), datetime.min.time()))
    return q.order_by(models.NotaCreditoProveedor.created_at.desc(), models.NotaCreditoProveedor.id.desc()).all()


@router.post("/notas-credito/{nc_id}/registrar", response_model=schemas.CompraRead)
def registrar_nota_credito_pendiente(
    nc_id: int,
    datos: schemas.NotaCreditoProveedorRegistrar,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Completa una NC pendiente con número, fecha y monto real del documento del proveedor."""
    nc = _nc_del_tenant(db, nc_id, current_user)
    with _errores_bd_a_400(db, "registrar la nota de crédito"):
        nc_svc.registrar_pendiente(db, nc, datos.numero_documento, datos.fecha_emision, datos.monto_total, current_user)
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, nc.compra_id, current_user.tenant_id)


@router.post("/notas-credito/{nc_id}/descartar", response_model=schemas.CompraRead)
def descartar_nota_credito(
    nc_id: int,
    body: schemas.MotivoNC,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Descarta una NC pendiente o anula una registrada, con motivo."""
    nc = _nc_del_tenant(db, nc_id, current_user)
    compra_id = nc.compra_id
    nc_svc.descartar(db, nc, body.motivo, current_user)
    with _errores_bd_a_400(db, "descartar la nota de crédito"):
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)


@router.post("/{compra_id}/notas-credito", response_model=schemas.CompraRead, status_code=status.HTTP_201_CREATED)
def crear_nota_credito_proveedor(
    compra_id: int,
    datos: schemas.NotaCreditoProveedorCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Registra una NC del proveedor sobre la factura de la compra (queda REGISTRADA)."""
    verificar_rol(current_user, ROLES_ADMIN)
    compra = _compra_del_tenant(db, compra_id, current_user.tenant_id)
    with _errores_bd_a_400(db, "registrar la nota de crédito"):
        nc_svc.crear_registrada(db, compra, datos.numero_documento, datos.fecha_emision,
                                datos.monto_total, datos.motivo, current_user)
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)


@router.post("/{compra_id}/devoluciones", response_model=schemas.CompraRead, status_code=status.HTTP_201_CREATED)
def crear_devolucion_proveedor(
    compra_id: int,
    datos: schemas.DevolucionProveedorCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Devuelve al proveedor mercadería de una compra recibida: sale del stock del local y,
    si la compra tiene factura, deja una NC pendiente."""
    verificar_rol(current_user, ROLES_ADMIN)
    compra = _compra_del_tenant(db, compra_id, current_user.tenant_id)
    with _errores_bd_a_400(db, "registrar la devolución"):
        dev_svc.registrar(db, compra, [(l.producto_id, l.cantidad) for l in datos.lineas], datos.motivo, current_user)
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)


@router.post("/devoluciones/{devolucion_id}/anular", response_model=schemas.CompraRead)
def anular_devolucion_proveedor(
    devolucion_id: int,
    body: schemas.MotivoNC,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Anula una devolución: la mercadería vuelve al stock y su NC pendiente se descarta."""
    verificar_rol(current_user, ROLES_ADMIN)
    dv = db.query(models.DevolucionProveedor).filter(
        models.DevolucionProveedor.id == devolucion_id,
        models.DevolucionProveedor.tenant_id == current_user.tenant_id,
    ).with_for_update().first()
    if not dv:
        raise HTTPException(status_code=404, detail="Devolución no encontrada")
    with _errores_bd_a_400(db, "anular la devolución"):
        dev_svc.anular(db, dv, body.motivo, current_user)
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, dv.compra_id, current_user.tenant_id)


@router.post("/{compra_id}/pagos", response_model=schemas.CompraRead, status_code=status.HTTP_201_CREATED)
def registrar_pago_compra(
    compra_id: int,
    pago: schemas.PagoCompraCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Registra un abono a proveedor. No genera movimientos de caja."""
    compra = _compra_del_tenant(db, compra_id, current_user.tenant_id)
    r = cxp.resumen_pago(compra)
    if r.estado == cxp.NO_APLICA:
        raise HTTPException(status_code=400, detail="Esta compra no genera deuda (solo facturas y notas de débito).")
    if r.estado == cxp.PAGADA_HISTORICA:
        raise HTTPException(status_code=400, detail="La compra está marcada como pagada (histórica). Reábrela para registrar pagos.")
    monto = Decimal(str(pago.monto))
    if monto > r.saldo:
        raise HTTPException(
            status_code=400,
            detail=f"El pago ({_fmt_monto(monto)}) supera el saldo pendiente ({_fmt_monto(r.saldo)})."
        )
    if not db.query(models.MedioPago).filter(models.MedioPago.id == pago.medio_pago_id).first():
        raise HTTPException(status_code=400, detail="Medio de pago no encontrado")

    with _errores_bd_a_400(db, "registrar el pago"):
        db.add(models.PagoCompra(
            compra_id=compra.id,
            fecha=pago.fecha,
            monto=monto,
            medio_pago_id=pago.medio_pago_id,
            referencia=pago.referencia,
            notas=pago.notas,
            creado_por_id=current_user.id,
        ))
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)


@router.delete("/{compra_id}/pagos/{pago_id}", response_model=schemas.CompraRead)
def anular_pago_compra(
    compra_id: int,
    pago_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Anula (borrado lógico) un pago registrado por error."""
    compra = _compra_del_tenant(db, compra_id, current_user.tenant_id)
    pago = next((p for p in compra.pagos if p.id == pago_id), None)
    if not pago:
        raise HTTPException(status_code=404, detail="Pago no encontrado")
    if pago.anulado:
        raise HTTPException(status_code=400, detail="El pago ya está anulado")
    pago.anulado = True
    pago.anulado_at = datetime.now(timezone.utc)
    pago.anulado_por_id = current_user.id
    db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)


@router.post("/{compra_id}/reabrir-pago", response_model=schemas.CompraRead)
def reabrir_pago_compra(
    compra_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Quita la marca de 'pagada (histórica)' para controlar el pago real de la factura."""
    compra = _compra_del_tenant(db, compra_id, current_user.tenant_id)
    if not compra.pago_historico:
        raise HTTPException(status_code=400, detail="La compra no está marcada como pagada (histórica)")
    compra.pago_historico = False
    db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)


@router.patch("/{compra_id}/cuenta-por-pagar", response_model=schemas.CompraRead)
def actualizar_cuenta_por_pagar(
    compra_id: int,
    datos: schemas.CuentaPorPagarUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Corrige total de la factura y/o vencimiento (también en compras ya recibidas)."""
    compra = _compra_del_tenant(db, compra_id, current_user.tenant_id)
    if not cxp.genera_deuda(compra.tipo_documento_codigo):
        raise HTTPException(status_code=400, detail="Esta compra no genera deuda (solo facturas y notas de débito).")
    cambios = datos.model_dump(exclude_unset=True)
    if cambios.get("total_documento") is not None:
        nuevo_total = Decimal(str(cambios["total_documento"]))
        _validar_total_factura(compra, nuevo_total)
        compra.total_documento = nuevo_total
    if cambios.get("fecha_vencimiento") is not None:
        compra.fecha_vencimiento = cambios["fecha_vencimiento"]
    with _errores_bd_a_400(db, "actualizar la cuenta por pagar"):
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)

def _exigir_sin_productos_de_inventario(db: Session, tenant_id: int, detalles) -> None:
    """Los productos que afectan inventario solo entran por la recepción de una orden de
    compra (add-ordenes-de-compra, D5). Las compras de operacionales siguen siendo directas."""
    ids = {d.producto_id for d in detalles}
    if not ids:
        return
    nombres = [n for (n,) in db.query(models.Producto.nombre).join(models.TipoProducto).filter(
        models.Producto.id.in_(ids),
        models.Producto.tenant_id == tenant_id,
        models.TipoProducto.afecta_inventario.is_(True),
    ).order_by(models.Producto.nombre).all()]
    if nombres:
        raise HTTPException(
            status_code=400,
            detail="Los productos de inventario se compran con una orden de compra: " + ", ".join(nombres),
        )


def _compra_con_oc_admin(db: Session, compra_id: int, current_user) -> models.Compra:
    verificar_rol(current_user, ROLES_ADMIN)
    compra = _compra_del_tenant(db, compra_id, current_user.tenant_id)
    if not compra.orden_compra_id:
        raise HTTPException(status_code=400, detail="Esta compra no viene de una orden de compra")
    return compra


@router.patch("/{compra_id}/factura", response_model=schemas.CompraRead)
def registrar_factura_compra(
    compra_id: int,
    datos: oc_schemas.RegistrarFactura,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """El admin ingresa la factura real del proveedor de una compra originada en una OC.
    Si el total cuadra con lo esperado según la OC (con IVA), queda conciliada sola."""
    compra = _compra_con_oc_admin(db, compra_id, current_user)
    if datos.tipo_documento_id is not None:
        codigo = _codigo_tipo_documento(db, datos.tipo_documento_id)
        if codigo is None:
            raise HTTPException(status_code=400, detail="Tipo de documento no válido")
        compra.tipo_documento_id = datos.tipo_documento_id
    else:
        codigo = compra.tipo_documento_codigo
    if not cxp.genera_deuda(codigo):
        raise HTTPException(status_code=400, detail="Indica una factura o nota de débito")
    nuevo_total = Decimal(str(datos.total_documento))
    _validar_total_factura(compra, nuevo_total)
    compra.numero_documento = datos.numero_documento.strip()
    compra.total_documento = nuevo_total
    compra.factura_registrada_at = datetime.now(timezone.utc)
    cxp.aplicar_defectos(compra, codigo, _plazo_proveedor(db, compra.proveedor_id))
    if oc_svc.diferencia_oc(compra) == 0:
        compra.conciliada = True
        compra.conciliacion_nota = oc_svc.nota_conciliacion_automatica(compra)
        compra.conciliada_por_id = current_user.id
        compra.conciliada_at = datetime.now(timezone.utc)
    else:
        compra.conciliada = False
        compra.conciliacion_nota = None
        compra.conciliada_por_id = None
        compra.conciliada_at = None
    with _errores_bd_a_400(db, "registrar la factura"):
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)


@router.post("/{compra_id}/conciliar", response_model=schemas.CompraRead)
def conciliar_compra(
    compra_id: int,
    body: oc_schemas.MotivoRequest,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """Da por resuelta la diferencia entre la factura y la OC, dejando una observación."""
    compra = _compra_con_oc_admin(db, compra_id, current_user)
    if compra.factura_registrada_at is None:
        raise HTTPException(status_code=400, detail="Registra primero la factura del proveedor")
    compra.conciliada = True
    compra.conciliacion_nota = body.motivo
    compra.conciliada_por_id = current_user.id
    compra.conciliada_at = datetime.now(timezone.utc)
    with _errores_bd_a_400(db, "conciliar la compra"):
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)


@router.get("/{compra_id}", response_model=schemas.CompraRead)
def get_compra(compra_id: int, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)

@router.post("/", response_model=schemas.CompraRead)
def create_compra(compra: schemas.CompraCreate, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    # Validar que el local pertenezca al tenant
    local = db.query(models.Local).filter(
        models.Local.id == compra.local_id,
        models.Local.tenant_id == current_user.tenant_id
    ).first()
    if not local:
        raise HTTPException(status_code=404, detail="Local no encontrado o no pertenece a tu organización")
    _exigir_sin_productos_de_inventario(db, current_user.tenant_id, compra.detalles)

    # 1. Crear Cabecera (Estado PENDIENTE)
    nueva_compra = models.Compra(
        proveedor_id=compra.proveedor_id,
        local_id=compra.local_id,
        fecha_compra=compra.fecha_compra or datetime.now(),
        numero_documento=compra.numero_documento,
        tipo_documento_id=compra.tipo_documento_id,
        notas=compra.notas,
        estado="PENDIENTE",
        monto_total=0,
        total_documento=compra.total_documento,
        fecha_vencimiento=compra.fecha_vencimiento,
    )
    with _errores_bd_a_400(db, "registrar la compra"):
        db.add(nueva_compra)
        db.flush()

        total_compra = 0

        # 2. Guardar Detalles (Sin afectar inventario aun)
        for det in compra.detalles:
            nuevo_detalle = models.DetalleCompra(
                compra_id=nueva_compra.id,
                producto_id=det.producto_id,
                cantidad=det.cantidad,
                precio_unitario=det.precio_unitario
            )
            db.add(nuevo_detalle)

            line_total = float(det.cantidad) * float(det.precio_unitario)
            total_compra += line_total

        nueva_compra.monto_total = total_compra
        cxp.aplicar_defectos(
            nueva_compra,
            _codigo_tipo_documento(db, compra.tipo_documento_id),
            _plazo_proveedor(db, compra.proveedor_id),
        )
        db.commit()
    return _compra_del_tenant(db, nueva_compra.id, current_user.tenant_id)

@router.post("/boleta", response_model=schemas.CompraRead, status_code=status.HTTP_201_CREATED)
def create_compra_boleta(
    compra: schemas.CompraBoletaCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user),
):
    """
    Compra con boleta pagada con la caja chica del local (add-compras-boleta-caja-chica, D2).

    En un solo paso: crea la compra RECIBIDA con tipo de documento boleta, suma al stock del
    local y la descuenta de la caja chica activa del local. Los precios son los de la boleta,
    CON IVA, y ese monto es el costo (entra así al costo promedio). Acepta productos de
    inventario sin orden de compra (excepción a D5). No actualiza el `precio_compra` de
    referencia del producto ni genera cuenta por pagar. Cualquier usuario del módulo puede
    registrarla en su local; corregirla es solo para administradores.
    """
    exigir_local(current_user, compra.local_id)
    local = db.query(models.Local).filter(
        models.Local.id == compra.local_id,
        models.Local.tenant_id == current_user.tenant_id
    ).first()
    if not local:
        raise HTTPException(status_code=404, detail="Local no encontrado o no pertenece a tu organización")
    if not db.query(models.Proveedor).filter(
        models.Proveedor.id == compra.proveedor_id,
        models.Proveedor.tenant_id == current_user.tenant_id
    ).first():
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    caja = caja_chica_svc.caja_activa_del_local(db, compra.local_id, current_user.tenant_id)
    if not caja:
        raise HTTPException(status_code=400, detail="El local no tiene una caja chica activa")
    boleta = db.query(models.TipoDocumento).filter(models.TipoDocumento.codigo == "BOL").first()
    if not boleta:
        raise HTTPException(status_code=400, detail="No existe el tipo de documento boleta (BOL)")
    ids = [d.producto_id for d in compra.detalles]
    if len(ids) != len(set(ids)):
        raise HTTPException(status_code=400, detail="Hay un producto repetido en el detalle.")
    validos = {pid for (pid,) in db.query(models.Producto.id).filter(
        models.Producto.id.in_(ids), models.Producto.tenant_id == current_user.tenant_id)}
    if validos != set(ids):
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    with _errores_bd_a_400(db, "registrar la compra con boleta"):
        nueva = models.Compra(
            proveedor_id=compra.proveedor_id,
            local_id=compra.local_id,
            fecha_compra=compra.fecha_compra or datetime.now(timezone.utc),
            numero_documento=compra.numero_documento,
            tipo_documento_id=boleta.id,
            notas=compra.notas,
            estado="PENDIENTE",
            caja_chica_id=caja.id,
            precios_con_iva=True,
        )
        db.add(nueva)
        db.flush()
        total = Decimal("0")
        for det in compra.detalles:
            db.add(models.DetalleCompra(
                compra_id=nueva.id, producto_id=det.producto_id,
                cantidad=det.cantidad, precio_unitario=det.precio_unitario,
            ))
            total += Decimal(str(det.cantidad)) * Decimal(str(det.precio_unitario))
        nueva.monto_total = total
        nueva.total_documento = total
        db.flush()
        db.refresh(nueva)
        ingresar_compra(db, nueva, actualizar_precio_compra=False, user=current_user)
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, nueva.id, current_user.tenant_id)


@router.put("/{compra_id}", response_model=schemas.CompraRead)
def update_compra(compra_id: int, compra_data: schemas.CompraCreate, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    db_compra = db.query(models.Compra).join(models.Local).filter(
        models.Compra.id == compra_id,
        models.Local.tenant_id == current_user.tenant_id
    ).first()
    if not db_compra:
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    
    if db_compra.estado == "RECIBIDA":
        if not es_admin(current_user):
            raise HTTPException(status_code=403, detail="Solo un administrador puede modificar una compra ya recibida")
        return _corregir_cantidades_compra_recibida(db, db_compra, compra_data, current_user)

    _exigir_sin_productos_de_inventario(db, current_user.tenant_id, compra_data.detalles)

    codigo_nuevo = _codigo_tipo_documento(db, compra_data.tipo_documento_id)
    if not cxp.genera_deuda(codigo_nuevo) and cxp.pagado_vigente(db_compra) > 0:
        raise HTTPException(
            status_code=400,
            detail="La compra tiene pagos registrados: no se puede cambiar a un documento que no genera deuda."
        )

    with _errores_bd_a_400(db, "actualizar la compra"):
        # Actualizar cabecera
        db_compra.proveedor_id = compra_data.proveedor_id
        db_compra.local_id = compra_data.local_id
        db_compra.fecha_compra = compra_data.fecha_compra or db_compra.fecha_compra
        db_compra.numero_documento = compra_data.numero_documento
        db_compra.tipo_documento_id = compra_data.tipo_documento_id
        db_compra.notas = compra_data.notas

        # Eliminar detalles anteriores
        db.query(models.DetalleCompra).filter(models.DetalleCompra.compra_id == compra_id).delete()

        # Crear nuevos detalles
        total_compra = 0
        for det in compra_data.detalles:
            nuevo_detalle = models.DetalleCompra(
                compra_id=db_compra.id,
                producto_id=det.producto_id,
                cantidad=det.cantidad,
                precio_unitario=det.precio_unitario
            )
            db.add(nuevo_detalle)
            line_total = float(det.cantidad) * float(det.precio_unitario)
            total_compra += line_total

        db_compra.monto_total = total_compra

        # Cuenta por pagar: valores informados o por defecto (solo FAC/ND)
        if compra_data.total_documento is not None:
            nuevo_total = Decimal(str(compra_data.total_documento))
            _validar_total_factura(db_compra, nuevo_total)
            db_compra.total_documento = nuevo_total
        if compra_data.fecha_vencimiento is not None:
            db_compra.fecha_vencimiento = compra_data.fecha_vencimiento
        cxp.aplicar_defectos(db_compra, codigo_nuevo, _plazo_proveedor(db, compra_data.proveedor_id))
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)

def _corregir_cantidades_compra_recibida(db: Session, db_compra: models.Compra, compra_data: schemas.CompraCreate, current_user):
    """Corrige las cantidades de una compra RECIBIDA (solo admin).

    Solo cambian las cantidades de las líneas existentes: proveedor, local, documento,
    productos y precios quedan como estaban. El stock del local se ajusta por la
    diferencia (convertida a unidad de inventario) y queda un movimiento AJUSTE.
    Si la cantidad sube, la diferencia entra al costo promedio al precio de la línea;
    si baja, el costo promedio no cambia (igual que cualquier salida).
    """
    nuevas = {}
    for det in compra_data.detalles:
        if det.producto_id in nuevas:
            raise HTTPException(status_code=400, detail="Hay un producto repetido en el detalle.")
        if float(det.cantidad) <= 0:
            raise HTTPException(status_code=400, detail="Las cantidades deben ser mayores que cero.")
        nuevas[det.producto_id] = det.cantidad

    actuales = {d.producto_id: d for d in db_compra.detalles}
    if set(nuevas) != set(actuales):
        raise HTTPException(
            status_code=400,
            detail="En una compra recibida solo se pueden cambiar cantidades: no se agregan ni quitan productos."
        )

    usuario = getattr(current_user, "email", None) or getattr(current_user, "username", None) or "admin"
    with _errores_bd_a_400(db, "corregir la compra recibida"):
        total_compra = 0
        for producto_id, det in actuales.items():
            nueva = Decimal(str(nuevas[producto_id]))
            diferencia = nueva - Decimal(str(det.cantidad))
            if diferencia != 0:
                producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
                factor = Decimal(str(producto.factor_conversion_compra)) if (producto and producto.factor_conversion_compra) else Decimal("1")
                delta_inv = diferencia * factor

                inventario = db.query(models.Inventario).filter(
                    models.Inventario.producto_id == producto_id,
                    models.Inventario.local_id == db_compra.local_id
                ).first()
                if not inventario:
                    inventario = models.Inventario(producto_id=producto_id, local_id=db_compra.local_id, cantidad_stock=0)
                    db.add(inventario)

                if delta_inv > 0 and producto:
                    # Igual que al recibir: el costo promedio se calcula ANTES de sumar al stock
                    registrar_entrada_costo(db, producto.id, delta_inv, Decimal(str(det.precio_unitario)) / factor)

                inventario.cantidad_stock = Decimal(str(inventario.cantidad_stock or 0)) + delta_inv

                db.add(models.MovimientoInventario(
                    producto_id=producto_id,
                    local_origen_id=db_compra.local_id if delta_inv < 0 else None,
                    local_destino_id=db_compra.local_id if delta_inv > 0 else None,
                    cantidad=abs(delta_inv),
                    tipo_movimiento="AJUSTE",
                    referencia_id=db_compra.id,
                    notas=f"Corrección de compra #{db_compra.id}: cantidad {float(det.cantidad):g} → {float(nueva):g}",
                    usuario=usuario,
                    usuario_id=current_user.id,
                ))
                det.cantidad = nueva
            total_compra += float(det.cantidad) * float(det.precio_unitario)

        db_compra.monto_total = total_compra

        # Boleta de caja chica: el total del documento es la suma (el saldo de la caja lo sigue solo)
        if db_compra.caja_chica_id is not None:
            db_compra.total_documento = total_compra
        # Cuenta por pagar: el total de la factura puede corregirse junto con las cantidades
        elif compra_data.total_documento is not None:
            nuevo_total = Decimal(str(compra_data.total_documento))
            _validar_total_factura(db_compra, nuevo_total)
            db_compra.total_documento = nuevo_total
        if compra_data.fecha_vencimiento is not None:
            db_compra.fecha_vencimiento = compra_data.fecha_vencimiento
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, db_compra.id, current_user.tenant_id)

@router.delete("/{compra_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_compra(
    compra_id: int, 
    force: bool = False,  # Parámetro para forzar eliminación
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_active_user)
):
    """
    Elimina una compra.
    
    Por defecto, no permite eliminar compras RECIBIDAS (que ya afectaron stock).
    Use force=true para eliminar cualquier compra (útil para resets completos).
    """
    db_compra = db.query(models.Compra).join(models.Local).filter(
        models.Compra.id == compra_id,
        models.Local.tenant_id == current_user.tenant_id
    ).first()
    if not db_compra:
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    
    # Una compra pagada con caja chica no se elimina ni forzando: se corrige (add-compras-boleta-caja-chica)
    if db_compra.caja_chica_id is not None:
        raise HTTPException(
            status_code=400,
            detail="No se puede eliminar una compra pagada con caja chica; corrígela."
        )

    # Una compra con pagos (vigentes o anulados) no se elimina: se perdería la trazabilidad
    if db.query(models.PagoCompra).filter(models.PagoCompra.compra_id == db_compra.id).first():
        raise HTTPException(
            status_code=400,
            detail="No se puede eliminar una compra con pagos registrados."
        )

    # Ni con devoluciones o notas de crédito registradas (add-devolucion-nota-credito-proveedor)
    if db.query(models.DevolucionProveedor.id).filter(models.DevolucionProveedor.compra_id == db_compra.id).first() or \
            db.query(models.NotaCreditoProveedor.id).filter(
                models.NotaCreditoProveedor.compra_id == db_compra.id,
                models.NotaCreditoProveedor.estado == models.EstadoNCProveedor.REGISTRADA).first():
        raise HTTPException(
            status_code=400,
            detail="No se puede eliminar una compra con devoluciones o notas de crédito registradas."
        )

    # Validar si es RECIBIDA y no se está forzando
    if db_compra.estado == "RECIBIDA" and not force:
        raise HTTPException(
            status_code=400, 
            detail="No se puede eliminar una compra ya recibida (afectó stock). Use force=true para eliminar de todos modos."
        )

    db.delete(db_compra)
    db.commit()
    return None

@router.post("/{compra_id}/recibir", response_model=schemas.CompraRead)
def recibir_compra(compra_id: int, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    """
    Cambia el estado de la compra a RECIBIDA y actualiza el inventario.
    """
    db_compra = db.query(models.Compra).join(models.Local).filter(
        models.Compra.id == compra_id,
        models.Local.tenant_id == current_user.tenant_id
    ).first()
    if not db_compra:
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    
    if db_compra.estado == "RECIBIDA":
        raise HTTPException(status_code=400, detail="La compra ya fue recibida")

    # Inventario, costo promedio y precio de compra (misma lógica que la recepción de OC)
    ingresar_compra(db, db_compra, user=current_user)
    with _errores_bd_a_400(db, "recibir la compra"):
        db.commit()
    db.expire_all()
    return _compra_del_tenant(db, compra_id, current_user.tenant_id)
