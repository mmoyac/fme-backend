"""
Punto de entrada principal de la aplicación FastAPI.
"""
from fastapi import FastAPI, Request, Depends
from fastapi.middleware.cors import CORSMiddleware  # noqa: F401 (kept for potential use)
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response, JSONResponse
from starlette.concurrency import run_in_threadpool
import asyncio
import logging
import time
import traceback

logger = logging.getLogger("fme.cors")

from routers.auth import get_current_active_user
from utils.modulos import require_modulo

# Importar routers
from routers import inventario, productos, locales, precios, pedidos, movimientos_inventario, clientes, dashboard, auth, admin_users, admin_utils, pagos_online, maestras, recetas, produccion, compras, cheques, puntos, caja, enrolamiento, gemini_vision, precios_proveedor, stock_cajas, alertas, tipos_pedido, despachos, configuracion, debug_menu, admin_configuracion_landing, tenants, etiquetas, paleta_colores, solicitudes_transferencia, locales_cliente, preventa, hojas_ruta, vehiculos, comisiones, canales_venta, cobranza, notas_credito, devoluciones, superadmin, oauth, notifications, ordenes_trabajo, cotizaciones, conteos_inventario, capacitacion, tarifas_delivery, preventa_clientes, plan_produccion
from routers import ordenes_compra
from routers import cajas_chicas


app = FastAPI(
    title="FME Backend API",
    description="API para el sistema FME - Consulta de Inventario",
    version="1.0.0"
)

# Orígenes estáticos siempre permitidos (desarrollo + apps móviles)
STATIC_ORIGINS = [
    # Producción masasestacion.cl
    "https://masasestacion.cl",
    "https://www.masasestacion.cl",
    "https://api.masasestacion.cl",
    "https://admin.masasestacion.cl",
    # Desarrollo local (localhost)
    "http://localhost:3000",
    "http://localhost:3001",
    "http://localhost:8080",
    "http://localhost",
    # POS App (Capacitor)
    "capacitor://localhost",
    "ionic://localhost",
]


def get_allowed_origins() -> list[str]:
    """
    Construye la lista de orígenes CORS combinando los estáticos
    con los dominios de todos los tenants registrados en la BD.
    Si la BD no responde, devuelve solo los estáticos.
    """
    try:
        return _fetch_allowed_origins()
    except Exception:
        return list(set(STATIC_ORIGINS))


def _fetch_allowed_origins() -> list[str]:
    """
    Igual que get_allowed_origins pero propaga el error si la BD falla.
    Genera automáticamente para cada tenant:
    - http://{subdomain}.local:3000 / :3001  (desarrollo)
    - https://{dominio_principal}            (producción)
    """
    from database.database import SessionLocal
    from database.models import Tenant
    origins = list(STATIC_ORIGINS)
    db = SessionLocal()
    try:
        tenants = db.query(Tenant).filter(Tenant.activo == True).all()
        for tenant in tenants:
            # Orígenes de desarrollo .local desde subdomain
            if tenant.subdomain:
                s = tenant.subdomain.strip()
                for port in [3000, 3001, 8080]:
                    origins.append(f"http://{s}.local:{port}")
                    origins.append(f"http://admin.{s}.local:{port}")
                origins.append(f"http://{s}.local")
            # Orígenes de producción desde dominio_principal
            if tenant.dominio_principal:
                d = tenant.dominio_principal.strip()
                origins.append(f"https://{d}")
                origins.append(f"https://www.{d}")
                origins.append(f"https://admin.{d}")
    finally:
        db.close()
    return list(set(origins))


# Caché de orígenes permitidos: evita una query a BD por cada request.
# (Incidente 2026-11-11: la query síncrona dentro del middleware async bloqueaba
# el event loop y, con el pool agotado, dejaba la API completamente colgada.)
_ORIGINS_TTL_SECONDS = 60
_ORIGINS_RETRY_SECONDS = 10
_origins_cache: dict = {"value": None, "expires": 0.0}
_origins_lock = asyncio.Lock()


async def get_allowed_origins_cached() -> list[str]:
    now = time.monotonic()
    if _origins_cache["value"] is not None and now < _origins_cache["expires"]:
        return _origins_cache["value"]
    async with _origins_lock:
        if _origins_cache["value"] is None or time.monotonic() >= _origins_cache["expires"]:
            try:
                # Consulta síncrona fuera del event loop
                _origins_cache["value"] = await run_in_threadpool(_fetch_allowed_origins)
                _origins_cache["expires"] = time.monotonic() + _ORIGINS_TTL_SECONDS
            except Exception:
                logger.warning("No se pudieron cargar orígenes CORS desde BD; se reintenta en %ss", _ORIGINS_RETRY_SECONDS)
                # Conservar la última lista buena; si no hay, usar solo los estáticos
                if _origins_cache["value"] is None:
                    _origins_cache["value"] = list(set(STATIC_ORIGINS))
                _origins_cache["expires"] = time.monotonic() + _ORIGINS_RETRY_SECONDS
    return _origins_cache["value"]


def is_origin_allowed(origin: str, allowed: list[str]) -> bool:
    """Verifica si un origen está permitido. Acepta comodín *.local en desarrollo."""
    if origin in allowed:
        return True
    # Comodín de desarrollo: cualquier *.local (cualquier puerto)
    try:
        from urllib.parse import urlparse
        parsed = urlparse(origin)
        if parsed.scheme == "http" and parsed.hostname and parsed.hostname.endswith(".local"):
            return True
    except Exception:
        pass
    return False


class DynamicCORSMiddleware(BaseHTTPMiddleware):
    """
    Middleware CORS dinámico: valida el Origin contra BD en cada petición.
    Permite agregar nuevos tenants sin redesplegar.
    """
    async def dispatch(self, request: Request, call_next):
        origin = request.headers.get("origin", "")
        allowed = await get_allowed_origins_cached()

        if request.method == "OPTIONS":
            if is_origin_allowed(origin, allowed):
                return Response(
                    status_code=204,
                    headers={
                        "Access-Control-Allow-Origin": origin,
                        "Access-Control-Allow-Credentials": "true",
                        "Access-Control-Allow-Methods": "*",
                        "Access-Control-Allow-Headers": "*",
                        "Access-Control-Max-Age": "600",
                    },
                )
            return Response(status_code=400)

        try:
            response = await call_next(request)
        except Exception:
            # Una excepción no controlada en el handler haría que call_next re-lance y
            # la respuesta 500 saliera SIN cabeceras CORS → el navegador lo reporta como
            # "Failed to fetch", ocultando el error real. Capturamos, logueamos el
            # traceback y devolvemos un 500 JSON con las cabeceras CORS aplicadas.
            logger.error("Excepción no controlada en %s %s\n%s", request.method, request.url.path, traceback.format_exc())
            response = JSONResponse(
                status_code=500,
                content={"detail": "Error interno del servidor"},
            )

        if is_origin_allowed(origin, allowed):
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            # Permite al frontend leer el nombre de archivo de las descargas (exportar a Excel)
            response.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
        return response


app.add_middleware(DynamicCORSMiddleware)


@app.on_event("startup")
def _iniciar_conciliacion_pagos():
    """Conciliación periódica de pagos en línea (change add-pasarelas-pago): hilo de fondo cada 2 min."""
    from services.pagos_online import iniciar_conciliacion
    iniciar_conciliacion()

# Servir archivos estáticos (imágenes de productos)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Endpoint de health check ligero (sin dependencias pesadas)
@app.get("/health", tags=["Health"])
async def health_check():
    """
    Endpoint ultra ligero para health checks.
    No requiere autenticación ni consultas a BD.
    Responde en < 5ms.
    """
    return {"status": "ok", "service": "fme-backend"}

# Registrar routers
app.include_router(inventario.router, prefix="/api/inventario", tags=["Inventario"], dependencies=[Depends(require_modulo("inventario")), Depends(get_current_active_user)])
app.include_router(productos.router, prefix="/api/productos", tags=["Productos"])
app.include_router(locales.router, prefix="/api/locales", tags=["Locales"], dependencies=[Depends(get_current_active_user)])
app.include_router(precios.router, prefix="/api/precios", tags=["Precios"], dependencies=[Depends(get_current_active_user)])
app.include_router(pedidos.router, prefix="/api/pedidos", tags=["Pedidos"], dependencies=[Depends(require_modulo("ventas"))])
app.include_router(movimientos_inventario.router, prefix="/api/movimientos", tags=["Movimientos"], dependencies=[Depends(require_modulo("inventario")), Depends(get_current_active_user)])
app.include_router(conteos_inventario.router, prefix="/api/conteos-inventario", tags=["Conteo Inventario"], dependencies=[Depends(require_modulo("inventario")), Depends(get_current_active_user)])
app.include_router(clientes.router, prefix="/api/clientes", tags=["Clientes"], dependencies=[Depends(get_current_active_user)])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["Dashboard"], dependencies=[Depends(get_current_active_user)])
app.include_router(admin_users.router, prefix="/api/admin", tags=["Administración Usuarios"])
app.include_router(admin_utils.router, prefix="/api/admin", tags=["Utilidades Admin"], dependencies=[Depends(get_current_active_user)])
app.include_router(auth.router, prefix="/api/auth", tags=["Autenticación"])
app.include_router(pagos_online.router, prefix="/api/pagos", tags=["Pagos en línea (público)"])
app.include_router(pagos_online.admin_router, prefix="/api/admin/pasarelas", tags=["Admin - Pasarelas de pago"], dependencies=[Depends(require_modulo("tienda_online"))])
app.include_router(tarifas_delivery.router, prefix="/api/tienda", tags=["Tienda (público)"])
app.include_router(tarifas_delivery.admin_router, prefix="/api/admin/tarifas-delivery", tags=["Admin - Tarifas de delivery"], dependencies=[Depends(require_modulo("tienda_online"))])
app.include_router(maestras.router, prefix="/api/maestras", tags=["Tablas Maestras"], dependencies=[Depends(get_current_active_user)])
app.include_router(recetas.router, prefix="/api/recetas", tags=["Recetas"], dependencies=[Depends(require_modulo("produccion")), Depends(get_current_active_user)])
app.include_router(produccion.router, prefix="/api", tags=["Producción"], dependencies=[Depends(require_modulo("produccion"))])
app.include_router(compras.router, prefix="/api", tags=["Compras"], dependencies=[Depends(require_modulo("compras")), Depends(get_current_active_user)])
app.include_router(ordenes_compra.router, prefix="/api", dependencies=[Depends(require_modulo("compras")), Depends(get_current_active_user)])
app.include_router(cajas_chicas.router, prefix="/api", dependencies=[Depends(require_modulo("compras")), Depends(get_current_active_user)])
app.include_router(cheques.router, prefix="/api/cheques", tags=["Cheques"], dependencies=[Depends(require_modulo("cobranza")), Depends(get_current_active_user)])
app.include_router(cobranza.router, prefix="/api/cobranza", tags=["Cobranza"], dependencies=[Depends(require_modulo("cobranza")), Depends(get_current_active_user)])
app.include_router(notas_credito.router, prefix="/api/notas-credito", tags=["Notas de Crédito"], dependencies=[Depends(require_modulo("cobranza")), Depends(get_current_active_user)])
app.include_router(devoluciones.router, prefix="/api/devoluciones", tags=["Devoluciones"], dependencies=[Depends(require_modulo("cobranza")), Depends(get_current_active_user)])
app.include_router(puntos.router, tags=["Puntos"], dependencies=[Depends(require_modulo("fidelizacion"))])
app.include_router(caja.router, prefix="/api/caja", tags=["Caja"], dependencies=[Depends(require_modulo("ventas")), Depends(get_current_active_user)])
app.include_router(tipos_pedido.router, prefix="/api/tipos-pedido", tags=["Tipos de Pedido"])
app.include_router(ordenes_trabajo.router, prefix="/api/ordenes-trabajo", tags=["Órdenes de Trabajo"], dependencies=[Depends(require_modulo("produccion"))])
app.include_router(cotizaciones.router, prefix="/api/cotizaciones", tags=["Cotizaciones"], dependencies=[Depends(require_modulo("cotizaciones"))])
app.include_router(enrolamiento.router, prefix="/api/enrolamiento", tags=["Enrolamiento WMS"], dependencies=[Depends(require_modulo("compras")), Depends(get_current_active_user)])
app.include_router(preventa.router, prefix="/api/preventa", tags=["Pre-Venta Cajas"], dependencies=[Depends(require_modulo("preventa")), Depends(get_current_active_user)])
app.include_router(preventa.router_pdf, prefix="/api/preventa", tags=["Pre-Venta Cajas PDF"], dependencies=[Depends(require_modulo("preventa"))])
app.include_router(preventa_clientes.router, prefix="/api/preventa-clientes", tags=["Pre-venta a clientes"], dependencies=[Depends(require_modulo("preventa_clientes")), Depends(get_current_active_user)])
app.include_router(plan_produccion.router, prefix="/api/plan-produccion", tags=["Plan de producción"], dependencies=[Depends(require_modulo("preventa_clientes")), Depends(get_current_active_user)])
app.include_router(gemini_vision.router, tags=["Gemini Vision"], dependencies=[Depends(require_modulo("compras")), Depends(get_current_active_user)])
app.include_router(precios_proveedor.router, prefix="/api/precios-proveedor", tags=["Precios Proveedor"], dependencies=[Depends(require_modulo("compras")), Depends(get_current_active_user)])
app.include_router(stock_cajas.router, prefix="/api/stock-cajas", tags=["Stock Cajas"], dependencies=[Depends(require_modulo("preventa")), Depends(get_current_active_user)])
app.include_router(capacitacion.router, prefix="/api/capacitacion", tags=["Capacitación"], dependencies=[Depends(get_current_active_user)])
app.include_router(alertas.router, prefix="/api/alertas", tags=["Alertas"], dependencies=[Depends(get_current_active_user)])
app.include_router(despachos.router, prefix="/api/despachos", tags=["Despachos"], dependencies=[Depends(require_modulo("despacho")), Depends(get_current_active_user)])
app.include_router(configuracion.router, prefix="/api/config", tags=["Configuración"])
app.include_router(admin_configuracion_landing.router, prefix="/api/admin/configuracion-landing", tags=["Admin - Configuración Landing"], dependencies=[Depends(require_modulo("tienda_online")), Depends(get_current_active_user)])
app.include_router(tenants.router, prefix="/api/tenants", tags=["Tenants (Multi-tenant SaaS)"])
app.include_router(superadmin.router, prefix="/api/superadmin", tags=["Super Admin (Plataforma)"])
app.include_router(oauth.router, prefix="/api/auth", tags=["OAuth"])
app.include_router(etiquetas.router, tags=["Etiquetas"], dependencies=[Depends(require_modulo("etiquetado")), Depends(get_current_active_user)])
app.include_router(paleta_colores.router, prefix="/api/paleta-colores", tags=["Paletas de Colores"], dependencies=[Depends(require_modulo("tienda_online")), Depends(get_current_active_user)])
app.include_router(debug_menu.router, prefix="/api/debug", tags=["Debug Menu"])

# Registrar router de locales_cliente (locales propios de cliente)
app.include_router(locales_cliente.router)

# Registrar router de solicitudes de transferencia
app.include_router(solicitudes_transferencia.router, dependencies=[Depends(require_modulo("inventario")), Depends(get_current_active_user)])
app.include_router(notifications.router)
app.include_router(comisiones.router, prefix="/api/comisiones", tags=["Comisiones Vendedores"], dependencies=[Depends(require_modulo("comisiones")), Depends(get_current_active_user)])

# Registrar router de hojas de ruta
app.include_router(hojas_ruta.router, dependencies=[Depends(require_modulo("despacho"))])
app.include_router(vehiculos.router, dependencies=[Depends(require_modulo("despacho")), Depends(get_current_active_user)])
app.include_router(canales_venta.router, prefix="/api/canales-venta", tags=["Canales de Venta"])

@app.get("/")
async def root():
    """Endpoint de bienvenida."""
    return {"message": "Bienvenido a FME Backend API"}

@app.get("/health")
async def health_check():
    """Endpoint de verificación de salud."""
    return {"status": "healthy"}
