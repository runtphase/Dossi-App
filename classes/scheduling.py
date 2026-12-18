"""Reglas de agenda: ventana de reserva, conflictos, series, lista de espera y citas."""

from datetime import datetime, timedelta
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.formats import date_format
from . import brand, credits
from .models import Appointment, Booking, CheckIn, Lesson, Penalty, Policy


def when(moment):
    return date_format(timezone.localtime(moment), "l j \\d\\e F · H:i")


def notify(user, subject, body, kind="general"):
    """Guarda el aviso en el portal y lo envía por correo cuando la transacción se
    confirma, si hay dirección y la persona no apagó ese tipo de correo."""
    from .models import Notice, StudentProfile

    emailed = bool(user.email)
    if emailed and kind in OPTIONAL_EMAIL:
        profile = StudentProfile.objects.filter(user=user).first()
        emailed = not profile or getattr(profile, OPTIONAL_EMAIL[kind])
    Notice.objects.create(user=user, kind=kind, subject=subject[:150], body=body, emailed=emailed)
    if not emailed:
        return
    full_subject, full_body = brand.subject(subject), brand.body(body)
    transaction.on_commit(
        lambda: send_mail(
            full_subject,
            full_body,
            None,
            [user.email],
            fail_silently=True,
        )
    )


OPTIONAL_EMAIL = {"recordatorio": "email_reminders", "aviso": "email_notices"}


def local_moment(day, time):
    return timezone.make_aware(datetime.combine(day, time))


def window(starts, policy):
    """Devuelve el momento en que abre y en que cierra la reserva."""
    return (
        starts - timedelta(days=policy.booking_opens_days),
        starts - timedelta(minutes=policy.booking_closes_minutes),
    )


def window_state(starts, policy, now=None):
    """'abierta', 'pronto' (aún no abre) o 'cerrada'."""
    now = now or timezone.now()
    opens, closes = window(starts, policy)
    if now < opens:
        return "pronto"
    if now >= closes or now >= starts:
        return "cerrada"
    return "abierta"


def active_count(lesson):
    return lesson.bookings.filter(active=True).count()


def overlaps(start, minutes, other_start, other_minutes):
    return start < other_start + timedelta(minutes=other_minutes) and (
        other_start < start + timedelta(minutes=minutes)
    )


def conflicts(starts, minutes, room, coach_account, exclude=None):
    """Clases o citas que ocupan la misma sala o coach en ese horario."""
    day_start = starts - timedelta(days=1)
    day_end = starts + timedelta(minutes=minutes) + timedelta(days=1)
    lessons = Lesson.objects.filter(
        cancelled=False, starts__gt=day_start, starts__lt=day_end
    )
    if exclude:
        lessons = lessons.exclude(pk=exclude)
    found = []
    for other in lessons:
        if not overlaps(starts, minutes, other.starts, other.minutes):
            continue
        if room and other.room.strip().lower() == room.strip().lower():
            found.append(f"La sala {other.room} ya tiene «{other}» a las "
                         f"{timezone.localtime(other.starts):%H:%M}.")
        elif coach_account and other.coach_account_id == coach_account.pk:
            found.append(f"El coach ya imparte «{other}» a las "
                         f"{timezone.localtime(other.starts):%H:%M}.")
    if coach_account:
        for appt in Appointment.objects.filter(
            staff=coach_account, active=True, starts__gt=day_start, starts__lt=day_end
        ):
            if overlaps(starts, minutes, appt.starts, appt.minutes):
                found.append(f"El coach tiene una cita a las "
                             f"{timezone.localtime(appt.starts):%H:%M}.")
    return found


@transaction.atomic
def promote_waitlist(lesson):
    """Inscribe a los primeros en espera con saldo o pase mientras haya plazas."""
    from .packages import charge_lesson, payment_label

    lesson.refresh_from_db()
    if lesson.cancelled or lesson.starts <= timezone.now():
        return []
    promoted = []
    policy = Policy.current()
    free = lesson.capacity - active_count(lesson)
    for entry in lesson.waitlist.select_related("user"):
        if free < 1:
            break
        if blocked_until(entry.user, policy):
            continue
        try:
            booking = charge_lesson(
                entry.user, lesson, new_booking(lesson.starts, policy),
                "Desde la lista de espera",
            )
        except credits.InsufficientCredits:
            continue
        entry.delete()
        free -= 1
        promoted.append(entry.user)
        notify(
            entry.user,
            "Tienes lugar en la clase",
            f"Se liberó una plaza y quedaste inscrito en {lesson.title}, "
            f"{when(lesson.starts)}. Se cobró con {payment_label(booking)}.",
        )
    return promoted


def cancel_lesson(lesson):
    """El estudio cancela la clase: devuelve créditos y avisa a los inscritos."""
    if lesson.cancelled:
        return 0
    lesson.cancelled = True
    lesson.save(update_fields=["cancelled"])
    refunded = 0
    for booking in lesson.bookings.filter(active=True).select_related("user"):
        booking.active = False
        booking.save(update_fields=["active"])
        if booking.credits:
            credits.move(
                booking.user, booking.credits, "devolucion",
                "Clase cancelada por el estudio", booking=booking,
            )
        refunded += 1
        notify(
            booking.user,
            "Clase cancelada",
            f"El estudio canceló {lesson.title} del {when(lesson.starts)}. "
            + (
                f"Te devolvimos {booking.credits} crédito(s)."
                if booking.credits
                else "Tu pase no se descontó."
            ),
        )
    for entry in lesson.waitlist.select_related("user"):
        notify(
            entry.user,
            "Clase cancelada",
            f"El estudio canceló {lesson.title} del {when(lesson.starts)}. "
            "Saliste de la lista de espera.",
        )
    lesson.waitlist.all().delete()
    return refunded


CHANGE_FIELDS = {"starts": "horario", "coach": "coach", "room": "sala", "minutes": "duración"}


def notify_change(lesson, before):
    """Avisa a los inscritos si cambian horario, coach, sala o duración."""
    changed = [
        label for field, label in CHANGE_FIELDS.items()
        if getattr(before, field) != getattr(lesson, field)
    ]
    if not changed or lesson.cancelled:
        return
    if before.starts != lesson.starts:
        lesson.bookings.filter(active=True).update(reminded_at=None)
    for booking in lesson.bookings.filter(active=True).select_related("user"):
        notify(
            booking.user,
            "Cambio en tu clase",
            f"Cambió {', '.join(changed)} de {lesson.title}. Ahora es el "
            f"{when(lesson.starts)} con {lesson.coach} en {lesson.room}, "
            f"{lesson.minutes} min. Tu reserva sigue activa.",
        )


SERIES_FIELDS = ["title", "mode", "coach", "coach_account", "room", "minutes",
                 "online_url"]


@transaction.atomic
def sync_series(series):
    """Crea, actualiza o retira las clases futuras para que coincidan con la serie.

    Las fechas modificadas individualmente se respetan. Una fecha retirada de la
    serie que ya tiene reservas no se borra: queda en la agenda para que recepción
    la cancele o la mantenga.
    """
    now = timezone.now()
    today = timezone.localdate()
    days = set()
    day = max(series.first_day, today)
    while day <= series.last_day:
        if day.weekday() in series.day_numbers():
            days.add(day)
        day += timedelta(days=1)
    result = {"created": 0, "updated": 0, "removed": 0, "kept": [], "skipped": []}
    existing = {}
    for lesson in series.lessons.filter(starts__gt=now, cancelled=False):
        local_day = timezone.localdate(lesson.starts)
        if local_day in days and local_day not in existing:
            existing[local_day] = lesson
        elif active_count(lesson):
            result["kept"].append(lesson)
        else:
            lesson.delete()
            result["removed"] += 1
    for day in sorted(days):
        starts = local_moment(day, series.time)
        lesson = existing.get(day)
        if lesson and lesson.custom:
            continue
        if starts <= now:
            continue
        clash = conflicts(
            starts, series.minutes, series.room, series.coach_account,
            exclude=lesson.pk if lesson else None,
        )
        if clash:
            result["skipped"].append(f"{date_format(day, 'D j M')}: {clash[0]}")
            continue
        if lesson is None:
            Lesson.objects.create(
                series=series,
                starts=starts,
                capacity=series.capacity,
                **{field: getattr(series, field) for field in SERIES_FIELDS},
            )
            result["created"] += 1
            continue
        before = Lesson.objects.get(pk=lesson.pk)
        for field in SERIES_FIELDS:
            setattr(lesson, field, getattr(series, field))
        lesson.starts = starts
        lesson.capacity = max(series.capacity, active_count(lesson))
        if any(getattr(before, f) != getattr(lesson, f)
               for f in SERIES_FIELDS + ["starts", "capacity"]):
            lesson.save()
            notify_change(lesson, before)
            promote_waitlist(lesson)
            result["updated"] += 1
    return result


def staff_busy(staff, day_start, day_end):
    """Intervalos (inicio, minutos) en los que el coach ya está ocupado."""
    busy = [
        (lesson.starts, lesson.minutes)
        for lesson in Lesson.objects.filter(
            coach_account=staff, cancelled=False,
            starts__gt=day_start - timedelta(days=1), starts__lt=day_end,
        )
    ]
    busy += [
        (appt.starts, appt.minutes)
        for appt in Appointment.objects.filter(
            staff=staff, active=True,
            starts__gt=day_start - timedelta(days=1), starts__lt=day_end,
        )
    ]
    return busy


def free_slots(service, staff, day, policy=None):
    """Horarios libres del coach para el servicio en un día local."""
    policy = policy or Policy.current()
    now = timezone.now()
    day_start = local_moment(day, datetime.min.time())
    day_end = day_start + timedelta(days=1)
    busy = staff_busy(staff, day_start, day_end)
    step = timedelta(minutes=policy.slot_minutes)
    slots = []
    for block in staff.availability.filter(weekday=day.weekday()):
        moment = local_moment(day, block.start)
        block_end = local_moment(day, block.end)
        while moment + timedelta(minutes=service.minutes) <= block_end:
            if window_state(moment, policy, now) == "abierta" and not any(
                overlaps(moment, service.minutes, start, minutes)
                for start, minutes in busy
            ) and moment not in slots:
                slots.append(moment)
            moment += step
    return sorted(slots)


def lessons_with_places(queryset):
    lessons = list(
        queryset.annotate(used=Count("bookings", filter=Q(bookings__active=True)))
    )
    for lesson in lessons:
        lesson.free = max(lesson.capacity - lesson.used, 0)
    return lessons


def reminder_mark(starts, policy, now=None):
    """Si la sesión empieza dentro del plazo del recordatorio, la confirmación
    ya cumple esa función y no se envía otro aviso."""
    now = now or timezone.now()
    hours = policy.reminder_hours
    return now if hours and starts - now <= timedelta(hours=hours) else None


def new_booking(starts, policy):
    return {
        "active": True,
        "attended": False,
        "no_show": False,
        "reminded_at": reminder_mark(starts, policy),
        "spot": None,
    }


def send_reminders(now=None):
    """Envía los recordatorios pendientes. Es idempotente: cada reserva o cita se
    marca al enviarse y un cambio de horario vuelve a dejarla pendiente."""
    now = now or timezone.now()
    policy = Policy.current()
    if not policy.reminder_hours:
        return 0
    horizon = now + timedelta(hours=policy.reminder_hours)
    sent = 0
    bookings = Booking.objects.filter(
        active=True,
        reminded_at__isnull=True,
        lesson__cancelled=False,
        lesson__starts__gt=now,
        lesson__starts__lte=horizon,
    ).values_list("pk", flat=True)
    for pk in list(bookings):
        with transaction.atomic():
            booking = (
                Booking.objects.select_related("lesson", "user")
                .filter(pk=pk, active=True, reminded_at__isnull=True)
                .first()
            )
            if booking is None:
                continue
            booking.reminded_at = now
            booking.save(update_fields=["reminded_at"])
            lesson = booking.lesson
            link = f"\nEnlace para unirte en línea: {lesson.online_url}" if lesson.online_url else ""
            notify(
                booking.user,
                "Recordatorio de tu clase",
                f"Te esperamos en {lesson.title} el {when(lesson.starts)} con "
                f"{lesson.coach} en {lesson.room}.{link}\n\n"
                f"{cancel_terms(policy.class_cancel_hours, 1, policy)}",
                kind="recordatorio",
            )
            sent += 1
    appointments = Appointment.objects.filter(
        active=True, reminded_at__isnull=True, starts__gt=now, starts__lte=horizon
    ).values_list("pk", flat=True)
    for pk in list(appointments):
        with transaction.atomic():
            appt = (
                Appointment.objects.select_related("service", "staff", "user")
                .filter(pk=pk, active=True, reminded_at__isnull=True)
                .first()
            )
            if appt is None:
                continue
            appt.reminded_at = now
            appt.save(update_fields=["reminded_at"])
            coach = appt.staff.get_full_name() or appt.staff.get_username()
            notify(
                appt.user,
                "Recordatorio de tu cita",
                f"Te esperamos en {appt.service.name} el {when(appt.starts)} con "
                f"{coach}.\n\n"
                f"{cancel_terms(policy.appointment_cancel_hours, appt.credits, policy)}",
                kind="recordatorio",
            )
            sent += 1
    return sent


def cancel_terms(hours, credits, policy):
    text = (
        f"Si no puedes asistir, cancela con al menos {hours} horas de anticipación "
        f"para recuperar {'tu crédito' if credits == 1 else 'tus créditos'}."
    )
    if policy.no_show_credits:
        text += (
            f" Si no te presentas sin cancelar se descuentan {policy.no_show_credits} "
            "crédito(s) adicionales."
        )
    return text


def blocked_until(user, policy=None, now=None):
    """Fecha hasta la que el alumno no puede reservar por inasistencias, o None."""
    policy = policy or Policy.current()
    if not policy.no_show_limit:
        return None
    now = now or timezone.now()
    recent = list(
        Penalty.objects.filter(
            user=user,
            waived=False,
            created__gte=now - timedelta(days=policy.no_show_window_days),
        ).values_list("created", flat=True)
    )
    if len(recent) < policy.no_show_limit:
        return None
    until = max(recent) + timedelta(days=policy.no_show_block_days)
    return until if until > now else None


STATES = {"asistio", "falta", "pendiente"}


def attendance_state(record):
    if record.no_show:
        return "falta"
    return "asistio" if record.attended else "pendiente"


@transaction.atomic
def set_attendance(record, state, actor):
    """Marca asistencia, inasistencia o la deja pendiente en una reserva o cita.

    Al marcar inasistencia se registra la penalización y se descuentan los
    créditos que fije el estudio. Al deshacerla se condona y se devuelven.
    """
    if state not in STATES or state == attendance_state(record):
        return
    policy = Policy.current()
    kind = "booking" if isinstance(record, Booking) else "appointment"
    if record.no_show:
        for penalty in Penalty.objects.filter(waived=False, **{kind: record}):
            waive(penalty, actor)
    record.attended = state == "asistio"
    record.no_show = state == "falta"
    record.save(update_fields=["attended", "no_show"])
    if kind == "booking" and not record.attended:
        CheckIn.objects.filter(booking=record).delete()
    if not record.no_show:
        return
    charged = min(policy.no_show_credits, credits.balance(record.user))
    credits.move(record.user, -charged, "inasistencia", actor=actor, **{kind: record})
    Penalty.objects.create(
        user=record.user, credits=charged, created_by=actor, **{kind: record}
    )
    session = (
        f"{record.lesson.title} del {when(record.lesson.starts)}"
        if kind == "booking"
        else f"{record.service.name} del {when(record.starts)}"
    )
    body = f"Registramos que no asististe a {session}."
    if charged:
        body += f" Se descontaron {charged} crédito(s) de tu saldo."
    until = blocked_until(record.user, policy)
    if until:
        body += (
            f" Acumulaste {policy.no_show_limit} inasistencias y no podrás reservar "
            f"hasta el {when(until)}."
        )
    notify(record.user, "Inasistencia registrada", body + " Si es un error, contacta con recepción.")


@transaction.atomic
def waive(penalty, actor):
    if penalty.waived:
        return
    penalty.waived = True
    penalty.waived_by = actor
    penalty.save(update_fields=["waived", "waived_by"])
    credits.move(
        penalty.user,
        penalty.credits,
        "condonacion",
        actor=actor,
        booking=penalty.booking,
        appointment=penalty.appointment,
    )
