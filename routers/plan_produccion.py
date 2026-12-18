"""Plan de producción desde pre-ventas a clientes (change add-preventa-clientes-masas).

El plan se calcula en vivo: suma por producto las pre-ventas en PREVENTA de una fecha
comprometida, resta el stock del local de producción, explota recetas activas para los
insumos y, al confirmar, genera la OP y vincula las pre-ventas.
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from database import models
from database.database import get_db
from routers.auth import get_current_active_user
from schemas.preventa_clientes import GenerarPlanIn
from services import preventa_clientes as pc
from utils.permisos import ROLES_ADMIN, ROLES_PRODUCCION, require_roles

router = APIRouter()


def _receta_activa(producto):
    if not producto or not producto.recetas:
        return None
    activas = [r for r in producto.recetas if r.activa]
    return max(activas, key=lambda r: r.id) if activas else None


def _afecta_inventario(prod) -> bool:
    tipo = getattr(prod, "tipo_producto", None) if prod else None
    return True if tipo is None else bool(getattr(tipo, "afecta_inventario", True))


def _rango(fecha: date):
    ini = datetime.combine(fecha, time.min, tzinfo=pc.TZ)
    return ini, ini + timedelta(days=1)


def _preventas_pendientes(db: Session, tenant_id: int, fecha: date):
    ini, fin = _rango(fecha)
    return db.query(models.Pedido).options(
        selectinload(models.Pedido.items),
    ).join(models.EstadoPedido, models.EstadoPedido.id == models.Pedido.estado_id).filter(
        models.Pedido.tenant_id == tenant_id,
        models.Pedido.fecha_compromiso >= ini,
        models.Pedido.fecha_compromiso < fin,
        models.EstadoPedido.codigo == "PREVENTA",
    ).all()


def _stock(db: Session, local_id: int, producto_ids) -> dict[int, float]:
    if not producto_ids:
        return {}
    filas = db.query(models.Inventario.producto_id, func.sum(models.Inventario.cantidad_stock)).filter(
        models.Inventario.local_id == local_id, models.Inventario.producto_id.in_(list(producto_ids)),
    ).group_by(models.Inventario.producto_id).all()
    return {pid: float(c or 0) for pid, c in filas}


def _productos(db: Session, ids):
    if not ids:
        return {}
    return {p.id: p for p in db.query(models.Producto).options(
        selectinload(models.Producto.recetas).selectinload(models.Receta.ingredientes),
        selectinload(models.Producto.tipo_producto),
    ).filter(models.Producto.id.in_(list(ids))).all()}


def _insumos(db: Session, productos: dict, cantidades: dict[int, float], local_id: int) -> list[dict]:
    """Insumos según receta para las cantidades dadas. Incluye también los de productos con cantidad 0
    (requerido 0) y, por insumo, el consumo por unidad de cada producto (`por_unidad`), para que la
    pantalla recalcule al cambiar lo que se va a producir."""
    requerido: dict[int, float] = defaultdict(float)
    por_unidad: dict[int, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for pid, cant in cantidades.items():
        receta = _receta_activa(productos.get(pid))
        if not receta:
            continue
        rendimiento = float(receta.rendimiento or 0)
        if rendimiento == 0:
            continue
        for ing in receta.ingredientes:
            unidad = float(ing.cantidad) / rendimiento
            por_unidad[ing.producto_ingrediente_id][pid] += unidad
            requerido[ing.producto_ingrediente_id] += unidad * max(cant, 0.0)
    if not por_unidad:
        return []
    ings = _productos(db, por_unidad.keys())
    ids = [i for i in por_unidad if _afecta_inventario(ings.get(i))]
    stock = _stock(db, local_id, ids)
    unidades = {u.id: u for u in db.query(models.UnidadMedida).filter(
        models.UnidadMedida.id.in_([ings[i].unidad_medida_id for i in ids if i in ings])).all()}
    out = []
    for i in ids:
        prod = ings.get(i)
        req, disp = requerido[i], stock.get(i, 0.0)
        um = unidades.get(prod.unidad_medida_id) if prod else None
        out.append({
            "producto_id": i,
            "nombre": prod.nombre if prod else f"#{i}",
            "sku": prod.sku if prod else None,
            "unidad": um.simbolo if um else None,
            "requerido": round(req, 3),
            "disponible": round(disp, 3),
            "faltante": round(max(0.0, req - disp), 3),
            "por_unidad": {str(pid): round(u, 8) for pid, u in por_unidad[i].items()},
        })
    out.sort(key=lambda x: (-x["faltante"], x["nombre"]))
    return out


@router.get("/")
def obtener_plan(fecha: date, db: Session = Depends(get_db), current_user=Depends(get_current_active_user)):
    tenant = db.query(models.Tenant).filter(models.Tenant.id == current_user.tenant_id).first()
    local_prod = pc.local_produccion(db, tenant)
    preventas = _preventas_pendientes(db, tenant.id, fecha)

    demanda: dict[int, float] = defaultdict(float)
    por_local: dict[int, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    locales_ids = set()
    for p in preventas:
        locales_ids.add(p.local_id)
        for it in p.items:
            demanda[it.producto_id] += float(it.cantidad)
            por_local[it.producto_id][p.local_id] += float(it.cantidad)

    productos = _productos(db, demanda.keys())
    stock = _stock(db, local_prod.id, demanda.keys())
    locales = {l.id: l.nombre for l in db.query(models.Local).filter(models.Local.id.in_(list(locales_ids))).all()} if locales_ids else {}

    lineas, sugeridos = [], {}
    for pid, dem in demanda.items():
        prod = productos.get(pid)
        tiene_receta = _receta_activa(prod) is not None
        disp = stock.get(pid, 0.0)
        sugerido = max(0.0, dem - disp)
        if tiene_receta:
            sugeridos[pid] = sugerido
        lineas.append({
            "producto_id": pid,
            "nombre": prod.nombre if prod else f"#{pid}",
            "sku": prod.sku if prod else None,
            "unidad_medida_id": prod.unidad_medida_id if prod else None,
            "demanda": round(dem, 3),
            "stock": round(disp, 3),
            "sugerido": round(sugerido, 3),
            "cubierto": sugerido <= 0,
            "tiene_receta": tiene_receta,
            "por_local": [{"local_id": lid, "local_nombre": locales.get(lid), "cantidad": round(c, 3)}
                          for lid, c in sorted(por_local[pid].items(), key=lambda x: locales.get(x[0]) or "")],
        })
    lineas.sort(key=lambda x: x["nombre"])

    ops = db.query(models.OrdenProduccion).join(
        models.PreventaOrdenProduccion, models.PreventaOrdenProduccion.orden_produccion_id == models.OrdenProduccion.id,
    ).join(models.Pedido, models.Pedido.id == models.PreventaOrdenProduccion.pedido_id).filter(
        models.Pedido.tenant_id == tenant.id,
        models.Pedido.fecha_compromiso >= _rango(fecha)[0],
        models.Pedido.fecha_compromiso < _rango(fecha)[1],
    ).distinct().all()

    cierre = pc.cierre_de(tenant, fecha)
    return {
        "fecha": fecha.isoformat(),
        "local_produccion_id": local_prod.id,
        "local_produccion_nombre": local_prod.nombre,
        "hora_corte": cierre.strftime("%d-%m-%Y %H:%M"),
        "corte_pasado": pc.fecha_cerrada(tenant, fecha),
        "pedido_ids": [p.id for p in preventas],
        "cantidad_preventas": len(preventas),
        "lineas": lineas,
        "insumos": _insumos(db, productos, sugeridos, local_prod.id),
        "ordenes_generadas": [{"id": o.id, "estado": o.estado, "fecha_programada": o.fecha_programada} for o in ops],
    }


@router.post("/generar")
def generar_ops(data: GenerarPlanIn, db: Session = Depends(get_db), current_user=Depends(require_roles(ROLES_ADMIN))):
    tenant = db.query(models.Tenant).filter(models.Tenant.id == current_user.tenant_id).first()
    local_prod = pc.local_produccion(db, tenant)

    # Solo las pre-ventas enviadas que sigan en PREVENTA para esa fecha (evita carreras).
    vigentes = {p.id: p for p in _preventas_pendientes(db, tenant.id, data.fecha)}
    pedidos = [vigentes[i] for i in data.pedido_ids if i in vigentes]
    if not pedidos:
        raise HTTPException(status_code=409, detail="No hay pre-ventas pendientes para esa fecha; recarga el plan")

    demanda = {it.producto_id for p in pedidos for it in p.items}
    productos = _productos(db, {l.producto_id for l in data.lineas} | demanda)
    lineas = []
    for l in data.lineas:
        if l.cantidad <= 0:
            continue
        prod = productos.get(l.producto_id)
        if not prod or prod.tenant_id != tenant.id:
            raise HTTPException(status_code=404, detail=f"Producto {l.producto_id} no encontrado")
        if _receta_activa(prod) is None:
            raise HTTPException(status_code=422, detail=f"'{prod.nombre}' no tiene receta activa")
        lineas.append((prod, l.cantidad))

    if lineas:
        orden = models.OrdenProduccion(
            local_id=local_prod.id,
            fecha_programada=datetime.combine(data.fecha, time(6, 0), tzinfo=pc.TZ),
            notas=data.notas or f"Plan de producción pre-ventas {data.fecha:%d-%m-%Y} ({len(pedidos)} pre-ventas)",
            estado="PLANIFICADA",
            solicitado_por_id=current_user.id,
        )
        db.add(orden)
        db.flush()
        for prod, cant in lineas:
            db.add(models.DetalleOrdenProduccion(
                orden_id=orden.id, producto_id=prod.id,
                unidad_medida_id=prod.unidad_medida_id, cantidad_programada=cant,
            ))
        id_prep = pc.estado_id(db, "EN_PREPARACION")
        for p in pedidos:
            db.add(models.PreventaOrdenProduccion(pedido_id=p.id, orden_produccion_id=orden.id))
            p.estado_id = id_prep
        db.commit()
        return {"orden_id": orden.id, "preventas": len(pedidos), "estado_preventas": "EN_PREPARACION"}

    # Todo cubierto con stock: no se crea OP, las pre-ventas quedan listas.
    id_listo = pc.estado_id(db, "LISTO")
    for p in pedidos:
        p.estado_id = id_listo
    db.commit()
    return {"orden_id": None, "preventas": len(pedidos), "estado_preventas": "LISTO"}
