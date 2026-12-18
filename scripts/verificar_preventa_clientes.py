"""Prueba de punta a punta de pre-venta a clientes + plan de producción (add-preventa-clientes-masas)
contra la BD local.

Corre en una transacción que se DESHACE al final (no deja datos). Usa usuarios, locales y productos
de la BD local de Masas Estación (tenant 1): ajustar las constantes si cambian.
Ejecutar: docker exec -w /app -e PYTHONPATH=/app fme-backend python scripts/verificar_preventa_clientes.py
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import HTTPException

from database.database import SessionLocal
from database import models
from routers import dashboard as rdash, pedidos as rped, plan_produccion as rpp, preventa as rcarnes, preventa_clientes as rpc, produccion as rprod
from schemas import preventa_clientes as s
from services import preventa_clientes as pc

db = SessionLocal()
def _commit_simulado():
    db.flush()
    db.expire_all()  # como un commit real (expire_on_commit)


db.commit = _commit_simulado  # nada se persiste
# Nunca disparar webhooks reales (n8n de producción envía correos a clientes).
import services.webhook_service as _ws
_ws._post_webhook = lambda url, payload: print(f"  (webhook omitido: {url.rsplit('/', 1)[-1]})")
db.rollback = lambda: None  # ninguna ruta debería depender de rollback; si lo hiciera, la prueba lo detecta
admin = db.query(models.User).filter_by(email="admin@fme.cl").one()
vend = db.query(models.User).filter_by(email="vtiltil@fme.cl").one()
LAMPA, TILTIL, BOULEVARD = 1, 2, 3  # Lampa = local de fabricación
EMPANADA, SOPAIPILLA = 1534, 1664
CLIENTE = 73
EFECTIVO, DEBITO = 1, 2
F = date.today() + timedelta(days=3)
F_10 = datetime.combine(F, time(10, 0), tzinfo=pc.TZ)


def stock(pid, local=LAMPA):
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
    raise AssertionError(f"se esperaba error {codigo}")


def crear(user, local, items, **kw):
    kw.setdefault("medio_pago_id", EFECTIVO)
    data = s.PreventaCreate(cliente_id=CLIENTE, local_id=local, fecha_compromiso=kw.pop("fecha", F_10),
                            items=[s.ItemPreventaIn(producto_id=p, cantidad=c) for p, c in items], **kw)
    return rpc.crear_preventa(data, db, user)


try:
    print("1. Configuración")
    cfg = rpc.actualizar_config(s.ConfigPreventaIn(hora_corte=time(14, 0), local_produccion_id=LAMPA), db, admin)
    assert cfg["local_produccion_id"] == LAMPA, cfg
    print("  ok", cfg)

    ventas_hoy_0 = rdash.obtener_estadisticas_dashboard(db, admin)["ventas"]["hoy"]
    print("2. Crear pre-ventas")
    a = crear(vend, TILTIL, [(EMPANADA, 70)], abono=s.PagoIn(monto=5000, medio_pago_id=EFECTIVO))
    assert a["estado"] == "PREVENTA" and a["monto_total"] == 70 * 2700 and a["pagado"] == 5000 and a["saldo"] == 70 * 2700 - 5000, a
    b = crear(admin, BOULEVARD, [(EMPANADA, 10), (SOPAIPILLA, 5)])
    assert b["saldo"] == 10 * 2700 + 5 * 2100, b
    stock_emp, stock_sop = stock(EMPANADA), stock(SOPAIPILLA)
    print(f"  ok A={a['numero_pedido']} saldo {a['saldo']}, B={b['numero_pedido']}; stock Lampa sin cambios: {stock_emp}/{stock_sop}")

    assert rdash.obtener_estadisticas_dashboard(db, admin)["ventas"]["hoy"] == ventas_hoy_0, "pre-venta abierta no debe sumar ventas"
    ids_lista = {(p["id"] if isinstance(p, dict) else p.id) for p in rped.listar_pedidos(0, 1000, None, None, None, None, None, None, None, db, admin)}
    assert a["id"] not in ids_lista, "listado de pedidos no debe mostrar pre-ventas abiertas por defecto"
    assert a["id"] in {(p["id"] if isinstance(p, dict) else p.id) for p in rped.listar_pedidos(0, 1000, None, None, None, None, None, None, True, db, admin)}
    assert a["id"] not in {(p["id"] if isinstance(p, dict) else p.id) for p in rcarnes.listar_preventas(date.today(), db, admin)}, "no debe aparecer en pre-venta de carnes"
    print("  ok no cuenta como venta, oculta en pedidos y en pre-venta de carnes")

    print("3. Validaciones de creación")
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)], medio_pago_id=999999), 422, "medio de pago")
    sin_abono = crear(vend, TILTIL, [(EMPANADA, 1)], medio_pago_id=DEBITO)
    assert sin_abono["medio_pago_id"] == DEBITO and sin_abono["pagado"] == 0, sin_abono
    rpc.cancelar_preventa(sin_abono["id"], s.CancelacionIn(motivo="prueba medio de pago"), db, vend)
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)], modalidad_entrega="DESPACHO"), 422, "dirección")
    # Despacho: mismas reglas que la tienda online (tarifa por comuna + verificación Mapbox simulada).
    from services.geocodificacion import Verificacion
    from services.tarifas_delivery import tarifa_de
    tarifa = tarifa_de(db, 1, "Comuna Prueba Despacho") or models.TarifaDelivery(
        tenant_id=1, comuna="Comuna Prueba Despacho", comuna_normalizada="comuna prueba despacho", costo=2500, activo=True)
    db.add(tarifa); db.flush()
    mapbox = {"comuna": "Comuna Prueba Despacho"}
    rpc.comuna_de_direccion = lambda _d: Verificacion(mapbox["comuna"], None)
    opciones = rpc.opciones_entrega(db, vend)
    assert any(o["comuna"] == "Comuna Prueba Despacho" for o in opciones["comunas"]), opciones
    desp = dict(modalidad_entrega="DESPACHO", direccion_entrega="Av. Prueba 123")
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)], **desp), 400, "solo retiro")
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)], comuna_entrega="Comuna Sin Tarifa XYZ", **desp), 400, "solo retiro")
    mapbox["comuna"] = "Otra Comuna"
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)], comuna_entrega="comuna prueba despacho", **desp), 400, "Otra Comuna")
    mapbox["comuna"] = None
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)], comuna_entrega="comuna prueba despacho", **desp), 400, "Confirma")
    ok = crear(vend, TILTIL, [(EMPANADA, 1)], comuna_entrega="comuna prueba despacho", confirma_comuna=True,
               costo_delivery=1, **desp)
    minimo = opciones["monto_minimo_gratis"]
    esperado = 0 if minimo is not None and 2700 >= minimo else 2500
    assert ok["comuna_entrega"] == "Comuna Prueba Despacho" and ok["costo_delivery"] == (esperado or None), ok  # el costo enviado (1) se ignora
    # Editar sin cambiar la dirección no vuelve a pedir confirmación.
    rpc.editar_preventa(ok["id"], s.PreventaUpdate(notas="sin cambio de dirección"), db, vend)
    rpc.cancelar_preventa(ok["id"], s.CancelacionIn(motivo="prueba despacho"), db, vend)
    mapbox["comuna"] = "Comuna Prueba Despacho"
    print("  ok despacho: sin tarifa → solo retiro; comuna distinta rechazada; sin verificar exige confirmación; costo desde la tarifa")
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)], fecha=datetime.combine(date.today() - timedelta(days=1), time(10), tzinfo=pc.TZ)), 422, "futura")
    esperar_error(lambda: rpc.registrar_pago(a["id"], s.PagoIn(monto=a["saldo"] + 1, medio_pago_id=EFECTIVO), db, vend), 400, "supera")

    print("4. Hora de corte")
    real = pc.ahora
    pc.ahora = lambda: datetime.combine(F - timedelta(days=1), time(15, 0), tzinfo=pc.TZ)
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)]), 403, "ya cerraron")
    esperar_error(lambda: rpc.editar_preventa(a["id"], s.PreventaUpdate(notas="x"), db, vend), 403, "ya cerraron")
    d = crear(admin, TILTIL, [(SOPAIPILLA, 2)])  # admin sí puede
    print("  ok admin crea después del corte:", d["numero_pedido"])
    pc.ahora = real
    rpc.cancelar_preventa(d["id"], s.CancelacionIn(motivo="prueba corte"), db, admin)

    print("5. Editar antes del corte")
    a2 = rpc.editar_preventa(a["id"], s.PreventaUpdate(items=[s.ItemPreventaIn(producto_id=EMPANADA, cantidad=72)]), db, vend)
    assert a2["monto_total"] == 72 * 2700 and a2["saldo"] == 72 * 2700 - 5000, a2
    esperar_error(lambda: rpc.editar_preventa(a["id"], s.PreventaUpdate(items=[s.ItemPreventaIn(producto_id=SOPAIPILLA, cantidad=1)]), db, vend), 400, "abonado")
    a2 = rpc.obtener_preventa(a["id"], db, vend)
    assert a2["monto_total"] == 72 * 2700, a2
    print("  ok total recalculado", a2["monto_total"])

    print("6. Plan de producción")
    plan = rpp.obtener_plan(F, db, admin)
    lin = {l["producto_id"]: l for l in plan["lineas"]}
    assert lin[EMPANADA]["demanda"] == 82 and lin[EMPANADA]["sugerido"] == max(0, 82 - stock_emp), lin[EMPANADA]
    assert lin[SOPAIPILLA]["demanda"] == 5, lin[SOPAIPILLA]
    assert set(plan["pedido_ids"]) == {a["id"], b["id"]}, plan["pedido_ids"]
    print(f"  ok empanada demanda 82, stock {stock_emp}, sugerido {lin[EMPANADA]['sugerido']}; sopaipilla sugerido {lin[SOPAIPILLA]['sugerido']}")
    print(f"  insumos: {[(i['nombre'], i['requerido'], i['disponible'], i['faltante']) for i in plan['insumos']]}")

    print("7. Generar OP, eliminarla y regenerar")
    lineas = [s.LineaPlanIn(producto_id=EMPANADA, cantidad=max(lin[EMPANADA]["sugerido"], 1))]
    gen = rpp.generar_ops(s.GenerarPlanIn(fecha=F, lineas=lineas, pedido_ids=plan["pedido_ids"]), db, admin)
    assert gen["orden_id"] and gen["estado_preventas"] == "EN_PREPARACION", gen
    assert rpc.obtener_preventa(a["id"], db, vend)["estado"] == "EN_PREPARACION"
    esperar_error(lambda: rpc.editar_preventa(a["id"], s.PreventaUpdate(notas="x"), db, vend), 400, "editar")
    assert rpp.obtener_plan(F, db, admin)["lineas"] == []
    rprod.eliminar_orden(gen["orden_id"], db, admin)
    db.expire_all()
    assert rpc.obtener_preventa(a["id"], db, vend)["estado"] == "PREVENTA"
    print("  ok eliminar OP devuelve a PREVENTA")
    gen = rpp.generar_ops(s.GenerarPlanIn(fecha=F, lineas=lineas, pedido_ids=plan["pedido_ids"]), db, admin)

    print("8. Finalizar OP → LISTO")
    for ins in rpp.obtener_plan(F, db, admin)["insumos"] or plan["insumos"]:
        if ins["faltante"] > 0:  # cargar insumos faltantes (solo dentro de esta transacción)
            inv = db.query(models.Inventario).filter_by(producto_id=ins["producto_id"], local_id=LAMPA).first()
            if inv:
                inv.cantidad_stock = float(inv.cantidad_stock) + ins["faltante"] + 1
            else:
                db.add(models.Inventario(producto_id=ins["producto_id"], local_id=LAMPA, cantidad_stock=ins["faltante"] + 1))
    db.flush()
    try:
        rprod.finalizar_orden(gen["orden_id"], None, db, admin)
        print("  ok OP finalizada con stock real de insumos")
    except HTTPException as e:
        print(f"  (insumos insuficientes en la BD local: {e.detail}) → se simula la finalización")
        orden = db.get(models.OrdenProduccion, gen["orden_id"])
        orden.estado = "FINALIZADA"
        pc.al_finalizar_orden(db, orden)
        inv = db.query(models.Inventario).filter_by(producto_id=EMPANADA, local_id=LAMPA).first()
        inv.cantidad_stock = float(inv.cantidad_stock) + lineas[0].cantidad
        db.flush()
    db.expire_all()
    assert rpc.obtener_preventa(a["id"], db, vend)["estado"] == "LISTO"
    assert rpc.obtener_preventa(b["id"], db, vend)["estado"] == "LISTO"

    print("9. Entrega")
    esperar_error(lambda: rpc.entregar_preventa(a["id"], s.EntregaIn(), db, vend), 400, "saldo")
    antes = stock(EMPANADA)
    saldo_a = rpc.obtener_preventa(a["id"], db, vend)["saldo"]
    ent = rpc.entregar_preventa(a["id"], s.EntregaIn(pago_saldo=s.PagoIn(monto=saldo_a, medio_pago_id=DEBITO, tipo="SALDO"),
                                                     retirado_por_nombre="Cliente prueba"), db, vend)
    assert ent["estado"] == "ENTREGADO" and ent["saldo"] == 0 and ent["es_pagado"], ent
    assert stock(EMPANADA) == antes - 72, (antes, stock(EMPANADA))
    print(f"  ok A entregada, stock Lampa {antes} → {stock(EMPANADA)}")
    hoy = rdash.obtener_estadisticas_dashboard(db, admin)["ventas"]["hoy"]
    assert abs(hoy - (ventas_hoy_0 + 72 * 2700)) < 0.01, (ventas_hoy_0, hoy)
    print(f"  ok ventas de hoy {ventas_hoy_0} → {hoy} al entregar")

    print("9b. Pre-venta a crédito")
    CREDITO = 7  # Transferencia a 30 días
    cli = db.get(models.Cliente, CLIENTE)
    cli.limite_credito, cli.credito_usado = 0, 0
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)], medio_pago_id=CREDITO), 400, "no tiene crédito")
    cli.limite_credito = 3000
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 2)], medio_pago_id=CREDITO), 400, "insuficiente")
    esperar_error(lambda: crear(vend, TILTIL, [(EMPANADA, 1)], medio_pago_id=CREDITO,
                                abono=s.PagoIn(monto=1000, medio_pago_id=CREDITO)), 400, "a crédito")
    cr = crear(vend, TILTIL, [(EMPANADA, 1)], medio_pago_id=CREDITO)
    assert cr["a_credito"] and cr["medio_pago_id"] == CREDITO, cr
    rpc.marcar_listo(cr["id"], db, admin)
    antes = stock(EMPANADA)
    ent = rpc.entregar_preventa(cr["id"], s.EntregaIn(retirado_por_nombre="Cliente crédito"), db, vend)
    assert ent["estado"] == "ENTREGADO" and ent["saldo"] == 2700 and not ent["es_pagado"], ent
    db.refresh(cli)
    assert float(cli.credito_usado) == 2700, cli.credito_usado
    cobro = db.query(models.CobroPendiente).filter_by(pedido_id=cr["id"]).one()
    assert float(cobro.monto) == 2700 and cobro.estado == "PENDIENTE"
    assert stock(EMPANADA) == antes - 1
    print(f"  ok sin crédito o con crédito insuficiente rechazada; entregada sin cobrar: crédito usado 2700, cobro pendiente vence {cobro.fecha_vencimiento:%d-%m-%Y}")

    print("9c. Despacho por hoja de ruta")
    from routers import hojas_ruta as rh
    dsp = crear(vend, TILTIL, [(EMPANADA, 1)], modalidad_entrega="DESPACHO", direccion_entrega="Av. Prueba 123",
                comuna_entrega="Comuna Prueba Despacho", confirma_comuna=True,
                abono=s.PagoIn(monto=1000, medio_pago_id=EFECTIVO))
    rpc.marcar_listo(dsp["id"], db, admin)
    esperar_error(lambda: rpc.entregar_preventa(dsp["id"], s.EntregaIn(), db, vend), 400, "hoja de ruta")
    bandeja = {x["id"]: x for x in rh._pendientes_despacho(db, admin) if x.get("tipo") == "pedido"}
    assert dsp["id"] in bandeja and bandeja[dsp["id"]]["es_preventa"], "la pre-venta LISTA debe estar en la bandeja"
    assert bandeja[dsp["id"]]["por_cobrar"] == dsp["total_a_pagar"] - 1000, bandeja[dsp["id"]]
    assert bandeja[dsp["id"]]["direccion"] == "Av. Prueba 123", bandeja[dsp["id"]]
    vehiculo = db.query(models.Vehiculo).filter_by(tenant_id=1).first()
    if not vehiculo:
        print("  (sin vehículos en la BD local: se omite la hoja de ruta)")
    else:
        hoja = rh.crear_hoja_ruta(rh.HojaRutaCreate(vehiculo_id=vehiculo.id, chofer_id=admin.id, pedido_ids=[dsp["id"]]), db, admin)
        esperar_error(lambda: rpc.cancelar_preventa(dsp["id"], s.CancelacionIn(motivo="prueba hoja"), db, admin), 400, "hoja de ruta")
        assert rpc.obtener_preventa(dsp["id"], db, vend)["hoja_ruta_id"] == hoja["id"]
        antes = stock(EMPANADA)
        rh.marcar_en_ruta(hoja["id"], db, admin)
        db.expire_all()
        assert stock(EMPANADA) == antes - 1, (antes, stock(EMPANADA))
        assert rpc.obtener_preventa(dsp["id"], db, vend)["estado"] == "EN_RUTA"
        item = db.query(models.HojaRutaItem).filter_by(hoja_ruta_id=hoja["id"], pedido_id=dsp["id"]).one()
        rh.marcar_entregado(hoja["id"], item.id, rh.EntregarItemRequest(), db, admin)
        db.expire_all()
        ent = rpc.obtener_preventa(dsp["id"], db, vend)
        assert ent["estado"] == "ENTREGADO" and ent["saldo"] > 0 and stock(EMPANADA) == antes - 1, ent
        pend = rpc.listar_preventas(None, None, None, "POR_COBRAR", None, None, db, vend)
        assert dsp["id"] in {x["id"] for x in pend}, "entregada con saldo debe salir en Por cobrar"
        pag = rpc.registrar_pago(dsp["id"], s.PagoIn(monto=ent["saldo"], medio_pago_id=EFECTIVO, tipo="SALDO"), db, vend)
        assert pag["saldo"] == 0 and pag["es_pagado"], pag
        print(f"  ok bandeja → hoja #{hoja['id']} → salir descuenta stock ({antes} → {stock(EMPANADA)}) → entregada con saldo → cobrada después")

    print("10. Cancelación con devolución")
    rpc.registrar_pago(b["id"], s.PagoIn(monto=3000, medio_pago_id=EFECTIVO), db, admin)
    esperar_error(lambda: rpc.cancelar_preventa(b["id"], s.CancelacionIn(motivo="cliente desiste"), db, vend), 403, "administrador")
    c = rpc.cancelar_preventa(b["id"], s.CancelacionIn(motivo="cliente desiste", devolver=True), db, admin)
    assert c["estado"] == "CANCELADO" and c["pagado"] == 0 and any(p["tipo"] == "DEVOLUCION" for p in c["pagos"]), c
    print("  ok B cancelada con devolución")

    print("11. Listado y comprobante")
    lst = rpc.listar_preventas(F, F, None, "ABIERTAS", None, None, db, admin)
    assert all(x["estado"] in pc.ESTADOS_ABIERTOS for x in lst)
    html = rpc.comprobante(a["id"], db, admin).body.decode()
    assert "Saldo a pagar" in html and a["numero_pedido"] in html
    print("  ok")

    print("\nTODO OK")
finally:
    db.close()  # sin commit real: se descarta todo
