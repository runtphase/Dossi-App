"""python -m preview.run seed|alumno|coach|recepcion|plataforma"""

import os
import sys

PORTS = {"alumno": 8131, "coach": 8132, "recepcion": 8133, "plataforma": 8134}


def seed():
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Permission
    from django.core.management import call_command
    from django.db import transaction
    from django.utils import timezone
    from datetime import time
    from classes.credits import move
    from classes.waiver import accept_waiver
    from classes.models import (
        Availability, Booking, Lesson, Policy, Service, StaffNote, StudentProfile, Tag,
        Wallet,
    )

    call_command("migrate", interactive=False)
    call_command("demo")
    with transaction.atomic():
        users = get_user_model().objects
        coach, _ = users.get_or_create(
            username="ana", defaults={"first_name": "Ana", "last_name": "Ruiz"}
        )
        reception, _ = users.get_or_create(
            username="recepcion", defaults={"is_staff": True}
        )
        reception.user_permissions.set(
            Permission.objects.filter(
                content_type__app_label="classes",
                codename__in=[
                    "view_lesson",
                    "change_lesson",
                    "add_lesson",
                    "view_wallet",
                    "change_wallet",
                    "view_booking",
                    "change_booking",
                    "view_appointment",
                    "change_appointment",
                    "view_series",
                    "add_series",
                    "change_series",
                    "view_service",
                    "view_availability",
                    "view_penalty",
                    "change_penalty",
                    "view_policy",
                    "change_policy",
                    "view_studentprofile",
                    "change_studentprofile",
                    "add_staffnote",
                    "view_tag",
                    "add_tag",
                    "change_tag",
                ],
            )
        )
        Lesson.objects.filter(coach="Ana Ruiz").update(coach_account=coach)
        first = Lesson.objects.filter(
            coach_account=coach, starts__date=timezone.localdate()
        ).first()
        for username, name in [("paula", "Paula"), ("leo", "Leo")]:
            student, _ = users.get_or_create(
                username=username, defaults={"first_name": name}
            )
            if not Wallet.objects.filter(user=student).exists():
                move(student, 3, "apertura", "Saldo de muestra")
            Booking.objects.get_or_create(user=student, lesson=first)
        profile, _ = StudentProfile.objects.get_or_create(
            user=users.get(username="paula"),
            defaults={"phone": "+52 55 1234 5678", "observations": "Lesión lumbar leve: evitar flexión profunda."},
        )
        profile.tags.add(Tag.objects.get_or_create(name="Mañanas")[0])
        StaffNote.objects.get_or_create(
            student=profile.user,
            text="Prefiere el reformer junto a la ventana.",
            defaults={"author": reception, "for_coach": True},
        )
        policy = Policy.current()
        if not policy.waiver_text:
            policy.waiver_text = (
                "Declaro que estoy en condiciones de realizar actividad física y que "
                "informaré al coach de cualquier lesión o condición.\n\n"
                "Acepto la política de cancelación y de inasistencias del estudio."
            )
            policy.save()
        accept_waiver(users.get(username="leo"), policy)
        service, _ = Service.objects.get_or_create(
            name="Sesión privada de reformer",
            defaults={
                "minutes": 50,
                "credits": 2,
                "room": "Sala 2",
                "description": "Trabajo individual con tu coach.",
            },
        )
        service.staff.add(coach)
        for weekday in range(5):
            Availability.objects.get_or_create(
                staff=coach, weekday=weekday, start=time(12), end=time(17)
            )


if __name__ == "__main__":
    import django
    from django.contrib.staticfiles.handlers import StaticFilesHandler
    from django.core.wsgi import get_wsgi_application
    from waitress import serve

    role = sys.argv[1] if len(sys.argv) == 2 else ""
    if role not in {*PORTS, "seed"}:
        sys.exit(__doc__)
    os.environ["DJANGO_SETTINGS_MODULE"] = "preview.settings"
    os.environ["PILATES_PREVIEW_ROLE"] = role
    django.setup()
    if role == "seed":
        seed()
    else:
        serve(
            StaticFilesHandler(get_wsgi_application()),
            host="127.0.0.1",
            port=PORTS[role],
        )
