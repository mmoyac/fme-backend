from datetime import timedelta
from typing import Annotated, Optional, List
from fastapi import APIRouter, Depends, HTTPException, status, Request, Header
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm, HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import event
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value
from jose import JWTError, jwt
import os

from database.database import get_db
from database.models import User, Role, MenuItem as MenuItemModel, Tenant
from schemas.auth import Token, UserCreate, User as UserSchema, MenuItem
from utils.security import verify_password, create_access_token, get_password_hash, SECRET_KEY, ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES
from services import tenant_service
from utils.modulos import modulos_de_tenant

INTEGRATION_API_KEY = os.getenv("INTEGRATION_API_KEY")

router = APIRouter()

# Dual Support:
# 1. OAuth2PasswordBearer: For automatic Swagger UI login (User/Pass)
# 2. HTTPBearer: For manual token pasting (e.g. valid when testing existing tokens)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/token", auto_error=False)
security_scheme = HTTPBearer(auto_error=False)

# Atributo no mapeado donde se guarda el tenant en que opera un superadmin durante la request.
_CTX_TENANT_ATTR = "_ctx_tenant_id"


def _aplicar_contexto_tenant(user: User, tenant_id: int) -> None:
    """Hace que un superadmin opere dentro de `tenant_id` SIN modificar su fila en la BD.

    `set_committed_value` asigna el valor sin marcar el atributo como modificado, por lo que
    ningún flush/commit de la request lo escribe en `users.tenant_id`.
    """
    setattr(user, _CTX_TENANT_ATTR, tenant_id)
    set_committed_value(user, "tenant_id", tenant_id)


@event.listens_for(User, "refresh")
def _reaplicar_contexto_tenant(target, context, attrs):
    # Tras un commit la sesión expira el objeto y lo recarga desde la BD; sin esto el
    # superadmin volvería a su tenant de origen a mitad de la request.
    ctx = target.__dict__.get(_CTX_TENANT_ATTR)
    if ctx is not None:
        set_committed_value(target, "tenant_id", ctx)

def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    auth: Annotated[HTTPAuthorizationCredentials, Depends(security_scheme)],
    db: Session = Depends(get_db)
):
    # Determine which method provided the token
    final_token = None
    if token:
        final_token = token
    elif auth:
        final_token = auth.credentials

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not final_token:
        raise credentials_exception

    try:
        payload = jwt.decode(final_token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        tenant_id: int = payload.get("tenant_id")
        is_superadmin: bool = payload.get("is_superadmin", False)
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    # Superadmin: buscar solo por email (sin filtro de tenant)
    if is_superadmin:
        user = db.query(User).filter(User.email == email).first()
        if user is None or not user.is_superadmin:
            raise credentials_exception
        # Si el token tiene tenant_id (modo "operando en tenant"), inyectarlo en el objeto
        if tenant_id:
            _aplicar_contexto_tenant(user, tenant_id)
        return user

    # Usuario normal: buscar por email Y tenant_id
    query = db.query(User).filter(User.email == email)
    if tenant_id:
        query = query.filter(User.tenant_id == tenant_id)

    user = query.first()
    if user is None:
        raise credentials_exception
    return user

async def get_current_active_user(current_user: Annotated[User, Depends(get_current_user)]):
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user


async def get_current_superadmin(current_user: Annotated[User, Depends(get_current_active_user)]):
    """Dependencia que exige que el usuario sea superadmin de plataforma."""
    if not current_user.is_superadmin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso restringido a superadministradores de la plataforma"
        )
    return current_user


class ApiKeyUser:
    """Representa una sesión autenticada por API Key (integraciones externas como n8n)."""
    def __init__(self, tenant_id: Optional[int] = None):
        self.tenant_id = tenant_id
        self.is_api_key = True
        self.id = None
        self.nombre_completo = "Integración API"


def get_current_user_or_api_key(
    token: Annotated[str, Depends(oauth2_scheme)],
    auth: Annotated[HTTPAuthorizationCredentials, Depends(security_scheme)],
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db)
):
    """
    Dependencia de autenticación dual:
    - Acepta JWT Bearer (usuarios del backoffice — comportamiento habitual)
    - Acepta X-API-Key header (integraciones externas: n8n, WhatsApp, etc.)

    Cuando se usa API Key, el tenant_id debe venir en el body del request.
    """
    # Opción 1: API Key externa
    if x_api_key:
        if not INTEGRATION_API_KEY or x_api_key != INTEGRATION_API_KEY:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API Key inválida")
        return ApiKeyUser()

    # Opción 2: JWT normal
    final_token = token or (auth.credentials if auth else None)
    if not final_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Se requiere autenticación (Bearer token o X-API-Key)",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(final_token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        tenant_id: int = payload.get("tenant_id")
        is_superadmin: bool = payload.get("is_superadmin", False)
        if email is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido")
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido")

    if is_superadmin:
        user = db.query(User).filter(User.email == email).first()
        if user is None or not user.is_active or not user.is_superadmin:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario no encontrado o inactivo")
        if tenant_id:
            _aplicar_contexto_tenant(user, tenant_id)
        return user

    query = db.query(User).filter(User.email == email)
    if tenant_id:
        query = query.filter(User.tenant_id == tenant_id)
    user = query.first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario no encontrado o inactivo")
    return user


def get_optional_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    auth: Annotated[HTTPAuthorizationCredentials, Depends(security_scheme)],
    db: Session = Depends(get_db)
) -> Optional[User]:
    """Como get_current_user pero retorna None en vez de lanzar excepcion."""
    final_token = token or (auth.credentials if auth else None)
    if not final_token:
        return None
    try:
        from utils.security import SECRET_KEY, ALGORITHM
        payload = jwt.decode(final_token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        tenant_id: int = payload.get("tenant_id")
        if not email:
            return None
        query = db.query(User).filter(User.email == email)
        if tenant_id:
            query = query.filter(User.tenant_id == tenant_id)
        user = query.first()
        return user if user and user.is_active else None
    except JWTError:
        return None

@router.post("/token", response_model=Token)
def login_for_access_token(
    request: Request,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Session = Depends(get_db)
):
    """
    Login inteligente que soporta:
    - Web/Backoffice: Detecta tenant por hostname (X-Forwarded-Host)
    - Apps Móviles: Busca usuario por email y usa su tenant_id
    """
    # Intentar detectar tenant desde el request (hostname)
    tenant_from_request = tenant_service.get_tenant_from_request(request, db)
    hostname = request.headers.get("x-forwarded-host", request.headers.get("host", "unknown"))
    
    # Determinar si el hostname es útil (no es IP ni localhost en fallback)
    is_hostname_useful = (
        tenant_from_request and 
        tenant_from_request.id != 1 and 
        not hostname.replace(".", "").replace(":", "").isdigit()  # No es IP
    )
    
    # Siempre verificar primero si es superadmin (puede ingresar desde cualquier dominio)
    superadmin_candidate = db.query(User).filter(
        User.email == form_data.username,
        User.is_superadmin == True
    ).first()
    if superadmin_candidate and verify_password(form_data.password, superadmin_candidate.hashed_password):
        if not superadmin_candidate.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Usuario inactivo")
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": superadmin_candidate.email, "is_superadmin": True},
            expires_delta=access_token_expires
        )
        return {"access_token": access_token, "token_type": "bearer"}

    if is_hostname_useful:
        # Modo WEB: Hostname específico detectado (ej: elolivo.masasestacion.cl)
        # Buscar usuario por email Y tenant_id del hostname
        tenant = tenant_from_request
        tenant_service.validar_tenant_activo(tenant)

        user = db.query(User).filter(
            User.email == form_data.username,
            User.tenant_id == tenant.id
        ).first()

        if not user or not verify_password(form_data.password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect username or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
    else:
        # Modo MOBILE / Superadmin: Hostname es IP o localhost
        # Buscar usuario solo por email
        user = db.query(User).filter(
            User.email == form_data.username
        ).first()

        if not user or not verify_password(form_data.password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect username or password",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Usuario normal: obtener tenant
        tenant = db.query(Tenant).filter(
            Tenant.id == user.tenant_id
        ).first()

        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Tenant del usuario no encontrado"
            )

        tenant_service.validar_tenant_activo(tenant)

    # Generar token con tenant_id correcto (usuarios normales)
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.email, "role": user.role.nombre if user.role else None, "tenant_id": tenant.id},
        expires_delta=access_token_expires
    )
    return {"access_token": access_token, "token_type": "bearer"}

@router.post("/setup/create_admin", response_model=UserSchema, status_code=status.HTTP_201_CREATED)
def create_initial_admin(db: Session = Depends(get_db)):
    """
    Endpoint temporal para crear el primer usuario admin.
    Credenciales por defecto: admin@fme.cl / admin
    Solo funciona si NO existen usuarios en la base de datos.
    """
    # Verificar si ya existen usuarios
    if db.query(User).count() > 0:
        raise HTTPException(status_code=400, detail="Users already exist. Setup disabled.")
    
    # Requiere que exista al menos un tenant
    first_tenant = db.query(Tenant).order_by(Tenant.id).first()
    if not first_tenant:
        raise HTTPException(status_code=400, detail="Debe existir al menos un tenant antes de crear el admin inicial.")

    # Crear Rol Admin para el primer tenant si no existe
    admin_role = db.query(Role).filter(
        Role.nombre == "admin",
        Role.tenant_id == first_tenant.id
    ).first()
    if not admin_role:
        admin_role = Role(nombre="admin", descripcion="Administrador del sistema", tenant_id=first_tenant.id)
        db.add(admin_role)
        db.commit()
        db.refresh(admin_role)
    
    # Crear Usuario
    hashed_password = get_password_hash("admin")
    db_user = User(
        email="admin@fme.cl",
        hashed_password=hashed_password,
        nombre_completo="Admin Inicial",
        role_id=admin_role.id,
        tenant_id=first_tenant.id
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

@router.get("/users/me", response_model=UserSchema)
def read_users_me(current_user: Annotated[User, Depends(get_current_active_user)], db: Session = Depends(get_db)):
    """
    Obtiene información del usuario actual incluyendo datos de su tenant.
    """
    # Obtener información del tenant
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    
    # Enrichar el usuario con información del tenant
    user_dict = {
        "id": current_user.id,
        "email": current_user.email,
        "nombre_completo": current_user.nombre_completo,
        "is_active": current_user.is_active,
        "is_superadmin": current_user.is_superadmin,
        "local_defecto_id": current_user.local_defecto_id,
        "tenant_id": current_user.tenant_id,
        "tenant_nombre": tenant.nombre if tenant else None,
        "tenant_dominio": tenant.dominio_principal if tenant else None,
        "role": current_user.role,
        "modulos": sorted(modulos_de_tenant(db, current_user.tenant_id)),
    }

    return user_dict

@router.get("/menu", response_model=List[MenuItem])
def get_user_menu(current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    """
    Obtiene los items de menú permitidos para el rol del usuario actual,
    excluyendo los de módulos que su tenant no tiene contratados.

    Superadmin: además ve todos los ítems de los módulos contratados por el tenant,
    aunque su rol no los tenga asignados (así ve cada módulo apenas se activa).
    Los ítems sin módulo siguen dependiendo de los permisos de su rol.
    """
    role = current_user.role
    if not role and not current_user.is_superadmin:
        return []

    contratados = modulos_de_tenant(db, current_user.tenant_id)
    visibles = [m for m in (role.menus if role else []) if m.modulo is None or m.modulo in contratados]
    if current_user.is_superadmin and contratados:
        ya = {m.id for m in visibles}
        visibles += [
            m for m in db.query(MenuItemModel).filter(MenuItemModel.modulo.in_(list(contratados))).all()
            if m.id not in ya
        ]
    # Ordenar por campo 'orden'
    return sorted(visibles, key=lambda x: x.orden or 0)


# ----------------------------------------------------------------------------- restablecer contraseña
# Públicos (sin sesión). Ver services/restablecer_contrasena.py para el diseño y los límites por usuario.
from pydantic import BaseModel as _BaseModel
import time as _time

_ventanas_ip_restablecer: dict = {}


def _limitar_ip_restablecer(request: Request, accion: str, maximo: int) -> str:
    """Límite por IP en memoria del proceso: frena abuso masivo (fuerza bruta o spam de correos)."""
    ip = (request.headers.get("x-real-ip") or (request.client.host if request.client else "?")).strip()
    clave = f"{accion}:{ip}"
    ahora = _time.monotonic()
    v = [t for t in _ventanas_ip_restablecer.get(clave, []) if ahora - t < 3600]
    if len(v) >= maximo:
        raise HTTPException(status_code=429, detail="Demasiadas solicitudes. Intenta más tarde.")
    v.append(ahora)
    _ventanas_ip_restablecer[clave] = v
    return ip


class _SolicitarRestablecer(_BaseModel):
    email: str


class _ConfirmarRestablecer(_BaseModel):
    email: str
    codigo: str
    nueva_contrasena: str


@router.post("/recuperar-contrasena/solicitar")
def solicitar_restablecer_contrasena(datos: _SolicitarRestablecer, request: Request, db: Session = Depends(get_db)):
    """Envía al correo un código para restablecer la contraseña. Responde lo mismo exista o no la cuenta."""
    from services import restablecer_contrasena as rc
    ip = _limitar_ip_restablecer(request, "solicitar", 10)
    return rc.solicitar(db, datos.email, ip)


@router.post("/recuperar-contrasena/confirmar")
def confirmar_restablecer_contrasena(datos: _ConfirmarRestablecer, request: Request, db: Session = Depends(get_db)):
    """Valida el código y cambia la contraseña."""
    from services import restablecer_contrasena as rc
    _limitar_ip_restablecer(request, "confirmar", 30)
    try:
        return rc.confirmar(db, datos.email, datos.codigo, datos.nueva_contrasena)
    except rc.ErrorRestablecer as e:
        raise HTTPException(status_code=400, detail=str(e))
