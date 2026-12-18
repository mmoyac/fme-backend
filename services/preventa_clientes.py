"""Reglas de la pre-venta a clientes (change add-preventa-clientes-masas).

Una pre-venta es un Pedido de tipo PRODUCTOS con `fecha_compromiso` no nula. Este módulo
concentra el cálculo de saldo, la regla de hora de corte, el registro de pagos y las
transiciones de estado ligadas a las órdenes de producción.
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from database import models
from utils.permisos import ROLES_ADMIN, rol_de

TZ = ZoneInfo("America/Santiago")
MODULO = "preventa_clientes"
HORA_CORTE_DEFECTO = time(14, 0)

# Estados en que una pre-venta sigue "abierta" (no entregada ni cancelada)
ESTADOS_ABIERTOS = ("PREVENTA", "EN_PREPARACION", "LISTO", "EN_RUTA")
ESTADOS_CANCELABLES = ("PREVENTA", "EN_PREPARACION", "LISTO")
TIPOS_PAGO = ("ABONO", "SALDO", "DEVOLUCION")


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------

def es_admin(user) -> bool:
    return bool(getattr(user, "is_superadmin", False)) or rol_de(user) in ROLES_ADMIN


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def estado_id(db: Session, codigo: str) -> int:
    estado = db.query(models.EstadoPedido).filter(models.EstadoPedido.codigo == codigo).first()
    if not estado:
        raise HTTPException(status_code=500, detail=f"Estado {codigo} no configurado en el sistema")
    return estado.id


def codigo_estado(pedido: models.Pedido) -> Optional[str]:
    return pedido.estado_pedido.codigo if pedido.estado_pedido else None


def tenant_tiene_modulo(db: Session, tenant_id: int) -> bool:
    return db.query(models.TenantModulo).filter(
        models.TenantModulo.tenant_id == tenant_id,
        models.TenantModulo.modulo == MODULO,
    ).first() is not None


def local_produccion(db: Session, tenant: models.Tenant) -> models.Local:
    """Local de producción configurado; si no hay, el único local de fabricación del tenant."""
    local = None
    if tenant.preventa_local_produccion_id:
        local = db.query(models.Local).filter(
            models.Local.id == tenant.preventa_local_produccion_id,
            models.Local.tenant_id == tenant.id,
        ).first()
    if not local:
        fabricacion = db.query(models.Local).filter(
            models.Local.tenant_id == tenant.id,
            models.Local.es_local_fabricacion.is_(True),
            models.Local.activo.is_(True),
        ).all()
        if len(fabricacion) == 1:
            local = fabricacion[0]
    if not local:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Falta configurar el local de producción de pre-ventas (Configuración > Pre-venta)",
        )
    return local


# --------------------------------------------------------------------------
# Reportes de ventas
# --------------------------------------------------------------------------

def es_venta():
    """Filtro SQL: excluye las pre-ventas a clientes que aún no se entregan (no son venta todavía)."""
    return or_(models.Pedido.fecha_compromiso.is_(None), models.Pedido.fecha_entrega.isnot(None))


def fecha_venta():
    """Fecha de venta: la de entrega para pre-ventas a clientes, la del pedido para el resto."""
    return case((models.Pedido.fecha_compromiso.isnot(None), models.Pedido.fecha_entrega), else_=models.Pedido.fecha_pedido)


def cantidad_pendiente_por_producto(db: Session, tenant_id: int) -> dict:
    """{producto_id: cantidad} comprometida en pre-ventas abiertas (aún no entregadas) del tenant."""
    filas = (
        db.query(models.ItemPedido.producto_id, func.sum(models.ItemPedido.cantidad))
        .join(models.Pedido, models.Pedido.id == models.ItemPedido.pedido_id)
        .join(models.EstadoPedido, models.EstadoPedido.id == models.Pedido.estado_id)
        .filter(
            models.Pedido.tenant_id == tenant_id,
            models.Pedido.fecha_compromiso.isnot(None),
            models.EstadoPedido.codigo.in_(ESTADOS_ABIERTOS),
        )
        .group_by(models.ItemPedido.producto_id)
        .all()
    )
    return {producto_id: float(total or 0) for producto_id, total in filas}


# --------------------------------------------------------------------------
# Montos
# --------------------------------------------------------------------------

def total_a_pagar(pedido: models.Pedido) -> Decimal:
    total = Decimal(str(pedido.monto_total or 0))
    if pedido.modalidad_entrega == "DESPACHO" and pedido.costo_delivery:
        total += Decimal(str(pedido.costo_delivery))
    return total


def total_pagado(pedido: models.Pedido) -> Decimal:
    return sum((Decimal(str(p.monto)) for p in pedido.pagos), Decimal("0"))


def saldo(pedido: models.Pedido) -> Decimal:
    return total_a_pagar(pedido) - total_pagado(pedido)


def sincronizar_pago(pedido: models.Pedido) -> None:
    # pedido.medio_pago_id es la forma de pago acordada al crear la pre-venta: los pagos no la cambian.
    pedido.es_pagado = saldo(pedido) <= 0 and total_a_pagar(pedido) > 0


def es_credito(medio: Optional[models.MedioPago]) -> bool:
    """Medio a plazo (p. ej. 'Transferencia a 30 días'): solo para clientes con crédito; el saldo queda por cobrar."""
    return bool(medio) and (medio.plazo_dias or 0) > 0 and not medio.permite_cheque


def credito_disponible(cliente: models.Cliente) -> Decimal:
    return Decimal(str(cliente.limite_credito or 0)) - Decimal(str(cliente.credito_usado or 0))


def validar_credito(cliente: models.Cliente, monto: Decimal) -> None:
    if Decimal(str(cliente.limite_credito or 0)) <= 0:
        raise HTTPException(status_code=400, detail="El cliente no tiene crédito: elige un medio de pago al contado")
    disponible = credito_disponible(cliente)
    if monto > disponible:
        pesos = lambda n: f"${n:,.0f}".replace(",", ".")
        raise HTTPException(status_code=400, detail=(
            f"Crédito insuficiente. Disponible: {pesos(disponible)}, requerido: {pesos(monto)}"))


def cargar_a_credito(db: Session, pedido: models.Pedido) -> None:
    """Al salir la mercadería, el saldo de una pre-venta a crédito ocupa crédito y queda como cobro pendiente
    (mismo tratamiento que un pedido con medio diferido)."""
    monto = saldo(pedido)
    if monto <= 0:
        return
    validar_credito(pedido.cliente, monto)
    pedido.cliente.credito_usado = Decimal(str(pedido.cliente.credito_usado or 0)) + monto
    db.add(models.CobroPendiente(
        tenant_id=pedido.tenant_id, pedido_id=pedido.id, monto=monto,
        fecha_vencimiento=ahora() + timedelta(days=pedido.medio_pago.plazo_dias), estado="PENDIENTE",
    ))


# --------------------------------------------------------------------------
# Hora de corte
# --------------------------------------------------------------------------

def fecha_local(dt: datetime) -> date:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ).date()


def cierre_de(tenant: models.Tenant, fecha: date) -> datetime:
    """Momento en que se cierran las pre-ventas con compromiso en `fecha`: el día anterior a la hora de corte."""
    hora = tenant.preventa_hora_corte or HORA_CORTE_DEFECTO
    return datetime.combine(fecha - timedelta(days=1), hora, tzinfo=TZ)


def fecha_cerrada(tenant: models.Tenant, fecha: date, momento: Optional[datetime] = None) -> bool:
    return (momento or ahora()) >= cierre_de(tenant, fecha)


def primera_fecha_abierta(tenant: models.Tenant, momento: Optional[datetime] = None) -> date:
    momento = momento or ahora()
    f = momento.astimezone(TZ).date()
    while fecha_cerrada(tenant, f, momento):
        f += timedelta(days=1)
    return f


def validar_corte(tenant: models.Tenant, fecha_compromiso: datetime, user) -> None:
    """403 si la fecha comprometida ya cerró y el usuario no es administrador."""
    fecha = fecha_local(fecha_compromiso)
    if fecha_cerrada(tenant, fecha) and not es_admin(user):
        sugerida = primera_fecha_abierta(tenant)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "preventa_dia_cerrado",
                "mensaje": f"Las pre-ventas para el {fecha.strftime('%d-%m-%Y')} ya cerraron (hora de corte). "
                           f"La fecha más próxima disponible es el {sugerida.strftime('%d-%m-%Y')}.",
                "fecha_sugerida": sugerida.isoformat(),
            },
        )


# --------------------------------------------------------------------------
# Pagos
# --------------------------------------------------------------------------

def _turno_abierto(db: Session, user, local_id: int) -> Optional[models.TurnoCaja]:
    if not user or not local_id:
        return None
    return db.query(models.TurnoCaja).filter(
        models.TurnoCaja.vendedor_id == user.id,
        models.TurnoCaja.local_id == local_id,
        models.TurnoCaja.estado == models.EstadoTurnoCaja.ABIERTO,
    ).first()


def registrar_pago(
    db: Session,
    pedido: models.Pedido,
    *,
    tipo: str,
    monto: Decimal,
    medio_pago_id: int,
    user,
    observaciones: Optional[str] = None,
    validar_saldo: bool = True,
) -> models.PagoPedido:
    """Registra un pago (o devolución, con monto positivo) y lo refleja en la caja si hay turno abierto."""
    tipo = (tipo or "").upper()
    if tipo not in TIPOS_PAGO:
        raise HTTPException(status_code=422, detail=f"Tipo de pago inválido: {tipo}")
    monto = Decimal(str(monto))
    if monto <= 0:
        raise HTTPException(status_code=422, detail="El monto debe ser mayor que 0")
    medio = db.query(models.MedioPago).filter(models.MedioPago.id == medio_pago_id).first()
    if not medio:
        raise HTTPException(status_code=400, detail=f"Medio de pago {medio_pago_id} no encontrado")
    if es_credito(medio) and tipo != "DEVOLUCION":
        raise HTTPException(status_code=400, detail=(
            f"{medio.nombre} es a crédito: no se cobra ahora, el saldo queda por cobrar al entregar"))

    if tipo == "DEVOLUCION":
        if monto > total_pagado(pedido):
            raise HTTPException(status_code=400, detail="La devolución supera lo pagado")
        monto_registro = -monto
    else:
        if validar_saldo and monto > saldo(pedido):
            raise HTTPException(
                status_code=400,
                detail=f"El pago (${monto:,.0f}) supera el saldo pendiente (${saldo(pedido):,.0f})".replace(",", "."),
            )
        monto_registro = monto

    turno = _turno_abierto(db, user, pedido.local_id)
    pago = models.PagoPedido(
        tenant_id=pedido.tenant_id,
        pedido_id=pedido.id,
        tipo=tipo,
        monto=monto_registro,
        medio_pago_id=medio.id,
        turno_caja_id=turno.id if turno else None,
        usuario_id=getattr(user, "id", None),
        observaciones=observaciones,
    )
    pedido.pagos.append(pago)

    if turno:
        # pedido_id queda vacío: Pedido.operacion_caja es uno-a-uno y una pre-venta puede tener varios pagos.
        etiqueta = {"ABONO": "Abono", "SALDO": "Saldo", "DEVOLUCION": "Devolución"}[tipo]
        db.add(models.OperacionCaja(
            turno_caja_id=turno.id,
            tipo_operacion=models.TipoOperacionCaja.DEVOLUCION if tipo == "DEVOLUCION" else models.TipoOperacionCaja.INGRESO,
            monto=monto,
            descripcion=f"{etiqueta} pre-venta {pedido.numero_pedido}",
            observaciones=observaciones,
            medio_pago_id=medio.id,
        ))

    sincronizar_pago(pedido)
    return pago


# --------------------------------------------------------------------------
# Estados ligados a producción
# --------------------------------------------------------------------------

def _preventas_de_orden(db: Session, orden_id: int):
    return db.query(models.Pedido).join(
        models.PreventaOrdenProduccion,
        models.PreventaOrdenProduccion.pedido_id == models.Pedido.id,
    ).filter(models.PreventaOrdenProduccion.orden_produccion_id == orden_id).all()


def al_finalizar_orden(db: Session, orden: models.OrdenProduccion) -> int:
    """Pasa a LISTO las pre-ventas EN_PREPARACION cuyas OP vinculadas estén todas finalizadas."""
    id_prep = estado_id(db, "EN_PREPARACION")
    id_listo = estado_id(db, "LISTO")
    n = 0
    for pedido in _preventas_de_orden(db, orden.id):
        if pedido.estado_id != id_prep:
            continue
        pendientes = db.query(models.OrdenProduccion).join(
            models.PreventaOrdenProduccion,
            models.PreventaOrdenProduccion.orden_produccion_id == models.OrdenProduccion.id,
        ).filter(
            models.PreventaOrdenProduccion.pedido_id == pedido.id,
            models.OrdenProduccion.id != orden.id,
            models.OrdenProduccion.estado != "FINALIZADA",
        ).count()
        if pendientes == 0:
            pedido.estado_id = id_listo
            n += 1
    return n


def al_eliminar_orden(db: Session, orden_id: int) -> int:
    """Antes de borrar una OP: sus pre-ventas EN_PREPARACION sin otra OP vuelven a PREVENTA."""
    id_prep = estado_id(db, "EN_PREPARACION")
    id_prev = estado_id(db, "PREVENTA")
    n = 0
    for pedido in _preventas_de_orden(db, orden_id):
        otras = db.query(models.PreventaOrdenProduccion).filter(
            models.PreventaOrdenProduccion.pedido_id == pedido.id,
            models.PreventaOrdenProduccion.orden_produccion_id != orden_id,
        ).count()
        if pedido.estado_id == id_prep and otras == 0:
            pedido.estado_id = id_prev
            n += 1
    db.query(models.PreventaOrdenProduccion).filter(
        models.PreventaOrdenProduccion.orden_produccion_id == orden_id
    ).delete(synchronize_session=False)
    return n


# --------------------------------------------------------------------------
# Despacho por hoja de ruta
# --------------------------------------------------------------------------

def es_preventa(pedido: Optional[models.Pedido]) -> bool:
    return bool(pedido) and pedido.fecha_compromiso is not None


def por_cobrar(pedido: models.Pedido) -> Decimal:
    """Lo que el chofer debe cobrar al entregar (0 si está pagada o si es a crédito)."""
    if es_credito(pedido.medio_pago):
        return Decimal("0")
    return max(Decimal("0"), saldo(pedido))


def salida_despacho(db: Session, pedido: models.Pedido) -> None:
    """La pre-venta sale de la central en una hoja de ruta: se descuenta el stock del local de
    producción y, si es a crédito, el saldo pasa a crédito del cliente. Idempotente."""
    if not es_preventa(pedido) or pedido.inventario_descontado:
        return
    from routers.pedidos import descontar_inventario  # import local: evita ciclo router ↔ servicio
    tenant = db.query(models.Tenant).filter(models.Tenant.id == pedido.tenant_id).first()
    if es_credito(pedido.medio_pago):
        cargar_a_credito(db, pedido)
    descontar_inventario(pedido, local_produccion(db, tenant).id, db)


def hoja_ruta_de(db: Session, pedido_id: int) -> Optional[int]:
    item = db.query(models.HojaRutaItem).filter(models.HojaRutaItem.pedido_id == pedido_id).first()
    return item.hoja_ruta_id if item else None
