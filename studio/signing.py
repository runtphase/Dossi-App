"""Firma de los mensajes entre el panel central y el portal de cada estudio.

El panel deriva una clave por estudio a partir de su clave maestra; el estudio
la recibe en PLATFORM_KEY. Cada petición lleva la hora y un HMAC del cuerpo."""

import hashlib
import hmac
import time

HEADER = "X-Dossi-Signature"
MAX_SKEW = 300


def derive_key(master, slug, version=1):
    return hmac.new(master.encode(), f"{slug}:{version}".encode(), hashlib.sha256).hexdigest()


def sign(key, method, path, body=b"", now=None):
    moment = int(now if now is not None else time.time())
    message = f"{moment}.{method.upper()}.{path}.".encode() + body
    return f"t={moment},v1={hmac.new(key.encode(), message, hashlib.sha256).hexdigest()}"


def verify(key, header, method, path, body=b"", now=None):
    """Verdadero solo si la firma corresponde a esta petición y es reciente."""
    if not key or not header:
        return False
    parts = dict(item.split("=", 1) for item in header.split(",") if "=" in item)
    try:
        moment = int(parts.get("t", ""))
    except ValueError:
        return False
    current = now if now is not None else time.time()
    if abs(current - moment) > MAX_SKEW:
        return False
    return hmac.compare_digest(sign(key, method, path, body, moment), header)
