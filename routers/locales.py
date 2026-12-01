"""
Router para endpoints de Locales/Sucursales.
"""
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database.database import get_db
from database.models import Local
from schemas.local import LocalResponse, LocalCreate, LocalUpdate
from routers.auth import get_current_active_user
from services.medios_pago_local import aplicar_medios_pago, medios_pago_efectivos, medio_pago_dict

router = APIRouter()


@router.get("/", response_model=List[LocalResponse])
def listar_locales(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user)
):
    """
    Lista todos los locales/sucursales del tenant del usuario.
    
    **Uso:** Backoffice - Tabla de locales
    """
    locales = db.query(Local).filter(Local.tenant_id == current_user.tenant_id).offset(skip).limit(limit).all()
    return locales


@router.get("/{local_id}", response_model=LocalResponse)
def obtener_local(local_id: int, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    """
    Obtiene un local por ID del tenant del usuario.
    
    **Uso:** Backoffice - Detalle/Edición de local
    """
    local = db.query(Local).filter(Local.id == local_id, Local.tenant_id == current_user.tenant_id).first()
    if not local:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Local con ID {local_id} no encontrado"
        )
    return local


@router.get("/{local_id}/medios-pago")
def medios_pago_del_local(local_id: int, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    """
    Medios de pago que acepta el local (activos ∩ permitidos; sin configuración = todos los activos).

    **Uso:** POS - selector de método de pago (add-medios-pago-por-local)
    """
    local = db.query(Local).filter(Local.id == local_id, Local.tenant_id == current_user.tenant_id).first()
    if not local:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Local con ID {local_id} no encontrado"
        )
    return [medio_pago_dict(m) for m in medios_pago_efectivos(db, local)]


@router.post("/", response_model=LocalResponse, status_code=status.HTTP_201_CREATED)
def crear_local(local: LocalCreate, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    """
    Crea un nuevo local/sucursal.
    
    **Validaciones:**
    - Nombre debe ser único dentro del tenant
    - Código se genera automáticamente (formato: LOC_###)
    
    **Uso:** Backoffice - Crear local
    """
    # Verificar que el nombre no exista en el tenant
    existing = db.query(Local).filter(Local.nombre == local.nombre, Local.tenant_id == current_user.tenant_id).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Ya existe un local con nombre '{local.nombre}'"
        )
    
    # Usar el código provisto; si no viene, generar automáticamente
    if local.codigo:
        # Verificar que el código no esté en uso en el mismo tenant
        existing_code = db.query(Local).filter(
            Local.codigo == local.codigo, Local.tenant_id == current_user.tenant_id
        ).first()
        if existing_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Ya existe un local con código '{local.codigo}'"
            )
        codigo = local.codigo.upper()
    else:
        max_id = db.query(Local).filter(Local.tenant_id == current_user.tenant_id).count()
        codigo = f"LOC_{max_id + 1:03d}"

    # Crear nuevo local con tenant_id
    local_data = local.model_dump(exclude={'codigo', 'medios_pago_ids'})
    db_local = Local(**local_data, codigo=codigo, tenant_id=current_user.tenant_id)
    aplicar_medios_pago(db, db_local, local.medios_pago_ids)
    db.add(db_local)
    db.commit()
    db.refresh(db_local)
    return db_local


@router.put("/{local_id}", response_model=LocalResponse)
def actualizar_local(
    local_id: int,
    local: LocalUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user)
):
    """
    Actualiza un local existente del tenant del usuario.
    
    **Validaciones:**
    - Si se cambia el nombre, debe ser único dentro del tenant
    
    **Uso:** Backoffice - Editar local
    """
    db_local = db.query(Local).filter(Local.id == local_id, Local.tenant_id == current_user.tenant_id).first()
    if not db_local:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Local con ID {local_id} no encontrado"
        )
    
    # Si se está actualizando el nombre, verificar que sea único en el tenant
    if local.nombre and local.nombre != db_local.nombre:
        existing = db.query(Local).filter(Local.nombre == local.nombre, Local.tenant_id == current_user.tenant_id).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Ya existe un local con nombre '{local.nombre}'"
            )
    
    # Actualizar solo los campos proporcionados
    update_data = local.model_dump(exclude_unset=True)
    # medios_pago_ids: ausente = no tocar; null = todos; lista = solo esos
    if 'medios_pago_ids' in update_data:
        aplicar_medios_pago(db, db_local, update_data.pop('medios_pago_ids'))
    for field, value in update_data.items():
        setattr(db_local, field, value)
    
    db.commit()
    db.refresh(db_local)
    return db_local


@router.delete("/{local_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_local(local_id: int, db: Session = Depends(get_db), current_user = Depends(get_current_active_user)):
    """
    Elimina un local/sucursal del tenant del usuario.
    
    **Nota:** Esto también eliminará todos los registros relacionados:
    - Inventario del local
    - Precios del local
    
    **Uso:** Backoffice - Eliminar local
    """
    db_local = db.query(Local).filter(Local.id == local_id, Local.tenant_id == current_user.tenant_id).first()
    if not db_local:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Local con ID {local_id} no encontrado"
        )
    
    db.delete(db_local)
    db.commit()
    return None
