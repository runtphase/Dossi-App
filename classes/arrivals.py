"""Vistas del check-in: el pase del alumno, la pantalla de llegadas de
recepción y la captura del código desde la clase del coach."""

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required, permission_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from . import checkin
from .models import Lesson


@login_required
def my_pass(request):
    code = checkin.issue_code(request.user)
    upcoming = checkin.arriving().filter(user=request.user).order_by("lesson__starts")
    seconds = max(0, int((code.expires - timezone.now()).total_seconds()))
    return render(
        request,
        "pass.html",
        {
            "code": code,
            "seconds": seconds,
            "remaining": f"{seconds // 60}:{seconds % 60:02d}",
            "upcoming": upcoming,
            "checked": {b.pk for b in upcoming if hasattr(b, "check_in")},
        },
    )


def _report(request, run):
    try:
        record, new = run()
    except checkin.CheckInError as error:
        messages.error(request, str(error))
        return
    name = record.user.get_full_name() or record.user.username
    lesson = record.booking.lesson
    if new:
        messages.success(request, f"{name} llegó a {lesson.title} de las {timezone.localtime(lesson.starts):%H:%M}.")
    else:
        messages.info(request, f"{name} ya estaba registrado en {lesson.title} ({timezone.localtime(record.created):%H:%M}).")


@staff_member_required(login_url="/entrar/")
@permission_required("classes.change_booking", raise_exception=True)
def front_desk(request):
    if request.method == "POST":
        _report(request, lambda: checkin.by_code(request.POST.get("codigo", ""), request.user, "recepcion"))
        return redirect("arrivals")
    arriving = checkin.arriving().order_by("lesson__starts", "user__first_name")
    return render(
        request,
        "arrivals.html",
        {"arrivals": checkin.today(), "pending": [b for b in arriving if not hasattr(b, "check_in")]},
    )


@login_required
@require_POST
def coach_code(request, pk):
    lesson = get_object_or_404(
        Lesson, pk=pk, coach_account=request.user, cancelled=False,
        starts__date=timezone.localdate(),
    )
    _report(
        request,
        lambda: checkin.by_code(request.POST.get("codigo", ""), request.user, "coach", lesson=lesson),
    )
    return redirect(f"/coach/?clase={lesson.pk}")
