"""Interesados y clases de prueba: captura pública, embudo y conversión."""

import re
import secrets
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordResetForm
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from . import credits
from .models import Lead, LeadNote, Wallet


class LeadError(Exception):
    pass


def _mail(address, subject, body):
    if not address:
        return
    name = settings.STUDIO_NAME
    transaction.on_commit(
        lambda: send_mail(f"{name} · {subject}", f"{body}\n\n{name}", None, [address],
                          fail_silently=True)
    )


def open_lead(email):
    if not email:
        return None
    return Lead.objects.filter(email__iexact=email, status__in=Lead.OPEN).first()


def account_for(email):
    if not email:
        return None
    return get_user_model().objects.filter(
        email__iexact=email, is_staff=False, is_superuser=False
    ).first()


@transaction.atomic
def capture(name, email, phone="", message="", preferred=None, source="web", actor=None):
    """Registra o actualiza un interesado. Un mismo correo con un caso abierto no
    duplica la ficha: se suma la nueva solicitud a su seguimiento."""
    email = (email or "").strip().lower()
    lead = open_lead(email)
    if lead:
        lead.phone = phone or lead.phone
        lead.preferred = preferred or lead.preferred
        lead.save(update_fields=["phone", "preferred", "updated"])
        LeadNote.objects.create(
            lead=lead, author=actor, text=f"Volvió a escribir. {message}".strip()
        )
    else:
        lead = Lead.objects.create(
            name=name.strip()[:120], email=email, phone=phone.strip()[:30],
            message=message.strip(), preferred=preferred, source=source,
            user=account_for(email), next_action="Contactar",
            next_action_on=timezone.localdate(),
        )
    if source == "web":
        _mail(
            email,
            "Recibimos tu solicitud de clase de prueba",
            f"Hola {lead.name}: gracias por tu interés. Te escribiremos para confirmar tu "
            "clase de prueba"
            + (f", que pediste para {preferred.title} el "
               f"{timezone.localtime(preferred.starts):%d/%m a las %H:%M}" if preferred else "")
            + ".",
        )
    return lead


def unique_username(email, name):
    base = re.sub(r"[^\w.@+-]", "", (email.split("@")[0] if email else name).lower())[:30]
    base = base or "alumno"
    users = get_user_model().objects
    candidate, n = base, 1
    while users.filter(username=candidate).exists():
        n += 1
        candidate = f"{base}{n}"
    return candidate


@transaction.atomic
def ensure_account(lead, request=None):
    """Crea la cuenta del interesado si no existe y le envía el enlace para elegir
    contraseña. Devuelve (usuario, creada)."""
    if lead.user_id:
        return lead.user, False
    if not lead.email:
        raise LeadError("Para crear la cuenta hace falta el correo del interesado.")
    user = account_for(lead.email)
    created = user is None
    if created:
        first, _, last = lead.name.partition(" ")
        user = get_user_model().objects.create_user(
            unique_username(lead.email, lead.name), email=lead.email,
            password=secrets.token_urlsafe(24), first_name=first[:150], last_name=last[:150],
        )
        Wallet.objects.get_or_create(user=user)
        if lead.phone:
            from .crm import profile_of

            profile = profile_of(user)
            profile.phone = lead.phone
            profile.save(update_fields=["phone"])
        if request is not None:
            form = PasswordResetForm({"email": user.email})
            if form.is_valid():
                transaction.on_commit(lambda: form.save(
                    request=request,
                    use_https=request.is_secure(),
                    subject_template_name="trial_welcome_subject.txt",
                    email_template_name="trial_welcome_email.txt",
                    extra_email_context={"studio_name": settings.STUDIO_NAME},
                ))
    lead.user = user
    lead.save(update_fields=["user", "updated"])
    return user, created


@transaction.atomic
def schedule_trial(lead, lesson, actor, request=None, courtesy=True):
    """Inscribe al interesado en su clase de prueba con el mismo cupo que la web.
    Con `courtesy` le regala el crédito de esa clase."""
    from .booking import BookingError, book_lesson

    user, created = ensure_account(lead, request)
    if courtesy:
        credits.move(user, 1, "ajuste", "Clase de prueba de cortesía", actor=actor)
    try:
        booking = book_lesson(user, lesson, actor, by_staff=True)
    except BookingError as error:
        raise LeadError(str(error))
    lead.trial = booking
    lead.status = "agendado"
    lead.next_action = "Confirmar asistencia y ofrecer paquete"
    lead.next_action_on = timezone.localdate(lesson.starts)
    lead.save(update_fields=["trial", "status", "next_action", "next_action_on", "updated"])
    LeadNote.objects.create(
        lead=lead, author=actor,
        text=f"Clase de prueba agendada: {lesson.title}, "
        f"{timezone.localtime(lesson.starts):%d/%m %H:%M}."
        + (" Cuenta creada y enlace para elegir contraseña enviado." if created else ""),
    )
    return booking


def convert(user, reason):
    """Marca como alumno los casos abiertos de esa cuenta o de su correo."""
    leads = Lead.objects.filter(status__in=Lead.OPEN)
    matches = leads.filter(user=user)
    if user.email:
        matches = matches | leads.filter(email__iexact=user.email, user__isnull=True)
    count = 0
    for lead in matches:
        lead.user = user
        lead.status = "convertido"
        lead.next_action = ""
        lead.next_action_on = None
        lead.save(update_fields=["user", "status", "next_action", "next_action_on", "updated"])
        LeadNote.objects.create(lead=lead, text=reason)
        count += 1
    return count


def sync_trials():
    """Las pruebas marcadas como asistidas avanzan solas en el embudo."""
    for lead in Lead.objects.filter(status="agendado", trial__attended=True):
        lead.status = "asistio"
        lead.next_action = "Ofrecer paquete"
        lead.next_action_on = timezone.localdate()
        lead.save(update_fields=["status", "next_action", "next_action_on", "updated"])
    for lead in Lead.objects.filter(status="agendado", trial__no_show=True).exclude(
        next_action="Reagendar la prueba"
    ):
        lead.next_action = "Reagendar la prueba"
        lead.next_action_on = timezone.localdate()
        lead.save(update_fields=["next_action", "next_action_on", "updated"])


def funnel():
    counts = dict.fromkeys(dict(Lead.STATUSES), 0)
    for status in Lead.objects.values_list("status", flat=True):
        counts[status] += 1
    return [(key, label, counts[key]) for key, label in Lead.STATUSES]


def trial_bookings(booking_ids):
    return set(
        Lead.objects.filter(trial_id__in=booking_ids).values_list("trial_id", flat=True)
    )

