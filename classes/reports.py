"""Reportes del estudio: ocupación, asistencia, altas, ventas, alumnos inactivos y
paquetes por vencer. Cada sección devuelve filas listas para la página y el CSV."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.db.models import Count, Max, Q
from django.utils import timezone
from .models import Booking, Policy, Purchase, amount_label

INACTIVE_DAYS = 30


def bounds(first, last):
    start = timezone.make_aware(datetime.combine(first, time.min))
    end = timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min))
    return start, end


def percent(part, whole):
    return round(100 * part / whole) if whole else 0


def lessons_in(first, last, coach=None):
    from .models import Lesson

    start, end = bounds(first, last)
    lessons = Lesson.objects.filter(cancelled=False, starts__gte=start, starts__lt=end)
    if coach is not None:
        lessons = lessons.filter(coach_account=coach)
    return lessons.annotate(
        booked=Count("bookings", filter=Q(bookings__active=True)),
        came=Count("bookings", filter=Q(bookings__active=True, bookings__attended=True)),
        missed=Count("bookings", filter=Q(bookings__active=True, bookings__no_show=True)),
    )


def occupancy(lessons, key):
    """Agrupa las clases por `key(lesson)` y calcula plazas, reservas y ocupación."""
    groups = defaultdict(lambda: {"lessons": 0, "capacity": 0, "booked": 0})
    for lesson in lessons:
        group = groups[key(lesson)]
        group["lessons"] += 1
        group["capacity"] += lesson.capacity
        group["booked"] += lesson.booked
    rows = [
        {"label": label, **values, "rate": percent(values["booked"], values["capacity"])}
        for label, values in groups.items()
    ]
    return sorted(rows, key=lambda row: (-row["rate"], str(row["label"])))


def by_class(lesson):
    return lesson.title


def by_coach(lesson):
    return lesson.coach


def by_hour(lesson):
    return f"{timezone.localtime(lesson.starts):%H}:00"


def attendance(lessons, now=None):
    """Asistencia de las clases que ya ocurrieron."""
    now = now or timezone.now()
    past = [lesson for lesson in lessons if lesson.starts <= now]
    booked = sum(lesson.booked for lesson in past)
    came = sum(lesson.came for lesson in past)
    missed = sum(lesson.missed for lesson in past)
    return {
        "lessons": len(past),
        "booked": booked,
        "came": came,
        "missed": missed,
        "unmarked": booked - came - missed,
        "rate": percent(came, came + missed),
    }


def signups(first, last):
    from .crm import students_queryset

    start, end = bounds(first, last)
    return list(
        students_queryset()
        .filter(date_joined__gte=start, date_joined__lt=end)
        .order_by("-date_joined")
    )


def sales(first, last):
    start, end = bounds(first, last)
    paid = list(
        Purchase.objects.filter(status="pagada", created__gte=start, created__lt=end)
        .select_related("user", "actor")
        .order_by("-created")
    )
    by_package = defaultdict(lambda: [0, Decimal("0")])
    by_method = defaultdict(lambda: [0, Decimal("0")])
    for sale in paid:
        by_package[sale.name][0] += 1
        by_package[sale.name][1] += sale.price
        by_method[sale.get_method_display()][0] += 1
        by_method[sale.get_method_display()][1] += sale.price
    total = sum((sale.price for sale in paid), Decimal("0"))

    def rows(groups):
        return sorted(
            ({"label": k, "count": c, "amount": amount_label(a)} for k, (c, a) in groups.items()),
            key=lambda row: -row["count"],
        )

    return {
        "list": paid,
        "count": len(paid),
        "total": amount_label(total),
        "by_package": rows(by_package),
        "by_method": rows(by_method),
    }


def inactive(now=None, days=INACTIVE_DAYS):
    """Alumnos sin visitas en los últimos días y sin reservas próximas."""
    from .crm import students_queryset

    now = now or timezone.now()
    since = now - timedelta(days=days)
    people = (
        students_queryset()
        .annotate(
            last_visit=Max(
                "booking__lesson__starts",
                filter=Q(booking__active=True, booking__no_show=False,
                         booking__lesson__starts__lte=now),
            ),
            upcoming=Count(
                "booking",
                filter=Q(booking__active=True, booking__lesson__starts__gt=now),
                distinct=True,
            ),
        )
        .filter(upcoming=0)
        .filter(Q(last_visit__lt=since) | Q(last_visit__isnull=True, date_joined__lt=since))
        .select_related("wallet", "profile")
        .order_by("last_visit")
    )
    return list(people)


def expiring(now=None, days=None):
    now = now or timezone.now()
    days = days or Policy.current().expiry_notice_days or 7
    return list(
        Purchase.objects.filter(
            Q(unlimited=True) | Q(remaining__gt=0),
            status="pagada",
            expires__gt=now,
            expires__lte=now + timedelta(days=days),
        )
        .select_related("user")
        .order_by("expires")
    )


def student_activity(user, now=None):
    """Resumen para el alumno: este mes, total y su clase más frecuente."""
    now = now or timezone.now()
    month = timezone.localtime(now).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    came = Booking.objects.filter(user=user, attended=True, lesson__starts__lte=now)
    favorite = (
        came.values("lesson__title").annotate(n=Count("pk")).order_by("-n").first()
    )
    return {
        "month": came.filter(lesson__starts__gte=month).count(),
        "total": came.count(),
        "favorite": favorite["lesson__title"] if favorite else "",
    }


def active_students():
    return get_user_model().objects.filter(
        booking__active=True,
        booking__lesson__starts__gte=timezone.now() - timedelta(days=INACTIVE_DAYS),
    ).distinct().count()
