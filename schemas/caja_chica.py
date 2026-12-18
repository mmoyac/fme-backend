"""Caja chica por local (add-compras-boleta-caja-chica)."""
from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class CajaChicaCreate(BaseModel):
    local_id: int
    nombre: str = Field(..., min_length=1, max_length=100)
    fondo_asignado: float = Field(0, ge=0)


class CajaChicaUpdate(BaseModel):
    nombre: Optional[str] = Field(None, min_length=1, max_length=100)
    fondo_asignado: Optional[float] = Field(None, ge=0)
    activa: Optional[bool] = None


class CajaChicaRead(BaseModel):
    id: int
    local_id: int
    local_nombre: Optional[str] = None
    nombre: str
    fondo_asignado: float
    activa: bool
    saldo: float
    por_reponer: float  # fondo_asignado − saldo (0 si el saldo supera el fondo)
    saldo_negativo: bool


class MovimientoCajaChicaCreate(BaseModel):
    """Monto y descripción se validan en el router (400 con mensaje legible)."""
    tipo: Literal["CARGA", "AJUSTE"]
    fecha: date
    monto: float
    descripcion: str = ""


class AnularMovimiento(BaseModel):
    motivo: str = ""


class MovimientoCajaChicaRead(BaseModel):
    id: int
    tipo: str
    fecha: date
    monto: float
    descripcion: str
    anulado: bool
    anulado_motivo: Optional[str] = None
    anulado_at: Optional[datetime] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class LineaRendicionRead(BaseModel):
    fecha: date
    tipo: str  # CARGA | AJUSTE | COMPRA
    descripcion: str
    monto: float  # con signo: las compras restan
    anulado: bool = False
    compra_id: Optional[int] = None
    movimiento_id: Optional[int] = None
    proveedor: Optional[str] = None
    numero_documento: Optional[str] = None


class RendicionRead(BaseModel):
    caja: CajaChicaRead
    desde: date
    hasta: date
    saldo_inicial: float
    lineas: List[LineaRendicionRead]
    total_cargas: float
    total_ajustes: float
    total_compras: float
    saldo_final: float
