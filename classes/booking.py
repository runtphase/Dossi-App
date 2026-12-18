"""Reservar y cancelar. La web del alumno y recepción usan estas mismas reglas e
inventario, así que una reserva de mostrador ocupa la misma plaza que una del
celular."""

from datetime import timedelta
from django.db import IntegrityError, transaction
from django.utils import timezone
from . import credits
from .models import Appointment, Policy, Spot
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


def check_pause(user, lesson):
    from .memberships import paused_at

    if paused_at(user, lesson.starts):
        raise BookingError(
            "La membresía está en pausa en esa fecha. Reanúdala para reservar."
        )


@transaction.atomic
def book_lesson(user, lesson, actor, by_staff=False):
    """Inscribe al alumno y descuenta 1 crédito. Recepción puede inscribir fuera de
    la ventana de reserva y aunque el alumno esté bloqueado, pero nunca por encima
    del cupo, sin saldo o en una clase que ya empezó."""
    # SQLite IMMEDIATE serializa los escritores desde el inicio de la transacción.
    # Recepción puede haber leído la clase antes de que cambiara el aforo.
    lesson.refresh_from_db()
    policy = Policy.current()
    if lesson.cancelled or lesson.starts <= timezone.now():
        raise BookingError("La clase ya no admite reservas.")
    if lesson.bookings.filter(user=user, active=True).exists():
        raise BookingError("Ya tiene una reserva en esta clase.")
    check_pause(user, lesson)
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
    booking.refresh_from_db()
    lesson = booking.lesson
    if not booking.active:
        return False
    if lesson.starts <= timezone.now():
        raise BookingError("La clase ya comenzó.")
    if refund is None:
        hours = Policy.current().class_cancel_hours
        refund = lesson.starts - timezone.now() >= timedelta(hours=hours)
    booking.active = False
    booking.spot = None
    booking.save(update_fields=["active", "spot"])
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


def can_change(booking, policy=None, now=None):
    """El alumno puede cambiar de horario mientras podría cancelar sin perder el
    crédito. Recepción puede hacerlo hasta que empiece la clase."""
    policy = policy or Policy.current()
    now = now or timezone.now()
    return booking.active and booking.lesson.starts - now >= timedelta(
        hours=policy.class_cancel_hours
    )


@transaction.atomic
def reschedule(booking, lesson, actor, by_staff=False):
    """Pasa la reserva a otra clase en un solo paso. Devuelve el crédito o libera el
    pase de la original y cobra la nueva con las mismas reglas que una reserva. Si
    algo falla no cambia nada: el alumno conserva su reserva original."""
    policy = Policy.current()
    booking.refresh_from_db()
    lesson.refresh_from_db()
    user, origin = booking.user, booking.lesson
    if not booking.active:
        raise BookingError("Esta reserva ya no está activa.")
    if origin.starts <= timezone.now():
        raise BookingError("La clase original ya comenzó.")
    if lesson.pk == origin.pk:
        raise BookingError("Elige una clase distinta.")
    if not by_staff and not can_change(booking, policy):
        raise BookingError(
            f"Los cambios se hacen con al menos {policy.class_cancel_hours} horas de "
            "anticipación. Contacta con recepción."
        )
    if lesson.cancelled or lesson.starts <= timezone.now():
        raise BookingError("La clase nueva ya no admite reservas.")
    if lesson.bookings.filter(user=user, active=True).exists():
        raise BookingError("Ya tiene una reserva en esa clase.")
    check_pause(user, lesson)
    if not by_staff:
        until = blocked_until(user, policy)
        if until:
            raise BookingError(
                f"Por inasistencias acumuladas no puedes reservar hasta el {when(until)}."
            )
        if window_state(lesson.starts, policy) != "abierta":
            raise BookingError("La reserva de esa clase no está abierta.")
    if lesson.bookings.filter(active=True).count() >= lesson.capacity:
        raise BookingError("Esa clase ya está completa.")
    booking.active = False
    booking.moved_to = lesson
    booking.spot = None
    booking.save(update_fields=["active", "moved_to", "spot"])
    if booking.credits:
        credits.move(
            user, booking.credits, "devolucion", "Cambio de horario",
            actor=actor, booking=booking,
        )
    try:
        new = charge_lesson(
            user, lesson, new_booking(lesson.starts, policy), "Cambio de horario",
            actor, moved_from=origin,
        )
    except credits.InsufficientCredits:
        raise BookingError(
            "La clase nueva no está cubierta por el pase y no hay créditos para pagarla."
        )
    lesson.waitlist.filter(user=user).delete()
    notify(
        user,
        "Cambio de horario confirmado",
        f"{'Recepción cambió tu reserva' if by_staff else 'Cambiaste tu reserva'} de "
        f"{origin.title} del {when(origin.starts)} a {lesson.title} del "
        f"{when(lesson.starts)} con {lesson.coach} en {lesson.room}. "
        f"Se cobró con {payment_label(new)}.",
    )
    promote_waitlist(origin)
    return new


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


def choose_spot(booking, spot, actor, by_staff=False):
    """Asigna el equipo de la reserva (o lo deja sin asignar con `spot=None`). El
    alumno elige hasta que empieza la clase; recepción también durante la clase."""
    lesson = booking.lesson
    if not booking.active:
        raise BookingError("Esta reserva ya no está activa.")
    limit = lesson.starts + timedelta(minutes=lesson.minutes) if by_staff else lesson.starts
    if timezone.now() >= limit:
        raise BookingError("La clase ya comenzó." if not by_staff else "La clase ya terminó.")
    if spot is not None and (spot.room != lesson.room or not spot.active):
        raise BookingError("Ese equipo no está disponible en la sala de esta clase.")
    if booking.spot_id == (spot.pk if spot else None):
        return booking
    booking.spot = spot
    try:
        with transaction.atomic():
            booking.save(update_fields=["spot"])
    except IntegrityError:
        booking.refresh_from_db(fields=["spot"])
        raise BookingError(f"{spot.label} ya está ocupado. Elige otro.")
    if by_staff and actor != booking.user and spot is not None:
        notify(
            booking.user, "Tu lugar en la clase",
            f"Recepción te asignó {spot.kind.lower()} {spot.label} para {lesson.title} del "
            f"{when(lesson.starts)}.",
        )
    return booking
