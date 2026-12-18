"""Inicio del alumno: lo que necesita ver al abrir el portal, arriba de la agenda."""

from django.utils import timezone
from . import credits, packages
from .checkin import arriving
from .models import Appointment, Booking, Policy, Studio
from .waiver import needs_waiver


def member_home(user, now=None):
    if not user.is_authenticated or user.is_staff:
        return None
    now = now or timezone.now()
    studio = Studio.current()
    booking = (
        Booking.objects.filter(user=user, active=True, lesson__starts__gt=now,
                               lesson__cancelled=False)
        .select_related("lesson").order_by("lesson__starts").first()
    )
    appointment = (
        Appointment.objects.filter(user=user, active=True, starts__gt=now)
        .select_related("service").order_by("starts").first()
        if studio.has("citas") else None
    )
    upcoming = None
    if booking and (not appointment or booking.lesson.starts <= appointment.starts):
        upcoming = {"title": booking.lesson.title, "starts": booking.lesson.starts,
                    "where": booking.lesson.room, "url": f"/clases/{booking.lesson_id}/"}
    elif appointment:
        upcoming = {"title": appointment.service.name, "starts": appointment.starts,
                    "where": "Cita", "url": "/reservas/"}
    pass_ = packages.active_pass(user, now)
    notices = []
    if needs_waiver(user, Policy.current()):
        notices.append(("Firma el consentimiento antes de tu primera clase.", "/cuenta/consentimiento/"))
    if studio.has("paquetes"):
        for membership in user.memberships.filter(status="activa").select_related("renewal"):
            if membership.renewal_id:
                notices.append((f"Tu renovación de {membership.package.name} está por pagar.",
                                "/cuenta/membresia/"))
            elif membership.paused(now):
                notices.append((membership.state(now) + ".", "/cuenta/membresia/"))
    return {
        "name": user.first_name or user.username,
        "upcoming": upcoming,
        "balance": credits.balance(user),
        "pass": pass_,
        "check_in": studio.has("acceso") and arriving(now).filter(user=user).exists(),
        "notices": notices,
    }
