from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from .models import Booking, Lesson


@login_required
def coach_dashboard(request):
    assigned = request.user.teaching_lessons.all()
    if not assigned.exists():
        raise PermissionDenied
    lessons = assigned.filter(starts__date__gte=timezone.localdate())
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
        {"lessons": lessons, "selected": selected, "attendees": attendees},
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


@staff_member_required(login_url="/entrar/")
@permission_required("classes.view_booking", raise_exception=True)
def dashboard(request):
    lessons = Lesson.objects.filter(starts__date=timezone.localdate())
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
        {"lessons": lessons, "selected": selected, "attendees": attendees},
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
