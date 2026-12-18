"""Esquemas de órdenes de compra y recepción de mercadería (add-ordenes-de-compra).

Regla de la recepción a ciegas (D3): los esquemas `RecepcionVista*` y `ResultadoConteo`
son los únicos que ve quien recibe y NO tienen cantidades pedidas, saldos, precios ni montos.
"""
from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


# --- Orden de compra (solo admin) ---

class DetalleOCCreate(BaseModel):
    producto_id: int
    cantidad: float = Field(..., gt=0)
    precio_unitario: float = Field(..., ge=0)


class OrdenCompraCreate(BaseModel):
    proveedor_id: int
    local_id: int
    fecha_entrega_esperada: Optional[date] = None
    notas: Optional[str] = None
    detalles: List[DetalleOCCreate] = Field(..., min_length=1)


class MotivoRequest(BaseModel):
    motivo: str = Field(..., min_length=1)

    @field_validator("motivo")
    @classmethod
    def _no_vacio(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Indica el motivo")
        return v.strip()


class LineaOCRead(BaseModel):
    """Línea de la OC con lo recibido en recepciones confirmadas (informe de diferencias)."""
    id: int
    producto_id: int
    producto_nombre: Optional[str] = None
    producto_sku: Optional[str] = None
    unidad_compra: Optional[str] = None
    cantidad: float
    precio_unitario: float
    subtotal: float
    recibido: float = 0
    rechazado: float = 0
    aceptado: float = 0
    diferencia: float = 0  # aceptado − pedido: negativo = faltante, positivo = sobrante
    motivos_rechazo: List[str] = []


class FueraDeOCRead(BaseModel):
    producto_id: int
    producto_nombre: Optional[str] = None
    producto_sku: Optional[str] = None
    recibido: float
    rechazado: float
    aceptado: float
    motivo: Optional[str] = None
    motivo_rechazo: Optional[str] = None
    recepcion_id: int
    recibido_por: Optional[str] = None
    fecha: Optional[datetime] = None


class RecepcionResumen(BaseModel):
    id: int
    estado: str
    fecha: Optional[datetime] = None
    recibido_por: Optional[str] = None
    tipo_documento: Optional[str] = None
    numero_documento: Optional[str] = None
    compra_id: Optional[int] = None
    notas: Optional[str] = None


class OrdenCompraListItem(BaseModel):
    id: int
    numero: int
    codigo: str
    proveedor_id: int
    proveedor_nombre: Optional[str] = None
    local_id: int
    local_nombre: Optional[str] = None
    estado: str
    fecha_entrega_esperada: Optional[date] = None
    created_at: Optional[datetime] = None
    emitida_at: Optional[datetime] = None
    monto_total: float
    con_diferencias: bool = False


class OrdenCompraRead(OrdenCompraListItem):
    notas: Optional[str] = None
    creado_por: Optional[str] = None
    proveedor_telefono: Optional[str] = None
    cerrada_at: Optional[datetime] = None
    motivo_cierre: Optional[str] = None
    lineas: List[LineaOCRead] = []
    fuera_de_oc: List[FueraDeOCRead] = []
    recepciones: List[RecepcionResumen] = []


# --- Recepción a ciegas (local de entrega) ---

class RecepcionPendiente(BaseModel):
    """OC pendiente de recibir, como la ve el local: sin montos."""
    orden_compra_id: int
    codigo: str
    proveedor_nombre: Optional[str] = None
    local_id: int
    local_nombre: Optional[str] = None
    fecha_entrega_esperada: Optional[date] = None
    estado: str
    recepcion_en_revision_id: Optional[int] = None


class ProductoRecepcion(BaseModel):
    producto_id: int
    nombre: str
    sku: Optional[str] = None
    unidad_compra: Optional[str] = None
    # Para mostrar cuánto entra al stock: 2 sacos × 25 = 50 kg
    factor_conversion: float = 1
    unidad_stock: Optional[str] = None


class LineaConteoVista(BaseModel):
    producto_id: int
    cantidad_recibida: float
    cantidad_rechazada: float = 0
    motivo_rechazo: Optional[str] = None
    fuera_de_oc: bool = False
    motivo_fuera_oc: Optional[str] = None
    marcado_reconteo: bool = False


class RecepcionEnRevisionVista(BaseModel):
    id: int
    reconteo_usado: bool
    tipo_documento_id: int
    numero_documento: Optional[str] = None
    notas: Optional[str] = None
    lineas: List[LineaConteoVista] = []
    productos_a_revisar: List[ProductoRecepcion] = []


class PedidoAdmin(BaseModel):
    """Solo para administradores: lo pedido y lo que falta recibir (en unidad de compra)."""
    producto_id: int
    pedido: float
    pendiente: float


class RecepcionVista(BaseModel):
    """Lo que ve quien recibe una OC. Sin cantidades pedidas, saldos ni precios, salvo
    `pedidos_admin`, que solo se llena cuando quien recibe es administrador."""
    orden_compra_id: int
    codigo: str
    proveedor_nombre: Optional[str] = None
    local_nombre: Optional[str] = None
    fecha_entrega_esperada: Optional[date] = None
    productos: List[ProductoRecepcion]
    recepcion_en_revision: Optional[RecepcionEnRevisionVista] = None
    pedidos_admin: Optional[List[PedidoAdmin]] = None


class LineaConteo(BaseModel):
    producto_id: int
    cantidad_recibida: float = Field(..., ge=0)
    cantidad_rechazada: float = Field(0, ge=0)
    motivo_rechazo: Optional[str] = None
    motivo_fuera_oc: Optional[str] = None  # Obligatorio si el producto no está en la OC


class ConteoCreate(BaseModel):
    tipo_documento_id: int
    numero_documento: Optional[str] = None
    notas: Optional[str] = None
    lineas: List[LineaConteo] = Field(..., min_length=1)


class ReconteoLinea(BaseModel):
    producto_id: int
    cantidad_recibida: float = Field(..., ge=0)
    cantidad_rechazada: float = Field(0, ge=0)
    motivo_rechazo: Optional[str] = None


class ConfirmarRecepcion(BaseModel):
    """Correcciones del reconteo (solo de los productos a revisar). Vacío = confirmar tal cual."""
    lineas: List[ReconteoLinea] = []


class ResultadoConteo(BaseModel):
    recepcion_id: int
    estado: str  # EN_REVISION o CONFIRMADA
    productos_a_revisar: List[ProductoRecepcion] = []
    mensaje: str


# --- Factura y conciliación de compras originadas en una OC ---

class RegistrarFactura(BaseModel):
    tipo_documento_id: Optional[int] = None
    numero_documento: str = Field(..., min_length=1)
    total_documento: float = Field(..., gt=0)
