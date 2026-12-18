"""Lo que el plan del estudio activa: módulos, zona horaria y límites.

El panel central lo fija con una petición firmada (ver platform_sync). Sin plan
fijado, el portal se comporta como siempre: todos los módulos y la zona de
STUDIO_TIMEZONE."""

import zoneinfo
from datetime import timedelta
from functools import wraps
from django.contrib.auth import get_user_model
from django.http import Http404
from django.utils import timezone
from .models import Booking, Purchase, Studio


def feature(module):
    """Vista que solo existe si el estudio tiene contratado el módulo."""
    def wrap(view):
        @wraps(view)
        def guarded(request, *args, **kwargs):
            if not Studio.current().has(module):
                raise Http404
            return view(request, *args, **kwargs)
        return guarded
    return wrap


def studio_zone(studio=None):
    studio = studio or Studio.current()
    if studio.timezone_name:
        try:
            return zoneinfo.ZoneInfo(studio.timezone_name)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):
            return None
    return None


def activate_studio_timezone():
    zone = studio_zone()
    if zone:
        timezone.activate(zone)
    else:
        timezone.deactivate()


class StudioTimezoneMiddleware:
    """Muestra fechas y horas en la zona del estudio que fijó el panel."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        activate_studio_timezone()
        try:
            return self.get_response(request)
        finally:
            timezone.deactivate()


def active_members(days=30):
    """Alumnos con una clase reservada desde hace 30 días en adelante, o con una
    compra en ese plazo: lo que cuenta el plan."""
    since = timezone.now() - timedelta(days=days)
    users = get_user_model().objects.filter(is_staff=False, is_active=True)
    booked = Booking.objects.filter(active=True, lesson__starts__gte=since).values("user")
    bought = Purchase.objects.filter(created__gte=since).values("user")
    return users.filter(pk__in=booked).union(users.filter(pk__in=bought)).count()


def staff_accounts():
    return get_user_model().objects.filter(is_staff=True, is_active=True).count()


def usage(studio=None):
    from .setup import progress

    studio = studio or Studio.current()
    return {
        "active_members": active_members(),
        "max_members": studio.max_members,
        "staff": staff_accounts(),
        "max_staff": studio.max_staff,
        "setup": progress(studio),
    }


def staff_full(studio=None):
    studio = studio or Studio.current()
    return studio.max_staff is not None and staff_accounts() >= studio.max_staff
