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
    diferencia_oc: Optional[float] = None  # total facturado − esperado según OC (con IVA)
    factura_registrada_at: Optional[datetime] = None
    conciliacion_nota: Optional[str] = None
    conciliada_at: Optional[datetime] = None

    class Config:
        orm_mode = True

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

class ComprasPorPagarResponse(BaseModel):
    items: List[CompraPorPagar]
    totales: TotalesPorPagar
