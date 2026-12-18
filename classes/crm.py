"""CRM del estudio: búsqueda de alumnos y ficha con acciones de recepción."""

from datetime import datetime, timedelta
from django import forms
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from . import credits, ical, leads, messaging, packages
from .booking import (
    BookingError,
    book_appointment,
    book_lesson,
    cancel_appointment,
    cancel_booking,
    reschedule,
    staff_name,
)
from .models import (
    Appointment,
    Booking,
    CalendarFeed,
    Message,
    CreditMovement,
    Lead,
    LeadNote,
    Lesson,
    Package,
    Penalty,
    Purchase,
    Policy,
    Service,
    StaffNote,
    StudentProfile,
    Tag,
    WaitlistEntry,
)
from .scheduling import blocked_until, free_slots, lessons_with_places
from .waiver import needs_waiver

desk = staff_member_required(login_url="/entrar/")


def profile_of(user):
    return StudentProfile.objects.get_or_create(user=user)[0]


def students_queryset():
    """Cuentas de alumnos. Un coach aparece solo si también tiene saldo o reservas."""
    teaches = Q(teaching_lessons__isnull=False) | Q(services__isnull=False)
    learns = Q(wallet__isnull=False) | Q(booking__isnull=False)
    return (
        get_user_model()
        .objects.filter(is_staff=False, is_superuser=False)
        .filter(learns | ~teaches)
        .distinct()
    )


@desk
@permission_required("classes.view_studentprofile", raise_exception=True)
def students(request):
    query = request.GET.get("q", "").strip()
    tag = request.GET.get("etiqueta", "")
    people = students_queryset().annotate(
        last_visit=Max("booking__lesson__starts", filter=Q(booking__attended=True)),
        upcoming=Count(
            "booking",
            filter=Q(booking__active=True, booking__lesson__starts__gt=timezone.now()),
            distinct=True,
        ),
    ).select_related("wallet", "profile").prefetch_related("profile__tags")
    if query:
        people = people.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
            | Q(profile__phone__icontains=query)
        )
    if tag.isdigit():
        people = people.filter(profile__tags=tag)
    return render(
        request,
        "students.html",
        {
            "people": people.order_by("first_name", "username")[:200],
            "query": query,
            "tags": Tag.objects.all(),
            "tag": int(tag) if tag.isdigit() else None,
        },
    )


class ProfileForm(forms.ModelForm):
    first_name = forms.CharField(label="Nombre", max_length=150, required=False)
    last_name = forms.CharField(label="Apellidos", max_length=150, required=False)
    email = forms.EmailField(label="Correo", required=False)
    new_tags = forms.CharField(
        label="Nuevas etiquetas", required=False, help_text="Separadas por comas."
    )

    class Meta:
        model = StudentProfile
        fields = ["phone", "emergency_contact", "observations", "tags"]
        widgets = {
            "tags": forms.CheckboxSelectMultiple,
            "observations": forms.Textarea(attrs={"rows": 3}),
        }

    def save(self, commit=True):
        profile = super().save(commit)
        user = profile.user
        for field in ("first_name", "last_name", "email"):
            setattr(user, field, self.cleaned_data[field])
        user.save(update_fields=["first_name", "last_name", "email"])
        for name in self.cleaned_data["new_tags"].split(","):
            if name.strip():
                profile.tags.add(Tag.objects.get_or_create(name=name.strip()[:40])[0])
        return profile


def appointment_options(days=14, limit=80):
    """Horarios libres de todos los servicios para agendar desde recepción."""
    policy = Policy.current()
    today = timezone.localdate()
    options = []
    for service in Service.objects.filter(active=True).prefetch_related("staff"):
        for person in service.staff.all():
            for offset in range(days):
                for slot in free_slots(service, person, today + timedelta(days=offset), policy):
                    options.append((service, person, slot))
    options.sort(key=lambda option: option[2])
    return [
        (f"{service.pk}|{person.pk}|{slot.isoformat()}",
         f"{timezone.localtime(slot):%d/%m %H:%M} · {service.name} con {staff_name(person)}")
        for service, person, slot in options[:limit]
    ]


@desk
@permission_required("classes.view_studentprofile", raise_exception=True)
def student(request, pk):
    person = get_object_or_404(students_queryset(), pk=pk)
    profile = profile_of(person)
    now = timezone.now()
    bookings = Booking.objects.filter(user=person).select_related("lesson")
    appointments = Appointment.objects.filter(user=person).select_related("service", "staff")
    booked_ids = bookings.filter(active=True).values_list("lesson_id", flat=True)
    open_lessons = [
        lesson
        for lesson in lessons_with_places(
            Lesson.objects.filter(
                cancelled=False,
                starts__gt=now,
                starts__lt=now + timedelta(days=14),
            ).exclude(pk__in=booked_ids)
        )
        if lesson.free
    ]
    policy = Policy.current()
    balance, lots = credits.balance(person), packages.usable(person)
    upcoming = bookings.filter(active=True, lesson__starts__gt=now).order_by("lesson__starts")
    upcoming_appointments = appointments.filter(active=True, starts__gt=now)
    history = sorted(
        [b for b in bookings if b.lesson.starts <= now]
        + [a for a in appointments if a.starts <= now],
        key=lambda item: item.lesson.starts if isinstance(item, Booking) else item.starts,
        reverse=True,
    )[:30]
    return render(
        request,
        "student.html",
        {
            "person": person,
            "name": staff_name(person),
            "profile": profile,
            "form": ProfileForm(
                instance=profile,
                initial={
                    "first_name": person.first_name,
                    "last_name": person.last_name,
                    "email": person.email,
                },
            ),
            "balance": balance,
            "lots": lots,
            "pool": packages.pool(balance, lots),
            "catalog": Package.objects.filter(active=True),
            "memberships": membership_rows(person, now),
            "notices": person.notices.all()[:10],
            "pause_max": 90,
            "today": timezone.localdate(),
            "methods": [m for m in Purchase.METHODS if m[0] != "en_linea"],
            "purchases": [
                (p, packages.can_void(p))
                for p in person.purchases.exclude(status="pendiente").select_related("actor")[:10]
            ],
            "upcoming": upcoming,
            "upcoming_appointments": upcoming_appointments,
            "upcoming_count": upcoming.count() + upcoming_appointments.count(),
            "waiting": WaitlistEntry.objects.filter(
                user=person, lesson__starts__gt=now
            ).select_related("lesson"),
            "history": history,
            "attended": bookings.filter(attended=True).count()
            + appointments.filter(attended=True).count(),
            "no_shows": bookings.filter(no_show=True).count()
            + appointments.filter(no_show=True).count(),
            "penalties": Penalty.objects.filter(user=person).select_related(
                "booking__lesson", "appointment__service"
            )[:10],
            "blocked": blocked_until(person, policy),
            "waiver_on": bool(policy.waiver_text.strip()),
            "calendar_feed": CalendarFeed.objects.filter(user=person).first(),
            "received": person.messages_received.select_related("message")
            .order_by("-message__created")[:10],
            "waiver_pending": needs_waiver(person, policy),
            "movements": CreditMovement.objects.filter(user=person).select_related(
                "actor", "booking__lesson", "appointment__service"
            )[:15],
            "notes": person.staff_notes.select_related("author"),
            "open_lessons": open_lessons[:60],
            "slots": appointment_options(),
        },
    )


def membership_rows(person, now):
    from .membership_views import decorate

    return decorate(list(person.memberships.select_related("package", "current", "renewal")[:5]), now)


def back(pk, anchor=""):
    return redirect(f"/equipo/alumnos/{pk}/{anchor}")


@desk
@permission_required("classes.change_studentprofile", raise_exception=True)
@require_POST
def update_profile(request, pk):
    person = get_object_or_404(students_queryset(), pk=pk)
    form = ProfileForm(request.POST, instance=profile_of(person))
    if form.is_valid():
        form.save()
        messages.success(request, "Ficha actualizada.")
    else:
        messages.error(request, "Revisa los datos: " + "; ".join(
            f"{form.fields[f].label if f in form.fields else f}: {e[0]}"
            for f, e in form.errors.items()
        ))
    return back(pk)


@desk
@permission_required("classes.change_studentprofile", raise_exception=True)
@require_POST
def reset_calendar(request, pk):
    person = get_object_or_404(students_queryset(), pk=pk)
    ical.reset(person)
    messages.success(request, "Anulamos su enlace de calendario. Para volver a suscribirse usa el nuevo desde Mi cuenta.")
    return back(pk)


@desk
@permission_required("classes.add_staffnote", raise_exception=True)
@require_POST
def add_note(request, pk):
    person = get_object_or_404(students_queryset(), pk=pk)
    text = request.POST.get("text", "").strip()
    if text:
        StaffNote.objects.create(
            student=person,
            author=request.user,
            text=text[:2000],
            for_coach=request.POST.get("for_coach") == "on",
        )
        messages.success(request, "Nota guardada.")
    return back(pk, "#notas")


@desk
@permission_required("classes.change_booking", raise_exception=True)
@require_POST
def enroll(request, pk):
    person = get_object_or_404(students_queryset(), pk=pk)
    lesson = get_object_or_404(Lesson, pk=request.POST.get("clase") or 0)
    try:
        book_lesson(person, lesson, request.user, by_staff=True)
        messages.success(request, f"Inscripción confirmada en {lesson.title}.")
    except BookingError as error:
        messages.error(request, str(error))
    return back(pk)


@desk
@permission_required("classes.change_booking", raise_exception=True)
@require_POST
def change_student_booking(request, pk, booking):
    record = get_object_or_404(Booking, pk=booking, user_id=pk, active=True)
    lesson = get_object_or_404(Lesson, pk=request.POST.get("clase") or 0)
    try:
        reschedule(record, lesson, request.user, by_staff=True)
        messages.success(request, f"Reserva cambiada a {lesson.title}.")
    except BookingError as error:
        messages.error(request, f"{error} La reserva original sigue activa.")
    return back(pk)


@desk
@permission_required("classes.change_appointment", raise_exception=True)
@require_POST
def schedule_appointment(request, pk):
    person = get_object_or_404(students_queryset(), pk=pk)
    try:
        service_id, staff_id, moment = request.POST.get("horario", "").split("|")
        service = Service.objects.get(pk=service_id, active=True)
        staff = service.staff.get(pk=staff_id)
        starts = datetime.fromisoformat(moment)
        book_appointment(person, service, staff, starts, request.user, by_staff=True)
        messages.success(request, f"Cita agendada: {service.name}.")
    except (ValueError, Service.DoesNotExist, get_user_model().DoesNotExist):
        messages.error(request, "Elige un horario disponible.")
    except BookingError as error:
        messages.error(request, str(error))
    return back(pk)


@desk
@permission_required("classes.change_booking", raise_exception=True)
@require_POST
def cancel_student_booking(request, pk, booking):
    record = get_object_or_404(Booking, pk=booking, user_id=pk)
    try:
        refunded = cancel_booking(
            record, request.user, refund=request.POST.get("devolver") == "on",
            reason="Cancelada por recepción",
        )
        messages.success(
            request, "Reserva cancelada." + (" Crédito devuelto." if refunded else "")
        )
    except BookingError as error:
        messages.error(request, str(error))
    return back(pk)


@desk
@permission_required("classes.change_appointment", raise_exception=True)
@require_POST
def cancel_student_appointment(request, pk, appointment):
    record = get_object_or_404(Appointment, pk=appointment, user_id=pk)
    try:
        refunded = cancel_appointment(
            record, request.user, refund=request.POST.get("devolver") == "on",
            reason="Cancelada por recepción",
        )
        messages.success(
            request, "Cita cancelada." + (" Créditos devueltos." if refunded else "")
        )
    except BookingError as error:
        messages.error(request, str(error))
    return back(pk)


@desk
@permission_required("classes.change_wallet", raise_exception=True)
@require_POST
def adjust_credits(request, pk):
    person = get_object_or_404(students_queryset(), pk=pk)
    reason = request.POST.get("reason", "").strip()
    try:
        delta = int(request.POST.get("delta", ""))
    except ValueError:
        delta = 0
    if not delta or not reason:
        messages.error(request, "Indica una cantidad distinta de cero y el motivo.")
    else:
        try:
            credits.move(person, delta, "ajuste", reason, actor=request.user)
            messages.success(request, "Saldo actualizado.")
        except credits.InsufficientCredits:
            messages.error(request, "El saldo no puede quedar negativo.")
    return back(pk, "#saldo")


@desk
@permission_required("classes.add_purchase", raise_exception=True)
@require_POST
def sell_package(request, pk):
    person = get_object_or_404(students_queryset(), pk=pk)
    package = Package.objects.filter(pk=request.POST.get("paquete"), active=True).first()
    if package is None:
        messages.error(request, "Elige un paquete del catálogo.")
        return back(pk, "#paquetes")
    starts = None
    if request.POST.get("desde"):
        try:
            starts = timezone.make_aware(
                datetime.strptime(request.POST["desde"], "%Y-%m-%d")
            )
        except ValueError:
            messages.error(request, "La fecha de inicio no es válida.")
            return back(pk, "#paquetes")
    try:
        packages.sell(
            person, package, request.POST.get("metodo", ""),
            request.POST.get("referencia", ""), request.user, starts,
        )
        messages.success(request, f"Venta registrada: {package.name}.")
    except packages.SaleError as error:
        messages.error(request, str(error))
    return back(pk, "#paquetes")


@desk
@permission_required("classes.change_purchase", raise_exception=True)
@require_POST
def void_purchase(request, pk, purchase):
    record = get_object_or_404(Purchase, pk=purchase, user_id=pk)
    try:
        packages.void(record, request.user, "Anulada por recepción")
        messages.success(request, "Venta anulada.")
    except packages.SaleError as error:
        messages.error(request, str(error))
    return back(pk, "#paquetes")


def attach_coach_info(records):
    """Añade a cada reserva o cita lo que el coach debe saber del alumno:
    observaciones, etiquetas y notas marcadas como visibles para coaches."""
    records = list(records)
    ids = {record.user_id for record in records}
    policy = Policy.current()
    now = timezone.now()
    trials = leads.trial_bookings([r.pk for r in records if hasattr(r, "lesson_id")])
    profiles = {
        p.user_id: p
        for p in StudentProfile.objects.filter(user_id__in=ids).prefetch_related("tags")
    }
    notes = {}
    for note in StaffNote.objects.filter(student_id__in=ids, for_coach=True):
        notes.setdefault(note.student_id, []).append(note)
    for record in records:
        record.profile = profiles.get(record.user_id)
        record.coach_notes = notes.get(record.user_id, [])[:3]
        record.waiver_pending = needs_waiver(record.user, policy)
        record.renew = renewal_hint(record.user, now)
        record.trial = record.pk in trials and hasattr(record, "lesson_id")
    return records


def renewal_hint(user, now):
    """Aviso corto para que el coach recuerde renovar: sin saldo ni pase, o con
    todo lo que le queda a punto de vencer."""
    balance = credits.balance(user)
    lots = packages.usable(user, now)
    if not lots and not balance:
        return "Sin créditos ni pase"
    pool = balance - sum(lot.remaining for lot in lots)
    soon = now + timedelta(days=3)
    if lots and not pool and all(lot.expires and lot.expires <= soon for lot in lots):
        last = max(lot.expires for lot in lots)
        return f"Su paquete vence el {timezone.localtime(last):%d/%m}"
    return ""


class LeadForm(forms.ModelForm):
    class Meta:
        model = Lead
        fields = ["name", "email", "phone", "source", "message"]


class FollowUpForm(forms.ModelForm):
    class Meta:
        model = Lead
        fields = ["status", "next_action", "next_action_on"]
        widgets = {"next_action_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


def trial_lessons(user=None):
    now = timezone.now()
    lessons = Lesson.objects.filter(
        cancelled=False, starts__gt=now, starts__lt=now + timedelta(days=14)
    )
    if user is not None:
        lessons = lessons.exclude(bookings__user=user, bookings__active=True)
    return [lesson for lesson in lessons_with_places(lessons) if lesson.free]


@desk
@permission_required("classes.view_lead", raise_exception=True)
def lead_list(request):
    leads.sync_trials()
    status = request.GET.get("estado", "abiertos")
    people = Lead.objects.select_related("preferred", "user")
    if status == "abiertos":
        people = people.filter(status__in=Lead.OPEN).order_by("next_action_on", "-created")
    elif status in dict(Lead.STATUSES):
        people = people.filter(status=status)
    query = request.GET.get("q", "").strip()
    if query:
        people = people.filter(Q(name__icontains=query) | Q(email__icontains=query)
                               | Q(phone__icontains=query))
    if request.method == "POST":
        if not request.user.has_perm("classes.add_lead"):
            raise PermissionDenied
        form = LeadForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            lead = leads.capture(data["name"], data["email"], data["phone"], data["message"],
                                 source=data["source"], actor=request.user)
            messages.success(request, f"Interesado registrado: {lead.name}.")
            return redirect("lead", pk=lead.pk)
    else:
        form = LeadForm(initial={"source": "telefono"})
    return render(request, "leads.html", {
        "people": people[:200], "funnel": leads.funnel(), "status": status, "query": query,
        "form": form,
    })


@desk
@permission_required("classes.view_lead", raise_exception=True)
def lead(request, pk):
    leads.sync_trials()
    record = get_object_or_404(Lead.objects.select_related("user", "preferred", "trial__lesson"), pk=pk)
    return render(request, "lead.html", {
        "lead": record,
        "follow": FollowUpForm(instance=record),
        "notes": record.notes.select_related("author"),
        "lessons": trial_lessons(record.user),
    })


@desk
@permission_required("classes.change_lead", raise_exception=True)
@require_POST
def lead_follow(request, pk):
    record = get_object_or_404(Lead, pk=pk)
    before = record.get_status_display()
    form = FollowUpForm(request.POST, instance=record)
    if form.is_valid():
        form.save()
        if record.get_status_display() != before:
            LeadNote.objects.create(lead=record, author=request.user,
                                    text=f"Estado: {before} → {record.get_status_display()}.")
        messages.success(request, "Seguimiento guardado.")
    else:
        messages.error(request, "Revisa el estado y la fecha.")
    return redirect("lead", pk=pk)


@desk
@permission_required("classes.change_lead", raise_exception=True)
@require_POST
def lead_note(request, pk):
    record = get_object_or_404(Lead, pk=pk)
    text = request.POST.get("text", "").strip()
    if text:
        LeadNote.objects.create(lead=record, author=request.user, text=text)
        if record.status == "nuevo":
            record.status = "contactado"
            record.save(update_fields=["status", "updated"])
    return redirect("lead", pk=pk)


@desk
@permission_required("classes.change_lead", raise_exception=True)
@permission_required("classes.change_booking", raise_exception=True)
@require_POST
def lead_trial(request, pk):
    record = get_object_or_404(Lead, pk=pk)
    lesson = get_object_or_404(Lesson, pk=request.POST.get("clase") or 0)
    try:
        leads.schedule_trial(record, lesson, request.user, request,
                             courtesy=request.POST.get("cortesia") == "on")
        messages.success(request, f"Clase de prueba agendada en {lesson.title}.")
    except (leads.LeadError, credits.InsufficientCredits) as error:
        messages.error(request, str(error) or "No se pudo agendar.")
    return redirect("lead", pk=pk)


def parse_audience(value):
    """«clase:12» o «etiqueta:3» → (clase, etiqueta)."""
    kind, _, pk = (value or "").partition(":")
    if not pk.isdigit():
        return None, None
    if kind == "clase":
        return messaging.lessons_for_desk().filter(pk=pk).first(), None
    if kind == "etiqueta":
        return None, Tag.objects.filter(pk=pk).first()
    return None, None


def with_choice(items, kind):
    items = list(items)
    for item in items:
        item.choice = f"{kind}:{item.pk}"
    return items


@desk
@permission_required("classes.view_message", raise_exception=True)
def message_list(request):
    form = messaging.MessageForm(request.POST or None)
    chosen = request.POST.get("destino") or (
        f"clase:{request.GET['clase']}" if request.GET.get("clase")
        else f"etiqueta:{request.GET['etiqueta']}" if request.GET.get("etiqueta") else ""
    )
    if request.method == "POST":
        if not request.user.has_perm("classes.add_message"):
            raise PermissionDenied
        lesson, tag = parse_audience(chosen)
        if form.is_valid():
            try:
                message = messaging.send(
                    request.user, form.cleaned_data["subject"], form.cleaned_data["body"],
                    lesson=lesson, tag=tag,
                    account_url=request.build_absolute_uri("/cuenta/"),
                )
            except messaging.MessageError as error:
                messages.error(request, str(error))
            else:
                messages.success(request, messaging.summary(message))
                return redirect("message", message.pk)
    lesson, tag = parse_audience(chosen)
    audience = (
        messaging.lesson_audience(lesson) if lesson
        else messaging.tag_audience(tag) if tag else None
    )
    history = Message.objects.select_related("sender", "lesson", "tag").annotate(
        total=Count("recipients"),
        emailed=Count("recipients", filter=Q(recipients__status="enviado")),
        seen=Count("recipients", filter=Q(recipients__read_at__isnull=False)),
    )[:50]
    return render(request, "messages.html", {
        "form": form,
        "chosen": chosen,
        "audience_count": None if audience is None else len(audience),
        "lessons": with_choice(messaging.lessons_for_desk(), "clase"),
        "tags": with_choice(Tag.objects.annotate(people=Count("studentprofile")), "etiqueta"),
        "history": history,
    })


@desk
@permission_required("classes.view_message", raise_exception=True)
def message(request, pk):
    item = get_object_or_404(Message.objects.select_related("sender", "lesson", "tag"), pk=pk)
    recipients = item.recipients.select_related("user")
    return render(request, "message.html", {
        "item": item,
        "sender_name": messaging.sender_name(item),
        "recipients": recipients,
        "seen": sum(1 for r in recipients if r.read_at),
    })
