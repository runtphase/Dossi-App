"""Reglas de agenda: ventana de reserva, conflictos, series, lista de espera y citas."""

from datetime import datetime, timedelta
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.formats import date_format
from .models import Appointment, Booking, Lesson, Policy, Wallet, WaitlistEntry


def when(moment):
    return date_format(timezone.localtime(moment), "l j \\d\\e F · H:i")


def notify(user, subject, body):
    """Envía el correo cuando la transacción se confirma, solo si hay dirección."""
    if not user.email:
        return
    name = settings.STUDIO_NAME
    transaction.on_commit(
        lambda: send_mail(
            f"{name} · {subject}",
            f"{body}\n\n{name}",
            None,
            [user.email],
            fail_silently=True,
        )
    )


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


def promote_waitlist(lesson):
    """Inscribe a los primeros en espera con saldo mientras haya plazas libres."""
    if lesson.cancelled or lesson.starts <= timezone.now():
        return []
    promoted = []
    free = lesson.capacity - active_count(lesson)
    for entry in lesson.waitlist.select_related("user"):
        if free < 1:
            break
        wallet, _ = Wallet.objects.get_or_create(user=entry.user)
        if wallet.credits < 1:
            continue
        Booking.objects.update_or_create(
            user=entry.user,
            lesson=lesson,
            defaults={"active": True, "attended": False},
        )
        wallet.credits -= 1
        wallet.save(update_fields=["credits"])
        entry.delete()
        free -= 1
        promoted.append(entry.user)
        notify(
            entry.user,
            "Tienes lugar en la clase",
            f"Se liberó una plaza y quedaste inscrito en {lesson.title}, "
            f"{when(lesson.starts)}. Se descontó 1 crédito de tu saldo.",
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
        wallet, _ = Wallet.objects.get_or_create(user=booking.user)
        wallet.credits += 1
        wallet.save(update_fields=["credits"])
        refunded += 1
        notify(
            booking.user,
            "Clase cancelada",
            f"El estudio canceló {lesson.title} del {when(lesson.starts)}. "
            "Te devolvimos 1 crédito.",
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
