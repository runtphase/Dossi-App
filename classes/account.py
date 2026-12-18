"""Cuenta del alumno: datos, historial, consentimiento, contraseña y calendario."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordResetView
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from .models import Appointment, Booking, Policy, StudentProfile, Studio
from .waiver import accept_waiver, needs_waiver
from . import brand, ical, messaging
from .reports import student_activity


class AccountForm(forms.ModelForm):
    first_name = forms.CharField(label="Nombre", max_length=150, required=False)
    last_name = forms.CharField(label="Apellidos", max_length=150, required=False)
    email = forms.EmailField(
        label="Correo electrónico",
        help_text="Para confirmaciones, recordatorios y recuperar tu contraseña.",
    )

    class Meta:
        model = StudentProfile
        fields = ["phone", "emergency_contact", "observations", "accepts_news"]
        labels = {"observations": "Lesiones o cuidados que tu coach debe conocer"}
        help_texts = {"observations": "Solo lo ven tu coach y recepción."}
        widgets = {"observations": forms.Textarea(attrs={"rows": 3})}

    field_order = ["first_name", "last_name", "email", "phone", "emergency_contact",
                   "observations", "accepts_news"]

    def save(self, commit=True):
        profile = super().save(commit)
        user = profile.user
        for field in ("first_name", "last_name", "email"):
            setattr(user, field, self.cleaned_data[field])
        user.save(update_fields=["first_name", "last_name", "email"])
        return profile


@login_required
def account(request):
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)
    user = request.user
    form = AccountForm(
        request.POST or None,
        instance=profile,
        initial={
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
        },
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Datos guardados.")
        return redirect("account")
    now = timezone.now()
    history = sorted(
        list(
            Booking.objects.filter(user=user, lesson__starts__lte=now)
            .exclude(active=False, attended=False, no_show=False)
            .select_related("lesson")
        )
        + list(
            Appointment.objects.filter(user=user, starts__lte=now)
            .exclude(active=False, attended=False, no_show=False)
            .select_related("service", "staff")
        ),
        key=lambda item: item.lesson.starts if isinstance(item, Booking) else item.starts,
        reverse=True,
    )
    policy = Policy.current()
    return render(
        request,
        "account_profile.html",
        {
            "form": form,
            "profile": profile,
            "history": history[:50],
            "attended": sum(1 for item in history if item.attended),
            "activity": student_activity(user, now),
            "waiver_on": bool(policy.waiver_text.strip()),
            "waiver_pending": needs_waiver(user, policy),
        },
    )


def safe_next(request, fallback):
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return target
    return fallback


@login_required
def waiver(request):
    policy = Policy.current()
    if not policy.waiver_text.strip():
        return redirect(safe_next(request, "/cuenta/"))
    if request.method == "POST":
        if request.POST.get("acepto") == "on":
            accept_waiver(request.user, policy)
            messages.success(request, "Consentimiento aceptado. Ya puedes reservar.")
            return redirect(safe_next(request, "/"))
        messages.error(request, "Marca la casilla para aceptar.")
    profile = StudentProfile.objects.filter(user=request.user).first()
    return render(
        request,
        "waiver.html",
        {
            "policy": policy,
            "pending": needs_waiver(request.user, policy),
            "profile": profile,
            "next": safe_next(request, ""),
        },
    )


class StudioPasswordResetView(PasswordResetView):
    """Recuperar contraseña con el nombre y el pie del estudio vigentes."""

    def form_valid(self, form):
        self.extra_email_context = brand.email_context()
        return super().form_valid(form)


def calendar_response(events, name, request, filename=None):
    body = ical.render(events, name, request.get_host(), feed=filename is None)
    response = HttpResponse(body, content_type="text/calendar; charset=utf-8")
    response["X-Robots-Tag"] = "noindex"
    response["Cache-Control"] = "private, no-cache"
    if filename:
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def feed_links(request, token, scope):
    url = request.build_absolute_uri(f"/calendario/{token}/{scope}.ics")
    return {"https": url, "webcal": "webcal://" + url.split("://", 1)[1]}


@login_required
def calendar(request):
    if request.method == "POST":
        ical.reset(request.user)
        messages.success(request, "Creamos un enlace nuevo. El anterior ya no funciona: vuelve a suscribirte.")
        return redirect("calendar")
    feed = ical.feed_for(request.user)
    teaches = request.user.teaching_lessons.exists() or request.user.appointments_given.exists()
    return render(request, "calendar.html", {
        "personal": feed_links(request, feed.token, "mi"),
        "studio_feed": feed_links(request, feed.token, "estudio") if ical.can_see_studio(request.user) else None,
        "teaches_feed": teaches,
    })


def calendar_feed(request, token, scope):
    user = ical.user_for(token)
    if user is None or scope not in ("mi", "estudio"):
        raise Http404
    studio = Studio.current()
    absolute = request.build_absolute_uri
    if scope == "estudio":
        if not ical.can_see_studio(user):
            raise Http404
        return calendar_response(ical.studio_events(absolute), f"{studio.name} · Agenda del estudio", request)
    return calendar_response(ical.personal_events(user, absolute), f"{studio.name} · {ical.person(user)}", request)


@login_required
def booking_calendar(request, pk):
    booking = get_object_or_404(
        Booking.objects.select_related("lesson"), pk=pk, user=request.user, active=True
    )
    event = ical.booking_event(booking, Studio.current(), request.build_absolute_uri)
    return calendar_response([event], "", request, f"clase-{booking.pk}.ics")


@login_required
def appointment_calendar(request, pk):
    appointment = get_object_or_404(
        Appointment.objects.select_related("service", "staff"), pk=pk, user=request.user, active=True
    )
    event = ical.appointment_event(appointment, Studio.current(), request.build_absolute_uri)
    return calendar_response([event], "", request, f"cita-{appointment.pk}.ics")


@login_required
def inbox(request):
    received = list(messaging.inbox(request.user)[:100])
    messaging.mark_read(request.user)
    for item in received:
        item.sender_name = messaging.sender_name(item.message)
    return render(request, "inbox.html", {"received": received})


class NoticePreferences(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ["email_reminders", "email_notices", "accepts_news"]


@login_required
def notices(request):
    """Centro de avisos: todo lo que el estudio le avisó, con o sin correo."""
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)
    form = NoticePreferences(request.POST or None, instance=profile)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, "Preferencias guardadas.")
        return redirect("notices")
    items = list(request.user.notices.all()[:50])
    unread = {item.pk for item in items if item.read_at is None}
    if unread:
        request.user.notices.filter(read_at__isnull=True).update(read_at=timezone.now())
    return render(request, "notices.html", {"items": items, "unread": unread, "form": form})
