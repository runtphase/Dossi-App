"""Mensajes del estudio a los inscritos de una clase o a una etiqueta.

Cada envío queda registrado con sus destinatarios y el estado de cada uno. Los
mensajes a una clase son avisos operativos y llegan a todos los inscritos; los
mensajes a una etiqueta son novedades y respetan a quien no quiere recibirlas.
Quien no tiene correo los ve igual en «Mensajes» dentro del portal.
"""

from datetime import timedelta
from django import forms
from django.core.mail import EmailMessage, get_connection
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format
from . import brand
from .models import Lesson, Message, MessageRecipient, StudentProfile, Studio


class MessageError(Exception):
    pass


class MessageForm(forms.Form):
    subject = forms.CharField(label="Asunto", max_length=120)
    body = forms.CharField(
        label="Mensaje", max_length=2000, widget=forms.Textarea(attrs={"rows": 6}),
        help_text="Se envía por correo y queda en «Mensajes» del portal de cada alumno.",
    )


def lesson_label(lesson):
    moment = date_format(timezone.localtime(lesson.starts), "D j/m H:i")
    return f"Inscritos en {lesson.title} · {moment}"


def lesson_audience(lesson):
    return [
        booking.user for booking in
        lesson.bookings.filter(active=True, user__is_active=True).select_related("user")
    ]


def tag_audience(tag):
    profiles = StudentProfile.objects.filter(
        tags=tag, user__is_active=True, user__is_staff=False
    ).select_related("user")
    return [profile.user for profile in profiles]


def lessons_for_desk(now=None):
    now = now or timezone.now()
    return Lesson.objects.filter(
        cancelled=False, starts__gte=now - timedelta(days=7), starts__lt=now + timedelta(days=30)
    ).order_by("starts")


def coach_can_write(user, lesson, now=None):
    now = now or timezone.now()
    return (
        lesson.coach_account_id == user.pk and not lesson.cancelled
        and lesson.starts >= now - timedelta(days=1)
    )


def news_refused(users):
    return set(
        StudentProfile.objects.filter(user__in=users, accepts_news=False)
        .values_list("user_id", flat=True)
    )


@transaction.atomic
def send(sender, subject, body, lesson=None, tag=None, role="recepcion", account_url=""):
    if (lesson is None) == (tag is None):
        raise MessageError("Elige una clase o una etiqueta.")
    if lesson is not None:
        users, audience, label = lesson_audience(lesson), "clase", lesson_label(lesson)
        refused = set()
    else:
        users, audience, label = tag_audience(tag), "etiqueta", f"Etiqueta «{tag.name}»"
        refused = news_refused(users)
    if not users:
        raise MessageError("No hay alumnos a quienes escribir.")
    message = Message.objects.create(
        audience=audience, lesson=lesson, tag=tag, audience_label=label,
        subject=subject.strip(), body=body.strip(), sender=sender, role=role,
    )
    outgoing = []
    for user in users:
        if user.pk in refused:
            status = "no_acepta"
        elif user.email:
            status = "enviado"
            outgoing.append(user.email)
        else:
            status = "sin_correo"
        MessageRecipient.objects.create(message=message, user=user, email=user.email, status=status)
    deliver(message, outgoing, account_url)
    return message


def deliver(message, addresses, account_url):
    if not addresses:
        return
    studio = Studio.current()
    text = message.body
    if message.audience == "etiqueta":
        text += (
            f"\n\nRecibes este correo porque eres alumno de {studio.name}. "
            "Si no quieres recibir novedades, desmarca la opción en Mi cuenta"
            + (f": {account_url}" if account_url else ".")
        )
    subject, body = brand.subject(message.subject), brand.body(text)
    reply_to = [studio.email] if studio.email else None

    def send_all():
        connection = get_connection(fail_silently=True)
        connection.send_messages([
            EmailMessage(subject, body, None, [address], reply_to=reply_to, connection=connection)
            for address in addresses
        ])

    transaction.on_commit(send_all)


def inbox(user):
    return (
        MessageRecipient.objects.filter(user=user)
        .exclude(status="no_acepta")
        .select_related("message", "message__sender")
        .order_by("-message__created")
    )


def unread(user):
    return inbox(user).filter(read_at__isnull=True).count()


def mark_read(user):
    inbox(user).filter(read_at__isnull=True).update(read_at=timezone.now())


def summary(message):
    reached = message.recipients.exclude(status="no_acepta").count()
    refused = message.recipients.filter(status="no_acepta").count()
    text = f"Enviamos «{message.subject}» a {reached} alumno(s)"
    if refused:
        text += f"; {refused} no acepta{'n' if refused > 1 else ''} novedades"
    return text + "."


def sender_name(message):
    if message.sender is None:
        return "Recepción"
    name = message.sender.get_full_name() or message.sender.get_username()
    return name if message.role == "coach" else "Recepción"

