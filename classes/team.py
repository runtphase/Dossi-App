from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from datetime import date, timedelta
from django.urls import reverse
from .models import Appointment, Booking, Lesson
from .crm import attach_coach_info
from .scheduling import set_attendance

RECEPTION_DAYS = 14


def attendance_param(request):
    """Acepta el estado nuevo o el formulario anterior de asistió sí/no."""
    state = request.POST.get("estado")
    if state:
        return state
    return "asistio" if request.POST.get("present") == "yes" else "pendiente"


@login_required
def coach_dashboard(request):
    assigned = request.user.teaching_lessons.filter(cancelled=False)
    given = request.user.appointments_given.filter(active=True)
    if not (
        assigned.exists() or given.exists() or request.user.services.exists()
    ):
        raise PermissionDenied
    lessons = assigned.filter(starts__date__gte=timezone.localdate())
    appointments = given.filter(
        starts__date__gte=timezone.localdate()
    ).select_related("service", "user")
    class_id = request.GET.get("clase")
    if class_id is not None and not class_id.isdecimal():
        raise Http404
    selected = get_object_or_404(lessons, pk=class_id) if class_id else lessons.first()
    attendees = attach_coach_info(
        selected.bookings.filter(active=True).select_related("user") if selected else []
    )
    appointments = attach_coach_info(appointments)
    return render(
        request,
        "coach.html",
        {
            "lessons": lessons,
            "selected": selected,
            "attendees": attendees,
            "appointments": appointments,
            "availability": request.user.availability.all(),
        },
    )


@login_required
@require_POST
@transaction.atomic
def coach_attendance(request, pk):
    booking = get_object_or_404(
        Booking,
        pk=pk,
        active=True,
        lesson__coach_account=request.user,
        lesson__starts__date=timezone.localdate(),
    )
    set_attendance(booking, attendance_param(request), request.user)
    return redirect(f"/coach/?clase={booking.lesson_id}")


@login_required
@require_POST
@transaction.atomic
def coach_appointment_attendance(request, pk):
    appointment = get_object_or_404(
        Appointment,
        pk=pk,
        active=True,
        staff=request.user,
        starts__date=timezone.localdate(),
    )
    set_attendance(appointment, attendance_param(request), request.user)
    return redirect("coach")


@staff_member_required(login_url="/entrar/")
@permission_required("classes.view_booking", raise_exception=True)
def dashboard(request):
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get("dia", ""))
    except ValueError:
        day = today
    if not today - timedelta(days=RECEPTION_DAYS) <= day <= today + timedelta(days=30):
        day = today
    lessons = Lesson.objects.filter(starts__date=day, cancelled=False)
    selected = (
        get_object_or_404(lessons, pk=request.GET["clase"])
        if request.GET.get("clase", "").isdigit()
        else lessons.first()
    )
    attendees = (
        selected.bookings.filter(active=True).select_related("user") if selected else []
    )
    return render(
        request,
        "team.html",
        {
            "lessons": lessons,
            "selected": selected,
            "attendees": attendees,
            "waiting": selected.waitlist.select_related("user") if selected else [],
            "appointments": Appointment.objects.filter(
                starts__date=day, active=True
            ).select_related("service", "staff", "user"),
            "day": day,
            "today": today,
            "previous": day - timedelta(days=1)
            if day > today - timedelta(days=RECEPTION_DAYS)
            else None,
            "next": day + timedelta(days=1),
            "can_mark": day <= today,
            "widget_url": request.build_absolute_uri(reverse("widget")),
        },
    )


@staff_member_required(login_url="/entrar/")
@permission_required("classes.change_booking", raise_exception=True)
@require_POST
@transaction.atomic
def attendance(request, pk):
    booking = get_object_or_404(
        Booking,
        pk=pk,
        active=True,
        lesson__starts__date__lte=timezone.localdate(),
        lesson__starts__date__gte=timezone.localdate() - timedelta(days=RECEPTION_DAYS),
    )
    set_attendance(booking, attendance_param(request), request.user)
    day = timezone.localdate(booking.lesson.starts)
    return redirect(f"/equipo/?dia={day.isoformat()}&clase={booking.lesson_id}")


@staff_member_required(login_url="/entrar/")
@permission_required("classes.change_appointment", raise_exception=True)
@require_POST
@transaction.atomic
def appointment_attendance(request, pk):
    appointment = get_object_or_404(
        Appointment,
        pk=pk,
        active=True,
        starts__date__lte=timezone.localdate(),
        starts__date__gte=timezone.localdate() - timedelta(days=RECEPTION_DAYS),
    )
    set_attendance(appointment, attendance_param(request), request.user)
    day = timezone.localdate(appointment.starts)
    return redirect(f"/equipo/?dia={day.isoformat()}")
