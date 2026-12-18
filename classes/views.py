import json
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlencode
from django import forms
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.http import Http404, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.http import require_POST
from .models import (
    Appointment,
    Booking,
    Lesson,
    Penalty,
    Policy,
    Package,
    Purchase,
    Service,
    Spot,
    Studio,
    Wallet,
    WaitlistEntry,
)
from . import credits, leads, messaging, packages, payments, spots
from .booking import (
    BookingError,
    WaiverRequired,
    book_appointment,
    book_lesson,
    cancel_appointment as cancel_appointment_record,
    cancel_booking,
    can_change,
    choose_spot as choose_spot_for,
    reschedule,
    staff_name,
)
from .waiver import accept_waiver, needs_waiver
from .staffing import is_coach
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
    teaches = bool(user and user.is_authenticated and is_coach(user))
    studio = Studio.current()
    return {
        "studio": studio,
        "studio_name": studio.name,
        "teaches": teaches,
        "features": studio.features(),
        "offers_appointments": studio.has("citas") and Service.objects.filter(active=True).exists(),
        "trial_enabled": (not (user and user.is_authenticated) and studio.has("interesados")
                          and Policy.current().trial_enabled),
        "unread_messages": messaging.unread(user) if user and user.is_authenticated else 0,
        "unread_notices": (
            user.notices.filter(read_at__isnull=True).count()
            if user and user.is_authenticated else 0
        ),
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
    from .home import member_home

    return render(request, "agenda.html", {
        **schedule_context(request), "home": member_home(request.user)})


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
    mine = lesson.bookings.filter(user=user, active=True).select_related("spot").first() if booked else None
    can_choose = bool(mine and lesson.starts > timezone.now())
    state = window_state(lesson.starts, policy)
    full = used >= lesson.capacity
    queue = lesson.waitlist.count()
    return render(
        request,
        "detail.html",
        {
            "lesson": lesson,
            "booked": booked,
            "my_booking": mine,
            "seat_map": spots.seat_map(lesson, viewer=user if booked else None),
            "choose_url": reverse("choose_spot", args=[mine.pk]) if can_choose else None,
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
            "pass": packages.active_pass(user, lesson.starts) if user.is_authenticated else None,
            "short": user.is_authenticated
            and not booked
            and not packages.can_pay_lesson(user, lesson),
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
            leads.convert(user, "Se registró en el portal con el mismo correo.")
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
    balance, lots = credits.balance(request.user), packages.usable(request.user)
    return render(
        request,
        "movements.html",
        {
            "movements": request.user.credit_movements.select_related(
                "booking__lesson", "appointment__service", "actor"
            )[:100],
            "balance": balance,
            "lots": lots,
            "pool": packages.pool(balance, lots),
            "purchases": request.user.purchases.exclude(status="pendiente")[:20],
        },
    )


@login_required
def mine(request):
    now = timezone.now()
    bookings = list(
        Booking.objects.filter(user=request.user, active=True, lesson__starts__gt=now)
        .select_related("lesson", "spot")
        .order_by("lesson__starts")
    )
    kinds = dict(
        Spot.objects.filter(active=True, room__in={b.lesson.room for b in bookings})
        .values_list("room", "kind")
    )
    for booking in bookings:
        booking.map_kind = kinds.get(booking.lesson.room)
    appointments = Appointment.objects.filter(
        user=request.user, active=True, starts__gt=now
    ).select_related("service", "staff")
    waiting = WaitlistEntry.objects.filter(
        user=request.user, lesson__starts__gt=now, lesson__cancelled=False
    ).select_related("lesson")
    policy = Policy.current()
    lots = packages.usable(request.user)
    balance = credits.balance(request.user)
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
            "balance": balance,
            "lots": lots,
            "pool": packages.pool(balance, lots),
            "expiring": packages.expiring_soon(lots, policy),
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
            "Reserva cancelada."
            if booking.purchase_id
            else "Reserva cancelada. Crédito devuelto."
            if refunded
            else "Reserva cancelada fuera de plazo. Crédito consumido.",
        )
    return redirect("mine")


def change_options(user, booking, policy, days=None):
    """Clases con lugar y reserva abierta a las que se puede pasar la reserva."""
    now = timezone.now()
    booked = Booking.objects.filter(user=user, active=True).values_list("lesson_id", flat=True)
    lessons = lessons_with_places(
        Lesson.objects.filter(
            cancelled=False,
            starts__gt=now,
            starts__lte=now + timedelta(days=days or policy.booking_opens_days),
        )
        .exclude(pk__in=booked)
        .order_by("starts")
    )
    return [
        lesson for lesson in lessons
        if lesson.free and window_state(lesson.starts, policy) == "abierta"
    ]


@login_required
def change(request, pk):
    booking = get_object_or_404(
        Booking.objects.select_related("lesson"), pk=pk, user=request.user, active=True
    )
    policy = Policy.current()
    if request.method == "POST":
        lesson = get_object_or_404(Lesson, pk=request.POST.get("clase") or 0)
        try:
            reschedule(booking, lesson, request.user)
        except BookingError as error:
            messages.error(request, f"{error} Tu reserva original sigue activa.")
            return redirect("change", pk=pk)
        messages.success(request, f"Listo: ahora estás en {lesson.title}, {when(lesson.starts)}.")
        return redirect("mine")
    allowed = can_change(booking, policy)
    options = change_options(request.user, booking, policy) if allowed else []
    same = [lesson for lesson in options if lesson.title == booking.lesson.title]
    return render(
        request,
        "change.html",
        {
            "booking": booking,
            "allowed": allowed,
            "policy": policy,
            "same": same,
            "others": [lesson for lesson in options if lesson not in same],
        },
    )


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


def catalog(request):
    user = request.user
    lots = packages.usable(user) if user.is_authenticated else []
    balance = credits.balance(user) if user.is_authenticated else None
    return render(
        request,
        "packages.html",
        {
            "packages": Package.objects.filter(active=True),
            "lots": lots,
            "balance": balance,
            "pool": packages.pool(balance, lots) if balance is not None else 0,
            "online": payments.enabled() and Studio.current().has("pago_en_linea"),
            "pending": user.purchases.filter(status="pendiente", method="en_linea")[:3]
            if user.is_authenticated
            else [],
        },
    )


@login_required
@require_POST
def buy(request, pk):
    package = get_object_or_404(Package, pk=pk, active=True)
    if not payments.enabled() or not Studio.current().has("pago_en_linea") or not package.price:
        messages.error(request, "Este paquete se compra en recepción.")
        return redirect("catalog")
    purchase = packages.new_purchase(request.user, package, "en_linea", actor=request.user)
    try:
        url = payments.checkout_url(
            purchase,
            request.build_absolute_uri(reverse("purchase", args=[purchase.pk])),
            request.build_absolute_uri(reverse("mercadopago")),
        )
    except payments.PaymentError as error:
        purchase.status = "anulada"
        purchase.save(update_fields=["status"])
        messages.error(request, f"{error} Intenta de nuevo o compra en recepción.")
        return redirect("catalog")
    return redirect(url)


@login_required
def purchase(request, pk):
    """Regreso del checkout. Se confirma consultando el pago, no la URL."""
    record = get_object_or_404(Purchase, pk=pk, user=request.user)
    payment_id = request.GET.get("payment_id") or request.GET.get("collection_id")
    if record.status == "pendiente" and payment_id and payments.enabled():
        try:
            payments.confirm(payment_id)
        except payments.PaymentError:
            pass
        record.refresh_from_db()
    return render(request, "purchase.html", {"purchase": record})


@csrf_exempt
def mercadopago(request):
    """Aviso de Mercado Pago. Solo dice qué pago revisar; el estado se consulta."""
    payment_id = request.GET.get("data.id") or request.GET.get("id")
    kind = request.GET.get("type") or request.GET.get("topic")
    if request.body:
        try:
            body = json.loads(request.body)
            payment_id = str((body.get("data") or {}).get("id") or payment_id or "")
            kind = body.get("type") or kind
        except (ValueError, AttributeError):
            pass
    if kind == "payment" and payment_id and payments.enabled():
        try:
            payments.confirm(payment_id)
        except payments.PaymentError:
            return HttpResponse(status=502)
    return HttpResponse("ok", content_type="text/plain")


class TrialForm(forms.Form):
    name = forms.CharField(label="Nombre", max_length=120)
    email = forms.EmailField(label="Correo electrónico")
    phone = forms.CharField(label="Teléfono o WhatsApp", max_length=30, required=False)
    lesson = forms.ModelChoiceField(
        label="Clase que te gustaría probar", queryset=Lesson.objects.none(), required=False,
        empty_label="Me da igual, propónganme un horario",
    )
    message = forms.CharField(
        label="¿Algo que debamos saber? (lesiones, experiencia, horarios)",
        widget=forms.Textarea(attrs={"rows": 3}), required=False, max_length=1000,
    )
    website = forms.CharField(required=False, widget=forms.HiddenInput)  # trampa para bots

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        now = timezone.now()
        self.fields["lesson"].queryset = Lesson.objects.filter(
            cancelled=False, starts__gt=now, starts__lte=now + timedelta(days=14)
        ).order_by("starts")
        self.fields["lesson"].label_from_instance = lambda lesson: (
            f"{date_format(timezone.localtime(lesson.starts), 'D j M · H:i')} · "
            f"{lesson.title} con {lesson.coach}"
        )


def trial(request):
    policy = Policy.current()
    if not policy.trial_enabled:
        raise Http404
    form = TrialForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        if not data["website"]:
            leads.capture(
                data["name"], data["email"], data["phone"], data["message"], data["lesson"]
            )
        return render(request, "trial_done.html", {"name": data["name"]})
    return render(request, "trial.html", {"form": form})


def studio_logo(request):
    studio = Studio.objects.filter(pk=1).exclude(logo_type="").first()
    if studio is None or not studio.logo:
        raise Http404
    response = HttpResponse(bytes(studio.logo), content_type=studio.logo_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = (
        "public, max-age=31536000, immutable"
        if request.GET.get("v") == str(studio.logo_version) else "no-cache"
    )
    return response


@login_required
@require_POST
def choose_spot(request, pk):
    booking = get_object_or_404(
        Booking.objects.select_related("lesson"), pk=pk, user=request.user, active=True
    )
    value = request.POST.get("equipo", "")
    spot = get_object_or_404(Spot, pk=value) if value.isdecimal() else None
    try:
        choose_spot_for(booking, spot, request.user)
    except BookingError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request, f"Listo: te esperamos en {spot.kind.lower()} {spot.label}." if spot
            else "Quitaste tu elección; el coach te asignará un lugar."
        )
    return redirect("detail", booking.lesson_id)
