from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.urls import reverse
from .models import Appointment, Booking, Lesson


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
    attendees = (
        selected.bookings.filter(active=True).select_related("user") if selected else []
    )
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
    booking.attended = request.POST.get("present") == "yes"
    booking.save(update_fields=["attended"])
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
    appointment.attended = request.POST.get("present") == "yes"
    appointment.save(update_fields=["attended"])
    return redirect("coach")


@staff_member_required(login_url="/entrar/")
@permission_required("classes.view_booking", raise_exception=True)
def dashboard(request):
    lessons = Lesson.objects.filter(
        starts__date=timezone.localdate(), cancelled=False
    )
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
                starts__date=timezone.localdate(), active=True
            ).select_related("service", "staff", "user"),
            "widget_url": request.build_absolute_uri(reverse("widget")),
        },
    )


@staff_member_required(login_url="/entrar/")
@permission_required("classes.change_booking", raise_exception=True)
@require_POST
@transaction.atomic
def attendance(request, pk):
    booking = get_object_or_404(
        Booking, pk=pk, active=True, lesson__starts__date=timezone.localdate()
    )
    booking.attended = request.POST.get("present") == "yes"
    booking.save(update_fields=["attended"])
    return redirect(f"/equipo/?clase={booking.lesson_id}")


@staff_member_required(login_url="/entrar/")
@permission_required("classes.change_appointment", raise_exception=True)
@require_POST
@transaction.atomic
def appointment_attendance(request, pk):
    appointment = get_object_or_404(
        Appointment, pk=pk, active=True, starts__date=timezone.localdate()
    )
    appointment.attended = request.POST.get("present") == "yes"
    appointment.save(update_fields=["attended"])
    return redirect("team")
