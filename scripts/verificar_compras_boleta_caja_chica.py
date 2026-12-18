"""Prueba de punta a punta de caja chica + compra con boleta (add-compras-boleta-caja-chica)
contra la BD local.

Corre en una transacción que se DESHACE al final (no deja datos). Usa usuarios y productos
de la BD local de Masas Estación (tenant 1): ajustar las constantes si cambian.
Ejecutar: docker exec -w /app -e PYTHONPATH=/app fme-backend python scripts/verificar_compras_boleta_caja_chica.py
"""
from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import event

from database.database import SessionLocal
from database import models
from routers import cajas_chicas as rcc, compras as rc
from schemas import caja_chica as s
from schemas import compras as cs
from services import caja_chica as svc
from services.ingreso_compra import ingresar_compra
from utils.permisos import verificar_rol, ROLES_ADMIN

db = SessionLocal()
db.commit = db.flush  # nada se persiste
admin = db.query(models.User).filter_by(email="admin@fme.cl").one()
vend_tiltil = db.query(models.User).filter_by(email="vtiltil@fme.cl").one()  # local 2
TILTIL, OTRO_LOCAL = 2, 3
HARINA, QUESO, ARRIENDO = 1559, 2219, 1506
PROVEEDOR = 1
HOY = date.today()


def stock(pid, local=TILTIL):
    i = db.query(models.Inventario).filter_by(producto_id=pid, local_id=local).first()
    return float(i.cantidad_stock) if i else 0.0


def producto(pid):
    p = db.get(models.Producto, pid)
    db.refresh(p)
    return p


def esperar_error(fn, codigo, texto=""):
    try:
        fn()
    except HTTPException as e:
        assert e.status_code == codigo, (e.status_code, e.detail)
        assert texto in str(e.detail), e.detail
        print(f"  ok {codigo}: {e.detail}")
        return
    raise AssertionError("se esperaba error")


def boleta(detalles, local=TILTIL, user=vend_tiltil, numero="B-1001"):
    return rc.create_compra_boleta(cs.CompraBoletaCreate(
        proveedor_id=PROVEEDOR, local_id=local, numero_documento=numero,
        detalles=[cs.DetalleCompraBoletaCreate(producto_id=p, cantidad=c, precio_unitario=pu) for p, c, pu in detalles],
    ), db=db, current_user=user)


# Partir sin caja chica en TilTil (la BD local podría tener una de pruebas manuales)
for c in db.query(models.CajaChica).filter_by(local_id=TILTIL).all():
    db.query(models.Compra).filter_by(caja_chica_id=c.id).update({"caja_chica_id": None})
    db.delete(c)
db.flush()

print("1. Permisos: vendedor no gestiona cajas")
esperar_error(lambda: verificar_rol(vend_tiltil, ROLES_ADMIN), 403)

print("2. Sin caja chica: la boleta se rechaza")
esperar_error(lambda: boleta([(HARINA, 1, 24990)]), 400, "no tiene una caja chica activa")

print("3. Crear caja chica; segunda del mismo local → 400")
caja = rcc.crear_caja_chica(s.CajaChicaCreate(local_id=TILTIL, nombre="Caja chica TilTil", fondo_asignado=100000),
                            db=db, current_user=admin)
assert caja.saldo == 0 and caja.por_reponer == 100000
esperar_error(lambda: rcc.crear_caja_chica(s.CajaChicaCreate(local_id=TILTIL, nombre="Otra"), db=db, current_user=admin),
              400, "ya tiene una caja chica")

print("4. Cargas y ajustes")
rcc.registrar_movimiento(caja.id, s.MovimientoCajaChicaCreate(tipo="CARGA", fecha=HOY, monto=100000,
                                                               descripcion="Fondo inicial"), db=db, current_user=admin)
esperar_error(lambda: rcc.registrar_movimiento(caja.id, s.MovimientoCajaChicaCreate(
    tipo="AJUSTE", fecha=HOY, monto=-1500), db=db, current_user=admin), 400, "motivo")
esperar_error(lambda: rcc.registrar_movimiento(caja.id, s.MovimientoCajaChicaCreate(
    tipo="CARGA", fecha=HOY, monto=0, descripcion="x"), db=db, current_user=admin), 400, "mayor que cero")
doble = rcc.registrar_movimiento(caja.id, s.MovimientoCajaChicaCreate(tipo="CARGA", fecha=HOY, monto=80000,
                                                                      descripcion="Reposición"), db=db, current_user=admin)
assert svc.saldo(db, caja.id) == 180000
esperar_error(lambda: rcc.anular_movimiento(caja.id, doble.id, s.AnularMovimiento(motivo=" "), db=db, current_user=admin),
              400, "motivo")
anulado = rcc.anular_movimiento(caja.id, doble.id, s.AnularMovimiento(motivo="Digitada dos veces"), db=db, current_user=admin)
assert anulado.anulado and anulado.anulado_motivo == "Digitada dos veces"
assert svc.saldo(db, caja.id) == 100000
print("   saldo tras carga y anulación:", svc.saldo(db, caja.id))

print("5. Compra con boleta: harina (inventario, con factor) y queso, por el vendedor")
harina = producto(HARINA)
factor = float(harina.factor_conversion_compra or 1)
precio_ref, stock_h0, stock_q0 = harina.precio_compra, stock(HARINA), stock(QUESO)
compra = boleta([(HARINA, 1, 24990), (QUESO, 2, 6000)])
assert compra.estado == "RECIBIDA" and compra.precios_con_iva and compra.caja_chica_id == caja.id
assert compra.tipo_documento_codigo == "BOL" and compra.estado_pago == "NO_APLICA"
assert float(compra.monto_total) == 36990 and float(compra.total_documento) == 36990
assert abs(stock(HARINA) - (stock_h0 + factor)) < 1e-6, (stock(HARINA), stock_h0, factor)
assert abs(stock(QUESO) - (stock_q0 + 2 * float(producto(QUESO).factor_conversion_compra or 1))) < 1e-6
assert producto(HARINA).precio_compra == precio_ref, "la boleta no debe tocar precio_compra (D4)"
assert svc.saldo(db, caja.id) == 100000 - 36990
print(f"   stock harina {stock_h0} → {stock(HARINA)} (factor {factor}); precio_compra intacto {precio_ref}")

print("6. Costo promedio con IVA (producto sin stock previo en ningún local)")
p_nuevo = models.Producto(tenant_id=admin.tenant_id, nombre="Prueba boleta", sku="PRB-BOL-1",
                          tipo_producto_id=harina.tipo_producto_id, unidad_medida_id=harina.unidad_medida_id,
                          categoria_id=harina.categoria_id)
db.add(p_nuevo)
db.flush()
boleta([(p_nuevo.id, 1, 9995)], numero="B-1002")
db.refresh(p_nuevo)
assert float(p_nuevo.costo_promedio) == 9995, p_nuevo.costo_promedio
assert p_nuevo.precio_compra in (None, 0), p_nuevo.precio_compra
print("   costo promedio:", float(p_nuevo.costo_promedio))

print("7. Saldo negativo permitido")
negativa = boleta([(QUESO, 10, 6000)], numero="B-1003")
saldo = svc.saldo(db, caja.id)
assert saldo == 100000 - 36990 - 9995 - 60000 and saldo < 0
leida = rcc.caja_chica_del_local(TILTIL, db=db, current_user=vend_tiltil)
assert leida.saldo_negativo and leida.saldo == float(saldo)
print("   saldo:", saldo)

print("8. Vendedor no registra boleta en otro local")
esperar_error(lambda: boleta([(QUESO, 1, 100)], local=OTRO_LOCAL), 403)

print("9. Corrección de cantidades (admin): stock y saldo siguen")
stock_q = stock(QUESO)
corregida = rc.update_compra(negativa.id, cs.CompraCreate(
    proveedor_id=PROVEEDOR, local_id=TILTIL, tipo_documento_id=negativa.tipo_documento_id,
    detalles=[cs.DetalleCompraCreate(producto_id=QUESO, cantidad=4, precio_unitario=6000)],
), db=db, current_user=admin)
fq = float(producto(QUESO).factor_conversion_compra or 1)
assert abs(stock(QUESO) - (stock_q - 6 * fq)) < 1e-6
assert float(corregida.monto_total) == 24000 and float(corregida.total_documento) == 24000
assert svc.saldo(db, caja.id) == 100000 - 36990 - 9995 - 24000
esperar_error(lambda: rc.update_compra(negativa.id, cs.CompraCreate(
    proveedor_id=PROVEEDOR, local_id=TILTIL, tipo_documento_id=negativa.tipo_documento_id,
    detalles=[cs.DetalleCompraCreate(producto_id=QUESO, cantidad=1, precio_unitario=6000)],
), db=db, current_user=vend_tiltil), 403)
print("   saldo tras corrección:", svc.saldo(db, caja.id))

print("10. No se elimina (ni forzando), no aparece por pagar ni acepta pagos")
esperar_error(lambda: rc.delete_compra(compra.id, force=True, db=db, current_user=admin), 400, "caja chica")
por_pagar = rc.get_compras_por_pagar(db=db, current_user=admin)
assert compra.id not in [i.id for i in por_pagar.items], "no debe estar por pagar"
medio = db.query(models.MedioPago).first()
esperar_error(lambda: rc.registrar_pago_compra(compra.id, cs.PagoCompraCreate(
    fecha=HOY, monto=1000, medio_pago_id=medio.id), db=db, current_user=admin), 400, "no genera deuda")

print("11. La compra directa con harina sigue exigiendo OC (D5)")
esperar_error(lambda: rc.create_compra(cs.CompraCreate(
    proveedor_id=PROVEEDOR, local_id=TILTIL, tipo_documento_id=compra.tipo_documento_id,
    detalles=[cs.DetalleCompraCreate(producto_id=HARINA, cantidad=1, precio_unitario=1)],
), db=db, current_user=admin), 400, "orden de compra")

print("12. Caja desactivada no acepta cargas ni boletas")
rcc.editar_caja_chica(caja.id, s.CajaChicaUpdate(activa=False), db=db, current_user=admin)
esperar_error(lambda: rcc.registrar_movimiento(caja.id, s.MovimientoCajaChicaCreate(
    tipo="CARGA", fecha=HOY, monto=1000, descripcion="x"), db=db, current_user=admin), 400, "desactivada")
esperar_error(lambda: boleta([(QUESO, 1, 100)]), 400, "no tiene una caja chica activa")
rcc.editar_caja_chica(caja.id, s.CajaChicaUpdate(activa=True), db=db, current_user=admin)

print("13. Rendición y Excel")
r = rcc.rendicion(caja.id, desde=HOY, hasta=HOY, db=db, current_user=admin)
assert r.saldo_inicial == 0
assert r.total_cargas == 100000 and r.total_compras == 36990 + 9995 + 24000
assert r.saldo_final == float(svc.saldo(db, caja.id))
assert [l.tipo for l in r.lineas].count("COMPRA") == 3 and any(l.anulado for l in r.lineas)
resp = rcc.rendicion_excel(caja.id, desde=HOY, hasta=HOY, db=db, current_user=admin)
assert resp.body[:2] == b"PK"
open("/tmp/rendicion_caja_chica.xlsx", "wb").write(resp.body)
print("   ", resp.headers["content-disposition"], len(resp.body), "bytes → /tmp/rendicion_caja_chica.xlsx")
esperar_error(lambda: rcc.rendicion(caja.id, desde=HOY, hasta=date(2000, 1, 1), db=db, current_user=admin), 400)

print("14. Listado de cajas y aislamiento por tenant")
lista = rcc.listar_cajas_chicas(db=db, current_user=admin)
assert any(c.id == caja.id for c in lista)
otro_tenant = db.query(models.User).filter(models.User.tenant_id != admin.tenant_id).first()
if otro_tenant:
    esperar_error(lambda: rcc.rendicion(caja.id, desde=HOY, hasta=HOY, db=db, current_user=otro_tenant), 404)

print("15. Excel de compras rotula la boleta")
from services.exportar_compras import filas_compras
cab, det = filas_compras([rc._compra_del_tenant(db, compra.id, admin.tenant_id)])
assert cab[0][-2:] == ["Caja chica TilTil", "Sí"] and det[0][-1] == "Sí"

print("16. ingresar_compra por defecto sigue actualizando precio_compra (OC y /recibir)")
c_oc = models.Compra(proveedor_id=PROVEEDOR, local_id=TILTIL, tipo_documento_id=1, estado="PENDIENTE")
db.add(c_oc)
db.flush()
db.add(models.DetalleCompra(compra_id=c_oc.id, producto_id=HARINA, cantidad=1, precio_unitario=12345))
db.flush()
db.refresh(c_oc)
ingresar_compra(db, c_oc)
db.flush()
assert float(producto(HARINA).precio_compra) == 12345

db.rollback()
print("\nOK: todo verificado (transacción deshecha)")
