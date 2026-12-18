"""Reglas de negocio de órdenes de compra y recepción a ciegas (add-ordenes-de-compra).

Las cantidades de OC y recepción están en UNIDAD DE COMPRA (ej. sacos); la conversión a
unidad de inventario la hace `services.ingreso_compra.ingresar_compra`.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Iterable, List, Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from database import models
from database.models import EstadoOrdenCompra as EOC, EstadoRecepcionOC as ERC
from services import cuentas_por_pagar as cxp
from services.ingreso_compra import ingresar_compra

IVA = Decimal("1.19")
_TOL = 1e-6  # Tolerancia al comparar cantidades decimales


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def nombre_usuario(user) -> Optional[str]:
    if not user:
        return None
    return getattr(user, "nombre_completo", None) or getattr(user, "email", None)


# ---------------------------------------------------------------------------
# Carga
# ---------------------------------------------------------------------------

def opciones_oc():
    return (
        joinedload(models.OrdenCompra.proveedor),
        joinedload(models.OrdenCompra.local),
        joinedload(models.OrdenCompra.creado_por),
        selectinload(models.OrdenCompra.detalles).joinedload(models.DetalleOrdenCompra.producto),
        selectinload(models.OrdenCompra.recepciones).selectinload(models.RecepcionOC.detalles)
        .joinedload(models.DetalleRecepcionOC.producto),
        selectinload(models.OrdenCompra.recepciones).joinedload(models.RecepcionOC.recibido_por),
        selectinload(models.OrdenCompra.recepciones).joinedload(models.RecepcionOC.tipo_documento_rel),
    )


def oc_del_tenant(db: Session, oc_id: int, tenant_id: int, bloquear: bool = False) -> models.OrdenCompra:
    q = db.query(models.OrdenCompra).filter(
        models.OrdenCompra.id == oc_id, models.OrdenCompra.tenant_id == tenant_id
    )
    if bloquear:
        # Serializa recepciones/confirmaciones concurrentes de la misma OC
        q = q.with_for_update(of=models.OrdenCompra)
        oc = q.first()
        if oc:
            db.refresh(oc)
    else:
        oc = q.options(*opciones_oc()).first()
    if not oc:
        raise HTTPException(status_code=404, detail="Orden de compra no encontrada")
    return oc


def siguiente_numero(db: Session, tenant_id: int) -> int:
    # Bloquea la fila del tenant: dos OC simultáneas no pueden tomar el mismo número
    db.query(models.Tenant).filter(models.Tenant.id == tenant_id).with_for_update().first()
    maximo = db.query(func.max(models.OrdenCompra.numero)).filter(
        models.OrdenCompra.tenant_id == tenant_id
    ).scalar()
    return (maximo or 0) + 1


def validar_cabecera(db: Session, tenant_id: int, proveedor_id: int, local_id: int) -> None:
    if not db.query(models.Proveedor.id).filter(
        models.Proveedor.id == proveedor_id, models.Proveedor.tenant_id == tenant_id
    ).first():
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    if not db.query(models.Local.id).filter(
        models.Local.id == local_id, models.Local.tenant_id == tenant_id
    ).first():
        raise HTTPException(status_code=404, detail="Local no encontrado o no pertenece a tu organización")


def productos_del_tenant(db: Session, tenant_id: int, ids: Iterable[int]) -> Dict[int, models.Producto]:
    ids = set(ids)
    productos = db.query(models.Producto).options(joinedload(models.Producto.tipo_producto)).filter(
        models.Producto.id.in_(ids), models.Producto.tenant_id == tenant_id
    ).all() if ids else []
    por_id = {p.id: p for p in productos}
    faltan = ids - set(por_id)
    if faltan:
        raise HTTPException(status_code=404, detail=f"Producto no encontrado: {sorted(faltan)}")
    return por_id


def validar_lineas_oc(db: Session, tenant_id: int, detalles) -> Dict[int, models.Producto]:
    vistos, repetidos = set(), []
    for d in detalles:
        if d.producto_id in vistos:
            repetidos.append(d.producto_id)
        vistos.add(d.producto_id)
    productos = productos_del_tenant(db, tenant_id, vistos)
    if repetidos:
        nombres = ", ".join(productos[i].nombre for i in dict.fromkeys(repetidos))
        raise HTTPException(status_code=400, detail=f"Producto repetido en la orden: {nombres}")
    return productos


# ---------------------------------------------------------------------------
# Lo recibido por línea (recepciones confirmadas)
# ---------------------------------------------------------------------------

@dataclass
class Recibido:
    recibido: float = 0.0
    rechazado: float = 0.0
    motivos_rechazo: List[str] = field(default_factory=list)

    @property
    def aceptado(self) -> float:
        return self.recibido - self.rechazado


def recibido_por_linea(oc: models.OrdenCompra) -> Dict[int, Recibido]:
    """{detalle_oc_id: Recibido} sumando solo recepciones CONFIRMADAS."""
    acumulado: Dict[int, Recibido] = defaultdict(Recibido)
    for rec in oc.recepciones:
        if rec.estado != ERC.CONFIRMADA:
            continue
        for d in rec.detalles:
            if d.detalle_oc_id is None:
                continue
            r = acumulado[d.detalle_oc_id]
            r.recibido += float(d.cantidad_recibida)
            r.rechazado += float(d.cantidad_rechazada or 0)
            if d.motivo_rechazo:
                r.motivos_rechazo.append(d.motivo_rechazo)
    return acumulado


def saldo_por_linea(oc: models.OrdenCompra) -> Dict[int, float]:
    """{detalle_oc_id: cantidad pendiente (≥ 0)}."""
    rec = recibido_por_linea(oc)
    return {d.id: max(float(d.cantidad) - rec[d.id].aceptado, 0.0) for d in oc.detalles}


def tiene_diferencias(oc: models.OrdenCompra) -> bool:
    confirmadas = [r for r in oc.recepciones if r.estado == ERC.CONFIRMADA]
    if not confirmadas:
        return False
    if any(d.detalle_oc_id is None or float(d.cantidad_rechazada or 0) > 0
           for r in confirmadas for d in r.detalles):
        return True
    rec = recibido_por_linea(oc)
    return any(abs(rec[d.id].aceptado - float(d.cantidad)) > _TOL for d in oc.detalles)


def estado_por_recepcion(oc: models.OrdenCompra) -> str:
    rec = recibido_por_linea(oc)
    completa = all(rec[d.id].aceptado + _TOL >= float(d.cantidad) for d in oc.detalles)
    return EOC.RECIBIDA if completa else EOC.RECIBIDA_PARCIAL


# ---------------------------------------------------------------------------
# Recepción a ciegas
# ---------------------------------------------------------------------------

def productos_a_revisar(oc: models.OrdenCompra, recepcion: models.RecepcionOC) -> List[int]:
    """Productos de la OC cuya cantidad recibida no coincide con el saldo pendiente.

    Se compara lo que LLEGÓ (recibido, incluye lo rechazado) contra lo que faltaba recibir.
    Un producto de la OC que no se contó cuenta como 0.
    """
    saldo = saldo_por_linea(oc)
    contado = {d.detalle_oc_id: float(d.cantidad_recibida) for d in recepcion.detalles if d.detalle_oc_id}
    return [
        d.producto_id for d in oc.detalles
        if saldo[d.id] > _TOL or d.id in contado  # líneas ya completas y no contadas no se revisan
        if abs(contado.get(d.id, 0.0) - saldo[d.id]) > _TOL
    ]


def validar_linea_conteo(nombre: str, recibida: float, rechazada: float, motivo_rechazo: Optional[str]) -> None:
    if rechazada - recibida > _TOL:
        raise HTTPException(status_code=400, detail=f"{nombre}: lo rechazado no puede ser mayor que lo recibido")
    if rechazada > _TOL and not (motivo_rechazo or "").strip():
        raise HTTPException(status_code=400, detail=f"{nombre}: indica el motivo del rechazo")


def _nc_pendiente_por_rechazo(db: Session, oc, recepcion, compra, lineas_oc, user) -> None:
    """Si se rechazaron unidades de líneas de la OC, deja una NC PENDIENTE en la compra por el
    valor rechazado con IVA (add-devolucion-nota-credito-proveedor, D4). Los productos fuera de
    la OC no tienen precio pactado y no generan NC."""
    rechazadas = [d for d in recepcion.detalles
                  if d.detalle_oc_id and float(d.cantidad_rechazada or 0) > _TOL]
    if not rechazadas:
        return
    neto = sum((Decimal(str(d.cantidad_rechazada)) * Decimal(str(lineas_oc[d.detalle_oc_id].precio_unitario))
                for d in rechazadas), Decimal("0"))
    motivos = []
    for d in rechazadas:
        nombre = d.producto.nombre if d.producto else f"Producto #{d.producto_id}"
        motivos.append(f"{nombre}: {float(d.cantidad_rechazada):g} rechazado(s)"
                       + (f" — {d.motivo_rechazo}" if d.motivo_rechazo else ""))
    db.add(models.NotaCreditoProveedor(
        tenant_id=oc.tenant_id,
        compra_id=compra.id,
        proveedor_id=oc.proveedor_id,
        recepcion_oc_id=recepcion.id,
        origen=models.OrigenNCProveedor.RECHAZO_RECEPCION,
        estado=models.EstadoNCProveedor.PENDIENTE,
        monto_esperado=con_iva(neto),
        motivo=f"Rechazo en la recepción de {oc.codigo}. " + "; ".join(motivos),
        creado_por_id=getattr(user, "id", None),
    ))


def confirmar_recepcion(db: Session, oc: models.OrdenCompra, recepcion: models.RecepcionOC, user) -> Optional[models.Compra]:
    """Crea la compra RECIBIDA con lo aceptado, ingresa el stock y actualiza la OC. Sin commit."""
    lineas_oc = {d.id: d for d in oc.detalles}
    compra = None
    aceptadas = [d for d in recepcion.detalles if d.cantidad_aceptada > _TOL]
    if aceptadas:
        compra = models.Compra(
            proveedor_id=oc.proveedor_id,
            local_id=oc.local_id,
            tipo_documento_id=recepcion.tipo_documento_id,
            numero_documento=recepcion.numero_documento,
            fecha_compra=ahora(),
            notas=f"Recepción de {oc.codigo}" + (f" — {recepcion.notas}" if recepcion.notas else ""),
            estado="PENDIENTE",
            orden_compra_id=oc.id,
        )
        total = Decimal("0")
        for d in aceptadas:
            if d.detalle_oc_id:
                precio = Decimal(str(lineas_oc[d.detalle_oc_id].precio_unitario))
            else:
                precio = Decimal(str(d.producto.precio_compra or 0))
            cantidad = Decimal(str(d.cantidad_aceptada))
            compra.detalles.append(models.DetalleCompra(
                producto_id=d.producto_id, cantidad=cantidad, precio_unitario=precio,
            ))
            total += cantidad * precio
        compra.monto_total = total
        db.add(compra)
        db.flush()

        codigo_doc = db.query(models.TipoDocumento.codigo).filter(
            models.TipoDocumento.id == recepcion.tipo_documento_id).scalar()
        if cxp.genera_deuda(codigo_doc):
            # Provisorio hasta que el admin registre la factura real (conciliación)
            compra.total_documento = total_esperado(compra)
        cxp.aplicar_defectos(compra, codigo_doc, oc.proveedor.plazo_pago_dias if oc.proveedor else None)
        ingresar_compra(db, compra, user=user)
        _nc_pendiente_por_rechazo(db, oc, recepcion, compra, lineas_oc, user)

    recepcion.estado = ERC.CONFIRMADA
    recepcion.confirmada_at = ahora()
    recepcion.compra_id = compra.id if compra else None
    db.flush()
    db.refresh(oc)
    oc.estado = estado_por_recepcion(oc)
    return compra


# ---------------------------------------------------------------------------
# Conciliación de la factura
# ---------------------------------------------------------------------------

PENDIENTE_FACTURA = "PENDIENTE_FACTURA"
CON_DIFERENCIA = "CON_DIFERENCIA"
CONCILIADA = "CONCILIADA"


def con_iva(neto) -> Decimal:
    """Neto × 1,19 redondeado a pesos (mitad al par), igual en la conciliación y en las NC."""
    return (Decimal(str(neto or 0)) * IVA).quantize(Decimal("1"))


def neto_devolucion(devolucion) -> Decimal:
    return sum((Decimal(str(d.cantidad)) * Decimal(str(d.precio_unitario)) for d in devolucion.detalles),
               Decimal("0"))


def total_esperado(compra) -> Decimal:
    """Valor de lo aceptado a precio de la OC, con IVA (los precios de compra son netos),
    menos lo devuelto al proveedor después de recibir. Cada devolución se descuenta con el
    mismo redondeo que su NC esperada, para que factura − NC cuadre al peso."""
    devuelto = sum((con_iva(neto_devolucion(dv)) for dv in (getattr(compra, "devoluciones_proveedor", None) or [])
                    if dv.estado == "REGISTRADA"), Decimal("0"))
    return con_iva(compra.monto_total) - devuelto


def diferencia_oc(compra) -> Optional[float]:
    """Total de la factura − NC registradas − esperado según la OC (add-devolucion-nota-credito-proveedor)."""
    if not compra.orden_compra_id or compra.factura_registrada_at is None or compra.total_documento is None:
        return None
    return float(Decimal(str(compra.total_documento)) - cxp.total_nc_registradas(compra) - total_esperado(compra))


def nota_conciliacion_automatica(compra) -> str:
    numeros = [nc.numero_documento for nc in (getattr(compra, "notas_credito_proveedor", None) or [])
               if nc.estado == models.EstadoNCProveedor.REGISTRADA and nc.numero_documento]
    if numeros:
        return "Cuadra con la OC y NC n.º " + ", ".join(numeros)
    return "Cuadra con la orden de compra"


def reconciliar_por_nc(compra, user) -> None:
    """Tras registrar o anular una NC, o registrar o anular una devolución: concilia sola si la diferencia queda en 0 y la compra no
    estaba conciliada; deshace solo una conciliación automática si deja de cuadrar. Una
    conciliación hecha a mano (con observación del admin) no se toca. Sin commit."""
    dif = diferencia_oc(compra)
    if dif is None:
        return
    automatica = (compra.conciliacion_nota or "").startswith("Cuadra con la")
    if dif == 0 and not compra.conciliada:
        compra.conciliada = True
        compra.conciliacion_nota = nota_conciliacion_automatica(compra)
        compra.conciliada_por_id = getattr(user, "id", None)
        compra.conciliada_at = ahora()
    elif dif == 0 and compra.conciliada and automatica:
        compra.conciliacion_nota = nota_conciliacion_automatica(compra)
    elif dif != 0 and compra.conciliada and automatica:
        compra.conciliada = False
        compra.conciliacion_nota = None
        compra.conciliada_por_id = None
        compra.conciliada_at = None


def estado_conciliacion(compra) -> Optional[str]:
    if not compra.orden_compra_id:
        return None
    if compra.conciliada:
        return CONCILIADA
    if compra.factura_registrada_at is None:
        return PENDIENTE_FACTURA
    return CON_DIFERENCIA
