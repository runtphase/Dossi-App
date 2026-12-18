"""Check-in con código: el alumno muestra un código de 6 dígitos que vence en
minutos; recepción o el coach lo capturan y queda marcada la asistencia a la
clase que está por empezar o acaba de empezar."""

import secrets
from datetime import timedelta
from django.db import IntegrityError, transaction
from django.utils import timezone
from .models import AccessCode, Booking, CheckIn
from .scheduling import set_attendance

CODE_MINUTES = 5
EARLY = timedelta(minutes=60)
LATE = timedelta(minutes=30)


class CheckInError(Exception):
    pass


def issue_code(user, now=None):
    """Devuelve el código vigente del alumno o le da uno nuevo."""
    now = now or timezone.now()
    current = AccessCode.objects.filter(user=user).first()
    if current and current.expires > now + timedelta(seconds=30):
        return current
    for _ in range(20):
        code = f"{secrets.randbelow(10**6):06d}"
        try:
            with transaction.atomic():
                AccessCode.objects.filter(user=user).delete()
                return AccessCode.objects.create(
                    user=user, code=code, expires=now + timedelta(minutes=CODE_MINUTES)
                )
        except IntegrityError:
            AccessCode.objects.filter(code=code, expires__lte=now).delete()
    raise CheckInError("No pudimos generar un código. Intenta de nuevo.")


def user_for_code(code, now=None):
    now = now or timezone.now()
    code = "".join(ch for ch in str(code) if ch.isdigit())
    found = AccessCode.objects.filter(code=code, expires__gt=now).select_related("user").first()
    if not found:
        raise CheckInError("Código inválido o vencido. Pide al alumno que lo actualice.")
    return found.user


def arriving(now=None):
    """Reservas activas de clases que empiezan pronto o acaban de empezar."""
    now = now or timezone.now()
    return Booking.objects.filter(
        active=True,
        lesson__cancelled=False,
        lesson__starts__gte=now - LATE,
        lesson__starts__lte=now + EARLY,
    ).select_related("lesson", "user")


@transaction.atomic
def check_in(user, actor, method="codigo", lesson=None, now=None):
    """Registra la llegada del alumno a su clase más próxima (o a `lesson`).
    Devuelve (registro, nueva) y lanza CheckInError si no hay clase que marcar."""
    bookings = arriving(now).filter(user=user).order_by("lesson__starts")
    if lesson is not None:
        bookings = bookings.filter(lesson=lesson)
    booking = bookings.first()
    if booking is None:
        where = "esta clase" if lesson is not None else "una clase de la próxima hora"
        raise CheckInError(f"{user.get_full_name() or user.username} no tiene reserva en {where}.")
    existing = CheckIn.objects.filter(booking=booking).first()
    if existing:
        return existing, False
    record = CheckIn.objects.create(user=user, booking=booking, method=method, actor=actor)
    set_attendance(booking, "asistio", actor)
    AccessCode.objects.filter(user=user).delete()
    return record, True


def by_code(code, actor, method, lesson=None, now=None):
    return check_in(user_for_code(code, now), actor, method=method, lesson=lesson, now=now)


def today(now=None):
    now = now or timezone.now()
    return CheckIn.objects.filter(created__date=timezone.localdate(now)).select_related(
        "user", "booking__lesson", "actor"
    )
