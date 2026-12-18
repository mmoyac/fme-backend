"""Prueba de punta a punta de devolución a proveedor y notas de crédito de proveedor
(add-devolucion-nota-credito-proveedor) contra la BD local.

Corre en una transacción que se DESHACE al final (no deja datos). Usa usuarios y productos
de la BD local de Masas Estación (tenant 1): ajustar las constantes si cambian.
Ejecutar: docker exec -w /app -e PYTHONPATH=/app fme-backend python scripts/verificar_devolucion_nota_credito.py
"""
from fastapi import HTTPException

from database.database import SessionLocal
from database import models
from routers import ordenes_compra as r, compras as rc
from schemas import ordenes_compra as s
from schemas import compras as cs
from utils.permisos import verificar_rol, ROLES_ADMIN

db = SessionLocal()
db.commit = db.flush  # nada se persiste
admin = db.query(models.User).filter_by(email="admin@fme.cl").one()
vend_tiltil = db.query(models.User).filter_by(email="vtiltil@fme.cl").one()  # local 2
TILTIL = 2
HARINA, QUESO = 1559, 2219  # harina: saco de 25 kg (factor 25); queso: por kg (factor 1)
FAC = 1


def stock(pid, local=TILTIL):
    i = db.query(models.Inventario).filter_by(producto_id=pid, local_id=local).first()
    return float(i.cantidad_stock) if i else 0.0


def movimientos(tipo, ref):
    return db.query(models.MovimientoInventario).filter_by(tipo_movimiento=tipo, referencia_id=ref).all()


def esperar_error(fn, codigo, texto=""):
    try:
        fn()
    except HTTPException as e:
        assert e.status_code == codigo, (e.status_code, e.detail)
        assert texto in str(e.detail), e.detail
        print(f"  ok {codigo}: {e.detail}")
        db.rollback() if False else None
        return
    raise AssertionError("se esperaba error")


def ncs(compra, estado=None):
    return [n for n in compra.notas_credito_proveedor if estado is None or n.estado == estado]


print("== Caso 2: rechazo en la recepción ==")
print("1. OC queso 40 kg a $5.590 y harina 4 sacos a $150.000, para TilTil; emitir")
oc = r.crear_orden_compra(s.OrdenCompraCreate(proveedor_id=1, local_id=TILTIL, detalles=[
    s.DetalleOCCreate(producto_id=QUESO, cantidad=40, precio_unitario=5590),
    s.DetalleOCCreate(producto_id=HARINA, cantidad=4, precio_unitario=150000),
]), db=db, current_user=admin)
oc = r.emitir_orden_compra(oc.id, db=db, current_user=admin)

print("2. Recepción con factura: llegan 40 kg de queso, se rechazan 5 'mal estado'; harina completa")
st_q, st_h = stock(QUESO), stock(HARINA)
res = r.registrar_conteo(oc.id, s.ConteoCreate(tipo_documento_id=FAC, numero_documento="F-9001", lineas=[
    s.LineaConteo(producto_id=QUESO, cantidad_recibida=40, cantidad_rechazada=5, motivo_rechazo="mal estado"),
    s.LineaConteo(producto_id=HARINA, cantidad_recibida=4),
]), db=db, current_user=vend_tiltil)
if res.estado == "EN_REVISION":
    res = r.confirmar_recepcion(res.recepcion_id, s.ConfirmarRecepcion(), db=db, current_user=vend_tiltil)
print("  ", res.estado, res.mensaje)
rec = db.get(models.RecepcionOC, res.recepcion_id)
compra = rc._compra_del_tenant(db, rec.compra_id, admin.tenant_id)
assert abs(stock(QUESO) - st_q - 35) < 1e-6 and abs(stock(HARINA) - st_h - 100) < 1e-6
movs = {m.producto_id: float(m.cantidad) for m in movimientos("COMPRA", compra.id)}
assert movs == {QUESO: 35.0, HARINA: 100.0}, movs
print("   stock queso +35, harina +100 kg; movimientos COMPRA:", movs)
pend = ncs(compra, "PENDIENTE")
assert len(pend) == 1 and float(pend[0].monto_esperado) == 33260 and pend[0].origen == "RECHAZO_RECEPCION", pend
assert "mal estado" in pend[0].motivo
print("   NC pendiente:", float(pend[0].monto_esperado), "|", pend[0].motivo)

print("3. Admin registra la factura por 40 kg + 4 sacos: queda con diferencia (falta la NC)")
neto_factura = 40 * 5590 + 4 * 150000
total_factura = round(neto_factura * 1.19)
compra = rc.registrar_factura_compra(compra.id, s.RegistrarFactura(numero_documento="F-9001", total_documento=total_factura),
                                     db=db, current_user=admin)
print("   factura", total_factura, "diferencia", compra.diferencia_oc, compra.estado_conciliacion)
assert compra.estado_conciliacion == "CON_DIFERENCIA" and abs(compra.diferencia_oc - 33260) <= 1
assert compra.nc_pendientes == 1 and compra.monto_nc_pendiente == 33260

print("4. Cuentas por pagar: filtro 'con NC pendiente'")
pp = rc.get_compras_por_pagar(con_nc_pendiente=True, db=db, current_user=admin)
fila = next(i for i in pp.items if i.id == compra.id)
assert fila.total_documento == total_factura and fila.deuda == total_factura and fila.nc_pendientes == 1
assert all(i.nc_pendientes for i in pp.items)
print("   fila:", fila.total_documento, fila.total_nc, fila.deuda, fila.monto_nc_pendiente)

print("5. Validaciones de NC")
esperar_error(lambda: verificar_rol(vend_tiltil, ROLES_ADMIN), 403)
esperar_error(lambda: rc.registrar_nota_credito_pendiente(pend[0].id, cs.NotaCreditoProveedorRegistrar(
    numero_documento="881", monto_total=total_factura + 1), db=db, current_user=admin), 400, "superarían")
esperar_error(lambda: rc.descartar_nota_credito(999999, cs.MotivoNC(motivo="x"), db=db, current_user=admin), 404)

print("6. Llega la NC real n.º 881 por $33.260: deuda neta y conciliación automática")
compra = rc.registrar_nota_credito_pendiente(pend[0].id, cs.NotaCreditoProveedorRegistrar(
    numero_documento="881", monto_total=33260), db=db, current_user=admin)
print("   factura", compra.total_factura, "NC", compra.total_nc, "saldo", compra.saldo, "|",
      compra.estado_conciliacion, "|", compra.conciliacion_nota)
assert compra.total_documento == total_factura and compra.total_nc == 33260
assert compra.saldo == total_factura - 33260 and compra.estado_conciliacion == "CONCILIADA"
assert compra.conciliacion_nota == "Cuadra con la OC y NC n.º 881"
esperar_error(lambda: rc.crear_nota_credito_proveedor(compra.id, cs.NotaCreditoProveedorCreate(
    numero_documento="881", monto_total=1000), db=db, current_user=admin), 400, "ya tiene registrada")
esperar_error(lambda: rc.actualizar_cuenta_por_pagar(compra.id, cs.CuentaPorPagarUpdate(total_documento=30000),
                                                      db=db, current_user=admin), 400, "notas de crédito")

print("== Caso 1: devolución después de recibir ==")
print("7. Validaciones de devolución")
esperar_error(lambda: rc.crear_devolucion_proveedor(compra.id, cs.DevolucionProveedorCreate(
    motivo="x", lineas=[cs.LineaDevolucionCreate(producto_id=1501, cantidad=1)]), db=db, current_user=admin), 400, "están en la compra")
esperar_error(lambda: rc.crear_devolucion_proveedor(compra.id, cs.DevolucionProveedorCreate(
    motivo="x", lineas=[cs.LineaDevolucionCreate(producto_id=QUESO, cantidad=36)]), db=db, current_user=admin), 400, "como máximo 35")
inv = db.query(models.Inventario).filter_by(producto_id=QUESO, local_id=TILTIL).one()
real = inv.cantidad_stock
inv.cantidad_stock = 2
db.flush()
esperar_error(lambda: rc.crear_devolucion_proveedor(compra.id, cs.DevolucionProveedorCreate(
    motivo="x", lineas=[cs.LineaDevolucionCreate(producto_id=QUESO, cantidad=5)]), db=db, current_user=admin), 400, "el local tiene 2")
inv.cantidad_stock = real
db.flush()
caja = db.query(models.Compra).filter(models.Compra.caja_chica_id.isnot(None)).first()
if caja:
    esperar_error(lambda: rc.crear_devolucion_proveedor(caja.id, cs.DevolucionProveedorCreate(
        motivo="x", lineas=[cs.LineaDevolucionCreate(producto_id=caja.detalles[0].producto_id, cantidad=1)]),
        db=db, current_user=admin), 400, "caja chica")

print("8. Devolver 5 kg de queso y 1 saco de harina por 'mal estado'")
st_q, st_h = stock(QUESO), stock(HARINA)
compra = rc.crear_devolucion_proveedor(compra.id, cs.DevolucionProveedorCreate(motivo="mal estado", lineas=[
    cs.LineaDevolucionCreate(producto_id=QUESO, cantidad=5),
    cs.LineaDevolucionCreate(producto_id=HARINA, cantidad=1),
]), db=db, current_user=admin)
dv = compra.devoluciones_proveedor[-1]
assert abs(st_q - stock(QUESO) - 5) < 1e-6 and abs(st_h - stock(HARINA) - 25) < 1e-6
movs = {m.producto_id: float(m.cantidad) for m in movimientos("DEVOLUCION_PROVEEDOR", dv.id)}
assert movs == {QUESO: 5.0, HARINA: 25.0}, movs
det = {d.producto_id: (d.cantidad, d.cantidad_devuelta) for d in compra.detalles}
assert det == {QUESO: (35, 5.0), HARINA: (4, 1.0)}, det  # la compra no cambia
nc_dv = [n for n in ncs(compra, "PENDIENTE") if n.devolucion_id == dv.id]
esperado = round((5 * 5590 + 150000) * 1.19)
assert len(nc_dv) == 1 and abs(float(nc_dv[0].monto_esperado) - esperado) <= 1, nc_dv
print("   stock −5 kg queso, −25 kg harina; NC pendiente", float(nc_dv[0].monto_esperado),
      "; compra sigue 35 kg / 4 sacos")
print("  ", [m.notas for m in movimientos("DEVOLUCION_PROVEEDOR", dv.id)])

print("9. Anular la devolución: stock de vuelta y NC descartada")
compra = rc.anular_devolucion_proveedor(dv.id, cs.MotivoNC(motivo="compra equivocada"), db=db, current_user=admin)
assert abs(stock(QUESO) - st_q) < 1e-6 and abs(stock(HARINA) - st_h) < 1e-6
assert db.get(models.NotaCreditoProveedor, nc_dv[0].id).estado == "DESCARTADA"
assert all(d.cantidad_devuelta == 0 for d in compra.detalles)
assert len(movimientos("ANULACION_DEVOLUCION_PROVEEDOR", dv.id)) == 2
esperar_error(lambda: rc.anular_devolucion_proveedor(dv.id, cs.MotivoNC(motivo="otra vez"), db=db, current_user=admin), 400, "ya está anulada")

print("10. Devolución con NC registrada no se anula; anular la NC primero")
compra = rc.crear_devolucion_proveedor(compra.id, cs.DevolucionProveedorCreate(motivo="vencido", lineas=[
    cs.LineaDevolucionCreate(producto_id=QUESO, cantidad=2)]), db=db, current_user=admin)
dv2 = compra.devoluciones_proveedor[-1]
nc2 = dv2.nota_credito
compra = rc.registrar_nota_credito_pendiente(nc2.id, cs.NotaCreditoProveedorRegistrar(
    numero_documento="882", monto_total=float(nc2.monto_esperado)), db=db, current_user=admin)
print("   NC 882 registrada; deuda", compra.saldo, "| conciliación:", compra.estado_conciliacion, compra.diferencia_oc)
esperar_error(lambda: rc.anular_devolucion_proveedor(dv2.id, cs.MotivoNC(motivo="x"), db=db, current_user=admin), 400, "anúlala primero")
compra = rc.descartar_nota_credito(nc2.id, cs.MotivoNC(motivo="NC mal digitada"), db=db, current_user=admin)
compra = rc.anular_devolucion_proveedor(dv2.id, cs.MotivoNC(motivo="error"), db=db, current_user=admin)
assert compra.estado_conciliacion == "CONCILIADA" and compra.total_nc == 33260
print("   OK: NC anulada y devolución anulada; conciliación vuelve a cuadrar con la NC 881")

print("11. Una compra con devoluciones no se elimina")
esperar_error(lambda: rc.delete_compra(compra.id, force=True, db=db, current_user=admin), 400, "devoluciones")

db.rollback()
db.close()
print("\nTODO OK (transacción deshecha)")
