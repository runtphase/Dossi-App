"""Suplencias entre coaches y nómina por clases impartidas."""

from copy import copy
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from .models import Appointment, Booking, CoachProfile, Lesson, SubRequest, amount_label
from .scheduling import conflicts, notify, notify_change, when


class StaffingError(Exception):
    pass


def name(user):
    return user.get_full_name() or user.get_username()


def is_coach(user):
    return (
        CoachProfile.objects.filter(user=user, active=True).exists()
        or user.teaching_lessons.exists()
        or user.services.exists()
        or user.appointments_given.exists()
    )


def free_for(lesson, coach):
    return not conflicts(lesson.starts, lesson.minutes, None, coach, exclude=lesson.pk)


def eligible(lesson):
    """Coaches habilitados para suplir y libres a esa hora, sin el titular."""
    profiles = CoachProfile.objects.filter(active=True, substitutes=True).select_related("user")
    return [
        p.user for p in profiles
        if p.user_id != lesson.coach_account_id and p.user.is_active and free_for(lesson, p.user)
    ]


@transaction.atomic
def request_sub(lesson, coach, reason=""):
    lesson = Lesson.objects.select_for_update().get(pk=lesson.pk)
    if lesson.coach_account_id != coach.pk:
        raise StaffingError("Solo el coach de la clase puede pedir suplente.")
    if lesson.cancelled or lesson.starts <= timezone.now():
        raise StaffingError("La clase ya no admite cambios.")
    if lesson.sub_requests.filter(status="abierta").exists():
        raise StaffingError("Ya pediste suplente para esta clase.")
    request = SubRequest.objects.create(
        lesson=lesson, requested_by=coach, original_coach=lesson.coach, reason=reason[:200]
    )
    for other in eligible(lesson):
        notify(
            other,
            "Se busca suplente",
            f"{name(coach)} busca suplente para {lesson.title} el {when(lesson.starts)} en "
            f"{lesson.room}, {lesson.minutes} min."
            + (f" Motivo: {request.reason}." if request.reason else "")
            + " La primera persona que la acepte en «Mis clases» se queda la clase.",
        )
    return request


@transaction.atomic
def take(request, coach):
    """El primero que acepta se queda la clase; los alumnos reciben el aviso."""
    request = SubRequest.objects.select_for_update().select_related("lesson").get(pk=request.pk)
    lesson = Lesson.objects.select_for_update().get(pk=request.lesson_id)
    if request.status != "abierta":
        raise StaffingError("Otra persona ya tomó esta clase o la solicitud se retiró.")
    if lesson.cancelled or lesson.starts <= timezone.now():
        raise StaffingError("La clase ya no admite cambios.")
    if not CoachProfile.objects.filter(user=coach, active=True, substitutes=True).exists():
        raise StaffingError("Tu cuenta no está habilitada para cubrir suplencias.")
    if coach.pk == lesson.coach_account_id:
        raise StaffingError("Ya eres el coach de esta clase.")
    if not free_for(lesson, coach):
        raise StaffingError("Tienes otra clase o cita a esa hora.")
    before = copy(lesson)
    lesson.coach_account = coach
    lesson.coach = name(coach)
    lesson.custom = bool(lesson.series_id) or lesson.custom
    lesson.save(update_fields=["coach_account", "coach", "custom"])
    request.status = "cubierta"
    request.taken_by = coach
    request.taken_at = timezone.now()
    request.save(update_fields=["status", "taken_by", "taken_at"])
    notify_change(lesson, before)
    if request.requested_by:
        notify(
            request.requested_by,
            "Suplencia cubierta",
            f"{name(coach)} cubrirá {lesson.title} del {when(lesson.starts)}. "
            "Avisamos a los alumnos inscritos.",
        )
    return lesson


@transaction.atomic
def withdraw(request, user):
    request = SubRequest.objects.select_for_update().get(pk=request.pk)
    if request.status != "abierta":
        raise StaffingError("La solicitud ya no está abierta.")
    if request.requested_by_id != user.pk and not user.is_staff:
        raise StaffingError("Solo quien pidió el suplente puede retirarla.")
    request.status = "retirada"
    request.save(update_fields=["status"])
    return request


def close_if_reassigned(lesson, actor):
    """Si recepción cambia el coach de una clase con suplencia abierta, la cierra."""
    for request in lesson.sub_requests.filter(status="abierta"):
        if lesson.coach_account_id and lesson.coach_account_id != request.requested_by_id:
            request.status = "cubierta"
            request.taken_by = lesson.coach_account
            request.taken_at = timezone.now()
            request.save(update_fields=["status", "taken_by", "taken_at"])


def month_range(value=None):
    """Primer y último día del mes indicado como AAAA-MM, o del mes actual."""
    today = timezone.localdate()
    try:
        first = datetime.strptime(value or "", "%Y-%m").date()
    except ValueError:
        first = today.replace(day=1)
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return first, last


def period(request_get):
    """Lee ?desde=&hasta= o ?mes=; por defecto el mes en curso."""
    first, last = month_range(request_get.get("mes"))
    try:
        first = date.fromisoformat(request_get.get("desde", "")) if request_get.get("desde") else first
        last = date.fromisoformat(request_get.get("hasta", "")) if request_get.get("hasta") else last
    except ValueError:
        pass
    if last < first:
        first, last = last, first
    return first, min(last, first + timedelta(days=366))


def payroll(first, last, coach=None, now=None):
    """Liquidación por coach de las clases y citas ya impartidas en el periodo.

    Cuenta quién impartió cada sesión (tras las suplencias). Por clase se paga la
    tarifa fija más la tarifa por alumno inscrito que no faltó. Se calcula con las
    tarifas vigentes del coach.
    """
    now = now or timezone.now()
    start = timezone.make_aware(datetime.combine(first, time.min))
    end = min(timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min)), now)
    lessons = Lesson.objects.filter(
        cancelled=False, coach_account__isnull=False, starts__gte=start, starts__lt=end
    ).select_related("coach_account")
    appointments = Appointment.objects.filter(
        active=True, starts__gte=start, starts__lt=end
    ).select_related("staff", "service", "user")
    if coach is not None:
        lessons = lessons.filter(coach_account=coach)
        appointments = appointments.filter(staff=coach)
    counts = {}
    for row in (
        Booking.objects.filter(lesson__in=lessons, active=True, no_show=False)
        .values_list("lesson_id", flat=True)
    ):
        counts[row] = counts.get(row, 0) + 1
    rates = {p.user_id: p for p in CoachProfile.objects.all()}
    zero = Decimal("0")
    sheets = {}

    def sheet(user):
        if user.pk not in sheets:
            profile = rates.get(user.pk)
            sheets[user.pk] = {
                "coach": user,
                "name": name(user),
                "profile": profile,
                "classes": 0,
                "students": 0,
                "appointments": 0,
                "total": zero,
                "lines": [],
            }
        return sheets[user.pk]

    for lesson in lessons:
        s = sheet(lesson.coach_account)
        profile = s["profile"]
        students = counts.get(lesson.pk, 0)
        amount = (profile.rate_class + profile.rate_student * students) if profile else zero
        s["classes"] += 1
        s["students"] += students
        s["total"] += amount
        s["lines"].append({
            "starts": lesson.starts, "what": lesson.title, "detail": lesson.room,
            "students": students, "amount": amount,
            "substitute": lesson.sub_requests.filter(
                status="cubierta", taken_by=lesson.coach_account
            ).exists(),
        })
    for appointment in appointments:
        if appointment.no_show:
            continue
        s = sheet(appointment.staff)
        amount = s["profile"].rate_appointment if s["profile"] else zero
        s["appointments"] += 1
        s["total"] += amount
        s["lines"].append({
            "starts": appointment.starts, "what": appointment.service.name,
            "detail": name(appointment.user), "students": 1, "amount": amount,
            "substitute": False,
        })
    result = sorted(sheets.values(), key=lambda s: s["name"].lower())
    for s in result:
        s["lines"].sort(key=lambda line: line["starts"])
        s["total_label"] = amount_label(s["total"])
        for line in s["lines"]:
            line["label"] = amount_label(line["amount"])
        profile = s["profile"]
        if profile:
            s["rates"] = (
                f"{amount_label(profile.rate_class)} por clase, "
                f"{amount_label(profile.rate_student)} por alumno que no faltó y "
                f"{amount_label(profile.rate_appointment)} por cita"
            )
    return result
