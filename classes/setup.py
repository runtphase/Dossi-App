"""Puesta en marcha del estudio: lo mínimo para abrir el portal a sus alumnos.
Se calcula con los datos, sin estado propio, y el panel central lo recibe en el uso."""

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from .models import Lesson, Package, Series, Studio


def steps(studio=None):
    studio = studio or Studio.current()
    users = get_user_model().objects.filter(is_active=True)
    items = [
        ("marca", "Marca", "Color de acento y logotipo.",
         studio.accent.lower() != "#212320" or studio.logo_version > 0, reverse("studio_brand")),
        ("contacto", "Contacto", "Dirección y un medio de contacto para los alumnos.",
         bool(studio.address and (studio.whatsapp or studio.email or studio.phone)),
         reverse("studio_brand")),
        ("agenda", "Primera clase", "Una clase o serie semanal en la agenda.",
         Series.objects.exists() or Lesson.objects.filter(starts__gte=timezone.now()).exists(),
         reverse("manage_new", args=["series"])),
    ]
    if studio.has("paquetes"):
        items.append(("catalogo", "Primer paquete", "Algo que vender: créditos, pase o membresía.",
                      Package.objects.filter(active=True).exists(),
                      reverse("manage_new", args=["paquetes"])))
    items += [
        ("equipo", "Equipo", "Una cuenta para recepción o un coach, además de la titular.",
         users.filter(is_staff=True).count() > 1
         or users.filter(teaching_lessons__isnull=False).exists(),
         reverse("manage_accounts")),
        ("alumnos", "Primer alumno", "Que alguien se registre o darlo de alta en recepción.",
         users.filter(is_staff=False, is_superuser=False, teaching_lessons__isnull=True).exists(),
         reverse("students")),
    ]
    return [
        {"key": key, "title": title, "hint": hint, "done": done, "url": url}
        for key, title, hint, done, url in items
    ]


def progress(studio=None):
    items = steps(studio)
    return {"done": sum(item["done"] for item in items), "total": len(items),
            "pending": [item["title"] for item in items if not item["done"]]}
