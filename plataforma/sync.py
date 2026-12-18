"""Llamadas del panel al portal de un estudio: salud y marca, siempre firmadas."""

import base64
import json
import urllib.error
import urllib.request
from django.conf import settings
from django.utils import timezone
from studio.signing import HEADER, sign
from .models import BRAND_FIELDS, PORTAL_NAMES, BrandVersion

TIMEOUT = 8
BRAND_PATH = "/plataforma/marca/"
CONFIG_PATH = "/plataforma/configuracion/"


class SyncError(Exception):
    pass


def base_url(tenant):
    url = tenant.service_url.rstrip("/")
    if not url:
        raise SyncError("Este estudio todavía no tiene un portal enlazado.")
    if not url.startswith("https://") and not (settings.DEBUG and url.startswith("http://")):
        raise SyncError("La URL del portal debe empezar por https://.")
    return url


def call(tenant, method, path, payload=None, signed=True):
    body = json.dumps(payload).encode() if payload is not None else b""
    request = urllib.request.Request(base_url(tenant) + path, data=body or None, method=method)
    if signed:
        request.add_header(HEADER, sign(tenant.link_key, method, path, body))
    if body:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.read(1024 * 1024)
    except urllib.error.HTTPError as error:
        try:
            reason = json.loads(error.read(4096)).get("error", "")
        except (ValueError, AttributeError):
            reason = ""
        if error.code == 404 and signed:
            reason = "El portal no tiene clave de enlace (PLATFORM_KEY)."
        elif error.code == 403 and signed:
            reason = "El portal rechazó la firma: revisa la clave de enlace."
        raise SyncError(reason or f"El portal respondió {error.code}.")
    except (urllib.error.URLError, OSError, ValueError):
        raise SyncError("No se pudo conectar con el portal.")


def check_health(tenant):
    try:
        call(tenant, "GET", "/health/", signed=False)
        tenant.healthy, tenant.check_detail = True, "Responde correctamente."
    except SyncError as error:
        tenant.healthy, tenant.check_detail = False, str(error)[:200]
    tenant.checked_at = timezone.now()
    tenant.save(update_fields=["healthy", "check_detail", "checked_at"])
    return tenant.healthy


def portal_payload(tenant):
    data = {PORTAL_NAMES.get(name, name): getattr(tenant, name) for name in BRAND_FIELDS}
    if tenant.logo_type and tenant.logo:
        data["logo"] = base64.b64encode(bytes(tenant.logo)).decode()
    else:
        data["remove_logo"] = True
    return data


def publish_brand(tenant, actor):
    """Envía la marca al portal y guarda la versión publicada."""
    call(tenant, "POST", BRAND_PATH, portal_payload(tenant))
    tenant.brand_published = timezone.now()
    tenant.save(update_fields=["brand_published"])
    return BrandVersion.objects.create(
        tenant=tenant, actor=actor, data=tenant.brand_data(),
        logo=bytes(tenant.logo) if tenant.logo_type and tenant.logo else None,
        logo_type=tenant.logo_type,
    )


def live_brand(tenant):
    """Marca que el portal muestra ahora, con los nombres de campo del panel."""
    try:
        live = json.loads(call(tenant, "GET", BRAND_PATH))["brand"]
    except (ValueError, KeyError, TypeError):
        raise SyncError("El portal devolvió una respuesta que no se pudo leer.")
    return {name: live.get(PORTAL_NAMES.get(name, name), "") for name in BRAND_FIELDS}


def read_config(raw):
    try:
        return json.loads(raw)["config"]
    except (ValueError, KeyError, TypeError):
        raise SyncError("El portal devolvió una respuesta que no se pudo leer.")


def apply_plan(tenant):
    """Envía módulos, zona, moneda y límites al portal y guarda el uso que devuelve."""
    live = read_config(call(tenant, "POST", CONFIG_PATH, tenant.plan_data()))
    tenant.plan_applied = timezone.now()
    tenant.usage = live.get("usage")
    tenant.save(update_fields=["plan_applied", "usage"])
    return live


def refresh_usage(tenant):
    live = read_config(call(tenant, "GET", CONFIG_PATH))
    tenant.usage = live.get("usage")
    tenant.save(update_fields=["usage"])
    return live
