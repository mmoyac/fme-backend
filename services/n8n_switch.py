"""Interruptor de los webhooks a n8n (correos a clientes y usuarios).

Apagados por defecto: solo se envían si N8N_WEBHOOKS_ACTIVOS=true, que está fijo en
docker-compose.prod.yml. Así un entorno local, un script o los tests nunca envían correos
reales desde la instancia de n8n de producción.
"""
import logging
import os

log = logging.getLogger(__name__)


def webhooks_activos() -> bool:
    return os.getenv("N8N_WEBHOOKS_ACTIVOS", "").strip().lower() in ("1", "true", "si", "sí", "yes")


def bloqueado(nombre: str, payload: dict | None = None) -> bool:
    """True (y lo registra en el log) si el webhook no debe enviarse en este entorno.
    Fuera de producción se registra el contenido para poder probar (p. ej. el enlace o código)."""
    if webhooks_activos():
        return False
    log.warning("Webhook n8n '%s' NO enviado (N8N_WEBHOOKS_ACTIVOS no está activo). Contenido: %s", nombre, payload)
    return True
