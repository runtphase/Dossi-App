"""Calendario: archivos .ics y enlaces de suscripción (RFC 5545).

Cada cuenta tiene un enlace secreto. El alumno ve sus reservas y citas; el
coach, además, las clases que imparte y las citas que da; recepción, con
permiso para ver clases, puede suscribirse a la agenda completa del estudio.
Los eventos no llevan nombres de otros alumnos salvo el nombre de pila en las
citas del coach, porque el enlace puede terminar compartido.
"""

import secrets
from datetime import timedelta, timezone as dt_timezone
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from .models import Appointment, Booking, CalendarFeed, Lesson, Studio

PAST_DAYS = 30
STUDIO_DAYS = 60
MAX_EVENTS = 500


def feed_for(user):
    feed = CalendarFeed.objects.filter(user=user).first()
    if feed is None:
        feed, _ = CalendarFeed.objects.get_or_create(
            user=user, defaults={"token": secrets.token_urlsafe(32)}
        )
    return feed


def reset(user):
    """Nuevo enlace: el anterior deja de funcionar de inmediato."""
    feed = feed_for(user)
    feed.token = secrets.token_urlsafe(32)
    feed.reset_count += 1
    feed.save(update_fields=["token", "reset_count"])
    return feed


def user_for(token):
    feed = CalendarFeed.objects.filter(token=token).select_related("user").first()
    if feed is None or not feed.user.is_active:
        return None
    return feed.user


def can_see_studio(user):
    return user.is_active and user.is_staff and user.has_perm("classes.view_lesson")


def person(user):
    return user.get_full_name() or user.get_username()


def event(uid, starts, minutes, summary, location="", description="", url=""):
    return {
        "uid": uid, "starts": starts, "ends": starts + timedelta(minutes=minutes),
        "summary": summary, "location": location, "description": description, "url": url,
    }


def place(room, studio):
    return " · ".join(part for part in [room, studio.address] if part)


def lesson_note(lesson):
    lines = [f"Coach: {lesson.coach}"]
    if lesson.substitute_of:
        lines[0] += f" (suplente de {lesson.substitute_of})"
    if lesson.online_url:
        lines.append(f"En línea: {lesson.online_url}")
    return "\n".join(lines)


def booking_event(booking, studio, absolute):
    lesson = booking.lesson
    return event(
        f"reserva-{booking.pk}", lesson.starts, lesson.minutes, lesson.title,
        place(lesson.room, studio), lesson_note(lesson),
        absolute(reverse("detail", args=[lesson.pk])),
    )


def appointment_event(appointment, studio, absolute):
    return event(
        f"cita-{appointment.pk}", appointment.starts, appointment.minutes,
        f"{appointment.service.name} con {person(appointment.staff)}",
        place(appointment.service.room, studio), "",
        absolute(reverse("mine")) + f"#cita-{appointment.pk}",
    )


def personal_events(user, absolute, now=None):
    now = now or timezone.now()
    since = now - timedelta(days=PAST_DAYS)
    studio = Studio.current()
    events = [
        booking_event(booking, studio, absolute)
        for booking in Booking.objects.filter(
            user=user, active=True, lesson__cancelled=False, lesson__starts__gte=since
        ).select_related("lesson").order_by("lesson__starts")[:MAX_EVENTS]
    ]
    events += [
        appointment_event(appointment, studio, absolute)
        for appointment in Appointment.objects.filter(
            user=user, active=True, starts__gte=since
        ).select_related("service", "staff").order_by("starts")[:MAX_EVENTS]
    ]
    taught = with_occupancy(
        Lesson.objects.filter(coach_account=user, cancelled=False, starts__gte=since)
    )
    for lesson in taught[:MAX_EVENTS]:
        events.append(event(
            f"imparte-{lesson.pk}", lesson.starts, lesson.minutes,
            f"Impartes {lesson.title}", place(lesson.room, studio),
            f"{lesson.booked} de {lesson.capacity} lugares reservados",
            absolute(reverse("coach")) + f"?clase={lesson.pk}",
        ))
    for appointment in Appointment.objects.filter(
        staff=user, active=True, starts__gte=since
    ).select_related("service", "user").order_by("starts")[:MAX_EVENTS]:
        events.append(event(
            f"da-cita-{appointment.pk}", appointment.starts, appointment.minutes,
            f"{appointment.service.name} · {appointment.user.first_name or 'Alumno'}",
            place(appointment.service.room, studio), "",
            absolute(reverse("coach")),
        ))
    return sorted(events, key=lambda item: item["starts"])[:MAX_EVENTS]


def with_occupancy(lessons):
    return lessons.annotate(
        booked=Count("bookings", filter=Q(bookings__active=True))
    ).order_by("starts")


def studio_events(absolute, now=None):
    now = now or timezone.now()
    since, until = now - timedelta(days=7), now + timedelta(days=STUDIO_DAYS)
    studio = Studio.current()
    events = [
        event(
            f"estudio-clase-{lesson.pk}", lesson.starts, lesson.minutes,
            f"{lesson.title} · {lesson.coach}", place(lesson.room, studio),
            f"{lesson.booked} de {lesson.capacity} lugares reservados",
            absolute("/equipo/") + f"?dia={timezone.localtime(lesson.starts):%Y-%m-%d}&clase={lesson.pk}",
        )
        for lesson in with_occupancy(Lesson.objects.filter(
            cancelled=False, starts__gte=since, starts__lt=until
        ))[:MAX_EVENTS]
    ]
    events += [
        event(
            f"estudio-cita-{appointment.pk}", appointment.starts, appointment.minutes,
            f"{appointment.service.name} · {person(appointment.staff)}",
            place(appointment.service.room, studio), "",
            absolute("/equipo/") + f"?dia={timezone.localtime(appointment.starts):%Y-%m-%d}",
        )
        for appointment in Appointment.objects.filter(
            active=True, starts__gte=since, starts__lt=until
        ).select_related("service", "staff").order_by("starts")[:MAX_EVENTS]
    ]
    return sorted(events, key=lambda item: item["starts"])[:MAX_EVENTS]


def escape(text):
    return (
        str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
        .replace("\r\n", "\\n").replace("\n", "\\n")
    )


def fold(line):
    """Corta las líneas a 75 octetos sin partir caracteres UTF-8."""
    if len(line.encode()) <= 75:
        return line
    parts, current, size, limit = [], [], 0, 75
    for char in line:
        width = len(char.encode())
        if size + width > limit:
            parts.append("".join(current))
            current, size, limit = [], 0, 74
        current.append(char)
        size += width
    parts.append("".join(current))
    return "\r\n ".join(parts)


def stamp(moment):
    return moment.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def render(events, name, host, feed=True, now=None):
    now = now or timezone.now()
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Dossi//Agenda del estudio//ES",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
    ]
    if feed:
        lines += [
            f"X-WR-CALNAME:{escape(name)}",
            "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H",
        ]
    for item in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{item['uid']}@{host}",
            f"DTSTAMP:{stamp(now)}",
            f"DTSTART:{stamp(item['starts'])}",
            f"DTEND:{stamp(item['ends'])}",
            f"SUMMARY:{escape(item['summary'])}",
        ]
        if item["location"]:
            lines.append(f"LOCATION:{escape(item['location'])}")
        if item["description"]:
            lines.append(f"DESCRIPTION:{escape(item['description'])}")
        if item["url"]:
            lines.append(f"URL:{item['url']}")
        lines += ["STATUS:CONFIRMED", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n"
