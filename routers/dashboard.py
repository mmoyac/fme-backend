"""
Router para endpoints del Dashboard.
Estadísticas y métricas de ventas.
"""
from typing import Dict, List
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, case
import pytz

from database.database import get_db
from database.models import Pedido, ItemPedido, Producto, Inventario, Cliente, Local, TurnoCaja, OperacionCaja, User, TipoOperacionCaja, EstadoTurnoCaja, NotaCredito
from routers.auth import get_current_active_user

from services.preventa_clientes import es_venta, fecha_venta  # add-preventa-clientes-masas
router = APIRouter()

# Zona horaria de Chile
CHILE_TZ = pytz.timezone('America/Santiago')


@router.get("/estadisticas")
def obtener_estadisticas_dashboard(db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    """
    Obtiene las estadísticas principales para el dashboard del tenant.
    
    Retorna:
    - Ventas del día y del mes
    - Total de pedidos por estado
    - Monto y cantidad de pedidos por cobrar
    - Ticket promedio
    - Productos más vendidos
    - Stock bajo
    - Total de clientes
    """
    # Obtener fecha/hora actual en zona horaria de Chile
    ahora_chile = datetime.now(CHILE_TZ)
    hoy = ahora_chile.date()
    inicio_mes = datetime(hoy.year, hoy.month, 1, tzinfo=CHILE_TZ).date()
    hace_7_dias = hoy - timedelta(days=7)
    
    # Buscar el ID del estado CANCELADO (usado en múltiples queries)
    from database.models import EstadoPedido as EstadoPedidoModel
    estado_cancelado = db.query(EstadoPedidoModel).filter(
        EstadoPedidoModel.codigo == 'CANCELADO'
    ).first()

    # Subquery: total acreditado por notas de crédito por pedido
    nc_sq = db.query(
        NotaCredito.pedido_id,
        func.coalesce(func.sum(NotaCredito.monto), 0).label('total_nc')
    ).group_by(NotaCredito.pedido_id).subquery()

    def monto_neto():
        """Expresión SQLAlchemy para monto_total menos notas de crédito."""
        return Pedido.monto_total - func.coalesce(nc_sq.c.total_nc, 0)

    # --- Ventas del día (filtrado por tenant, excluye CANCELADO) ---
    ventas_hoy = db.query(func.sum(monto_neto())).join(Cliente).outerjoin(nc_sq, nc_sq.c.pedido_id == Pedido.id).filter(
        func.date(fecha_venta()) == hoy,
        Cliente.tenant_id == current_user.tenant_id,
        Pedido.estado_id != estado_cancelado.id if estado_cancelado else True, es_venta(),
    ).scalar() or 0

    # --- Ventas del mes (filtrado por tenant, excluye CANCELADO) ---
    ventas_mes = db.query(func.sum(monto_neto())).join(Cliente).outerjoin(nc_sq, nc_sq.c.pedido_id == Pedido.id).filter(
        func.date(fecha_venta()) >= inicio_mes,
        Cliente.tenant_id == current_user.tenant_id,
        Pedido.estado_id != estado_cancelado.id if estado_cancelado else True, es_venta(),
    ).scalar() or 0
    
    # --- Pedidos pendientes de pago (filtrado por tenant) ---
    # notas_credito en bloque (antes: una consulta por pedido sin pagar)
    from sqlalchemy.orm import selectinload
    pedidos_sin_pagar = db.query(Pedido).join(Cliente).options(selectinload(Pedido.notas_credito)).filter(
        Pedido.es_pagado == False,
        Pedido.estado_id != estado_cancelado.id if estado_cancelado else True, es_venta(),
        Cliente.tenant_id == current_user.tenant_id
    ).all()
    
    monto_por_cobrar = sum(
        float(p.monto_total) - sum(float(nc.monto) for nc in p.notas_credito)
        for p in pedidos_sin_pagar
    )
    cantidad_sin_pagar = len(pedidos_sin_pagar)
    
    # --- Pedidos por estado (filtrado por tenant) ---
    pedidos_por_estado_query = db.query(
        EstadoPedidoModel.codigo,
        func.count(Pedido.id).label('cantidad')
    ).join(Pedido, Pedido.estado_id == EstadoPedidoModel.id).join(Cliente).filter(
        Cliente.tenant_id == current_user.tenant_id
    ).group_by(EstadoPedidoModel.codigo).all()
    
    # Inicializar estados dinámicamente desde la base de datos
    todos_estados = db.query(EstadoPedidoModel).filter(EstadoPedidoModel.activo == True).all()
    estados = {estado.codigo: 0 for estado in todos_estados}
    
    for estado, cantidad in pedidos_por_estado_query:
        estados[estado] = cantidad
    
    total_pedidos = sum(v for k, v in estados.items() if k != 'CANCELADO')
    
    # --- Ticket promedio ---
    if total_pedidos > 0:
        ticket_promedio = ventas_mes / total_pedidos
    else:
        ticket_promedio = 0
    
    # --- Productos más vendidos (top 5, filtrado por tenant) ---
    productos_mas_vendidos = db.query(
        Producto.nombre,
        Producto.sku,
        func.sum(ItemPedido.cantidad).label('total_vendido')
    ).join(ItemPedido, Producto.id == ItemPedido.producto_id)\
     .join(Pedido, Pedido.id == ItemPedido.pedido_id)\
     .join(Cliente, Cliente.id == Pedido.cliente_id)\
     .filter(
         Pedido.estado_id != estado_cancelado.id if estado_cancelado else True, es_venta(),
         Producto.tenant_id == current_user.tenant_id
     ).group_by(Producto.id, Producto.nombre, Producto.sku)\
     .order_by(func.sum(ItemPedido.cantidad).desc())\
     .limit(5)\
     .all()
    
    top_productos = [
        {
            'nombre': p.nombre,
            'sku': p.sku,
            'cantidad_vendida': int(p.total_vendido)
        }
        for p in productos_mas_vendidos
    ]
    
    # --- Stock bajo (menos de 10 unidades totales, filtrado por tenant) ---
    stock_bajo = db.query(
        Producto.nombre,
        Producto.sku,
        func.sum(Inventario.cantidad_stock).label('stock_total')
    ).join(Inventario, Producto.id == Inventario.producto_id)\
     .join(Local, Local.id == Inventario.local_id)\
     .filter(
         Local.codigo != 'WEB',
         Producto.tenant_id == current_user.tenant_id
     ).group_by(Producto.id, Producto.nombre, Producto.sku)\
     .having(func.sum(Inventario.cantidad_stock) < 10)\
     .order_by(func.sum(Inventario.cantidad_stock))\
     .limit(5)\
     .all()
    
    productos_stock_bajo = [
        {
            'nombre': p.nombre,
            'sku': p.sku,
            'stock': int(p.stock_total)
        }
        for p in stock_bajo
    ]
    
    # --- Clientes nuevos (últimos 7 días) ---
    # Nota: Cliente no tiene campo fecha_creacion, se usa conteo total por ahora
    total_clientes = db.query(func.count(Cliente.id)).filter(Cliente.tenant_id == current_user.tenant_id).scalar() or 0
    
    # --- Ventas por día (últimos 7 días, filtrado por tenant) ---
    # --- Ventas por día (últimos 7 días) ---
    ventas_por_dia = []
    for i in range(7):
        fecha = hoy - timedelta(days=6-i)
        ventas_dia = db.query(func.sum(monto_neto())).join(Cliente).outerjoin(nc_sq, nc_sq.c.pedido_id == Pedido.id).filter(
            func.date(fecha_venta()) == fecha,
            Cliente.tenant_id == current_user.tenant_id,
            Pedido.estado_id != estado_cancelado.id if estado_cancelado else True, es_venta(),
        ).scalar() or 0
        
        ventas_por_dia.append({
            'fecha': fecha.strftime('%Y-%m-%d'),
            'dia': fecha.strftime('%a'),
            'ventas': float(ventas_dia)
        })
    
    # --- Últimos pedidos (5 más recientes, filtrado por tenant) ---
    ultimos_pedidos = db.query(Pedido).join(Cliente).filter(
        Cliente.tenant_id == current_user.tenant_id
    ).order_by(Pedido.fecha_pedido.desc()).limit(5).all()
    
    pedidos_recientes = [
        {
            'id': p.id,
            'numero_pedido': f"PED-{p.id:05d}",
            'cliente': p.cliente.nombre if p.cliente else 'N/A',
            'monto': float(p.monto_total),
            'estado': p.estado_pedido.codigo if p.estado_pedido else 'N/A',
            'fecha': p.fecha_pedido.astimezone(CHILE_TZ).strftime('%Y-%m-%d %H:%M')
        }
        for p in ultimos_pedidos
    ]
    
    # --- MÉTRICAS DE CAJA (RESUMEN, filtrado por tenant) ---
    # Turnos abiertos actualmente (filtrar por locales del tenant)
    turnos_abiertos_count = db.query(func.count(TurnoCaja.id)).join(Local).filter(
        TurnoCaja.estado == EstadoTurnoCaja.ABIERTO,
        Local.tenant_id == current_user.tenant_id
    ).scalar() or 0
    
    # Ventas de caja del día (desde operaciones de caja)
    ventas_caja_hoy = db.query(func.sum(OperacionCaja.monto)).filter(
        func.date(OperacionCaja.fecha_operacion) == hoy,
        OperacionCaja.tipo_operacion == TipoOperacionCaja.VENTA
    ).scalar() or 0
    
    # Diferencias de cuadre pendientes (turnos cerrados con diferencia != 0)
    diferencias_pendientes = db.query(func.count(TurnoCaja.id)).filter(
        TurnoCaja.estado == EstadoTurnoCaja.CERRADO,
        func.date(TurnoCaja.fecha_cierre) >= hace_7_dias,
        TurnoCaja.diferencia != 0
    ).scalar() or 0
    
    # --- Pedidos por canal (Web vs Tiendas Físicas) ---
    pedidos_por_canal = db.query(
        case(
            (Local.codigo == 'WEB', 'web'),
            else_='tienda'
        ).label('canal'),
        func.count(Pedido.id).label('cantidad'),
        func.sum(monto_neto()).label('ventas')
    ).join(Cliente, Pedido.cliente_id == Cliente.id)\
     .join(Local, Pedido.local_id == Local.id)\
     .outerjoin(nc_sq, nc_sq.c.pedido_id == Pedido.id)\
     .filter(
        Cliente.tenant_id == current_user.tenant_id,
        Pedido.estado_id != estado_cancelado.id if estado_cancelado else True, es_venta()
    ).group_by('canal').all()
    
    pedidos_web = 0
    ventas_web = 0
    pedidos_tienda = 0
    ventas_tienda = 0
    
    for canal, cantidad, ventas in pedidos_por_canal:
        if canal == 'web':
            pedidos_web = cantidad
            ventas_web = ventas or 0
        else:
            pedidos_tienda = cantidad
            ventas_tienda = ventas or 0
    
    # --- Desglose por local físico (excluyendo WEB) ---
    ventas_por_local = db.query(
        Local.id,
        Local.nombre,
        Local.codigo,
        func.count(Pedido.id).label('cantidad'),
        func.sum(monto_neto()).label('ventas')
    ).join(Cliente, Pedido.cliente_id == Cliente.id)\
     .join(Local, Pedido.local_id == Local.id)\
     .outerjoin(nc_sq, nc_sq.c.pedido_id == Pedido.id)\
     .filter(
        Cliente.tenant_id == current_user.tenant_id,
        Local.codigo != 'WEB',
        Pedido.estado_id != estado_cancelado.id if estado_cancelado else True, es_venta()
    ).group_by(Local.id, Local.nombre, Local.codigo)\
     .order_by(func.sum(monto_neto()).desc())\
     .all()
    
    locales_detalle = [
        {
            'local_id': local.id,
            'nombre': local.nombre,
            'codigo': local.codigo,
            'cantidad_pedidos': int(local.cantidad),
            'total_ventas': float(local.ventas or 0)
        }
        for local in ventas_por_local
    ]
    
    # --- Ventas por vendedor (usuario) ---
    ventas_por_vendedor = db.query(
        User.id,
        User.nombre_completo,
        User.email,
        func.count(Pedido.id).label('cantidad'),
        func.sum(monto_neto()).label('ventas')
    ).join(Pedido, User.id == Pedido.usuario_id)\
     .join(Cliente, Pedido.cliente_id == Cliente.id)\
     .outerjoin(nc_sq, nc_sq.c.pedido_id == Pedido.id)\
     .filter(
        Cliente.tenant_id == current_user.tenant_id,
        Pedido.estado_id != estado_cancelado.id if estado_cancelado else True, es_venta(),
        Pedido.usuario_id.isnot(None)
    ).group_by(User.id, User.nombre_completo, User.email)\
     .order_by(func.sum(monto_neto()).desc())\
     .all()

    vendedores_detalle = [
        {
            'usuario_id': vendedor.id,
            'nombre': vendedor.nombre_completo,
            'email': vendedor.email,
            'cantidad_pedidos': int(vendedor.cantidad),
            'total_ventas': float(vendedor.ventas or 0)
        }
        for vendedor in ventas_por_vendedor
    ]

    # --- Ventas por medio de pago ---
    from database.models import MedioPago
    ventas_por_medio_pago = db.query(
        MedioPago.id,
        MedioPago.nombre,
        MedioPago.codigo,
        func.count(Pedido.id).label('cantidad'),
        func.sum(monto_neto()).label('ventas')
    ).join(Pedido, MedioPago.id == Pedido.medio_pago_id)\
     .join(Cliente, Pedido.cliente_id == Cliente.id)\
     .outerjoin(nc_sq, nc_sq.c.pedido_id == Pedido.id)\
     .filter(
        Cliente.tenant_id == current_user.tenant_id,
        Pedido.estado_id != estado_cancelado.id if estado_cancelado else True, es_venta()
    ).group_by(MedioPago.id, MedioPago.nombre, MedioPago.codigo)\
     .order_by(func.sum(monto_neto()).desc())\
     .all()
    
    medios_pago_detalle = [
        {
            'medio_pago_id': medio.id,
            'nombre': medio.nombre,
            'codigo': medio.codigo,
            'cantidad_pedidos': int(medio.cantidad),
            'total_ventas': float(medio.ventas or 0)
        }
        for medio in ventas_por_medio_pago
    ]
    
    return {
        'ventas': {
            'hoy': float(ventas_hoy),
            'mes': float(ventas_mes)
        },
        'pedidos': {
            'total': total_pedidos,
            'por_estado': estados,
            'por_canal': {
                'web': {
                    'cantidad': pedidos_web,
                    'ventas': float(ventas_web)
                },
                'tienda': {
                    'cantidad': pedidos_tienda,
                    'ventas': float(ventas_tienda),
                    'locales_detalle': locales_detalle
                }
            }
        },
        'por_cobrar': {
            'monto': float(monto_por_cobrar),
            'cantidad': cantidad_sin_pagar
        },
        'ticket_promedio': float(ticket_promedio),
        'top_productos': top_productos,
        'stock_bajo': productos_stock_bajo,
        'total_clientes': total_clientes,
        'ventas_por_dia': ventas_por_dia,
        'ventas_por_vendedor': vendedores_detalle,
        'ventas_por_medio_pago': medios_pago_detalle,
        'ultimos_pedidos': pedidos_recientes,
        'caja': {
            'turnos_abiertos': turnos_abiertos_count,
            'ventas_hoy': float(ventas_caja_hoy),
            'diferencias_pendientes': diferencias_pendientes
        }
    }


@router.get("/metricas-caja")
def obtener_metricas_caja(db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    """
    Obtiene métricas específicas del sistema de caja del tenant.
    
    Retorna:
    - Turnos abiertos por local
    - Ventas por vendedor del día
    - Diferencias en cuadres recientes
    - Resumen de operaciones por tipo
    """
    # Obtener fecha actual en zona horaria de Chile
    ahora_chile = datetime.now(CHILE_TZ)
    hoy = ahora_chile.date()
    
    # --- Turnos abiertos por local (filtrado por tenant) ---
    turnos_abiertos = db.query(
        TurnoCaja.id,
        TurnoCaja.local_id,
        Local.nombre.label('local_nombre'),
        TurnoCaja.vendedor_id,
        User.nombre_completo.label('vendedor_nombre'),
        TurnoCaja.fecha_apertura,
        TurnoCaja.monto_inicial
    ).join(Local, TurnoCaja.local_id == Local.id)\
     .join(User, TurnoCaja.vendedor_id == User.id)\
     .filter(
         TurnoCaja.estado == EstadoTurnoCaja.ABIERTO,
         Local.tenant_id == current_user.tenant_id
     ).all()
    
    turnos_info = []
    for turno in turnos_abiertos:
        # Calcular total de operaciones para este turno
        total_operaciones = db.query(func.sum(OperacionCaja.monto)).filter(
            OperacionCaja.turno_caja_id == turno.id,
            OperacionCaja.tipo_operacion == TipoOperacionCaja.VENTA
        ).scalar() or 0
        
        turnos_info.append({
            'turno_id': turno.id,
            'local_id': turno.local_id,
            'local_nombre': turno.local_nombre,
            'vendedor_id': turno.vendedor_id,
            'vendedor_nombre': turno.vendedor_nombre,
            'fecha_apertura': turno.fecha_apertura.strftime('%Y-%m-%d %H:%M:%S'),
            'monto_inicial': float(turno.monto_inicial),
            'ventas_acumuladas': float(total_operaciones),
            'efectivo_esperado': float(turno.monto_inicial + total_operaciones)
        })
    
    # --- Ventas por vendedor del día ---
    ventas_por_vendedor = db.query(
        User.id,
        User.nombre_completo,
        func.count(OperacionCaja.id).label('num_ventas'),
        func.sum(OperacionCaja.monto).label('total_ventas')
    ).join(TurnoCaja, User.id == TurnoCaja.vendedor_id)\
     .join(OperacionCaja, TurnoCaja.id == OperacionCaja.turno_caja_id)\
     .join(Local, TurnoCaja.local_id == Local.id)\
     .filter(
         func.date(OperacionCaja.fecha_operacion) == hoy,
         OperacionCaja.tipo_operacion == TipoOperacionCaja.VENTA,
         Local.tenant_id == current_user.tenant_id
     ).group_by(User.id, User.nombre_completo)\
     .order_by(func.sum(OperacionCaja.monto).desc())\
     .limit(10)\
     .all()
    
    vendedores_stats = [
        {
            'vendedor_id': v.id,
            'vendedor_nombre': v.nombre_completo,
            'num_ventas': v.num_ventas,
            'total_ventas': float(v.total_ventas or 0)
        }
        for v in ventas_por_vendedor
    ]
    
    # --- Diferencias en cuadres recientes (últimos 7 días) ---
    hace_7_dias = hoy - timedelta(days=7)
    diferencias_cuadre = db.query(
        TurnoCaja.id,
        TurnoCaja.fecha_cierre,
        Local.nombre.label('local_nombre'),
        User.nombre_completo.label('vendedor_nombre'),
        TurnoCaja.efectivo_esperado,
        TurnoCaja.efectivo_real,
        TurnoCaja.diferencia
    ).join(Local, TurnoCaja.local_id == Local.id)\
     .join(User, TurnoCaja.vendedor_id == User.id)\
     .filter(
         TurnoCaja.estado == EstadoTurnoCaja.CERRADO,
         func.date(TurnoCaja.fecha_cierre) >= hace_7_dias,
         TurnoCaja.diferencia != 0,
         Local.tenant_id == current_user.tenant_id
     ).order_by(TurnoCaja.fecha_cierre.desc())\
     .limit(15)\
     .all()
    
    diferencias_info = [
        {
            'turno_id': d.id,
            'fecha_cierre': d.fecha_cierre.strftime('%Y-%m-%d %H:%M:%S'),
            'local_nombre': d.local_nombre,
            'vendedor_nombre': d.vendedor_nombre,
            'efectivo_esperado': float(d.efectivo_esperado or 0),
            'efectivo_real': float(d.efectivo_real or 0),
            'diferencia': float(d.diferencia or 0),
            'tipo_diferencia': 'sobrante' if (d.diferencia or 0) > 0 else 'faltante'
        }
        for d in diferencias_cuadre
    ]
    
    # --- Resumen de operaciones por tipo (últimos 30 días) ---
    hace_30_dias = hoy - timedelta(days=30)
    resumen_operaciones = db.query(
        OperacionCaja.tipo_operacion,
        func.count(OperacionCaja.id).label('cantidad'),
        func.sum(OperacionCaja.monto).label('total_monto')
    ).join(TurnoCaja, OperacionCaja.turno_caja_id == TurnoCaja.id)\
     .join(Local, TurnoCaja.local_id == Local.id)\
     .filter(
        func.date(OperacionCaja.fecha_operacion) >= hace_30_dias,
        Local.tenant_id == current_user.tenant_id
    ).group_by(OperacionCaja.tipo_operacion)\
     .all()
    
    operaciones_resumen = [
        {
            'tipo': op.tipo_operacion.value,
            'cantidad': op.cantidad,
            'total_monto': float(op.total_monto or 0)
        }
        for op in resumen_operaciones
    ]
    
    # --- Estadísticas generales ---
    total_turnos_activos = len(turnos_abiertos)
    total_vendedores_activos_hoy = len(vendedores_stats)
    
    return {
        'fecha_consulta': hoy.isoformat(),
        'turnos_abiertos': {
            'total': total_turnos_activos,
            'detalle': turnos_info
        },
        'ventas_por_vendedor_hoy': {
            'total_vendedores_activos': total_vendedores_activos_hoy,
            'detalle': vendedores_stats
        },
        'diferencias_cuadre_recientes': {
            'total_con_diferencia': len(diferencias_info),
            'detalle': diferencias_info
        },
        'resumen_operaciones_30d': {
            'por_tipo': operaciones_resumen,
            'total_operaciones': sum(op['cantidad'] for op in operaciones_resumen)
        }
    }


@router.get("/clientes")
def kpis_clientes(dias: int = 30, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    """KPIs de clientes para el dashboard (pensado para gerencia).

    Período = últimos `dias` días (hora de Chile), comparado con los `dias` anteriores.
    Ventas netas de notas de crédito y sin pedidos CANCELADO, igual que /estadisticas.
    - activos: clientes con al menos un pedido en el período.
    - nuevos: clientes cuya PRIMERA compra cae en el período (Cliente no tiene fecha de alta).
    - recurrentes: activos que ya habían comprado antes del período.
    - en_riesgo: clientes cuya última compra fue hace 60 a 180 días (compraban y dejaron de hacerlo).
    """
    from database.models import EstadoPedido as EstadoPedidoModel, CanalVenta, MedioPago

    dias = max(7, min(int(dias or 30), 730))
    tenant_id = current_user.tenant_id
    ahora = datetime.now(CHILE_TZ)
    hoy_inicio = CHILE_TZ.localize(datetime(ahora.year, ahora.month, ahora.day))
    desde = hoy_inicio - timedelta(days=dias - 1)
    desde_ant = desde - timedelta(days=dias)

    cancelado = db.query(EstadoPedidoModel.id).filter(EstadoPedidoModel.codigo == 'CANCELADO').scalar()
    validos = [Pedido.tenant_id == tenant_id]
    if cancelado:
        validos.append(Pedido.estado_id != cancelado)
    validos.append(es_venta())  # add-preventa-clientes-masas

    nc_sq = db.query(
        NotaCredito.pedido_id,
        func.coalesce(func.sum(NotaCredito.monto), 0).label('total_nc')
    ).group_by(NotaCredito.pedido_id).subquery()

    # Pedidos de los dos períodos (actual + anterior) en una sola consulta
    filas = (
        db.query(
            Pedido.id, Pedido.cliente_id, Pedido.fecha_pedido,
            (Pedido.monto_total - func.coalesce(nc_sq.c.total_nc, 0)).label('neto'),
            Pedido.modalidad_entrega, Pedido.comuna_entrega,
            CanalVenta.nombre, MedioPago.nombre, Local.nombre, Cliente.es_empresa,
        )
        .join(Cliente, Cliente.id == Pedido.cliente_id)
        .join(Local, Local.id == Pedido.local_id)
        .outerjoin(nc_sq, nc_sq.c.pedido_id == Pedido.id)
        .outerjoin(CanalVenta, CanalVenta.id == Pedido.canal_venta_id)
        .outerjoin(MedioPago, MedioPago.id == Pedido.medio_pago_id)
        .filter(*validos, Pedido.fecha_pedido >= desde_ant)
        .all()
    )
    actuales = [f for f in filas if f.fecha_pedido >= desde]
    anteriores = [f for f in filas if f.fecha_pedido < desde]

    # Primera y última compra de cada cliente (histórico completo)
    extremos = {
        cid: (primera, ultima)
        for cid, primera, ultima in db.query(
            Pedido.cliente_id, func.min(Pedido.fecha_pedido), func.max(Pedido.fecha_pedido)
        ).filter(*validos).group_by(Pedido.cliente_id).all()
    }

    def resumen(pedidos, inicio):
        clientes = {f.cliente_id for f in pedidos}
        ventas = sum(float(f.neto or 0) for f in pedidos)
        nuevos = {c for c in clientes if extremos.get(c, (None,))[0] and extremos[c][0] >= inicio}
        return {
            "clientes_activos": len(clientes),
            "clientes_nuevos": len(nuevos),
            "clientes_recurrentes": len(clientes - nuevos),
            "pedidos": len(pedidos),
            "ventas": round(ventas),
            "ticket_promedio": round(ventas / len(pedidos)) if pedidos else 0,
            "ventas_por_cliente": round(ventas / len(clientes)) if clientes else 0,
            "pedidos_por_cliente": round(len(pedidos) / len(clientes), 2) if clientes else 0,
        }

    actual = resumen(actuales, desde)
    anterior = resumen(anteriores, desde_ant)
    actual["tasa_recurrencia"] = round(actual["clientes_recurrentes"] / actual["clientes_activos"] * 100, 1) if actual["clientes_activos"] else 0
    anterior["tasa_recurrencia"] = round(anterior["clientes_recurrentes"] / anterior["clientes_activos"] * 100, 1) if anterior["clientes_activos"] else 0

    # Ventas por cliente en el período: top y concentración
    por_cliente: Dict[int, dict] = {}
    for f in actuales:
        d = por_cliente.setdefault(f.cliente_id, {"ventas": 0.0, "pedidos": 0})
        d["ventas"] += float(f.neto or 0)
        d["pedidos"] += 1
    ranking = sorted(por_cliente.items(), key=lambda kv: kv[1]["ventas"], reverse=True)
    top_ids = [cid for cid, _ in ranking[:10]]
    total_ventas = actual["ventas"] or 0
    concentracion_top10 = round(sum(v["ventas"] for _, v in ranking[:10]) / total_ventas * 100, 1) if total_ventas > 0 else 0

    # Clientes en riesgo: última compra hace 60-180 días
    lim_riesgo = hoy_inicio - timedelta(days=60)
    lim_perdido = hoy_inicio - timedelta(days=180)
    riesgo_ids = [cid for cid, (_, ultima) in extremos.items() if lim_perdido <= ultima < lim_riesgo]
    historico_riesgo = {}
    if riesgo_ids:
        historico_riesgo = {
            cid: (int(n), float(v or 0))
            for cid, n, v in db.query(
                Pedido.cliente_id, func.count(Pedido.id),
                func.sum(Pedido.monto_total - func.coalesce(nc_sq.c.total_nc, 0))
            ).outerjoin(nc_sq, nc_sq.c.pedido_id == Pedido.id)
             .filter(*validos, Pedido.cliente_id.in_(riesgo_ids)).group_by(Pedido.cliente_id).all()
        }

    nombres = {}
    ids_nombre = set(top_ids) | set(riesgo_ids)
    if ids_nombre:
        for c in db.query(Cliente).filter(Cliente.id.in_(ids_nombre)).all():
            nombres[c.id] = {
                "nombre": " ".join(x.strip() for x in [c.nombre, c.apellido] if x and x.strip()) or f"Cliente #{c.id}",
                "es_empresa": bool(c.es_empresa),
                "email": c.email, "telefono": c.telefono,
            }

    def fecha_txt(dt):
        return dt.astimezone(CHILE_TZ).date().isoformat() if dt else None

    top_clientes = [{
        "id": cid, **nombres.get(cid, {"nombre": f"Cliente #{cid}"}),
        "pedidos": v["pedidos"], "ventas": round(v["ventas"]),
        "participacion": round(v["ventas"] / total_ventas * 100, 1) if total_ventas > 0 else 0,
        "ultima_compra": fecha_txt(extremos.get(cid, (None, None))[1]),
    } for cid, v in ranking[:10]]

    en_riesgo = sorted([{
        "id": cid, **nombres.get(cid, {"nombre": f"Cliente #{cid}"}),
        "ultima_compra": fecha_txt(extremos[cid][1]),
        "dias_sin_comprar": (hoy_inicio - extremos[cid][1].astimezone(CHILE_TZ)).days,
        "pedidos_historicos": historico_riesgo.get(cid, (0, 0))[0],
        "ventas_historicas": round(historico_riesgo.get(cid, (0, 0))[1]),
    } for cid in riesgo_ids], key=lambda r: r["ventas_historicas"], reverse=True)

    # Distribuciones del período: dónde y cómo compran
    def distribucion(clave):
        grupos: Dict[str, dict] = {}
        for f in actuales:
            g = grupos.setdefault(clave(f), {"pedidos": 0, "ventas": 0.0, "clientes": set()})
            g["pedidos"] += 1
            g["ventas"] += float(f.neto or 0)
            g["clientes"].add(f.cliente_id)
        salida = [{
            "nombre": k, "pedidos": g["pedidos"], "ventas": round(g["ventas"]), "clientes": len(g["clientes"]),
            "porcentaje": round(g["ventas"] / total_ventas * 100, 1) if total_ventas > 0 else 0,
        } for k, g in grupos.items()]
        return sorted(salida, key=lambda x: x["ventas"], reverse=True)

    return {
        "periodo": {"dias": dias, "desde": desde.date().isoformat(), "hasta": ahora.date().isoformat()},
        "actual": actual,
        "anterior": anterior,
        "concentracion_top10": concentracion_top10,
        "clientes_en_riesgo": len(riesgo_ids),
        "distribucion": {
            "canal": distribucion(lambda f: f[6] or "Sin canal"),
            "medio_pago": distribucion(lambda f: f[7] or "Sin medio registrado"),
            "local": distribucion(lambda f: f[8] or "Sin local"),
            "modalidad": distribucion(lambda f: "Despacho" if f.modalidad_entrega == "DESPACHO" else "Retiro / mesón"),
            "comuna_despacho": distribucion(lambda f: f.comuna_entrega or ("Sin comuna" if f.modalidad_entrega == "DESPACHO" else "Retiro / mesón")),
            "tipo_cliente": distribucion(lambda f: "Empresa" if f[9] else "Persona"),
        },
        "top_clientes": top_clientes,
        "en_riesgo": en_riesgo[:15],
    }


@router.get("/por-entregar")
def pedidos_por_entregar(db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    """Pedidos del tenant que aún no se entregan, por estado, más los pagados en línea que quedaron sin confirmar
    (change add-pasarelas-pago: la confirmación automática falló, p. ej. por stock en el local de despacho)."""
    from database.models import EstadoPedido
    filas = (
        db.query(EstadoPedido.codigo, func.count(Pedido.id), func.coalesce(func.sum(Pedido.monto_total), 0))
        .join(Pedido, Pedido.estado_id == EstadoPedido.id)
        .filter(Pedido.tenant_id == current_user.tenant_id,
                EstadoPedido.codigo.in_(["CONFIRMADO", "EN_PREPARACION", "EN_RUTA"]))
        .group_by(EstadoPedido.codigo)
        .all()
    )
    por_estado = {codigo: {"cantidad": int(n), "monto": float(m)} for codigo, n, m in filas}
    pagados_sin_confirmar = (
        db.query(func.count(Pedido.id))
        .join(EstadoPedido, Pedido.estado_id == EstadoPedido.id)
        .filter(Pedido.tenant_id == current_user.tenant_id, EstadoPedido.codigo == "PENDIENTE",
                Pedido.es_pagado.is_(True))
        .scalar()
    ) or 0
    vacio = {"cantidad": 0, "monto": 0.0}
    return {
        "confirmados": por_estado.get("CONFIRMADO", vacio),
        "en_preparacion": por_estado.get("EN_PREPARACION", vacio),
        "en_ruta": por_estado.get("EN_RUTA", vacio),
        "pagados_sin_confirmar": int(pagados_sin_confirmar),
        "total": sum(v["cantidad"] for v in por_estado.values()),
    }
