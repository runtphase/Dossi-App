"""Enlace con el panel central: lee y aplica la marca y el plan del estudio con firma.

Sin PLATFORM_KEY el estudio no está enlazado y estas rutas no existen."""

import base64
import binascii
import json
import zoneinfo
from functools import wraps
from django.conf import settings
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from studio.signing import HEADER, verify
from .brand import LOGO_MAX_BYTES, StudioForm, logo_type
from studio.modules import KEYS
from .features import usage
from .models import Studio

FIELDS = StudioForm.Meta.fields
MAX_BODY = 600 * 1024


def snapshot(studio):
    data = {name: getattr(studio, name) for name in FIELDS}
    data["logo_version"] = studio.logo_version
    data["has_logo"] = bool(studio.logo_type)
    return data


def signed(view):
    """Solo con PLATFORM_KEY y una firma válida del panel."""
    @csrf_exempt
    @require_http_methods(["GET", "POST"])
    @wraps(view)
    def checked(request):
        key = settings.PLATFORM_KEY
        if not key:
            raise Http404
        if int(request.META.get("CONTENT_LENGTH") or 0) > MAX_BODY:
            return JsonResponse({"error": "El mensaje es demasiado grande."}, status=413)
        body = request.body
        if not verify(key, request.headers.get(HEADER, ""), request.method, request.path, body):
            return JsonResponse({"error": "Firma no válida o vencida."}, status=403)
        return view(request, body)
    return checked


def read_json(body):
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError
    return data


@signed
def brand(request, body):
    studio = Studio.current()
    if request.method == "GET":
        return JsonResponse({"brand": snapshot(studio)})
    try:
        data = read_json(body)
    except ValueError:
        return JsonResponse({"error": "El mensaje no es JSON válido."}, status=400)
    form = StudioForm({name: data.get(name, "") for name in FIELDS}, instance=studio)
    if not form.is_valid():
        return JsonResponse({"error": "Datos no válidos.", "fields": form.errors}, status=400)
    logo = None
    if data.get("logo"):
        try:
            logo = base64.b64decode(data["logo"], validate=True)
        except (binascii.Error, ValueError, TypeError):
            return JsonResponse({"error": "El logotipo no se pudo leer."}, status=400)
        if len(logo) > LOGO_MAX_BYTES or logo_type(logo) is None:
            return JsonResponse(
                {"error": "El logotipo debe ser PNG, JPG o WebP de hasta 300 KB."}, status=400
            )
    studio = form.save(commit=False)
    if logo is not None:
        current = Studio.objects.filter(pk=studio.pk).values_list("logo", flat=True).first()
        if current is None or bytes(current) != logo:
            studio.logo, studio.logo_type = logo, logo_type(logo)
            studio.logo_version += 1
    elif data.get("remove_logo") and studio.logo_type:
        studio.logo, studio.logo_type = None, ""
        studio.logo_version += 1
    studio.save()
    return JsonResponse({"brand": snapshot(Studio.current())})


def plan_snapshot(studio):
    return {
        "modules": studio.modules,
        "timezone": studio.timezone_name,
        "currency": studio.currency,
        "max_members": studio.max_members,
        "max_staff": studio.max_staff,
        "usage": usage(studio),
    }


def limit(value):
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError
    return value


@signed
def config(request, body):
    """Módulos, zona horaria, moneda y límites del plan."""
    studio = Studio.current()
    if request.method == "GET":
        return JsonResponse({"config": plan_snapshot(studio)})
    try:
        data = read_json(body)
    except ValueError:
        return JsonResponse({"error": "El mensaje no es JSON válido."}, status=400)
    errors = {}
    modules = data.get("modules")
    if modules is not None and (not isinstance(modules, list)
                                or any(m not in KEYS for m in modules)):
        errors["modules"] = "Módulos desconocidos."
    zone = str(data.get("timezone") or "")
    if zone and zone not in zoneinfo.available_timezones():
        errors["timezone"] = "Zona horaria desconocida."
    currency = str(data.get("currency") or "").upper()
    if currency and (len(currency) != 3 or not currency.isalpha()):
        errors["currency"] = "Moneda no válida."
    limits = {}
    for name in ("max_members", "max_staff"):
        try:
            limits[name] = limit(data.get(name))
        except ValueError:
            errors[name] = "Debe ser un número entero o vacío."
    if errors:
        return JsonResponse({"error": "Datos no válidos.", "fields": errors}, status=400)
    studio.modules = sorted(set(modules), key=KEYS.index) if modules is not None else None
    studio.timezone_name, studio.currency = zone, currency
    studio.max_members, studio.max_staff = limits["max_members"], limits["max_staff"]
    studio.save(update_fields=["modules", "timezone_name", "currency", "max_members", "max_staff"])
    return JsonResponse({"config": plan_snapshot(Studio.current())})
