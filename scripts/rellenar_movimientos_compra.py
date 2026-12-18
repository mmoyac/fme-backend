"""Crea el movimiento de inventario COMPRA de las compras recibidas antes de que el ingreso a
stock lo registrara (add-devolucion-nota-credito-proveedor, D8).

Idempotente: solo toma compras RECIBIDA sin ningún movimiento COMPRA con su id. Usa la
cantidad actual del detalle × factor de conversión y la fecha de la compra. NO toca el stock.

Ejecutar (por defecto solo muestra lo que haría):
  docker exec -w /app -e PYTHONPATH=/app fme-backend python scripts/rellenar_movimientos_compra.py
  docker exec -w /app -e PYTHONPATH=/app fme-backend python scripts/rellenar_movimientos_compra.py --aplicar
"""
import sys

from sqlalchemy.orm import selectinload, joinedload

from database.database import SessionLocal
from database import models

APLICAR = "--aplicar" in sys.argv


def main() -> None:
    db = SessionLocal()
    try:
        con_movimiento = {r for (r,) in db.query(models.MovimientoInventario.referencia_id).filter(
            models.MovimientoInventario.tipo_movimiento == "COMPRA",
            models.MovimientoInventario.referencia_id.isnot(None),
        ).distinct()}
        compras = db.query(models.Compra).options(
            selectinload(models.Compra.detalles).joinedload(models.DetalleCompra.producto),
        ).filter(models.Compra.estado == "RECIBIDA").order_by(models.Compra.id).all()
        pendientes = [c for c in compras if c.id not in con_movimiento]

        creados = 0
        for c in pendientes:
            for det in c.detalles:
                p = det.producto
                factor = float(p.factor_conversion_compra) if (p and p.factor_conversion_compra) else 1.0
                cantidad = float(det.cantidad) * factor
                if cantidad <= 0:
                    continue
                notas = f"Compra #{c.id}"
                if c.numero_documento:
                    notas += f" · doc {c.numero_documento}"
                if factor != 1:
                    notas += f" · {float(det.cantidad):g} × {factor:g}"
                notas += " · (relleno histórico)"
                print(f"  compra #{c.id} {c.fecha_compra:%Y-%m-%d} local {c.local_id} "
                      f"producto {det.producto_id} +{cantidad:g}")
                if APLICAR:
                    db.add(models.MovimientoInventario(
                        producto_id=det.producto_id, local_origen_id=None, local_destino_id=c.local_id,
                        cantidad=cantidad, tipo_movimiento="COMPRA", referencia_id=c.id,
                        notas=notas[:500], usuario="sistema", fecha_movimiento=c.fecha_compra,
                    ))
                creados += 1

        print(f"\nCompras recibidas: {len(compras)} · sin movimiento COMPRA: {len(pendientes)} · "
              f"movimientos {'creados' if APLICAR else 'a crear'}: {creados}")
        if APLICAR:
            db.commit()
        else:
            print("(simulación: ejecuta con --aplicar para guardar)")
    finally:
        db.close()


if __name__ == "__main__":
    main()
