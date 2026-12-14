from datetime import date, datetime, timedelta
from urllib.parse import quote, urlencode
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.http import require_POST
from .models import (
    Appointment,
    Booking,
    Lesson,
    Penalty,
    Policy,
    Service,
    Wallet,
    WaitlistEntry,
)
from .booking import (
    BookingError,
    WaiverRequired,
    book_appointment,
    book_lesson,
    cancel_appointment as cancel_appointment_record,
    cancel_booking,
    staff_name,
)
from .waiver import accept_waiver, needs_waiver
from .scheduling import (
    blocked_until,
    free_slots,
    lessons_with_places,
    when,
    window,
    window_state,
)


def brand(request):
    user = getattr(request, "user", None)
    teaches = bool(
        user
        and user.is_authenticated
        and (
            user.teaching_lessons.exists()
            or user.services.exists()
            or user.appointments_given.exists()
        )
    )
    return {
        "studio_name": settings.STUDIO_NAME,
        "teaches": teaches,
        "offers_appointments": Service.objects.filter(active=True).exists(),
    }


def health(request):
    Lesson.objects.exists()
    return HttpResponse("ok", content_type="text/plain")


def schedule_context(request):
    """Días navegables dentro de la ventana de reserva, filtros y clases del día."""
    policy = Policy.current()
    today = timezone.localdate()
    horizon = max(policy.booking_opens_days, 7)
    visible = Lesson.objects.filter(
        cancelled=False,
        starts__gt=timezone.now(),
        starts__date__lt=today + timedelta(days=horizon),
    )
    mode = request.GET.get("modo", "")
    coach = request.GET.get("coach", "")
    if mode in dict(Lesson.MODES):
        visible = visible.filter(mode=mode)
    else:
        mode = ""
    coaches = sorted(set(visible.values_list("coach", flat=True)))
    if coach in coaches:
        visible = visible.filter(coach=coach)
    else:
        coach = ""
    upcoming = visible.first()
    default_day = timezone.localdate(upcoming.starts) if upcoming else today
    try:
        day = date.fromisoformat(request.GET.get("dia", ""))
    except ValueError:
        day = default_day
    if not today <= day < today + timedelta(days=horizon):
        day = default_day
    offset = (day - today).days // 7 * 7
    week = [today + timedelta(days=offset + i) for i in range(7)]
    week = [d for d in week if d < today + timedelta(days=horizon)]
    filters = urlencode({k: v for k, v in (("modo", mode), ("coach", coach)) if v})
    return {
        "lessons": lessons_with_places(visible.filter(starts__date=day)),
        "days": week,
        "day": day,
        "previous": week[0] - timedelta(days=7) if offset else None,
        "next": week[-1] + timedelta(days=1)
        if week[-1] + timedelta(days=1) < today + timedelta(days=horizon)
        else None,
        "modes": Lesson.MODES,
        "mode": mode,
        "coaches": coaches,
        "coach": coach,
        "filters": filters,
    }


def agenda(request):
    return render(request, "agenda.html", schedule_context(request))


@xframe_options_exempt
def widget(request):
    return render(request, "widget.html", schedule_context(request))


def detail(request, pk):
    lesson = get_object_or_404(Lesson, pk=pk, cancelled=False)
    policy = Policy.current()
    user = request.user
    booked = (
        user.is_authenticated
        and lesson.bookings.filter(user=user, active=True).exists()
    )
    waiting = (
        user.is_authenticated and lesson.waitlist.filter(user=user).exists()
    )
    used = lesson.bookings.filter(active=True).count()
    state = window_state(lesson.starts, policy)
    full = used >= lesson.capacity
    queue = lesson.waitlist.count()
    return render(
        request,
        "detail.html",
        {
            "lesson": lesson,
            "booked": booked,
            "waiting": waiting,
            "position": (
                list(lesson.waitlist.values_list("user_id", flat=True)).index(user.pk)
                + 1
                if waiting
                else None
            ),
            "free": max(lesson.capacity - used, 0),
            "state": state,
            "opens": window(lesson.starts, policy)[0],
            "available": state == "abierta" and not full,
            "can_wait": state == "abierta"
            and full
            and queue < policy.waitlist_size,
            "policy": policy,
            "blocked": blocked_until(user, policy) if user.is_authenticated else None,
            "waiver_pending": user.is_authenticated and needs_waiver(user, policy),
        },
    )


class SignupForm(UserCreationForm):
    email = forms.EmailField(
        label="Correo electrónico",
        help_text="Para confirmaciones y avisos de cambios en tus clases.",
    )

    class Meta(UserCreationForm.Meta):
        fields = ("username", "first_name", "email")
        labels = {"first_name": "Nombre"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.policy = Policy.current()
        if self.policy.waiver_text.strip():
            self.fields["waiver"] = forms.BooleanField(
                label="Leí y acepto el consentimiento del estudio",
                help_text=self.policy.waiver_text,
            )


def signup(request):
    form = SignupForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            Wallet.objects.create(user=user)
            if form.cleaned_data.get("waiver"):
                accept_waiver(user, form.policy)
        login(request, user)
        return redirect("agenda")
    return render(request, "account.html", {"form": form, "signup": True})


@login_required
@require_POST
@transaction.atomic
def reserve(request, pk):
    lesson = get_object_or_404(Lesson, pk=pk, cancelled=False)
    if lesson.bookings.filter(user=request.user, active=True).exists():
        return redirect("mine")
    try:
        book_lesson(request.user, lesson, request.user)
    except WaiverRequired:
        return redirect(f"/cuenta/consentimiento/?next={reverse('detail', args=[pk])}")
    except BookingError as error:
        messages.error(request, str(error))
        return redirect("detail", pk=pk)
    messages.success(request, "Reserva confirmada.")
    return redirect("mine")


def blocked_message(until):
    return (
        f"Por inasistencias acumuladas no puedes reservar hasta el {when(until)}. "
        "Contacta con recepción si crees que es un error."
    )


@login_required
@require_POST
@transaction.atomic
def join_waitlist(request, pk):
    lesson = get_object_or_404(Lesson, pk=pk, cancelled=False)
    policy = Policy.current()
    if lesson.bookings.filter(user=request.user, active=True).exists():
        return redirect("mine")
    if needs_waiver(request.user, policy):
        return redirect(f"/cuenta/consentimiento/?next={reverse('detail', args=[pk])}")
    blocked = blocked_until(request.user, policy)
    if blocked:
        messages.error(request, blocked_message(blocked))
    elif (
        window_state(lesson.starts, policy) != "abierta"
        or lesson.waitlist.count() >= policy.waitlist_size
    ):
        messages.error(request, "La lista de espera no admite más lugares.")
    elif lesson.bookings.filter(active=True).count() < lesson.capacity:
        return redirect("detail", pk=pk)
    else:
        WaitlistEntry.objects.get_or_create(lesson=lesson, user=request.user)
        messages.success(
            request,
            "Estás en la lista de espera. Si se libera un lugar te inscribimos "
            "y descontamos 1 crédito.",
        )
    return redirect("detail", pk=pk)


@login_required
@require_POST
def leave_waitlist(request, pk):
    WaitlistEntry.objects.filter(lesson_id=pk, user=request.user).delete()
    messages.success(request, "Saliste de la lista de espera.")
    return redirect("mine")


@login_required
def movements(request):
    return render(
        request,
        "movements.html",
        {
            "movements": request.user.credit_movements.select_related(
                "booking__lesson", "appointment__service", "actor"
            )[:100],
            "wallet": Wallet.objects.get_or_create(user=request.user)[0],
        },
    )


@login_required
def mine(request):
    now = timezone.now()
    bookings = (
        Booking.objects.filter(user=request.user, active=True, lesson__starts__gt=now)
        .select_related("lesson")
        .order_by("lesson__starts")
    )
    appointments = Appointment.objects.filter(
        user=request.user, active=True, starts__gt=now
    ).select_related("service", "staff")
    waiting = WaitlistEntry.objects.filter(
        user=request.user, lesson__starts__gt=now, lesson__cancelled=False
    ).select_related("lesson")
    wallet, _ = Wallet.objects.get_or_create(user=request.user)
    policy = Policy.current()
    return render(
        request,
        "mine.html",
        {
            "blocked": blocked_until(request.user, policy),
            "penalties": Penalty.objects.filter(
                user=request.user,
                waived=False,
                created__gte=timezone.now() - timedelta(days=policy.no_show_window_days),
            ).select_related("booking__lesson", "appointment__service"),
            "bookings": bookings,
            "appointments": appointments,
            "waiting": waiting,
            "wallet": wallet,
            "policy": policy,
        },
    )


@login_required
@require_POST
@transaction.atomic
def cancel(request, pk):
    booking = get_object_or_404(Booking, pk=pk, user=request.user)
    if booking.active:
        try:
            refunded = cancel_booking(booking, request.user)
        except BookingError as error:
            messages.error(request, str(error))
            return redirect("mine")
        messages.success(
            request,
            "Reserva cancelada. Crédito devuelto."
            if refunded
            else "Reserva cancelada fuera de plazo. Crédito consumido.",
        )
    return redirect("mine")


def services(request):
    return render(
        request,
        "services.html",
        {"services": Service.objects.filter(active=True).prefetch_related("staff")},
    )


def book_service(request, pk):
    service = get_object_or_404(Service, pk=pk, active=True)
    policy = Policy.current()
    staff = list(service.staff.all())
    chosen = next(
        (s for s in staff if str(s.pk) == request.GET.get("coach")),
        staff[0] if len(staff) == 1 else None,
    )
    today = timezone.localdate()
    days = [today + timedelta(days=i) for i in range(policy.booking_opens_days + 1)]
    try:
        day = date.fromisoformat(request.GET.get("dia", ""))
    except ValueError:
        day = None
    people = [chosen] if chosen else staff
    if day not in days:
        day = next(
            (d for d in days if any(free_slots(service, p, d, policy) for p in people)),
            today,
        )
    return render(
        request,
        "book_service.html",
        {
            "service": service,
            "staff": [(person, staff_name(person)) for person in staff],
            "chosen": chosen,
            "days": days,
            "day": day,
            "slots": [
                (person, staff_name(person), free_slots(service, person, day, policy))
                for person in people
            ],
            "policy": policy,
        },
    )


@login_required
@require_POST
@transaction.atomic
def reserve_appointment(request, pk):
    service = get_object_or_404(Service, pk=pk, active=True)
    staff = service.staff.filter(pk=request.POST.get("coach")).first()
    try:
        starts = datetime.fromisoformat(request.POST.get("inicio", ""))
    except ValueError:
        starts = None
    if staff is None or starts is None or timezone.is_naive(starts):
        messages.error(request, "Elige un coach y un horario disponibles.")
        return redirect("book_service", pk=pk)
    back = f"{reverse('book_service', args=[pk])}?coach={staff.pk}&dia={timezone.localdate(starts).isoformat()}"
    try:
        appointment = book_appointment(request.user, service, staff, starts, request.user)
    except WaiverRequired:
        return redirect(f"/cuenta/consentimiento/?next={quote(back)}")
    except BookingError as error:
        messages.error(request, str(error))
        return redirect(back)
    messages.success(request, "Cita confirmada.")
    return redirect(f"{reverse('mine')}#cita-{appointment.pk}")


@login_required
@require_POST
@transaction.atomic
def cancel_appointment(request, pk):
    appointment = get_object_or_404(Appointment, pk=pk, user=request.user)
    if appointment.active:
        try:
            refunded = cancel_appointment_record(appointment, request.user)
        except BookingError as error:
            messages.error(request, str(error))
            return redirect("mine")
        messages.success(
            request,
            "Cita cancelada. Créditos devueltos."
            if refunded
            else "Cita cancelada fuera de plazo. Créditos consumidos.",
        )
    return redirect("mine")
