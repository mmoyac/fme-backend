"""Devolución a proveedor de mercadería de una compra ya recibida
(add-devolucion-nota-credito-proveedor, D5).

La compra no se modifica (sigue coincidiendo con la factura). La mercadería sale del stock del
local con un movimiento DEVOLUCION_PROVEEDOR y, si el documento genera deuda, queda una NC
PENDIENTE. El costo promedio no cambia (igual que cualquier salida). Sin commit.
"""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from database import models
from database.models import EstadoDevolucionProveedor as EDV, EstadoNCProveedor as ENC
from services import notas_credito_proveedor as nc_svc
from services import ordenes_compra as oc_svc

TIPO_MOVIMIENTO = "DEVOLUCION_PROVEEDOR"
TIPO_MOVIMIENTO_ANULACION = "ANULACION_DEVOLUCION_PROVEEDOR"
_TOL = Decimal("0.0005")


def _usuario(user) -> str:
    return (getattr(user, "email", None) or getattr(user, "username", None) or "admin") if user else "admin"


def _fmt(cantidad) -> str:
    return f"{float(cantidad):g}".replace(".", ",")


def devuelto_por_producto(compra: models.Compra) -> Dict[int, Decimal]:
    """Cantidad devuelta acumulada (unidad de compra) por producto, sin las anuladas."""
    total: Dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    for dv in compra.devoluciones_proveedor or []:
        if dv.estado != EDV.REGISTRADA:
            continue
        for d in dv.detalles:
            total[d.producto_id] += Decimal(str(d.cantidad))
    return dict(total)


def _inventario_bloqueado(db: Session, producto_id: int, local_id: int) -> models.Inventario:
    inv = db.query(models.Inventario).filter(
        models.Inventario.producto_id == producto_id,
        models.Inventario.local_id == local_id,
    ).with_for_update().first()
    if not inv:
        inv = models.Inventario(producto_id=producto_id, local_id=local_id, cantidad_stock=0)
        db.add(inv)
        db.flush()
    return inv


def registrar(db: Session, compra: models.Compra, lineas: List[Tuple[int, float]], motivo: str, user) -> models.DevolucionProveedor:
    """`lineas`: (producto_id, cantidad en unidad de compra)."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="Indica el motivo de la devolución.")
    if compra.estado != "RECIBIDA":
        raise HTTPException(status_code=400, detail="Solo se puede devolver mercadería de una compra recibida.")
    if compra.caja_chica_id is not None:
        raise HTTPException(status_code=400,
                            detail="Las compras pagadas con caja chica no se devuelven: corrígelas.")
    if not lineas:
        raise HTTPException(status_code=400, detail="Indica al menos un producto a devolver.")

    por_producto = {d.producto_id: d for d in compra.detalles}
    ya_devuelto = devuelto_por_producto(compra)
    vistos = set()
    dv = models.DevolucionProveedor(
        tenant_id=compra.local.tenant_id, compra_id=compra.id, local_id=compra.local_id,
        motivo=motivo, creado_por_id=getattr(user, "id", None),
    )
    for producto_id, cantidad in lineas:
        cantidad = Decimal(str(cantidad))
        det = por_producto.get(producto_id)
        if det is None:
            raise HTTPException(status_code=400, detail="Solo se pueden devolver productos que están en la compra.")
        if producto_id in vistos:
            raise HTTPException(status_code=400, detail="Hay un producto repetido en la devolución.")
        vistos.add(producto_id)
        nombre = det.producto.nombre if det.producto else f"Producto #{producto_id}"
        if cantidad <= 0:
            raise HTTPException(status_code=400, detail=f"{nombre}: la cantidad debe ser mayor que 0.")
        maximo = Decimal(str(det.cantidad)) - ya_devuelto.get(producto_id, Decimal("0"))
        if cantidad - maximo > _TOL:
            raise HTTPException(status_code=400,
                                detail=f"{nombre}: se pueden devolver como máximo {_fmt(max(maximo, Decimal('0')))}.")
        producto = det.producto
        factor = Decimal(str(producto.factor_conversion_compra)) if (producto and producto.factor_conversion_compra) else Decimal("1")
        cant_inv = cantidad * factor
        inv = _inventario_bloqueado(db, producto_id, compra.local_id)
        stock = Decimal(str(inv.cantidad_stock or 0))
        if cant_inv - stock > _TOL:
            unidad = producto.unidad_medida.simbolo if (producto and producto.unidad_medida) else "u."
            raise HTTPException(status_code=400,
                                detail=f"{nombre}: el local tiene {_fmt(stock)} {unidad} y se intentan devolver {_fmt(cant_inv)} {unidad}.")
        inv.cantidad_stock = stock - cant_inv
        precio = Decimal(str(det.precio_unitario))
        dv.detalles.append(models.DetalleDevolucionProveedor(
            producto_id=producto_id, detalle_compra_id=det.id, cantidad=cantidad,
            precio_unitario=precio, cantidad_inventario=cant_inv,
        ))

    compra.devoluciones_proveedor.append(dv)
    db.flush()
    doc = f" · doc {compra.numero_documento}" if compra.numero_documento else ""
    for d in dv.detalles:
        conversion = f" · {_fmt(d.cantidad)} × {_fmt(d.cantidad_inventario / d.cantidad)}" if d.cantidad_inventario != d.cantidad else ""
        db.add(models.MovimientoInventario(
            producto_id=d.producto_id, local_origen_id=compra.local_id, local_destino_id=None,
            cantidad=d.cantidad_inventario, tipo_movimiento=TIPO_MOVIMIENTO, referencia_id=dv.id,
            notas=f"Devolución #{dv.id} de compra #{compra.id}{doc}{conversion} · {motivo}"[:500],
            usuario=_usuario(user), usuario_id=getattr(user, "id", None),
        ))
    nc_svc.crear_pendiente_por_devolucion(compra, dv, oc_svc.neto_devolucion(dv), user)
    db.flush()
    # Lo devuelto baja el esperado: si estaba conciliada sola, vuelve a "con diferencia" hasta la NC
    oc_svc.reconciliar_por_nc(compra, user)
    return dv


def anular(db: Session, dv: models.DevolucionProveedor, motivo: str, user) -> None:
    """Devuelve la mercadería al stock y descarta la NC pendiente asociada."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="Indica el motivo de la anulación.")
    if dv.estado != EDV.REGISTRADA:
        raise HTTPException(status_code=400, detail="La devolución ya está anulada.")
    nc = dv.nota_credito
    if nc is not None and nc.estado == ENC.REGISTRADA:
        raise HTTPException(status_code=400,
                            detail="La nota de crédito de esta devolución ya está registrada: anúlala primero.")
    for d in dv.detalles:
        inv = _inventario_bloqueado(db, d.producto_id, dv.local_id)
        inv.cantidad_stock = Decimal(str(inv.cantidad_stock or 0)) + Decimal(str(d.cantidad_inventario))
        db.add(models.MovimientoInventario(
            producto_id=d.producto_id, local_origen_id=None, local_destino_id=dv.local_id,
            cantidad=d.cantidad_inventario, tipo_movimiento=TIPO_MOVIMIENTO_ANULACION, referencia_id=dv.id,
            notas=f"Anulación de la devolución #{dv.id} de compra #{dv.compra_id} · {motivo}"[:500],
            usuario=_usuario(user), usuario_id=getattr(user, "id", None),
        ))
    dv.estado = EDV.ANULADA
    dv.motivo_anulacion = motivo
    dv.anulada_por_id = getattr(user, "id", None)
    dv.anulada_at = datetime.now(timezone.utc)
    if nc is not None and nc.estado == ENC.PENDIENTE:
        nc_svc.descartar(db, nc, f"Devolución anulada: {motivo}", user)
    db.flush()
    oc_svc.reconciliar_por_nc(dv.compra, user)
