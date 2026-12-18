"""Pre-venta a clientes (change add-preventa-clientes-masas).

Una pre-venta es un Pedido de tipo PRODUCTOS con `fecha_compromiso`. Se crea en estado
PREVENTA sin descontar stock; el plan de producción la lleva a EN_PREPARACION, la OP
finalizada a LISTO y la entrega la deja como un pedido ENTREGADO más.

Todos los endpoints son `def` síncronos (BD síncrona; ver incidente del event loop).
"""
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session, joinedload, object_session, selectinload

from database import models
from database.database import get_db
from routers.auth import get_current_active_user
from routers.pedidos import descontar_inventario
from schemas.preventa_clientes import (
    CancelacionIn, ConfigPreventaIn, EntregaIn, PagoIn, PreventaCreate, PreventaUpdate,
)
from services import preventa_clientes as pc
from services.entrega_pedido import registrar_entrega
from services.geocodificacion import comuna_de_direccion
from services.tarifas_delivery import ErrorEntrega, costo_delivery, monto_minimo_gratis, normalizar_comuna, tarifa_de
from services.tenant_service import obtener_siguiente_numero_pedido
from utils.permisos import ROLES_ADMIN, require_roles

router = APIRouter()
solo_admin = require_roles(ROLES_ADMIN)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _tenant(db: Session, user) -> models.Tenant:
    return db.query(models.Tenant).filter(models.Tenant.id == user.tenant_id).first()


def _query_preventas(db: Session, tenant_id: int):
    return db.query(models.Pedido).options(
        joinedload(models.Pedido.cliente),
        joinedload(models.Pedido.local),
        joinedload(models.Pedido.estado_pedido),
        selectinload(models.Pedido.items).joinedload(models.ItemPedido.producto),
        selectinload(models.Pedido.pagos).joinedload(models.PagoPedido.medio_pago),
    ).filter(
        models.Pedido.tenant_id == tenant_id,
        models.Pedido.fecha_compromiso.isnot(None),
    )


def _get_preventa(db: Session, pedido_id: int, user) -> models.Pedido:
    pedido = _query_preventas(db, user.tenant_id).filter(models.Pedido.id == pedido_id).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pre-venta no encontrada")
    return pedido


def _exigir_estado(pedido: models.Pedido, permitidos, accion: str) -> None:
    cod = pc.codigo_estado(pedido)
    if cod not in permitidos:
        raise HTTPException(
            status_code=400,
            detail=f"No se puede {accion} una pre-venta en estado {pedido.estado_pedido.nombre if pedido.estado_pedido else cod}",
        )


def _validar_fecha_futura(fecha: datetime) -> datetime:
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=pc.TZ)
    if fecha <= pc.ahora():
        raise HTTPException(status_code=422, detail="La fecha y hora comprometida debe ser futura")
    return fecha


def _validar_modalidad(modalidad: str) -> None:
    if modalidad not in ("RETIRO", "DESPACHO"):
        raise HTTPException(status_code=422, detail="Modalidad inválida (RETIRO o DESPACHO)")


def _resolver_despacho(db: Session, tenant_id: int, direccion: Optional[str], comuna: Optional[str],
                       confirma_comuna: bool, monto_productos: float) -> tuple[str, str, float]:
    """Mismas reglas que el checkout de la tienda: dirección, comuna con tarifa activa y dirección
    que corresponda a esa comuna según Mapbox (o confirmada a mano si Mapbox no la reconoce).
    El costo lo calcula el backend desde la tarifa; nunca se toma el que envía el navegador.
    Devuelve (dirección, comuna tal como está en la tarifa, costo)."""
    direccion = (direccion or "").strip()
    if len(direccion) < 5:
        raise HTTPException(status_code=422, detail="Para despacho falta la dirección")
    if not tarifa_de(db, tenant_id, comuna):
        raise HTTPException(status_code=400, detail="No hay despacho a esa comuna: solo retiro en tienda")
    verificacion = comuna_de_direccion(f"{direccion}, {comuna}")
    if verificacion.comuna:
        if normalizar_comuna(verificacion.comuna) != normalizar_comuna(comuna):
            raise HTTPException(status_code=400, detail=(
                f"La dirección está en {verificacion.comuna}, no en {comuna}. Corrige la comuna o la dirección."))
    elif not confirma_comuna:
        raise HTTPException(status_code=400, detail=(
            "No pudimos verificar la dirección. Confirma que está en la comuna indicada."))
    try:
        costo, comuna_tarifa = costo_delivery(db, tenant_id, "DESPACHO", comuna, monto_productos)
    except ErrorEntrega as e:
        raise HTTPException(status_code=400, detail=str(e))
    return direccion, comuna_tarifa, float(costo)


def _armar_items(db: Session, tenant_id: int, local_id: int, items) -> tuple[list[models.ItemPedido], float]:
    """Items con el precio vigente del local. Suma cantidades si un producto viene repetido."""
    cantidades: dict[int, float] = {}
    for it in items:
        cantidades[it.producto_id] = cantidades.get(it.producto_id, 0) + float(it.cantidad)
    productos = {p.id: p for p in db.query(models.Producto).filter(
        models.Producto.id.in_(cantidades.keys()), models.Producto.tenant_id == tenant_id,
    ).all()}
    precios = {}
    for pr in db.query(models.Precio).filter(
        models.Precio.producto_id.in_(cantidades.keys()), models.Precio.local_id == local_id,
    ).order_by(models.Precio.fecha_vigencia.asc()).all():
        precios[pr.producto_id] = pr.monto_precio  # el más reciente queda al final
    resultado, total = [], 0.0
    for pid, cant in cantidades.items():
        prod = productos.get(pid)
        if not prod:
            raise HTTPException(status_code=404, detail=f"Producto {pid} no encontrado")
        if pid not in precios:
            raise HTTPException(status_code=422, detail=f"'{prod.nombre}' no tiene precio en el local seleccionado")
        precio = float(precios[pid])
        resultado.append(models.ItemPedido(producto_id=pid, cantidad=cant, precio_unitario_venta=precio))
        total += round(precio * cant)
    return resultado, total


def _out(pedido: models.Pedido) -> dict:
    return {
        "id": pedido.id,
        "numero_pedido": pedido.numero_pedido,
        "estado": pc.codigo_estado(pedido),
        "estado_nombre": pedido.estado_pedido.nombre if pedido.estado_pedido else None,
        "estado_color": pedido.estado_pedido.color if pedido.estado_pedido else None,
        "cliente_id": pedido.cliente_id,
        "cliente_nombre": " ".join(x for x in [pedido.cliente.nombre, pedido.cliente.apellido] if x) if pedido.cliente else None,
        "cliente_telefono": pedido.cliente.telefono if pedido.cliente else None,
        "local_id": pedido.local_id,
        "local_nombre": pedido.local.nombre if pedido.local else None,
        "modalidad_entrega": pedido.modalidad_entrega,
        "fecha_pedido": pedido.fecha_pedido,
        "fecha_compromiso": pedido.fecha_compromiso,
        "fecha_entrega": pedido.fecha_entrega,
        "comuna_entrega": pedido.comuna_entrega,
        "direccion_entrega": pedido.nota_entrega if pedido.modalidad_entrega == "DESPACHO" else None,
        "costo_delivery": float(pedido.costo_delivery) if pedido.costo_delivery else None,
        "notas": pedido.notas,
        "notas_admin": pedido.notas_admin,
        "monto_total": float(pedido.monto_total or 0),
        "total_a_pagar": float(pc.total_a_pagar(pedido)),
        "pagado": float(pc.total_pagado(pedido)),
        "saldo": float(pc.saldo(pedido)),
        "es_pagado": bool(pedido.es_pagado),
        "medio_pago_id": pedido.medio_pago_id,
        "medio_pago_nombre": pedido.medio_pago.nombre if pedido.medio_pago else None,
        "a_credito": pc.es_credito(pedido.medio_pago),
        "hoja_ruta_id": pc.hoja_ruta_de(object_session(pedido), pedido.id) if pedido.modalidad_entrega == "DESPACHO" else None,
        "items": [{
            "id": it.id,
            "producto_id": it.producto_id,
            "producto_nombre": it.producto.nombre if it.producto else None,
            "sku": it.producto.sku if it.producto else None,
            "cantidad": float(it.cantidad),
            "precio_unitario_venta": float(it.precio_unitario_venta),
            "subtotal": round(float(it.precio_unitario_venta) * float(it.cantidad)),
        } for it in pedido.items],
        "pagos": [{
            "id": p.id,
            "tipo": p.tipo,
            "monto": float(p.monto),
            "medio_pago_id": p.medio_pago_id,
            "medio_pago_nombre": p.medio_pago.nombre if p.medio_pago else None,
            "fecha": p.fecha,
            "en_caja": p.turno_caja_id is not None,
            "observaciones": p.observaciones,
        } for p in pedido.pagos],
    }


def _tipo_productos_id(db: Session) -> int:
    tipo = db.query(models.TipoPedido).filter(models.TipoPedido.codigo == "PRODUCTOS").first()
    if not tipo:
        raise HTTPException(status_code=500, detail="Tipo de pedido PRODUCTOS no configurado")
    return tipo.id


# --------------------------------------------------------------------------
# Configuración
# --------------------------------------------------------------------------

@router.get("/opciones-entrega")
def opciones_entrega(db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    """Comunas con despacho (tarifas activas) y el monto desde el que el despacho es gratis.
    Sin tarifas, la pre-venta solo admite retiro en tienda (igual que la tienda online)."""
    tarifas = (db.query(models.TarifaDelivery)
               .filter(models.TarifaDelivery.tenant_id == current_user.tenant_id,
                       models.TarifaDelivery.activo.is_(True))
               .order_by(models.TarifaDelivery.comuna).all())
    minimo = monto_minimo_gratis(db, current_user.tenant_id)
    return {
        "comunas": [{"comuna": t.comuna, "costo": float(t.costo)} for t in tarifas],
        "monto_minimo_gratis": float(minimo) if minimo is not None else None,
    }


@router.get("/config")
def obtener_config(db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    tenant = _tenant(db, current_user)
    try:
        local = pc.local_produccion(db, tenant)
    except HTTPException:
        local = None
    hora = tenant.preventa_hora_corte or pc.HORA_CORTE_DEFECTO
    return {
        "hora_corte": hora.strftime("%H:%M"),
        "local_produccion_id": local.id if local else None,
        "local_produccion_nombre": local.nombre if local else None,
        "local_produccion_configurado": tenant.preventa_local_produccion_id,
        "primera_fecha_abierta": pc.primera_fecha_abierta(tenant).isoformat(),
        "es_admin": pc.es_admin(current_user),
    }


@router.put("/config")
def actualizar_config(data: ConfigPreventaIn, db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    tenant = _tenant(db, current_user)
    if data.hora_corte is not None:
        tenant.preventa_hora_corte = data.hora_corte
    if data.local_produccion_id is not None:
        local = db.query(models.Local).filter(
            models.Local.id == data.local_produccion_id, models.Local.tenant_id == tenant.id,
        ).first()
        if not local:
            raise HTTPException(status_code=404, detail="Local no encontrado")
        tenant.preventa_local_produccion_id = local.id
    db.commit()
    return obtener_config(db, current_user)


# --------------------------------------------------------------------------
# CRUD
# --------------------------------------------------------------------------

@router.post("/", status_code=status.HTTP_201_CREATED)
def crear_preventa(data: PreventaCreate, db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    tenant = _tenant(db, current_user)
    fecha = _validar_fecha_futura(data.fecha_compromiso)
    pc.validar_corte(tenant, fecha, current_user)
    modalidad = (data.modalidad_entrega or "RETIRO").upper()
    _validar_modalidad(modalidad)

    cliente = db.query(models.Cliente).filter(
        models.Cliente.id == data.cliente_id, models.Cliente.tenant_id == tenant.id,
    ).first()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    local = db.query(models.Local).filter(
        models.Local.id == data.local_id, models.Local.tenant_id == tenant.id,
    ).first()
    if not local:
        raise HTTPException(status_code=404, detail="Local no encontrado")

    medio = db.query(models.MedioPago).filter(
        models.MedioPago.id == data.medio_pago_id, models.MedioPago.activo.isnot(False),
    ).first()
    if not medio:
        raise HTTPException(status_code=422, detail="Indica el medio de pago de la pre-venta")

    items, total = _armar_items(db, tenant.id, local.id, data.items)
    direccion = comuna = costo = None
    if modalidad == "DESPACHO":
        direccion, comuna, costo = _resolver_despacho(
            db, tenant.id, data.direccion_entrega, data.comuna_entrega, data.confirma_comuna, total)
    if pc.es_credito(medio):
        if data.abono:
            raise HTTPException(status_code=400, detail=f"{medio.nombre} es a crédito: la pre-venta no lleva abono")
        pc.validar_credito(cliente, Decimal(str(total)) + Decimal(str(costo or 0)))
    pedido = models.Pedido(
        tenant_id=tenant.id,
        numero_pedido=obtener_siguiente_numero_pedido(db, tenant.id),
        cliente_id=cliente.id,
        local_id=local.id,
        tipo_pedido_id=_tipo_productos_id(db),
        usuario_id=current_user.id,
        monto_total=total,
        estado_id=pc.estado_id(db, "PREVENTA"),
        es_pagado=False,
        medio_pago_id=medio.id,
        token_seguimiento=secrets.token_hex(32),
        notas=data.notas,
        modalidad_entrega=modalidad,
        fecha_compromiso=fecha,
        comuna_entrega=comuna,
        nota_entrega=direccion,
        costo_delivery=costo,
    )
    pedido.items = items
    db.add(pedido)
    db.flush()
    if data.abono:
        pc.registrar_pago(
            db, pedido, tipo=data.abono.tipo or "ABONO", monto=Decimal(str(data.abono.monto)),
            medio_pago_id=data.abono.medio_pago_id, user=current_user, observaciones=data.abono.observaciones,
        )
    db.commit()
    db.expire_all()
    return _out(_get_preventa(db, pedido.id, current_user))


@router.get("/")
def listar_preventas(
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    local_id: Optional[int] = None,
    estado: Optional[str] = Query(None, description="Código de estado o ABIERTAS"),
    cliente_id: Optional[int] = None,
    q: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    query = _query_preventas(db, current_user.tenant_id)
    if fecha_desde:
        query = query.filter(models.Pedido.fecha_compromiso >= datetime.combine(fecha_desde, time.min, tzinfo=pc.TZ))
    if fecha_hasta:
        query = query.filter(models.Pedido.fecha_compromiso < datetime.combine(fecha_hasta + timedelta(days=1), time.min, tzinfo=pc.TZ))
    if local_id:
        query = query.filter(models.Pedido.local_id == local_id)
    if cliente_id:
        query = query.filter(models.Pedido.cliente_id == cliente_id)
    por_cobrar = bool(estado) and estado.upper() == "POR_COBRAR"  # entregadas con saldo pendiente
    if estado:
        codigos = (list(pc.ESTADOS_ABIERTOS) if estado.upper() == "ABIERTAS"
                   else ["ENTREGADO"] if por_cobrar else [estado.upper()])
        query = query.join(models.EstadoPedido, models.EstadoPedido.id == models.Pedido.estado_id).filter(
            models.EstadoPedido.codigo.in_(codigos))
    if q:
        like = f"%{q.strip()}%"
        query = query.join(models.Cliente, models.Cliente.id == models.Pedido.cliente_id).filter(
            (models.Pedido.numero_pedido.ilike(like)) | (models.Cliente.nombre.ilike(like)) | (models.Cliente.apellido.ilike(like)))
    pedidos = query.order_by(models.Pedido.fecha_compromiso.asc(), models.Pedido.id.asc()).limit(500).all()
    if por_cobrar:
        pedidos = [p for p in pedidos if pc.por_cobrar(p) > 0]
    return [_out(p) for p in pedidos]


@router.get("/{pedido_id}")
def obtener_preventa(pedido_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    return _out(_get_preventa(db, pedido_id, current_user))


@router.put("/{pedido_id}")
def editar_preventa(pedido_id: int, data: PreventaUpdate, db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    pedido = _get_preventa(db, pedido_id, current_user)
    _exigir_estado(pedido, ("PREVENTA",), "editar")
    tenant = _tenant(db, current_user)
    pc.validar_corte(tenant, pedido.fecha_compromiso, current_user)

    if data.fecha_compromiso is not None:
        nueva = _validar_fecha_futura(data.fecha_compromiso)
        pc.validar_corte(tenant, nueva, current_user)

    modalidad = (data.modalidad_entrega or pedido.modalidad_entrega).upper()
    direccion = data.direccion_entrega if data.direccion_entrega is not None else pedido.nota_entrega
    comuna = data.comuna_entrega if data.comuna_entrega is not None else pedido.comuna_entrega
    _validar_modalidad(modalidad)

    # Validar todo (despacho y nuevo total contra lo abonado) ANTES de modificar nada.
    nuevos, total = (None, float(pedido.monto_total or 0))
    if data.items is not None:
        nuevos, total = _armar_items(db, pedido.tenant_id, pedido.local_id, data.items)
    costo = None
    if modalidad == "DESPACHO":
        # Si no cambió la dirección ni la comuna, ya se verificó al guardarla: no se vuelve a pedir confirmación.
        sin_cambios = (pedido.modalidad_entrega == "DESPACHO" and direccion == pedido.nota_entrega
                       and normalizar_comuna(comuna) == normalizar_comuna(pedido.comuna_entrega))
        direccion, comuna, costo = _resolver_despacho(
            db, pedido.tenant_id, direccion, comuna, data.confirma_comuna or sin_cambios, total)
    nuevo_total_a_pagar = Decimal(str(total)) + (Decimal(str(costo)) if costo else Decimal("0"))
    if nuevo_total_a_pagar < pc.total_pagado(pedido):
        raise HTTPException(status_code=400, detail="El nuevo total queda por debajo de lo ya abonado")

    if data.fecha_compromiso is not None:
        pedido.fecha_compromiso = nueva
    pedido.modalidad_entrega = modalidad
    if modalidad == "DESPACHO":
        pedido.nota_entrega, pedido.comuna_entrega, pedido.costo_delivery = direccion, comuna, costo
    else:
        pedido.nota_entrega = pedido.comuna_entrega = pedido.costo_delivery = None
    if data.notas is not None:
        pedido.notas = data.notas
    if nuevos is not None:
        pedido.items.clear()
        db.flush()
        pedido.items.extend(nuevos)
        pedido.monto_total = total

    pc.sincronizar_pago(pedido)
    db.commit()
    db.expire_all()
    return _out(_get_preventa(db, pedido_id, current_user))


# --------------------------------------------------------------------------
# Pagos, estados, entrega y cancelación
# --------------------------------------------------------------------------

@router.post("/{pedido_id}/pagos")
def registrar_pago(pedido_id: int, data: PagoIn, db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    pedido = _get_preventa(db, pedido_id, current_user)
    _exigir_estado(pedido, pc.ESTADOS_ABIERTOS + ("ENTREGADO",), "registrar pagos en")
    if (data.tipo or "").upper() not in ("ABONO", "SALDO"):
        raise HTTPException(status_code=422, detail="Tipo de pago inválido (ABONO o SALDO)")
    pc.registrar_pago(db, pedido, tipo=data.tipo, monto=Decimal(str(data.monto)),
                      medio_pago_id=data.medio_pago_id, user=current_user, observaciones=data.observaciones)
    db.commit()
    db.expire_all()
    return _out(_get_preventa(db, pedido_id, current_user))


@router.post("/{pedido_id}/listo")
def marcar_listo(pedido_id: int, db: Session = Depends(get_db), current_user=Depends(solo_admin)):
    pedido = _get_preventa(db, pedido_id, current_user)
    _exigir_estado(pedido, ("PREVENTA", "EN_PREPARACION"), "marcar como lista")
    pedido.estado_id = pc.estado_id(db, "LISTO")
    marca = f"[{pc.ahora().astimezone(pc.TZ):%d-%m-%Y %H:%M}] Marcada lista manualmente por {current_user.email}"
    pedido.notas_admin = f"{pedido.notas_admin}\n{marca}" if pedido.notas_admin else marca
    db.commit()
    db.expire_all()
    return _out(_get_preventa(db, pedido_id, current_user))


@router.post("/{pedido_id}/entregar")
def entregar_preventa(pedido_id: int, data: EntregaIn, db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    """RETIRO: LISTO → ENTREGADO. DESPACHO: LISTO → EN_RUTA (sale de la central) y EN_RUTA → ENTREGADO.

    El stock se descuenta del local de producción al salir el producto (entrega o despacho).
    Para quedar ENTREGADO el saldo debe quedar en 0.
    """
    pedido = _get_preventa(db, pedido_id, current_user)
    # Despacho: va por hoja de ruta. Excepción: las que ya salieron En ruta sin hoja (antes de esta regla).
    sin_hoja_en_ruta = (pedido.modalidad_entrega == "DESPACHO" and pc.codigo_estado(pedido) == "EN_RUTA"
                        and not pc.hoja_ruta_de(db, pedido.id))
    if pedido.modalidad_entrega == "DESPACHO" and not sin_hoja_en_ruta:
        raise HTTPException(status_code=400, detail=(
            "Las pre-ventas con despacho se despachan y entregan desde Despacho (hoja de ruta)"))
    _exigir_estado(pedido, ("EN_RUTA",) if sin_hoja_en_ruta else ("LISTO",), "entregar")
    tenant = _tenant(db, current_user)

    sale_a_ruta = False
    a_credito = pc.es_credito(pedido.medio_pago)
    pago = Decimal(str(data.pago_saldo.monto)) if data.pago_saldo else Decimal("0")
    if not sale_a_ruta and not a_credito and pc.saldo(pedido) - pago > 0:
        raise HTTPException(status_code=400, detail=f"Queda un saldo de ${pc.saldo(pedido) - pago:,.0f}; regístralo para entregar".replace(",", "."))
    if data.pago_saldo:
        pc.registrar_pago(db, pedido, tipo=data.pago_saldo.tipo or "SALDO", monto=pago,
                          medio_pago_id=data.pago_saldo.medio_pago_id, user=current_user,
                          observaciones=data.pago_saldo.observaciones)

    if not pedido.inventario_descontado:
        if a_credito:  # al salir la mercadería el saldo pasa a crédito (cobro pendiente)
            pc.cargar_a_credito(db, pedido)
        descontar_inventario(pedido, pc.local_produccion(db, tenant).id, db)

    if sale_a_ruta:
        pedido.estado_id = pc.estado_id(db, "EN_RUTA")
    else:
        registrar_entrega(db, pedido, current_user.id,
                          retirado_por_nombre=data.retirado_por_nombre,
                          retirado_por_rut=data.retirado_por_rut,
                          nota=data.nota if pedido.modalidad_entrega != "DESPACHO" else None)
    db.commit()
    db.expire_all()
    return _out(_get_preventa(db, pedido_id, current_user))


@router.post("/{pedido_id}/cancelar")
def cancelar_preventa(pedido_id: int, data: CancelacionIn, db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    pedido = _get_preventa(db, pedido_id, current_user)
    _exigir_estado(pedido, pc.ESTADOS_CANCELABLES, "cancelar")
    hoja = pc.hoja_ruta_de(db, pedido.id)
    if hoja:
        raise HTTPException(status_code=400, detail=f"Está en la hoja de ruta #{hoja}: quítala de la hoja antes de cancelar")
    if pc.codigo_estado(pedido) == "PREVENTA":
        pc.validar_corte(_tenant(db, current_user), pedido.fecha_compromiso, current_user)
    elif not pc.es_admin(current_user):
        raise HTTPException(status_code=403, detail="Solo un administrador puede cancelar una pre-venta en producción o lista")

    pagado = pc.total_pagado(pedido)
    if data.devolver and pagado > 0:
        medio = data.medio_pago_id or next((p.medio_pago_id for p in reversed(pedido.pagos) if Decimal(str(p.monto)) > 0), None)
        pc.registrar_pago(db, pedido, tipo="DEVOLUCION", monto=pagado, medio_pago_id=medio, user=current_user,
                          observaciones=f"Cancelación: {data.motivo}")

    # Si estaba en una OP aún no finalizada, se suelta el vínculo (la OP no se modifica).
    db.query(models.PreventaOrdenProduccion).filter(models.PreventaOrdenProduccion.pedido_id == pedido.id).delete(synchronize_session=False)
    pedido.estado_id = pc.estado_id(db, "CANCELADO")
    marca = f"[{pc.ahora().astimezone(pc.TZ):%d-%m-%Y %H:%M}] Cancelada por {current_user.email}: {data.motivo}" + (
        "" if data.devolver or pagado <= 0 else f" (abono de ${pagado:,.0f} no devuelto)".replace(",", "."))
    pedido.notas_admin = f"{pedido.notas_admin}\n{marca}" if pedido.notas_admin else marca
    db.commit()
    db.expire_all()
    return _out(_get_preventa(db, pedido_id, current_user))


# --------------------------------------------------------------------------
# Comprobante
# --------------------------------------------------------------------------

def _pesos(v) -> str:
    return "$" + f"{float(v):,.0f}".replace(",", ".")


@router.get("/{pedido_id}/comprobante", response_class=HTMLResponse)
def comprobante(pedido_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    from html import escape
    p = _out(_get_preventa(db, pedido_id, current_user))
    tenant = _tenant(db, current_user)
    fc = p["fecha_compromiso"].astimezone(pc.TZ)
    filas = "".join(
        f"<tr><td>{escape(i['producto_nombre'] or '')}</td><td class='n'>{i['cantidad']:g}</td>"
        f"<td class='n'>{_pesos(i['precio_unitario_venta'])}</td><td class='n'>{_pesos(i['subtotal'])}</td></tr>"
        for i in p["items"])
    entrega = ("Retiro en " + escape(p["local_nombre"] or "")) if p["modalidad_entrega"] == "RETIRO" else (
        "Despacho a " + escape(p["direccion_entrega"] or "") + (", " + escape(p["comuna_entrega"]) if p["comuna_entrega"] else ""))
    delivery = f"<tr><td>Despacho</td><td class='n'>{_pesos(p['costo_delivery'])}</td></tr>" if p["costo_delivery"] and p["modalidad_entrega"] == "DESPACHO" else ""
    html = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Pre-venta {escape(p['numero_pedido'])}</title>
<style>
 body{{font-family:Arial,sans-serif;font-size:13px;max-width:380px;margin:12px auto;color:#000}}
 h1{{font-size:16px;margin:0 0 4px}} h2{{font-size:14px;margin:10px 0 4px}}
 table{{width:100%;border-collapse:collapse}} td,th{{padding:3px 2px;border-bottom:1px dotted #999;text-align:left}}
 .n{{text-align:right}} .tot td{{font-weight:bold;border:none}} .muted{{color:#444}}
 .saldo{{font-size:15px}} @media print{{button{{display:none}}}}
</style></head><body>
<h1>{escape(tenant.nombre)}</h1>
<div class="muted">Comprobante de pre-venta (no es boleta)</div>
<h2>N° {escape(p['numero_pedido'])}</h2>
<div>Cliente: <b>{escape(p['cliente_nombre'] or '')}</b></div>
<div>{entrega}</div>
<div>Fecha comprometida: <b>{fc:%d-%m-%Y %H:%M}</b></div>
<table><thead><tr><th>Producto</th><th class="n">Cant.</th><th class="n">Precio</th><th class="n">Subtotal</th></tr></thead>
<tbody>{filas}</tbody></table>
<table>{delivery}
<tr class="tot"><td>Total</td><td class="n">{_pesos(p['total_a_pagar'])}</td></tr>
<tr><td>Abonado</td><td class="n">{_pesos(p['pagado'])}</td></tr>
<tr class="tot saldo"><td>Saldo a pagar</td><td class="n">{_pesos(p['saldo'])}</td></tr></table>
<p class="muted">Emitido {pc.ahora().astimezone(pc.TZ):%d-%m-%Y %H:%M}</p>
<button onclick="window.print()">Imprimir</button>
</body></html>"""
    return HTMLResponse(html)
