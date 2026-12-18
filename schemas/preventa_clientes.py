"""Schemas de pre-venta a clientes y plan de producción (add-preventa-clientes-masas)."""
from datetime import date, datetime, time
from typing import List, Optional

from pydantic import BaseModel, Field


class ItemPreventaIn(BaseModel):
    producto_id: int
    cantidad: float = Field(gt=0)


class PagoIn(BaseModel):
    monto: float = Field(gt=0)
    medio_pago_id: int
    tipo: str = "ABONO"  # ABONO | SALDO
    observaciones: Optional[str] = None


class PreventaCreate(BaseModel):
    cliente_id: int
    local_id: int  # local donde se toma y se retira
    medio_pago_id: int  # forma de pago acordada con el cliente (obligatoria); un abono usa este mismo medio
    modalidad_entrega: str = "RETIRO"  # RETIRO | DESPACHO
    fecha_compromiso: datetime
    items: List[ItemPreventaIn] = Field(min_length=1)
    notas: Optional[str] = None
    direccion_entrega: Optional[str] = None
    comuna_entrega: Optional[str] = None
    costo_delivery: Optional[float] = Field(default=None, ge=0)  # ignorado: lo calcula el backend desde la tarifa
    confirma_comuna: bool = False  # el usuario confirma la comuna cuando Mapbox no reconoce la dirección
    abono: Optional[PagoIn] = None


class PreventaUpdate(BaseModel):
    modalidad_entrega: Optional[str] = None
    fecha_compromiso: Optional[datetime] = None
    items: Optional[List[ItemPreventaIn]] = Field(default=None, min_length=1)
    notas: Optional[str] = None
    direccion_entrega: Optional[str] = None
    comuna_entrega: Optional[str] = None
    costo_delivery: Optional[float] = Field(default=None, ge=0)  # ignorado: lo calcula el backend desde la tarifa
    confirma_comuna: bool = False  # el usuario confirma la comuna cuando Mapbox no reconoce la dirección


class EntregaIn(BaseModel):
    pago_saldo: Optional[PagoIn] = None
    retirado_por_nombre: Optional[str] = None
    retirado_por_rut: Optional[str] = None
    nota: Optional[str] = None


class CancelacionIn(BaseModel):
    motivo: str = Field(min_length=3)
    devolver: bool = False
    medio_pago_id: Optional[int] = None  # medio de la devolución; por defecto el del último pago


class ConfigPreventaIn(BaseModel):
    hora_corte: Optional[time] = None
    local_produccion_id: Optional[int] = None


class LineaPlanIn(BaseModel):
    producto_id: int
    cantidad: float = Field(ge=0)


class GenerarPlanIn(BaseModel):
    fecha: date
    lineas: List[LineaPlanIn]
    pedido_ids: List[int] = Field(min_length=1)
    notas: Optional[str] = None
