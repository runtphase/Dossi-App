"""Reservar y cancelar. La web del alumno y recepción usan estas mismas reglas e
inventario, así que una reserva de mostrador ocupa la misma plaza que una del
celular."""

from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from . import credits
from .models import Appointment, Policy
from .packages import charge_lesson, payment_label
from .waiver import needs_waiver
from .scheduling import (
    blocked_until,
    free_slots,
    new_booking,
    notify,
    promote_waitlist,
    when,
    window_state,
)


class BookingError(Exception):
    pass


class WaiverRequired(BookingError):
    def __init__(self):
        super().__init__("Antes de reservar, acepta el consentimiento del estudio.")


def staff_name(user):
    return user.get_full_name() or user.get_username()


@transaction.atomic
def book_lesson(user, lesson, actor, by_staff=False):
    """Inscribe al alumno y descuenta 1 crédito. Recepción puede inscribir fuera de
    la ventana de reserva y aunque el alumno esté bloqueado, pero nunca por encima
    del cupo, sin saldo o en una clase que ya empezó."""
    policy = Policy.current()
    if lesson.cancelled or lesson.starts <= timezone.now():
        raise BookingError("La clase ya no admite reservas.")
    if lesson.bookings.filter(user=user, active=True).exists():
        raise BookingError("Ya tiene una reserva en esta clase.")
    if not by_staff:
        if needs_waiver(user, policy):
            raise WaiverRequired
        until = blocked_until(user, policy)
        if until:
            raise BookingError(
                f"Por inasistencias acumuladas no puedes reservar hasta el {when(until)}. "
                "Contacta con recepción si crees que es un error."
            )
        if window_state(lesson.starts, policy) != "abierta":
            raise BookingError("La reserva de esta clase no está abierta.")
    if lesson.bookings.filter(active=True).count() >= lesson.capacity:
        raise BookingError("La clase está completa. Puedes unirte a la lista de espera.")
    try:
        booking = charge_lesson(
            user, lesson, new_booking(lesson.starts, policy),
            "Inscripción en recepción" if by_staff else "", actor,
        )
    except credits.InsufficientCredits:
        raise BookingError(
            "Necesita un crédito o un pase vigente. Recepción puede venderle un paquete."
            if by_staff
            else "Necesitas un crédito o un pase vigente. Compra un paquete para reservar."
        )
    lesson.waitlist.filter(user=user).delete()
    notify(
        user,
        "Reserva confirmada",
        f"{'Recepción te inscribió en' if by_staff else 'Reservaste'} {lesson.title} el "
        f"{when(lesson.starts)} con {lesson.coach} en {lesson.room}. "
        f"Se cobró con {payment_label(booking)}.",
    )
    return booking


@transaction.atomic
def cancel_booking(booking, actor, refund=None, reason=""):
    """Cancela una reserva. Sin `refund` se aplica la política del estudio; recepción
    puede decidir devolver o no. Devuelve True si se reembolsó."""
    lesson = booking.lesson
    if not booking.active:
        return False
    if lesson.starts <= timezone.now():
        raise BookingError("La clase ya comenzó.")
    if refund is None:
        hours = Policy.current().class_cancel_hours
        refund = lesson.starts - timezone.now() >= timedelta(hours=hours)
    booking.active = False
    booking.save(update_fields=["active"])
    refund = bool(refund and booking.credits)
    if refund:
        credits.move(
            booking.user, booking.credits, "devolucion", reason or "Cancelación a tiempo",
            actor=actor, booking=booking,
        )
    if actor != booking.user:
        notify(
            booking.user,
            "Reserva cancelada",
            f"Recepción canceló tu reserva de {lesson.title} del {when(lesson.starts)}."
            + (f" Te devolvimos {booking.credits} crédito(s)." if refund else ""),
        )
    promote_waitlist(lesson)
    return refund


@transaction.atomic
def book_appointment(user, service, staff, starts, actor, by_staff=False):
    policy = Policy.current()
    if not by_staff:
        if needs_waiver(user, policy):
            raise WaiverRequired
        until = blocked_until(user, policy)
        if until:
            raise BookingError(
                f"Por inasistencias acumuladas no puedes reservar hasta el {when(until)}. "
                "Contacta con recepción si crees que es un error."
            )
    if starts not in free_slots(service, staff, timezone.localdate(starts), policy):
        raise BookingError("Ese horario ya no está disponible.")
    if credits.balance(user) < service.credits:
        raise BookingError(
            f"Necesita {service.credits} crédito(s). Recepción puede venderle un paquete."
            if by_staff
            else f"Necesitas {service.credits} crédito(s). Compra un paquete para agendar."
        )
    appointment = Appointment.objects.create(
        service=service,
        staff=staff,
        user=user,
        starts=starts,
        minutes=service.minutes,
        credits=service.credits,
        reminded_at=new_booking(starts, policy)["reminded_at"],
    )
    credits.move(
        user, -service.credits, "cita", "Agendada en recepción" if by_staff else "",
        actor=actor, appointment=appointment,
    )
    notify(
        user,
        "Cita confirmada",
        f"{'Recepción agendó' if by_staff else 'Agendaste'} {service.name} con "
        f"{staff_name(staff)} el {when(starts)}.",
    )
    notify(
        staff,
        "Nueva cita",
        f"{staff_name(user)} tiene {service.name} el {when(starts)}.",
    )
    return appointment


@transaction.atomic
def cancel_appointment(appointment, actor, refund=None, reason=""):
    if not appointment.active:
        return False
    if appointment.starts <= timezone.now():
        raise BookingError("La cita ya comenzó.")
    if refund is None:
        hours = Policy.current().appointment_cancel_hours
        refund = appointment.starts - timezone.now() >= timedelta(hours=hours)
    appointment.active = False
    appointment.save(update_fields=["active"])
    if refund:
        credits.move(
            appointment.user, appointment.credits, "devolucion_cita",
            reason or "Cancelación a tiempo", actor=actor, appointment=appointment,
        )
    notify(
        appointment.staff,
        "Cita cancelada",
        f"Se canceló {appointment.service.name} de {staff_name(appointment.user)} del "
        f"{when(appointment.starts)}.",
    )
    if actor != appointment.user:
        notify(
            appointment.user,
            "Cita cancelada",
            f"Recepción canceló {appointment.service.name} del {when(appointment.starts)}."
            + (f" Te devolvimos {appointment.credits} crédito(s)." if refund else ""),
        )
    return refund
