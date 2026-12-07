from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from .models import Booking, Lesson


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
