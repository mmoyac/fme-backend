"""
Router para endpoints de Clientes.
CRUD completo para gestión de clientes.
"""
from datetime import date
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from utils.excel import generar_xlsx, FORMATO_CLP

from database.database import get_db
from database.models import Cliente, Pedido
from services import notification_preferences_service
from schemas.cliente import ClienteCreate, ClienteUpdate, ClienteResponse
from services.puntos_service import PuntosService
from routers.auth import get_current_active_user

router = APIRouter()


@router.get("/", response_model=List[ClienteResponse])
def listar_clientes(
    skip: int = 0,
    limit: int = 5000,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user)
):
    """
    Lista todos los clientes del tenant con paginación e información de puntos.
    
    **Uso:** Backoffice - Tabla de clientes
    """
    clientes = db.query(Cliente).filter(Cliente.tenant_id == current_user.tenant_id).offset(skip).limit(limit).all()
    return _clientes_con_puntos(db, clientes)


class _ExportarClientesRequest(BaseModel):
    ids: List[int] = []  # vacío = todos los clientes del tenant


@router.post("/excel")
def exportar_clientes_excel(
    body: _ExportarClientesRequest,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user)
):
    """
    Exporta a Excel los clientes que se ven en la pantalla de Clientes (el backoffice
    envía los ids ya filtrados), con datos tributarios, crédito y puntos.
    """
    q = db.query(Cliente).filter(Cliente.tenant_id == current_user.tenant_id)
    if body.ids:
        q = q.filter(Cliente.id.in_(body.ids))
    datos = _clientes_con_puntos(db, q.order_by(Cliente.nombre, Cliente.apellido).all())

    filas = []
    for c in datos:
        limite, usado = c["limite_credito"], c["credito_usado"]
        filas.append([
            c["id"], c["nombre"], c["apellido"], "Empresa" if c["es_empresa"] else "Persona",
            c["rut"], c["razon_social"], c["giro"], c["email"], c["telefono"], c["direccion"],
            limite or None, usado or None, (limite - usado) if limite else None,
            round(usado / limite * 100, 1) if limite else None,
            c["puntos_disponibles"], c["puntos_totales_ganados"], c["puntos_totales_usados"],
        ])

    contenido = generar_xlsx(
        "Clientes",
        ["ID", "Nombre", "Apellido", "Tipo", "RUT", "Razón social", "Giro", "Email", "Teléfono", "Dirección",
         "Límite crédito", "Crédito usado", "Crédito disponible", "% uso crédito",
         "Puntos disponibles", "Puntos ganados", "Puntos usados"],
        filas,
        anchos=[7, 22, 18, 10, 13, 28, 22, 28, 14, 32, 14, 14, 16, 12, 12, 12, 12],
        formatos={10: FORMATO_CLP, 11: FORMATO_CLP, 12: FORMATO_CLP},
    )
    nombre = f"clientes_{date.today().isoformat()}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


def _clientes_con_puntos(db: Session, clientes) -> list:
    # Puntos de todos los clientes en una consulta (antes: una por cliente, y además creaba
    # el registro dentro de este GET). Sin registro = 0 puntos, igual que antes.
    from database.models import PuntosCliente
    from types import SimpleNamespace
    ids = [c.id for c in clientes]
    puntos_por_cliente = {
        p.cliente_id: p
        for p in (db.query(PuntosCliente).filter(PuntosCliente.cliente_id.in_(ids)).all() if ids else [])
    }
    sin_puntos = SimpleNamespace(puntos_disponibles=0, puntos_totales_ganados=0, puntos_totales_usados=0)

    clientes_con_puntos = []
    for cliente in clientes:
        puntos_cliente = puntos_por_cliente.get(cliente.id, sin_puntos)
        
        cliente_data = {
            "id": cliente.id,
            "nombre": cliente.nombre,
            "apellido": cliente.apellido,
            "email": cliente.email,
            "telefono": cliente.telefono,
            "direccion": cliente.direccion,
            "comuna": cliente.comuna,
            "rut": cliente.rut,
            "es_empresa": cliente.es_empresa,
            "razon_social": cliente.razon_social,
            "giro": cliente.giro,
            "limite_credito": float(cliente.limite_credito),
            "credito_usado": float(cliente.credito_usado),
            "puntos_disponibles": puntos_cliente.puntos_disponibles,
            "puntos_totales_ganados": puntos_cliente.puntos_totales_ganados,
            "puntos_totales_usados": puntos_cliente.puntos_totales_usados
        }
        clientes_con_puntos.append(cliente_data)
    
    return clientes_con_puntos


@router.get("/{cliente_id}", response_model=ClienteResponse)
def obtener_cliente(
    cliente_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user)
):
    """
    Obtiene un cliente específico por ID con información completa de puntos.
    
    **Uso:** Backoffice - Ver detalle de cliente
    """
    cliente = db.query(Cliente).filter(Cliente.id == cliente_id, Cliente.tenant_id == current_user.tenant_id).first()
    if not cliente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cliente con ID {cliente_id} no encontrado"
        )
    
    # Obtener información de puntos
    puntos_cliente = PuntosService.obtener_puntos_cliente(db, cliente.id)
    
    return {
        "id": cliente.id,
        "nombre": cliente.nombre,
        "apellido": cliente.apellido,
        "email": cliente.email,
        "telefono": cliente.telefono,
        "direccion": cliente.direccion,
        "comuna": cliente.comuna,
        "rut": cliente.rut,
        "es_empresa": cliente.es_empresa,
        "razon_social": cliente.razon_social,
        "giro": cliente.giro,
        "limite_credito": float(cliente.limite_credito),
        "credito_usado": float(cliente.credito_usado),
        "puntos_disponibles": puntos_cliente.puntos_disponibles,
        "puntos_totales_ganados": puntos_cliente.puntos_totales_ganados,
        "puntos_totales_usados": puntos_cliente.puntos_totales_usados
    }


@router.post("/", response_model=ClienteResponse, status_code=status.HTTP_201_CREATED)
def crear_cliente(
    cliente: ClienteCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user)
):
    """
    Crea un nuevo cliente con información inicial de puntos.
    
    **Uso:** Backoffice - Alta de cliente
    """
    # Normalizar email vacío a None
    email_normalizado = cliente.email.strip() if cliente.email else None
    if email_normalizado == "":
        email_normalizado = None
        
    # Verificar si el email ya existe (si se proporciona) dentro del tenant
    if email_normalizado:
        cliente_existente = db.query(Cliente).filter(Cliente.email == email_normalizado, Cliente.tenant_id == current_user.tenant_id).first()
        if cliente_existente:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Ya existe un cliente con el email '{email_normalizado}'"
            )
    
    # Crear cliente con email normalizado y tenant_id
    cliente_data = cliente.model_dump()
    cliente_data['email'] = email_normalizado
    cliente_data['tenant_id'] = current_user.tenant_id
    db_cliente = Cliente(**cliente_data)
    db.add(db_cliente)
    db.commit()
    db.refresh(db_cliente)
    
    # Crear preferencias de notificación por defecto
    notification_preferences_service.crear_preferencias_default(db, db_cliente.id)

    # Crear registro inicial de puntos
    puntos_cliente = PuntosService.obtener_puntos_cliente(db, db_cliente.id)
    
    return {
        "id": db_cliente.id,
        "nombre": db_cliente.nombre,
        "apellido": db_cliente.apellido,
        "email": db_cliente.email,
        "telefono": db_cliente.telefono,
        "direccion": db_cliente.direccion,
        "comuna": db_cliente.comuna,
        "rut": db_cliente.rut,
        "es_empresa": db_cliente.es_empresa,
        "razon_social": db_cliente.razon_social,
        "giro": db_cliente.giro,
        "limite_credito": float(db_cliente.limite_credito),
        "credito_usado": float(db_cliente.credito_usado),
        "puntos_disponibles": puntos_cliente.puntos_disponibles,
        "puntos_totales_ganados": puntos_cliente.puntos_totales_ganados,
        "puntos_totales_usados": puntos_cliente.puntos_totales_usados
    }


@router.put("/{cliente_id}", response_model=ClienteResponse)
def actualizar_cliente(
    cliente_id: int,
    cliente: ClienteUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user)
):
    """
    Actualiza los datos de un cliente y retorna información completa incluyendo puntos.
    
    **Uso:** Backoffice - Editar cliente
    """
    db_cliente = db.query(Cliente).filter(Cliente.id == cliente_id, Cliente.tenant_id == current_user.tenant_id).first()
    if not db_cliente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cliente con ID {cliente_id} no encontrado"
        )
    
    # Verificar email único si se está actualizando dentro del tenant
    email_normalizado = None
    if cliente.email is not None:
        email_normalizado = cliente.email.strip()
        if email_normalizado == "":
            email_normalizado = None
            
        if email_normalizado and email_normalizado != db_cliente.email:
            cliente_existente = db.query(Cliente).filter(Cliente.email == email_normalizado, Cliente.tenant_id == current_user.tenant_id).first()
            if cliente_existente:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Ya existe un cliente con el email '{email_normalizado}'"
                )
    
    # Actualizar campos
    update_data = cliente.model_dump(exclude_unset=True)
    if 'email' in update_data:
        update_data['email'] = email_normalizado
    for field, value in update_data.items():
        setattr(db_cliente, field, value)
    
    db.commit()
    db.refresh(db_cliente)
    
    # Obtener información de puntos actualizada
    puntos_cliente = PuntosService.obtener_puntos_cliente(db, db_cliente.id)
    
    return {
        "id": db_cliente.id,
        "nombre": db_cliente.nombre,
        "apellido": db_cliente.apellido,
        "email": db_cliente.email,
        "telefono": db_cliente.telefono,
        "direccion": db_cliente.direccion,
        "comuna": db_cliente.comuna,
        "rut": db_cliente.rut,
        "es_empresa": db_cliente.es_empresa,
        "razon_social": db_cliente.razon_social,
        "giro": db_cliente.giro,
        "limite_credito": float(db_cliente.limite_credito),
        "credito_usado": float(db_cliente.credito_usado),
        "puntos_disponibles": puntos_cliente.puntos_disponibles,
        "puntos_totales_ganados": puntos_cliente.puntos_totales_ganados,
        "puntos_totales_usados": puntos_cliente.puntos_totales_usados
    }


@router.delete("/{cliente_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_cliente(
    cliente_id: int,
    force: bool = False,  # Parámetro para forzar eliminación
    db: Session = Depends(get_db),
    current_user = Depends(get_current_active_user)
):
    """
    Elimina un cliente del tenant.
    
    **Uso:** Backoffice - Borrar cliente
    **Nota:** Por defecto, no se puede eliminar si tiene pedidos asociados.
    Use force=true para eliminar de todos modos (útil para resets completos).
    """
    db_cliente = db.query(Cliente).filter(Cliente.id == cliente_id, Cliente.tenant_id == current_user.tenant_id).first()
    if not db_cliente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cliente con ID {cliente_id} no encontrado"
        )
    
    # Verificar si tiene pedidos (solo si no se está forzando)
    if not force:
        pedidos_count = db.query(Pedido).filter(Pedido.cliente_id == cliente_id).count()
        if pedidos_count > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"No se puede eliminar el cliente porque tiene {pedidos_count} pedido(s) asociado(s). Use force=true para eliminar de todos modos."
            )
    
    db.delete(db_cliente)
    db.commit()
    return None


@router.get("/unsubscribe", include_in_schema=True)
def toggle_notificacion(token: str, db: Session = Depends(get_db)):
    """
    Endpoint público para suscribirse/desuscribirse de notificaciones.
    No requiere autenticación — el token identifica al cliente y canal.
    """
    from fastapi.responses import HTMLResponse

    resultado = notification_preferences_service.toggle_suscripcion(db, token)

    if not resultado:
        return HTMLResponse(content="""
        <html><body style="font-family:Arial;text-align:center;padding:40px">
            <h2>❌ Link inválido</h2>
            <p>Este enlace no es válido o ya expiró.</p>
        </body></html>
        """, status_code=404)

    canal_nombre = {"email": "Correo electrónico", "whatsapp": "WhatsApp", "telegram": "Telegram", "sms": "SMS"}.get(resultado["canal"], resultado["canal"])

    if resultado["activo"]:
        mensaje = f"✅ Te has <strong>suscrito</strong> nuevamente a notificaciones por {canal_nombre}."
        boton = "Desuscribirme"
        color = "#22c55e"
    else:
        mensaje = f"🔕 Te has <strong>desuscrito</strong> de notificaciones por {canal_nombre}."
        boton = "Volver a suscribirme"
        color = "#64748b"

    return HTMLResponse(content=f"""
    <html><head><meta charset="utf-8"></head>
    <body style="font-family:Arial,sans-serif;text-align:center;padding:60px;background:#f8fafc">
        <div style="max-width:480px;margin:0 auto;background:white;padding:40px;border-radius:12px;box-shadow:0 2px 12px rgba(0,0,0,0.08)">
            <h2 style="color:#1e293b">Masas Estación</h2>
            <p style="font-size:16px;color:#334155">{mensaje}</p>
            <p style="color:#64748b;font-size:14px">Canal: <strong>{canal_nombre}</strong></p>
            <a href="/api/clientes/unsubscribe?token={token}"
               style="display:inline-block;margin-top:20px;padding:10px 24px;background:{color};color:white;border-radius:8px;text-decoration:none;font-size:14px">
                {boton}
            </a>
        </div>
    </body></html>
    """)
