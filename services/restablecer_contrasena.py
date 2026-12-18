"""Restablecer la contraseña de un usuario del backoffice con un código de 6 dígitos enviado por correo.

Mismo diseño que `services/verificacion_email.py`:
- `solicitar`: si el correo es de un usuario activo (no superadmin) con tenant activo, genera un código (se guarda
  solo su HMAC), vence en 15 min, anula los anteriores y lo envía por n8n (webhook `restablecer-contrasena`).
  Límites: 1 envío por minuto y 5 por hora por usuario. La respuesta es SIEMPRE la misma (exista o no el correo,
  o esté limitado) para no revelar qué correos tienen cuenta.
- `confirmar`: máximo 5 intentos por código; si es correcto cambia la contraseña y el código queda usado.
En desarrollo (ENTORNO != produccion) el código también se escribe en el log, para probar sin n8n.
"""
import hashlib
import hmac
import logging
import os
import secrets
import threading
from datetime import datetime, timedelta, timezone

import httpx

from services.n8n_switch import bloqueado
from sqlalchemy import func
from sqlalchemy.orm import Session

from database.models import RestablecimientoContrasena, Tenant, User
from services.pasarelas import config
from utils.security import get_password_hash

log = logging.getLogger(__name__)

N8N_WEBHOOK_RESTABLECER_CONTRASENA = os.getenv(
    "N8N_WEBHOOK_RESTABLECER_CONTRASENA", "https://n8n.effi4tech.cl/webhook/restablecer-contrasena")
MINUTOS_CODIGO = 15
MAX_INTENTOS = 5
ESPERA_REENVIO_S = 60
MAX_ENVIOS_HORA = 5
LARGO_MINIMO = 8

RESPUESTA_SOLICITUD = {
    "enviado": True,
    "mensaje": "Si el correo corresponde a una cuenta, te enviamos un código para restablecer la contraseña.",
    "minutos": MINUTOS_CODIGO,
    "reenviar_en": ESPERA_REENVIO_S,
}


class ErrorRestablecer(ValueError):
    pass


def _secreto() -> bytes:
    base = os.getenv("SECRET_KEY") or os.getenv("JWT_SECRET_KEY") or "fme-desarrollo"
    return hashlib.sha256(f"restablecer-contrasena:{base}".encode()).digest()


def _hash_codigo(user_id: int, codigo: str) -> str:
    return hmac.new(_secreto(), f"{user_id}:{codigo}".encode(), hashlib.sha256).hexdigest()


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _usuario(db: Session, email: str) -> User | None:
    """Usuario activo del backoffice para ese correo (el email de `users` es único). Excluye superadmin."""
    email = (email or "").strip().lower()
    if not email:
        return None
    user = db.query(User).filter(func.lower(User.email) == email).first()
    if not user or not user.is_active or user.is_superadmin:
        return None
    tenant = db.get(Tenant, user.tenant_id)
    if not tenant or getattr(tenant, "activo", True) is False:
        return None
    return user


def _post(payload: dict) -> None:
    if bloqueado("restablecer-contrasena", payload):
        return
    try:
        with httpx.Client(timeout=10) as c:
            r = c.post(N8N_WEBHOOK_RESTABLECER_CONTRASENA, json=payload)
            if r.status_code >= 400:
                log.warning("Webhook restablecer-contrasena respondió %s", r.status_code)
    except Exception as e:   # noqa: BLE001
        log.warning("Webhook restablecer-contrasena falló: %s", e)


def solicitar(db: Session, email: str, ip: str | None) -> dict:
    user = _usuario(db, email)
    if not user:
        return RESPUESTA_SOLICITUD
    ahora = _ahora()
    recientes = (db.query(RestablecimientoContrasena)
                 .filter(RestablecimientoContrasena.user_id == user.id,
                         RestablecimientoContrasena.created_at > ahora - timedelta(hours=1))
                 .order_by(RestablecimientoContrasena.created_at.desc()).all())
    if recientes and (ahora - recientes[0].created_at).total_seconds() < ESPERA_REENVIO_S:
        return RESPUESTA_SOLICITUD
    if len(recientes) >= MAX_ENVIOS_HORA:
        log.warning("Restablecer contraseña: límite por hora alcanzado para user_id=%s", user.id)
        return RESPUESTA_SOLICITUD
    for r in recientes:
        if not r.usado_en:
            r.anulado = True
    codigo = f"{secrets.randbelow(1_000_000):06d}"
    db.add(RestablecimientoContrasena(user_id=user.id, codigo_hash=_hash_codigo(user.id, codigo),
                                      expira_en=ahora + timedelta(minutes=MINUTOS_CODIGO), ip=(ip or "")[:64]))
    db.commit()
    tenant = db.get(Tenant, user.tenant_id)
    payload = {"email": user.email, "nombre": user.nombre_completo or "", "codigo": codigo,
               "minutos": MINUTOS_CODIGO, "empresa": tenant.nombre if tenant else ""}
    if not config.es_produccion():
        log.warning("🔐 [DESARROLLO] Código para restablecer contraseña de %s: %s", user.email, codigo)
    threading.Thread(target=_post, args=(payload,), daemon=True).start()
    return RESPUESTA_SOLICITUD


def confirmar(db: Session, email: str, codigo: str, nueva_contrasena: str) -> dict:
    nueva_contrasena = nueva_contrasena or ""
    if len(nueva_contrasena) < LARGO_MINIMO:
        raise ErrorRestablecer(f"La contraseña debe tener al menos {LARGO_MINIMO} caracteres.")
    codigo = (codigo or "").strip()
    user = _usuario(db, email)
    r = None
    if user:
        r = (db.query(RestablecimientoContrasena)
             .filter(RestablecimientoContrasena.user_id == user.id,
                     RestablecimientoContrasena.anulado.is_(False), RestablecimientoContrasena.usado_en.is_(None))
             .order_by(RestablecimientoContrasena.created_at.desc()).with_for_update().first())
    if not r or r.expira_en <= _ahora():
        raise ErrorRestablecer("El código expiró o no es válido. Pide uno nuevo.")
    if r.intentos >= MAX_INTENTOS:
        raise ErrorRestablecer("Superaste los intentos permitidos. Pide un código nuevo.")
    r.intentos += 1
    if not (codigo.isdigit() and len(codigo) == 6 and hmac.compare_digest(r.codigo_hash, _hash_codigo(user.id, codigo))):
        restantes = MAX_INTENTOS - r.intentos
        if restantes <= 0:
            r.anulado = True
        db.commit()
        raise ErrorRestablecer("Código incorrecto." + (f" Te quedan {restantes} intentos." if restantes > 0
                                                       else " Pide un código nuevo."))
    r.usado_en = _ahora()
    user.hashed_password = get_password_hash(nueva_contrasena)
    db.commit()
    log.info("Contraseña restablecida para user_id=%s", user.id)
    return {"restablecida": True}
