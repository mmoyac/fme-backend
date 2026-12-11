"""Prueba de punta a punta de órdenes de compra + recepción a ciegas contra la BD local.

Corre en una transacción que se DESHACE al final (no deja datos). Usa usuarios y productos
de la BD local de Masas Estación (tenant 1): ajustar las constantes si cambian.
Ejecutar: docker exec -w /app -e PYTHONPATH=/app fme-backend python scripts/verificar_ordenes_compra.py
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
vend_boul = db.query(models.User).filter_by(email="vboulevard@fme.cl").one()  # local 3
HARINA, QUESO, ACEITUNA, ARRIENDO = 1559, 2219, 1501, 1506
FAC = 1


def stock(pid, local=2):
    i = db.query(models.Inventario).filter_by(producto_id=pid, local_id=local).first()
    return float(i.cantidad_stock) if i else 0.0


def esperar_error(fn, codigo, texto=""):
    try:
        fn()
    except HTTPException as e:
        assert e.status_code == codigo, (e.status_code, e.detail)
        assert texto in str(e.detail), e.detail
        print(f"  ok {codigo}: {e.detail}")
        return
    raise AssertionError("se esperaba error")


print("1. Roles")
esperar_error(lambda: verificar_rol(vend_tiltil, ROLES_ADMIN), 403)

print("2. Crear OC (harina 10 sacos a 150.000, queso 5 a 5.590) para TilTil")
datos = s.OrdenCompraCreate(proveedor_id=1, local_id=2, detalles=[
    s.DetalleOCCreate(producto_id=HARINA, cantidad=10, precio_unitario=150000),
    s.DetalleOCCreate(producto_id=QUESO, cantidad=5, precio_unitario=5590),
])
oc = r.crear_orden_compra(datos, db=db, current_user=admin)
print("  ", oc.codigo, oc.estado, oc.monto_total)
assert oc.estado == "BORRADOR" and oc.monto_total == 1527950
esperar_error(lambda: r.crear_orden_compra(s.OrdenCompraCreate(proveedor_id=1, local_id=2, detalles=[
    s.DetalleOCCreate(producto_id=HARINA, cantidad=1, precio_unitario=1),
    s.DetalleOCCreate(producto_id=HARINA, cantidad=2, precio_unitario=1)]), db=db, current_user=admin), 400, "repetido")
oc2 = r.crear_orden_compra(datos, db=db, current_user=admin)
assert oc2.numero == oc.numero + 1
print("   correlativo siguiente:", oc2.codigo)

print("3. No se recibe en borrador; emitir; no editar emitida")
esperar_error(lambda: r.vista_recepcion(oc.id, db=db, current_user=vend_tiltil), 400)
oc = r.emitir_orden_compra(oc.id, db=db, current_user=admin)
assert oc.estado == "EMITIDA"
esperar_error(lambda: r.editar_orden_compra(oc.id, datos, db=db, current_user=admin), 400, "borrador")

print("4. PDF")
resp = r.pdf_orden_compra(oc.id, db=db, current_user=admin)
assert resp.body[:4] == b"%PDF", resp.body[:10]
open("/tmp/OC_prueba.pdf", "wb").write(resp.body)
print("   PDF bytes:", len(resp.body), resp.headers["content-disposition"])

print("5. Vista a ciegas de la vendedora de TilTil; Boulevard no la ve")
pend = r.recepciones_pendientes(db=db, current_user=vend_tiltil)
assert any(p.orden_compra_id == oc.id for p in pend)
assert not any(p.orden_compra_id == oc.id for p in r.recepciones_pendientes(db=db, current_user=vend_boul))
esperar_error(lambda: r.vista_recepcion(oc.id, db=db, current_user=vend_boul), 403)
vista = r.vista_recepcion(oc.id, db=db, current_user=vend_tiltil)
txt = vista.model_dump_json()
for prohibido in ("cantidad\"", "precio", "monto", "saldo", "150000", "5590"):
    assert prohibido not in txt, prohibido
assert vista.pedidos_admin is None
print("   vista:", txt[:160], "...")
va = r.vista_recepcion(oc.id, db=db, current_user=admin)
assert {(x.producto_id, x.pedido, x.pendiente) for x in va.pedidos_admin} == {(HARINA, 10, 10), (QUESO, 5, 5)}
print("   el admin sí ve lo pedido:", [(x.producto_id, x.pedido) for x in va.pedidos_admin])

print("6. Validaciones del conteo")
conteo = lambda lineas: s.ConteoCreate(tipo_documento_id=3, numero_documento="G-77", lineas=lineas)  # guía
esperar_error(lambda: r.registrar_conteo(oc.id, conteo([s.LineaConteo(producto_id=ACEITUNA, cantidad_recibida=2)]),
                                         db=db, current_user=vend_tiltil), 400, "no está en la orden")
esperar_error(lambda: r.registrar_conteo(oc.id, conteo([s.LineaConteo(producto_id=HARINA, cantidad_recibida=9,
                                         cantidad_rechazada=1)]), db=db, current_user=vend_tiltil), 400, "motivo del rechazo")

print("7. Conteo: llegan 9 sacos (1 roto), queso 7 (sobra 2), aceitunas fuera de OC")
st_h, st_q, st_a = stock(HARINA), stock(QUESO), stock(ACEITUNA)
res = r.registrar_conteo(oc.id, conteo([
    s.LineaConteo(producto_id=HARINA, cantidad_recibida=9, cantidad_rechazada=1, motivo_rechazo="Saco roto"),
    s.LineaConteo(producto_id=QUESO, cantidad_recibida=7),
    s.LineaConteo(producto_id=ACEITUNA, cantidad_recibida=2, motivo_fuera_oc="Regalo del proveedor"),
]), db=db, current_user=vend_tiltil)
print("  ", res.estado, res.mensaje)
assert res.estado == "EN_REVISION" and {p.producto_id for p in res.productos_a_revisar} == {HARINA, QUESO}
assert "150000" not in res.model_dump_json()
esperar_error(lambda: r.registrar_conteo(oc.id, conteo([s.LineaConteo(producto_id=HARINA, cantidad_recibida=1)]),
                                         db=db, current_user=vend_tiltil), 409)
v2 = r.vista_recepcion(oc.id, db=db, current_user=vend_tiltil)
assert v2.recepcion_en_revision and len(v2.recepcion_en_revision.productos_a_revisar) == 2

print("8. Reconteo: queso eran 6; no se puede corregir aceituna; confirmar")
esperar_error(lambda: r.confirmar_recepcion(res.recepcion_id, s.ConfirmarRecepcion(lineas=[
    s.ReconteoLinea(producto_id=ACEITUNA, cantidad_recibida=5)]), db=db, current_user=vend_tiltil), 400)
fin = r.confirmar_recepcion(res.recepcion_id, s.ConfirmarRecepcion(lineas=[
    s.ReconteoLinea(producto_id=QUESO, cantidad_recibida=6)]), db=db, current_user=vend_tiltil)
print("  ", fin.estado, fin.mensaje)
esperar_error(lambda: r.confirmar_recepcion(res.recepcion_id, s.ConfirmarRecepcion(), db=db,
                                            current_user=vend_tiltil), 400)
print(f"   stock harina +{stock(HARINA) - st_h} (esperado 8×25=200), queso +{stock(QUESO) - st_q}, "
      f"aceituna +{stock(ACEITUNA) - st_a}")
assert abs(stock(HARINA) - st_h - 200) < 1e-6 and abs(stock(QUESO) - st_q - 6) < 1e-6
assert abs(stock(ACEITUNA) - st_a - 2) < 1e-6

print("9. Informe del admin")
det = r.obtener_orden_compra(oc.id, db=db, current_user=admin)
print("   estado OC:", det.estado, "| con diferencias:", det.con_diferencias)
for l in det.lineas:
    print(f"   {l.producto_nombre}: pedido {l.cantidad} recibido {l.recibido} rechazado {l.rechazado} "
          f"aceptado {l.aceptado} dif {l.diferencia} {l.motivos_rechazo}")
for f in det.fuera_de_oc:
    print(f"   FUERA: {f.producto_nombre} {f.aceptado} motivo={f.motivo} por {f.recibido_por}")
assert det.estado == "RECIBIDA_PARCIAL" and det.con_diferencias
compra_id = det.recepciones[0].compra_id

print("10. Compra generada y conciliación")
c = rc.get_compra(compra_id, db=db, current_user=admin)
print(f"   compra #{c.id} {c.estado} {c.tipo_documento_codigo} OC={c.orden_compra_codigo} "
      f"neto={c.monto_total} conc={c.estado_conciliacion} lineas={[(d.producto_id, d.cantidad, d.precio_unitario) for d in c.detalles]}")
assert c.orden_compra_codigo == oc.codigo and c.estado == "RECIBIDA"
esperado = round((8 * 150000 + 6 * 5590 + 2 * float(db.get(models.Producto, ACEITUNA).precio_compra or 0)) * 1.19)
c = rc.registrar_factura_compra(compra_id, s.RegistrarFactura(tipo_documento_id=FAC, numero_documento="F-555",
                                total_documento=esperado + 10000), db=db, current_user=admin)
print(f"   factura +10.000 -> {c.estado_conciliacion} dif={c.diferencia_oc} estado_pago={c.estado_pago} vence={c.fecha_vencimiento}")
assert c.estado_conciliacion == "CON_DIFERENCIA" and c.diferencia_oc == 10000
c = rc.conciliar_compra(compra_id, s.MotivoRequest(motivo="Proveedor emitirá nota de crédito"), db=db, current_user=admin)
assert c.estado_conciliacion == "CONCILIADA"
c = rc.registrar_factura_compra(compra_id, s.RegistrarFactura(numero_documento="F-555", total_documento=esperado),
                                db=db, current_user=admin)
assert c.estado_conciliacion == "CONCILIADA" and c.diferencia_oc == 0
print("   factura exacta -> conciliada sola")

print("11. Compras directas con productos de inventario bloqueadas; operacionales OK")
cc = lambda pid: cs.CompraCreate(proveedor_id=1, local_id=2, tipo_documento_id=2, detalles=[
    cs.DetalleCompraCreate(producto_id=pid, cantidad=1, precio_unitario=1000)])
esperar_error(lambda: rc.create_compra(cc(HARINA), db=db, current_user=admin), 400, "orden de compra")
ok = rc.create_compra(cc(ARRIENDO), db=db, current_user=admin)
print("   compra de ARRIENDO creada:", ok.id, ok.estado)

print("12. Cerrar con saldo / anular")
esperar_error(lambda: r.anular_orden_compra(oc.id, s.MotivoRequest(motivo="x"), db=db, current_user=admin), 400)
det = r.cerrar_orden_compra(oc.id, s.MotivoRequest(motivo="Proveedor sin stock de harina"), db=db, current_user=admin)
assert det.estado == "CERRADA"
assert not any(p.orden_compra_id == oc.id for p in r.recepciones_pendientes(db=db, current_user=vend_tiltil))
det2 = r.anular_orden_compra(oc2.id, s.MotivoRequest(motivo="Duplicada"), db=db, current_user=admin)
assert det2.estado == "ANULADA"

print("13. Excel de OC")
x = r.exportar_ordenes_compra_excel(r._ExportarOCRequest(ids=[oc.id, oc2.id]), db=db, current_user=admin)
from io import BytesIO
from openpyxl import load_workbook
wb = load_workbook(BytesIO(x.body))
print("  ", wb.sheetnames, [row for row in wb["Detalle"].iter_rows(min_row=2, max_row=4, values_only=True)])

print("14. Recepción completa de una OC -> RECIBIDA")
oc3 = r.crear_orden_compra(s.OrdenCompraCreate(proveedor_id=1, local_id=2, detalles=[
    s.DetalleOCCreate(producto_id=QUESO, cantidad=3, precio_unitario=5000)]), db=db, current_user=admin)
r.emitir_orden_compra(oc3.id, db=db, current_user=admin)
res = r.registrar_conteo(oc3.id, s.ConteoCreate(tipo_documento_id=FAC, numero_documento="F-9", lineas=[
    s.LineaConteo(producto_id=QUESO, cantidad_recibida=3)]), db=db, current_user=vend_tiltil)
assert res.estado == "CONFIRMADA", res
assert r.obtener_orden_compra(oc3.id, db=db, current_user=admin).estado == "RECIBIDA"
c3 = rc.get_compra(r.obtener_orden_compra(oc3.id, db=db, current_user=admin).recepciones[0].compra_id, db=db, current_user=admin)
print(f"   sin diferencias -> confirmada directo; compra FAC total_documento provisorio={c3.total_documento} conc={c3.estado_conciliacion}")
assert c3.total_documento == round(15000 * 1.19) and c3.estado_conciliacion == "PENDIENTE_FACTURA"

db.rollback()
print("\nTODO OK (transacción deshecha)")
