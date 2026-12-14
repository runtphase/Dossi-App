"""Cuenta del alumno: datos, historial, consentimiento y contraseña."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordResetView
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from .models import Appointment, Booking, Policy, StudentProfile
from .waiver import accept_waiver, needs_waiver
from . import brand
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
        fields = ["phone", "emergency_contact", "observations"]
        labels = {"observations": "Lesiones o cuidados que tu coach debe conocer"}
        help_texts = {"observations": "Solo lo ven tu coach y recepción."}
        widgets = {"observations": forms.Textarea(attrs={"rows": 3})}

    field_order = ["first_name", "last_name", "email", "phone", "emergency_contact",
                   "observations"]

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
