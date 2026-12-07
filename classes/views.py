from datetime import timedelta
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from .models import Booking, Lesson, Wallet


def brand(request):
    return {"studio_name": settings.STUDIO_NAME}


def health(request):
    Lesson.objects.exists()
    return HttpResponse("ok", content_type="text/plain")


def agenda(request):
    today = timezone.localdate()
    days = [today + timedelta(days=i) for i in range(7)]
    upcoming = Lesson.objects.filter(
        starts__gt=timezone.now(), starts__date__lte=days[-1]
    ).first()
    default_day = timezone.localdate(upcoming.starts) if upcoming else today
    day = next(
        (d for d in days if d.isoformat() == request.GET.get("dia")), default_day
    )
    lessons = Lesson.objects.filter(
        starts__date=day, starts__gt=timezone.now()
    ).annotate(used=Count("bookings", filter=Q(bookings__active=True)))
    for lesson in lessons:
        lesson.free = lesson.capacity - lesson.used
    return render(
        request, "agenda.html", {"lessons": lessons, "days": days, "day": day}
    )


def detail(request, pk):
    lesson = get_object_or_404(Lesson, pk=pk)
    booked = (
        request.user.is_authenticated
        and lesson.bookings.filter(user=request.user, active=True).exists()
    )
    return render(
        request,
        "detail.html",
        {
            "lesson": lesson,
            "booked": booked,
            "available": lesson.capacity > lesson.bookings.filter(active=True).count()
            and lesson.starts > timezone.now(),
        },
    )


def signup(request):
    form = UserCreationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            Wallet.objects.create(user=user)
        login(request, user)
        return redirect("agenda")
    return render(request, "account.html", {"form": form, "signup": True})


@login_required
@require_POST
@transaction.atomic
def reserve(request, pk):
    lesson = get_object_or_404(Lesson, pk=pk)
    wallet, _ = Wallet.objects.get_or_create(user=request.user)
    previous = lesson.bookings.filter(user=request.user).first()
    if previous and previous.active:
        return redirect("mine")
    if (
        lesson.starts <= timezone.now()
        or lesson.bookings.filter(active=True).count() >= lesson.capacity
    ):
        messages.error(request, "La clase ya no admite reservas.")
    elif wallet.credits < 1:
        messages.error(
            request,
            "Necesitas un crédito. Contacta con recepción para cargar tu saldo.",
        )
    else:
        Booking.objects.update_or_create(
            user=request.user,
            lesson=lesson,
            defaults={"active": True, "attended": False},
        )
        wallet.credits -= 1
        wallet.save(update_fields=["credits"])
        messages.success(request, "Reserva confirmada.")
        return redirect("mine")
    return redirect("detail", pk=pk)


@login_required
def mine(request):
    bookings = (
        Booking.objects.filter(
            user=request.user, active=True, lesson__starts__gt=timezone.now()
        )
        .select_related("lesson")
        .order_by("lesson__starts")
    )
    wallet, _ = Wallet.objects.get_or_create(user=request.user)
    return render(request, "mine.html", {"bookings": bookings, "wallet": wallet})


@login_required
@require_POST
@transaction.atomic
def cancel(request, pk):
    booking = get_object_or_404(Booking, pk=pk, user=request.user)
    if booking.active:
        if booking.lesson.starts <= timezone.now():
            messages.error(request, "La clase ya comenzó.")
            return redirect("mine")
        timely = booking.lesson.starts - timezone.now() >= timedelta(hours=6)
        booking.active = False
        booking.save(update_fields=["active"])
        if timely:
            wallet = Wallet.objects.get(user=request.user)
            wallet.credits += 1
            wallet.save(update_fields=["credits"])
        messages.success(
            request,
            (
                "Reserva cancelada. Crédito devuelto."
                if timely
                else "Reserva cancelada fuera de plazo. Crédito consumido."
            ),
        )
    return redirect("mine")
