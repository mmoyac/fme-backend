"""Órdenes de compra y recepción de mercadería a ciegas (add-ordenes-de-compra).

- /ordenes-compra/...  gestión de la OC: solo administradores.
- /recepciones-oc/... y /ordenes-compra/{id}/recepcion(es): quien tenga acceso al local de
  entrega. Estas respuestas NO incluyen cantidades pedidas, saldos ni precios (D3).

Endpoints `def` síncronos a propósito (BD síncrona; ver incidente event loop).
"""
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload, selectinload

from database import models
from database.database import get_db
from database.models import EstadoOrdenCompra as EOC, EstadoRecepcionOC as ERC
from routers.auth import get_current_active_user
from schemas import ordenes_compra as schemas
from services import ordenes_compra as svc
from utils.alcance_local import exigir_local, local_de_alcance
from utils.permisos import ROLES_ADMIN, require_roles, rol_de

router = APIRouter(tags=["Órdenes de compra"])
solo_admin = require_roles(ROLES_ADMIN)


# ---------------------------------------------------------------------------
# Serialización
# ---------------------------------------------------------------------------

def _item(oc: models.OrdenCompra) -> dict:
    return dict(
        id=oc.id, numero=oc.numero, codigo=oc.codigo, proveedor_id=oc.proveedor_id,
        proveedor_nombre=oc.proveedor_nombre, local_id=oc.local_id, local_nombre=oc.local_nombre,
        estado=oc.estado, fecha_entrega_esperada=oc.fecha_entrega_esperada,
        created_at=oc.created_at, emitida_at=oc.emitida_at, monto_total=float(oc.monto_total or 0),
        con_diferencias=svc.tiene_diferencias(oc),
    )


def _detalle(oc: models.OrdenCompra) -> schemas.OrdenCompraRead:
    rec = svc.recibido_por_linea(oc)
    lineas = []
    for d in oc.detalles:
        r = rec[d.id]
        p = d.producto
        lineas.append(schemas.LineaOCRead(
            id=d.id, producto_id=d.producto_id, producto_nombre=p.nombre if p else None,
            producto_sku=p.sku if p else None, unidad_compra=p.unidad_compra_descripcion if p else None,
            cantidad=float(d.cantidad), precio_unitario=float(d.precio_unitario),
            subtotal=float(d.cantidad) * float(d.precio_unitario),
            recibido=r.recibido, rechazado=r.rechazado, aceptado=r.aceptado,
            diferencia=r.aceptado - float(d.cantidad) if any(
                x.estado == ERC.CONFIRMADA for x in oc.recepciones) else 0,
            motivos_rechazo=r.motivos_rechazo,
        ))
    fuera, recepciones = [], []
    for rc in oc.recepciones:
        recepciones.append(schemas.RecepcionResumen(
            id=rc.id, estado=rc.estado, fecha=rc.confirmada_at or rc.created_at,
            recibido_por=svc.nombre_usuario(rc.recibido_por),
            tipo_documento=rc.tipo_documento_rel.nombre if rc.tipo_documento_rel else None,
            numero_documento=rc.numero_documento, compra_id=rc.compra_id, notas=rc.notas,
        ))
        if rc.estado != ERC.CONFIRMADA:
            continue
        for d in rc.detalles:
            if d.detalle_oc_id is None:
                fuera.append(schemas.FueraDeOCRead(
                    producto_id=d.producto_id, producto_nombre=d.producto.nombre if d.producto else None,
                    producto_sku=d.producto.sku if d.producto else None,
                    recibido=float(d.cantidad_recibida), rechazado=float(d.cantidad_rechazada or 0),
                    aceptado=d.cantidad_aceptada, motivo=d.motivo_fuera_oc, motivo_rechazo=d.motivo_rechazo,
                    recepcion_id=rc.id, recibido_por=svc.nombre_usuario(rc.recibido_por),
                    fecha=rc.confirmada_at,
                ))
    return schemas.OrdenCompraRead(
        **_item(oc), notas=oc.notas, creado_por=svc.nombre_usuario(oc.creado_por),
        proveedor_telefono=oc.proveedor.telefono if oc.proveedor else None,
        cerrada_at=oc.cerrada_at, motivo_cierre=oc.motivo_cierre,
        lineas=lineas, fuera_de_oc=fuera, recepciones=recepciones,
    )


def _leer(db: Session, oc_id: int, tenant_id: int) -> schemas.OrdenCompraRead:
    db.expire_all()
    return _detalle(svc.oc_del_tenant(db, oc_id, tenant_id))


def _producto_recepcion(p: models.Producto) -> schemas.ProductoRecepcion:
    return schemas.ProductoRecepcion(
        producto_id=p.id, nombre=p.nombre, sku=p.sku, unidad_compra=p.unidad_compra_descripcion,
        factor_conversion=float(p.factor_conversion_compra or 1),
        unidad_stock=p.unidad_medida.simbolo if p.unidad_medida else None,
    )


# ---------------------------------------------------------------------------
# Órdenes de compra (admin)
# ---------------------------------------------------------------------------

def _query_oc(db: Session, tenant_id: int):
    return db.query(models.OrdenCompra).options(*svc.opciones_oc()).filter(
        models.OrdenCompra.tenant_id == tenant_id
    )


@router.get("/ordenes-compra/", response_model=List[schemas.OrdenCompraListItem])
def listar_ordenes_compra(
    estado: Optional[str] = None,
    proveedor_id: Optional[int] = None,
    local_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user=Depends(solo_admin),
):
    q = _query_oc(db, current_user.tenant_id)
    if estado:
        q = q.filter(models.OrdenCompra.estado == estado)
    if proveedor_id:
        q = q.filter(models.OrdenCompra.proveedor_id == proveedor_id)
    if local_id:
        q = q.filter(models.OrdenCompra.local_id == local_id)
    return [_item(oc) for oc in q.order_by(models.OrdenCompra.numero.desc()).all()]


def _guardar_lineas(db: Session, oc: models.OrdenCompra, datos: schemas.OrdenCompraCreate, tenant_id: int):
    svc.validar_cabecera(db, tenant_id, datos.proveedor_id, datos.local_id)
    svc.validar_lineas_oc(db, tenant_id, datos.detalles)
    oc.proveedor_id = datos.proveedor_id
    oc.local_id = datos.local_id
    oc.fecha_entrega_esperada = datos.fecha_entrega_esperada
    oc.notas = datos.notas
    oc.detalles.clear()
    db.flush()
    total = 0.0
    for d in datos.detalles:
        oc.detalles.append(models.DetalleOrdenCompra(
            producto_id=d.producto_id, cantidad=d.cantidad, precio_unitario=d.precio_unitario,
        ))
        total += d.cantidad * d.precio_unitario
    oc.monto_total = round(total, 2)


@router.post("/ordenes-compra/", response_model=schemas.OrdenCompraRead, status_code=201)
def crear_orden_compra(datos: schemas.OrdenCompraCreate, db: Session = Depends(get_db),
                       current_user=Depends(solo_admin)):
    tenant_id = current_user.tenant_id
    oc = models.OrdenCompra(
        tenant_id=tenant_id, estado=EOC.BORRADOR, creado_por_id=current_user.id,
        proveedor_id=datos.proveedor_id, local_id=datos.local_id,
    )
    _guardar_lineas(db, oc, datos, tenant_id)
    oc.numero = svc.siguiente_numero(db, tenant_id)
    db.add(oc)
    db.commit()
    return _leer(db, oc.id, tenant_id)


@router.get("/ordenes-compra/{oc_id}", response_model=schemas.OrdenCompraRead)
def obtener_orden_compra(oc_id: int, db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    return _detalle(svc.oc_del_tenant(db, oc_id, current_user.tenant_id))


@router.put("/ordenes-compra/{oc_id}", response_model=schemas.OrdenCompraRead)
def editar_orden_compra(oc_id: int, datos: schemas.OrdenCompraCreate, db: Session = Depends(get_db),
                        current_user=Depends(solo_admin)):
    oc = svc.oc_del_tenant(db, oc_id, current_user.tenant_id, bloquear=True)
    if oc.estado != EOC.BORRADOR:
        raise HTTPException(status_code=400, detail="Solo se puede editar una orden de compra en borrador")
    _guardar_lineas(db, oc, datos, current_user.tenant_id)
    db.commit()
    return _leer(db, oc_id, current_user.tenant_id)


@router.delete("/ordenes-compra/{oc_id}", status_code=204)
def eliminar_orden_compra(oc_id: int, db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    oc = svc.oc_del_tenant(db, oc_id, current_user.tenant_id, bloquear=True)
    if oc.estado != EOC.BORRADOR:
        raise HTTPException(status_code=400, detail="Solo se puede eliminar una orden en borrador; si ya se emitió, anúlala")
    db.delete(oc)
    db.commit()
    return Response(status_code=204)


@router.post("/ordenes-compra/{oc_id}/emitir", response_model=schemas.OrdenCompraRead)
def emitir_orden_compra(oc_id: int, db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    oc = svc.oc_del_tenant(db, oc_id, current_user.tenant_id, bloquear=True)
    if oc.estado != EOC.BORRADOR:
        raise HTTPException(status_code=400, detail="La orden de compra ya fue emitida")
    oc.estado = EOC.EMITIDA
    oc.emitida_at = svc.ahora()
    db.commit()
    return _leer(db, oc_id, current_user.tenant_id)


@router.post("/ordenes-compra/{oc_id}/cerrar", response_model=schemas.OrdenCompraRead)
def cerrar_orden_compra(oc_id: int, body: schemas.MotivoRequest, db: Session = Depends(get_db),
                        current_user=Depends(solo_admin)):
    """Da por terminado el saldo pendiente de una OC recibida parcialmente."""
    oc = svc.oc_del_tenant(db, oc_id, current_user.tenant_id, bloquear=True)
    if oc.estado != EOC.RECIBIDA_PARCIAL:
        raise HTTPException(status_code=400, detail="Solo se puede cerrar con saldo una orden recibida parcialmente")
    if any(r.estado == ERC.EN_REVISION for r in oc.recepciones):
        raise HTTPException(status_code=409, detail="Hay una recepción en curso: confírmala o cancélala antes de cerrar")
    oc.estado = EOC.CERRADA
    oc.cerrada_at, oc.cerrada_por_id, oc.motivo_cierre = svc.ahora(), current_user.id, body.motivo
    db.commit()
    return _leer(db, oc_id, current_user.tenant_id)


@router.post("/ordenes-compra/{oc_id}/anular", response_model=schemas.OrdenCompraRead)
def anular_orden_compra(oc_id: int, body: schemas.MotivoRequest, db: Session = Depends(get_db),
                        current_user=Depends(solo_admin)):
    oc = svc.oc_del_tenant(db, oc_id, current_user.tenant_id, bloquear=True)
    if oc.estado not in (EOC.BORRADOR, EOC.EMITIDA):
        raise HTTPException(status_code=400, detail="No se puede anular una orden que ya tiene recepciones; ciérrala con saldo")
    # Una recepción en revisión sin confirmar no movió stock: se descarta con la anulación
    for r in [r for r in oc.recepciones if r.estado == ERC.EN_REVISION]:
        db.delete(r)
    oc.estado = EOC.ANULADA
    oc.cerrada_at, oc.cerrada_por_id, oc.motivo_cierre = svc.ahora(), current_user.id, body.motivo
    db.commit()
    return _leer(db, oc_id, current_user.tenant_id)


@router.get("/ordenes-compra/{oc_id}/pdf")
def pdf_orden_compra(oc_id: int, db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    from services.pdf_orden_compra import generar_pdf_oc
    oc = svc.oc_del_tenant(db, oc_id, current_user.tenant_id)
    if oc.estado in (EOC.BORRADOR, EOC.ANULADA):
        raise HTTPException(status_code=400, detail="Emite la orden de compra para generar el PDF")
    tenant = db.query(models.Tenant).filter(models.Tenant.id == current_user.tenant_id).first()
    config = db.query(models.ConfiguracionLanding).filter(
        models.ConfiguracionLanding.tenant_id == current_user.tenant_id).first()
    logo_url = (config.logo_url or config.etiqueta_logo_url) if config else None
    contenido = generar_pdf_oc(oc, tenant, logo_url)
    return Response(
        content=contenido, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{oc.codigo}.pdf"'},
    )


class _ExportarOCRequest(BaseModel):
    ids: List[int] = []  # vacío = todas las OC del tenant


@router.post("/ordenes-compra/excel")
def exportar_ordenes_compra_excel(body: _ExportarOCRequest, db: Session = Depends(get_db),
                                  current_user=Depends(solo_admin)):
    from services.exportar_compras import generar_excel_ordenes_compra
    q = _query_oc(db, current_user.tenant_id)
    if body.ids:
        q = q.filter(models.OrdenCompra.id.in_(body.ids))
    ocs = q.order_by(models.OrdenCompra.numero.desc()).all()
    nombre = f"ordenes_compra_{date.today().isoformat()}.xlsx"
    return Response(
        content=generar_excel_ordenes_compra([_detalle(oc) for oc in ocs]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


# ---------------------------------------------------------------------------
# Recepción a ciegas (local de entrega)
# ---------------------------------------------------------------------------

def _oc_para_recibir(db: Session, oc_id: int, user, bloquear: bool = False) -> models.OrdenCompra:
    oc = svc.oc_del_tenant(db, oc_id, user.tenant_id, bloquear=bloquear)
    exigir_local(user, oc.local_id)
    if oc.estado not in EOC.PENDIENTES_RECEPCION:
        raise HTTPException(status_code=400, detail="Esta orden de compra no está pendiente de recepción")
    return oc


def _vista_en_revision(oc: models.OrdenCompra, rc: models.RecepcionOC) -> schemas.RecepcionEnRevisionVista:
    marcados = [d.producto for d in rc.detalles if d.marcado_reconteo and d.producto]
    return schemas.RecepcionEnRevisionVista(
        id=rc.id, reconteo_usado=rc.reconteo_usado, tipo_documento_id=rc.tipo_documento_id,
        numero_documento=rc.numero_documento, notas=rc.notas,
        lineas=[schemas.LineaConteoVista(
            producto_id=d.producto_id, cantidad_recibida=float(d.cantidad_recibida),
            cantidad_rechazada=float(d.cantidad_rechazada or 0), motivo_rechazo=d.motivo_rechazo,
            fuera_de_oc=d.detalle_oc_id is None, motivo_fuera_oc=d.motivo_fuera_oc,
            marcado_reconteo=d.marcado_reconteo,
        ) for d in rc.detalles],
        productos_a_revisar=[_producto_recepcion(p) for p in marcados],
    )


@router.get("/recepciones-oc/pendientes", response_model=List[schemas.RecepcionPendiente])
def recepciones_pendientes(db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    q = db.query(models.OrdenCompra).options(
        joinedload(models.OrdenCompra.proveedor), joinedload(models.OrdenCompra.local),
        selectinload(models.OrdenCompra.recepciones),
    ).filter(
        models.OrdenCompra.tenant_id == current_user.tenant_id,
        models.OrdenCompra.estado.in_(EOC.PENDIENTES_RECEPCION),
    )
    propio = local_de_alcance(current_user)
    if propio is not None:
        q = q.filter(models.OrdenCompra.local_id == propio)
    salida = []
    for oc in q.order_by(models.OrdenCompra.fecha_entrega_esperada.asc().nullslast(),
                         models.OrdenCompra.numero.asc()).all():
        en_rev = next((r.id for r in oc.recepciones if r.estado == ERC.EN_REVISION), None)
        salida.append(schemas.RecepcionPendiente(
            orden_compra_id=oc.id, codigo=oc.codigo, proveedor_nombre=oc.proveedor_nombre,
            local_id=oc.local_id, local_nombre=oc.local_nombre,
            fecha_entrega_esperada=oc.fecha_entrega_esperada, estado=oc.estado,
            recepcion_en_revision_id=en_rev,
        ))
    return salida


@router.get("/ordenes-compra/{oc_id}/recepcion", response_model=schemas.RecepcionVista)
def vista_recepcion(oc_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    oc = _oc_para_recibir(db, oc_id, current_user)
    en_rev = next((r for r in oc.recepciones if r.estado == ERC.EN_REVISION), None)
    pedidos_admin = None
    if getattr(current_user, "is_superadmin", False) or rol_de(current_user) in ROLES_ADMIN:
        # El admin creó la OC: ver lo pedido no sesga su conteo. Las vendedoras siguen a ciegas.
        saldo = svc.saldo_por_linea(oc)
        pedidos_admin = [schemas.PedidoAdmin(producto_id=d.producto_id, pedido=float(d.cantidad), pendiente=saldo[d.id])
                         for d in oc.detalles]
    return schemas.RecepcionVista(
        orden_compra_id=oc.id, codigo=oc.codigo, proveedor_nombre=oc.proveedor_nombre,
        local_nombre=oc.local_nombre, fecha_entrega_esperada=oc.fecha_entrega_esperada,
        productos=[_producto_recepcion(d.producto) for d in oc.detalles if d.producto],
        recepcion_en_revision=_vista_en_revision(oc, en_rev) if en_rev else None,
        pedidos_admin=pedidos_admin,
    )


def _resultado(rc: models.RecepcionOC, revisar: List[models.Producto]) -> schemas.ResultadoConteo:
    if rc.estado == ERC.CONFIRMADA:
        return schemas.ResultadoConteo(
            recepcion_id=rc.id, estado=rc.estado,
            mensaje="Recepción confirmada. La mercadería aceptada ya está en el stock del local.",
        )
    nombres = ", ".join(p.nombre for p in revisar)
    return schemas.ResultadoConteo(
        recepcion_id=rc.id, estado=rc.estado, productos_a_revisar=[_producto_recepcion(p) for p in revisar],
        mensaje=f"Revisa nuevamente: {nombres}. Vuelve a contar esos productos y confirma.",
    )


@router.post("/ordenes-compra/{oc_id}/recepciones", response_model=schemas.ResultadoConteo, status_code=201)
def registrar_conteo(oc_id: int, datos: schemas.ConteoCreate, db: Session = Depends(get_db),
                     current_user=Depends(get_current_active_user)):
    oc = _oc_para_recibir(db, oc_id, current_user, bloquear=True)
    if any(r.estado == ERC.EN_REVISION for r in oc.recepciones):
        raise HTTPException(status_code=409, detail="Ya hay una recepción en curso para esta orden; continúala")
    if not db.query(models.TipoDocumento.id).filter(models.TipoDocumento.id == datos.tipo_documento_id).first():
        raise HTTPException(status_code=400, detail="Tipo de documento no válido")

    linea_por_producto = {d.producto_id: d for d in oc.detalles}
    productos = svc.productos_del_tenant(db, current_user.tenant_id, [l.producto_id for l in datos.lineas])
    vistos = set()
    rc = models.RecepcionOC(
        orden_compra_id=oc.id, local_id=oc.local_id, recibido_por_id=current_user.id,
        tipo_documento_id=datos.tipo_documento_id, numero_documento=datos.numero_documento,
        notas=datos.notas, estado=ERC.EN_REVISION,
    )
    for l in datos.lineas:
        p = productos[l.producto_id]
        if l.producto_id in vistos:
            raise HTTPException(status_code=400, detail=f"{p.nombre} está repetido en el conteo")
        vistos.add(l.producto_id)
        svc.validar_linea_conteo(p.nombre, l.cantidad_recibida, l.cantidad_rechazada, l.motivo_rechazo)
        det_oc = linea_por_producto.get(l.producto_id)
        if det_oc is None:
            if not (l.motivo_fuera_oc or "").strip():
                raise HTTPException(status_code=400,
                                    detail=f"Indica el motivo para recibir un producto que no está en la orden: {p.nombre}")
            if l.cantidad_recibida <= 0:
                raise HTTPException(status_code=400, detail=f"{p.nombre}: indica la cantidad recibida")
        rc.detalles.append(models.DetalleRecepcionOC(
            producto_id=l.producto_id, detalle_oc_id=det_oc.id if det_oc else None,
            cantidad_recibida=l.cantidad_recibida, cantidad_rechazada=l.cantidad_rechazada,
            motivo_rechazo=(l.motivo_rechazo or "").strip() or None,
            motivo_fuera_oc=(l.motivo_fuera_oc or "").strip() or None if det_oc is None else None,
        ))
    # Productos de la OC que no se contaron = llegaron 0
    for d in oc.detalles:
        if d.producto_id not in vistos:
            rc.detalles.append(models.DetalleRecepcionOC(
                producto_id=d.producto_id, detalle_oc_id=d.id, cantidad_recibida=0, cantidad_rechazada=0,
            ))
    db.add(rc)
    db.flush()

    revisar_ids = set(svc.productos_a_revisar(oc, rc))
    revisar = []
    for d in rc.detalles:
        if d.producto_id in revisar_ids:
            d.marcado_reconteo = True
            revisar.append(productos.get(d.producto_id) or d.producto)
    if not revisar:
        svc.confirmar_recepcion(db, oc, rc, current_user)
    db.commit()
    db.refresh(rc)
    return _resultado(rc, revisar)


@router.post("/recepciones-oc/{recepcion_id}/confirmar", response_model=schemas.ResultadoConteo)
def confirmar_recepcion(recepcion_id: int, datos: schemas.ConfirmarRecepcion, db: Session = Depends(get_db),
                        current_user=Depends(get_current_active_user)):
    """Aplica el reconteo (solo de los productos marcados) y confirma. Tras el reconteo no se
    piden más correcciones: las diferencias quedan para el administrador."""
    rc = _recepcion_del_tenant(db, recepcion_id, current_user)
    oc = _oc_para_recibir(db, rc.orden_compra_id, current_user, bloquear=True)
    db.refresh(rc)
    if rc.estado != ERC.EN_REVISION:
        raise HTTPException(status_code=400, detail="La recepción ya fue confirmada")
    por_producto = {d.producto_id: d for d in rc.detalles}
    for l in datos.lineas:
        d = por_producto.get(l.producto_id)
        if d is None or not d.marcado_reconteo:
            raise HTTPException(status_code=400, detail="Solo se pueden corregir los productos que se pidió revisar")
        nombre = d.producto.nombre if d.producto else str(l.producto_id)
        svc.validar_linea_conteo(nombre, l.cantidad_recibida, l.cantidad_rechazada, l.motivo_rechazo)
        d.cantidad_recibida = l.cantidad_recibida
        d.cantidad_rechazada = l.cantidad_rechazada
        d.motivo_rechazo = (l.motivo_rechazo or "").strip() or None
    rc.reconteo_usado = True
    svc.confirmar_recepcion(db, oc, rc, current_user)
    db.commit()
    db.refresh(rc)
    return _resultado(rc, [])


@router.delete("/recepciones-oc/{recepcion_id}", status_code=204)
def cancelar_recepcion(recepcion_id: int, db: Session = Depends(get_db),
                       current_user=Depends(get_current_active_user)):
    """Descarta una recepción en revisión (no movió stock) para empezar el conteo de nuevo."""
    rc = _recepcion_del_tenant(db, recepcion_id, current_user)
    if rc.estado != ERC.EN_REVISION:
        raise HTTPException(status_code=400, detail="Una recepción confirmada no se puede cancelar")
    db.delete(rc)
    db.commit()
    return Response(status_code=204)


def _recepcion_del_tenant(db: Session, recepcion_id: int, user) -> models.RecepcionOC:
    rc = db.query(models.RecepcionOC).join(models.OrdenCompra).filter(
        models.RecepcionOC.id == recepcion_id, models.OrdenCompra.tenant_id == user.tenant_id,
    ).first()
    if not rc:
        raise HTTPException(status_code=404, detail="Recepción no encontrada")
    exigir_local(user, rc.local_id)
    return rc
