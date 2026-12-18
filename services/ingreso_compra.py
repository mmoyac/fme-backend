"""Ingreso a stock de una compra (add-ordenes-de-compra, D4).

Única implementación de "la compra entra al inventario": la usan `POST /compras/{id}/recibir`
(compras PENDIENTE heredadas) y la confirmación de la recepción de una orden de compra.
No hace commit: lo decide quien llama, para que todo quede en una sola transacción.
"""
from sqlalchemy.orm import Session

from database import models
from services.costo_promedio import registrar_entrada_costo


def _nombre_usuario(user) -> str:
    return (getattr(user, "email", None) or getattr(user, "username", None) or "admin") if user else "admin"


def ingresar_compra(db: Session, compra: models.Compra, actualizar_precio_compra: bool = True, user=None) -> None:
    """Suma al inventario del local cada detalle (con factor de conversión), registra el costo
    promedio, deja un movimiento de inventario COMPRA por producto (historial/kardex),
    actualiza `precio_compra` y deja la compra RECIBIDA.

    `actualizar_precio_compra=False` lo usa la compra con boleta de caja chica
    (add-compras-boleta-caja-chica, D4): `precio_compra` es el precio neto de referencia del
    proveedor habitual y una compra de urgencia con IVA no debe pisarlo."""
    for det in compra.detalles:
        inventario = db.query(models.Inventario).filter(
            models.Inventario.producto_id == det.producto_id,
            models.Inventario.local_id == compra.local_id
        ).first()
        if not inventario:
            inventario = models.Inventario(
                producto_id=det.producto_id,
                local_id=compra.local_id,
                cantidad_stock=0
            )
            db.add(inventario)

        # Si el producto se compra en otra unidad: 2 sacos de 25 kg → 50 kg al inventario
        producto = db.query(models.Producto).filter(models.Producto.id == det.producto_id).first()
        factor = float(producto.factor_conversion_compra) if (producto and producto.factor_conversion_compra) else 1.0
        cantidad_en_unidad_inventario = float(det.cantidad) * factor

        # Costo promedio ponderado: se calcula ANTES de sumar al stock (add-valorizacion-inventario)
        if producto:
            registrar_entrada_costo(
                db, producto.id, cantidad_en_unidad_inventario, float(det.precio_unitario) / factor
            )

        inventario.cantidad_stock = float(inventario.cantidad_stock or 0) + cantidad_en_unidad_inventario

        # Historial: entrada al local por compra (referencia_id = id de la compra)
        if cantidad_en_unidad_inventario > 0:
            notas = f"Compra #{compra.id}"
            if compra.numero_documento:
                notas += f" · doc {compra.numero_documento}"
            if factor != 1:
                notas += f" · {float(det.cantidad):g} × {factor:g}"
            if compra.notas:
                notas += f" · {compra.notas}"
            db.add(models.MovimientoInventario(
                producto_id=det.producto_id,
                local_origen_id=None,
                local_destino_id=compra.local_id,
                cantidad=cantidad_en_unidad_inventario,
                tipo_movimiento="COMPRA",
                referencia_id=compra.id,
                notas=notas[:500],
                usuario=_nombre_usuario(user),
                usuario_id=getattr(user, "id", None),
            ))

        # precio_compra se guarda POR UNIDAD DE COMPRA (ej: saco), igual que en el formulario de
        # productos y en el costeo de recetas (que lo divide por factor_conversion_compra).
        # El costo por unidad de inventario (ej: kg) vive en costo_promedio.
        if producto and actualizar_precio_compra:
            producto.precio_compra = float(det.precio_unitario)

    compra.estado = "RECIBIDA"
