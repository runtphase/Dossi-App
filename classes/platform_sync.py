"""Enlace con el panel central: lee y aplica la marca del estudio con firma.

Sin PLATFORM_KEY el estudio no está enlazado y estas rutas no existen."""

import base64
import binascii
import json
from django.conf import settings
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from studio.signing import HEADER, verify
from .brand import LOGO_MAX_BYTES, StudioForm, logo_type
from .models import Studio

FIELDS = StudioForm.Meta.fields
MAX_BODY = 600 * 1024


def snapshot(studio):
    data = {name: getattr(studio, name) for name in FIELDS}
    data["logo_version"] = studio.logo_version
    data["has_logo"] = bool(studio.logo_type)
    return data


@csrf_exempt
@require_http_methods(["GET", "POST"])
def brand(request):
    key = settings.PLATFORM_KEY
    if not key:
        raise Http404
    if int(request.META.get("CONTENT_LENGTH") or 0) > MAX_BODY:
        return JsonResponse({"error": "El mensaje es demasiado grande."}, status=413)
    body = request.body
    if not verify(key, request.headers.get(HEADER, ""), request.method, request.path, body):
        return JsonResponse({"error": "Firma no válida o vencida."}, status=403)
    studio = Studio.current()
    if request.method == "GET":
        return JsonResponse({"brand": snapshot(studio)})
    try:
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError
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
