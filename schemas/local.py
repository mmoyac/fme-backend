"""
Schemas Pydantic para Local.
"""
from pydantic import BaseModel, Field
from typing import List, Optional


class LocalBase(BaseModel):
    """Schema base de Local."""
    nombre: str = Field(..., min_length=1, max_length=255)
    codigo: Optional[str] = Field(None, max_length=50)
    direccion: Optional[str] = None
    activo: bool = True
    es_local_fabricacion: bool = False


class LocalCreate(LocalBase):
    """Schema para crear un Local."""
    # None/ausente = acepta todos los medios activos (add-medios-pago-por-local)
    medios_pago_ids: Optional[List[int]] = None


class LocalUpdate(BaseModel):
    """Schema para actualizar un Local."""
    nombre: Optional[str] = Field(None, min_length=1, max_length=255)
    codigo: Optional[str] = Field(None, max_length=50)
    direccion: Optional[str] = None
    activo: Optional[bool] = None
    es_local_fabricacion: Optional[bool] = None
    # Ausente = no se toca; null = todos los medios activos; lista = solo esos (no vacía)
    medios_pago_ids: Optional[List[int]] = None


class LocalResponse(LocalBase):
    """Schema de respuesta de Local."""
    id: int
    # None = acepta todos los medios activos; lista = solo esos
    medios_pago_ids: Optional[List[int]] = None

    class Config:
        from_attributes = True
