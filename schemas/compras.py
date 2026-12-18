from pydantic import BaseModel, Field
from typing import List, Optional, Union
from datetime import datetime, date
from .maestras import TipoProveedor

# --- Proveedores ---

class ProveedorBase(BaseModel):
    nombre: str
    rut: Optional[str] = None
    contacto: Optional[str] = None
    email: Optional[str] = None
    telefono: Optional[str] = None
    direccion: Optional[str] = None
    tipo_proveedor_id: Optional[int] = None
    activo: bool = True
    plazo_pago_dias: int = Field(30, ge=0, le=365)

class ProveedorCreate(ProveedorBase):
    pass

class ProveedorUpdate(BaseModel):
    nombre: Optional[str] = None
    rut: Optional[str] = None
    contacto: Optional[str] = None
    email: Optional[str] = None
    telefono: Optional[str] = None
    direccion: Optional[str] = None
    tipo_proveedor_id: Optional[int] = None
    activo: Optional[bool] = None
    plazo_pago_dias: Optional[int] = Field(None, ge=0, le=365)

class ProveedorRead(ProveedorBase):
    id: int
    tipo_proveedor: Optional[TipoProveedor] = None

    class Config:
        from_attributes = True

# --- Compras ---

class DetalleCompraBase(BaseModel):
    producto_id: int
    cantidad: float
    precio_unitario: float

class DetalleCompraCreate(DetalleCompraBase):
    pass

class DetalleCompraRead(DetalleCompraBase):
    id: int
    producto_nombre: Optional[str] = None # Helper
    cantidad_devuelta: float = 0  # devuelto al proveedor (add-devolucion-nota-credito-proveedor)

    class Config:
        orm_mode = True

class CompraBase(BaseModel):
    proveedor_id: int
    local_id: int
    tipo_documento_id: int
    fecha_compra: Optional[Union[datetime, date]] = None
    numero_documento: Optional[str] = None
    notas: Optional[str] = None
    # Cuenta por pagar (solo aplica a FAC/ND; si no se informan se calculan)
    total_documento: Optional[float] = Field(None, gt=0)
    fecha_vencimiento: Optional[date] = None

class CompraCreate(CompraBase):
    detalles: List[DetalleCompraCreate]

# --- Pagos a proveedor (add-cuentas-por-pagar-compras) ---

class PagoCompraCreate(BaseModel):
    fecha: date
    monto: float = Field(..., gt=0)
    medio_pago_id: int
    referencia: Optional[str] = None
    notas: Optional[str] = None

class PagoCompraRead(PagoCompraCreate):
    id: int
    medio_pago_nombre: Optional[str] = None
    anulado: bool = False
    anulado_at: Optional[datetime] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class CuentaPorPagarUpdate(BaseModel):
    total_documento: Optional[float] = Field(None, gt=0)
    fecha_vencimiento: Optional[date] = None

# --- Notas de crédito y devoluciones a proveedor (add-devolucion-nota-credito-proveedor) ---

class NotaCreditoProveedorCreate(BaseModel):
    """NC manual: queda REGISTRADA de inmediato."""
    numero_documento: str = Field(..., min_length=1)
    fecha_emision: Optional[date] = None
    monto_total: float = Field(..., gt=0)
    motivo: Optional[str] = None

class NotaCreditoProveedorRegistrar(BaseModel):
    """Completa una NC PENDIENTE con los datos del documento del proveedor."""
    numero_documento: str = Field(..., min_length=1)
    fecha_emision: Optional[date] = None
    monto_total: float = Field(..., gt=0)

class MotivoNC(BaseModel):
    motivo: str = Field(..., min_length=1)

class NotaCreditoProveedorRead(BaseModel):
    id: int
    compra_id: int
    proveedor_id: int
    proveedor_nombre: Optional[str] = None
    compra_numero_documento: Optional[str] = None
    devolucion_id: Optional[int] = None
    recepcion_oc_id: Optional[int] = None
    origen: str
    estado: str
    monto_esperado: Optional[float] = None
    monto_total: Optional[float] = None
    numero_documento: Optional[str] = None
    fecha_emision: Optional[date] = None
    motivo: Optional[str] = None
    motivo_descarte: Optional[str] = None
    created_at: Optional[datetime] = None
    registrada_at: Optional[datetime] = None
    descartada_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class LineaDevolucionCreate(BaseModel):
    producto_id: int
    cantidad: float = Field(..., gt=0)  # en unidad de compra

class DevolucionProveedorCreate(BaseModel):
    motivo: str = Field(..., min_length=1)
    lineas: List[LineaDevolucionCreate] = Field(..., min_length=1)

class DetalleDevolucionProveedorRead(BaseModel):
    id: int
    producto_id: int
    producto_nombre: Optional[str] = None
    cantidad: float
    precio_unitario: float
    cantidad_inventario: float

    class Config:
        from_attributes = True

class DevolucionProveedorRead(BaseModel):
    id: int
    compra_id: int
    local_id: int
    estado: str
    motivo: str
    motivo_anulacion: Optional[str] = None
    created_at: Optional[datetime] = None
    creado_por_nombre: Optional[str] = None
    anulada_at: Optional[datetime] = None
    detalles: List[DetalleDevolucionProveedorRead] = []

    class Config:
        from_attributes = True

class CompraRead(CompraBase):
    id: int
    monto_total: float
    estado: str
    detalles: List[DetalleCompraRead] = []
    total_documento: Optional[float] = None  # en lectura sin restricción (históricas pueden ser 0)
    proveedor_nombre: Optional[str] = None
    tipo_documento_codigo: Optional[str] = None
    pago_historico: bool = False
    estado_pago: str
    monto_pagado: float
    saldo: float
    pagos: List[PagoCompraRead] = []
    # Orden de compra de origen y conciliación de la factura (add-ordenes-de-compra)
    orden_compra_id: Optional[int] = None
    orden_compra_codigo: Optional[str] = None
    estado_conciliacion: Optional[str] = None  # PENDIENTE_FACTURA, CON_DIFERENCIA, CONCILIADA
    diferencia_oc: Optional[float] = None  # total facturado − NC registradas − esperado según OC (con IVA)
    total_esperado_oc: Optional[float] = None  # aceptado a precio OC con IVA, menos lo devuelto
    factura_registrada_at: Optional[datetime] = None
    conciliacion_nota: Optional[str] = None
    conciliada_at: Optional[datetime] = None
    # Compra con boleta pagada con caja chica (add-compras-boleta-caja-chica)
    caja_chica_id: Optional[int] = None
    caja_chica_nombre: Optional[str] = None
    precios_con_iva: bool = False
    # Notas de crédito y devoluciones a proveedor (add-devolucion-nota-credito-proveedor)
    total_factura: float = 0
    total_nc: float = 0
    saldo_a_favor: float = 0
    nc_pendientes: int = 0
    monto_nc_pendiente: float = 0
    notas_credito_proveedor: List[NotaCreditoProveedorRead] = []
    devoluciones_proveedor: List[DevolucionProveedorRead] = []

    class Config:
        orm_mode = True


class DetalleCompraBoletaCreate(BaseModel):
    producto_id: int
    cantidad: float = Field(..., gt=0)
    precio_unitario: float = Field(..., ge=0)  # precio de la boleta, CON IVA


class CompraBoletaCreate(BaseModel):
    """Compra con boleta pagada con la caja chica del local (add-compras-boleta-caja-chica)."""
    proveedor_id: int
    local_id: int
    fecha_compra: Optional[Union[datetime, date]] = None
    numero_documento: Optional[str] = None
    notas: Optional[str] = None
    detalles: List[DetalleCompraBoletaCreate] = Field(..., min_length=1)

class TotalesPorPagar(BaseModel):
    adeudado: float
    vencido: float
    por_vencer_7d: float
    cantidad: int

class CompraPorPagar(BaseModel):
    id: int
    proveedor_id: int
    proveedor_nombre: Optional[str] = None
    local_id: int
    tipo_documento_codigo: Optional[str] = None
    numero_documento: Optional[str] = None
    fecha_compra: Optional[Union[datetime, date]] = None
    fecha_vencimiento: Optional[date] = None
    dias_para_vencer: Optional[int] = None  # negativo = días de atraso
    estado: str
    estado_pago: str
    total_documento: float
    monto_pagado: float
    saldo: float
    orden_compra_codigo: Optional[str] = None
    estado_conciliacion: Optional[str] = None
    diferencia_oc: Optional[float] = None
    # add-devolucion-nota-credito-proveedor: total_documento es el total de la FACTURA
    total_nc: float = 0
    deuda: float = 0  # factura − NC registradas
    saldo_a_favor: float = 0
    nc_pendientes: int = 0
    monto_nc_pendiente: float = 0

class ComprasPorPagarResponse(BaseModel):
    items: List[CompraPorPagar]
    totales: TotalesPorPagar
