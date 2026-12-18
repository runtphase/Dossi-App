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
    from datetime import time, timedelta
    from classes.credits import move
    from classes.waiver import accept_waiver
    from classes.models import (
        Availability, Booking, CoachProfile, Lesson, Package, Policy, Service, StaffNote,
        StudentProfile, SubRequest, Tag, Wallet,
    )
    from classes.staffing import request_sub
    from decimal import Decimal
    from classes.packages import sell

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
                    "view_package",
                    "add_package",
                    "change_package",
                    "view_purchase",
                    "add_purchase",
                    "change_purchase",
                    "view_coachprofile",
                    "change_coachprofile",
                    "view_subrequest",
                    "change_subrequest",
                    "view_lead",
                    "add_lead",
                    "change_lead",
                    "view_studio",
                    "change_studio",
                    "view_message",
                    "add_message",
                    "view_spot",
                    "add_spot",
                    "change_spot",
                ],
            )
        )
        Lesson.objects.filter(coach="Ana Ruiz").update(coach_account=coach)
        luis, _ = users.get_or_create(
            username="luis", defaults={"first_name": "Luis", "last_name": "Vega"}
        )
        Lesson.objects.filter(coach="Luis Vega").update(coach_account=luis)
        for person, base in [(coach, "220"), (luis, "200")]:
            CoachProfile.objects.get_or_create(
                user=person,
                defaults={"rate_class": Decimal(base), "rate_student": Decimal("20"),
                          "rate_appointment": Decimal("350")},
            )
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
        catalog = [
            ("Clase suelta", 1, False, "250", 15, "Para probar o completar tu semana."),
            ("8 clases", 8, False, "1600", 45, "Dos clases por semana durante un mes."),
            ("Mensual ilimitado", 0, True, "2400", 30, "Todas las clases grupales del mes."),
        ]
        for position, (name, amount, unlimited, price, days, text) in enumerate(catalog):
            Package.objects.get_or_create(
                name=name,
                defaults={"credits": amount, "unlimited": unlimited, "price": Decimal(price),
                          "validity_days": days, "description": text, "position": position},
            )
        paula = users.get(username="paula")
        if not paula.purchases.exists():
            sale = sell(paula, Package.objects.get(name="8 clases"), "tarjeta", "TPV 0042",
                        reception)
            sale.expires = timezone.now() + timedelta(days=5)
            sale.save(update_fields=["expires"])
        if not SubRequest.objects.exists():
            later = Lesson.objects.filter(
                coach_account=luis, starts__gt=timezone.now() + timedelta(days=1)
            ).first()
            if later:
                request_sub(later, luis, "Cita médica")
        from classes.leads import capture
        from classes.models import Lead

        if not Lead.objects.exists():
            capture("Marta Gil", "marta@example.com", "+52 55 8765 4321",
                    "Nunca he hecho reformer. Tengo una lesión de hombro antigua.",
                    Lesson.objects.filter(starts__gt=timezone.now()).first())
            capture("Sofía León", "sofia@example.com", "+52 55 1111 2222",
                    "Vi su Instagram", source="redes", actor=reception)
            Lead.objects.filter(name="Sofía León").update(
                status="contactado", next_action="Enviar horarios",
                next_action_on=timezone.localdate() - timedelta(days=1))
        from classes.models import Studio

        Studio.objects.filter(pk=Studio.current().pk, address="").update(
            accent="#2f5d50", address="Av. Álvaro Obregón 120, Roma Norte, CDMX",
            maps_url="https://maps.google.com/?q=Roma+Norte+CDMX",
            whatsapp="+52 55 1234 5678", instagram="estudio.pilates",
            email="hola@example.com",
        )
        from classes.messaging import send
        from classes.models import Message

        if not Message.objects.exists():
            busy = Lesson.objects.filter(
                starts__gt=timezone.now(), bookings__active=True, cancelled=False
            ).order_by("starts").first()
            if busy:
                send(reception, "Cambio de sala",
                     "Mañana la clase será en la Sala 2, al fondo del pasillo. "
                     "Te esperamos 10 minutos antes.", lesson=busy)
        from classes.models import Spot
        from classes.spots import build_grid

        if not Spot.objects.exists():
            build_grid("Sala 1", "Reformer", "R", 2, 4)
            first = Lesson.objects.filter(
                room="Sala 1", starts__gt=timezone.now(), bookings__active=True
            ).order_by("starts").first()
            if first:
                for booking, label in zip(first.bookings.filter(active=True).order_by("pk"), ["R2", "R5"]):
                    booking.spot = Spot.objects.get(room="Sala 1", label=label)
                    booking.save(update_fields=["spot"])
        leo = users.get(username="leo")
        if not leo.purchases.exists():
            sell(leo, Package.objects.get(name="Mensual ilimitado"), "efectivo",
                 actor=reception)
        for weekday in range(5):
            Availability.objects.get_or_create(
                staff=coach, weekday=weekday, start=time(12), end=time(17)
            )
        # Recepción de muestra es la titular: ve toda la administración y las cuentas.
        users.filter(pk=reception.pk).update(is_superuser=True, first_name="Rocío",
                                             last_name="Campos", email="rocio@example.com")
        # Una segunda cuenta con acceso parcial, para ver los niveles por área.
        from django.contrib.auth.models import Permission
        from classes.manage import AREAS

        helper, made = users.get_or_create(
            username="marta", defaults={"is_staff": True, "first_name": "Marta",
                                        "last_name": "Solís", "email": "marta@example.com"})
        if made:
            helper.set_unusable_password()
            helper.save()
            names = [name for key, _, view, manage in AREAS
                     for name in view + (manage if key in ("agenda", "alumnos") else [])
                     if key in ("agenda", "alumnos", "ventas", "interesados")]
            helper.user_permissions.set(Permission.objects.filter(
                content_type__app_label="classes", codename__in=names))
        # La mensualidad ilimitada es una membresía; la de Leo ya tiene la renovación por cobrar.
        from classes.memberships import run as renew, track
        from classes.models import Membership

        if not Membership.objects.exists():
            Package.objects.filter(name="Mensual ilimitado").update(recurring=True)
            sale = leo.purchases.filter(status="pagada").first()
            if sale:
                sale.refresh_from_db()
                track(sale)
                renew(sale.expires - timedelta(days=2))
        # Una clase que empieza pronto, para ver el pase y las llegadas.
        from classes.checkin import arriving, check_in

        if not arriving().exists():
            soon = Lesson.objects.create(
                title="Mat express", mode="mat", coach="Ana Ruiz", coach_account=coach,
                room="Sala 2", capacity=6,
                starts=timezone.now().replace(second=0, microsecond=0) + timedelta(minutes=25),
            )
            for name in ("paula", "leo"):
                Booking.objects.get_or_create(lesson=soon, user=users.get(username=name))
            check_in(users.get(username="leo"), reception, "recepcion")
        from classes.models import Series
        from classes.scheduling import sync_series

        if not Series.objects.exists():
            sync_series(Series.objects.create(
                title="Reformer sábados", mode="reformer", coach="Ana Ruiz", coach_account=coach,
                room="Sala 2", weekdays="5", time=time(10), capacity=6,
                first_day=timezone.localdate(), last_day=timezone.localdate() + timedelta(weeks=8),
            ))


def seed_platform():
    """Directorio de muestra del panel central, con datos ficticios."""
    from datetime import timedelta
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group
    from django.core.management import call_command
    from django.utils import timezone
    from plataforma.models import AuditEntry, BrandVersion, Tenant

    call_command("migrate", interactive=False, verbosity=0)
    if Tenant.objects.exists():
        return
    users = get_user_model().objects
    team = {}
    for username, first, last, role in [
        ("ada", "Ada", "Navarro", "Administración"),
        ("olga", "Olga", "Prieto", "Operaciones"),
        ("saul", "Saúl", "Medina", "Soporte"),
    ]:
        team[username] = users.create(username=username, first_name=first, last_name=last,
                                      email=f"{username}@example.com")
        team[username].groups.add(Group.objects.get(name=role))
    now = timezone.now()
    common = {"timezone": "America/Mexico_City", "currency": "MXN"}
    centro = Tenant.objects.create(
        name="Estudio Centro", slug="centro", stage="activo", public_name="Estudio de pilates",
        owner_name="Marta Gil", owner_email="marta@example.com", owner_phone="+52 55 8765 4321",
        manager=team["olga"], accent="#2f5d50",
        address="Av. Álvaro Obregón 120, Roma Norte, CDMX",
        maps_url="https://maps.google.com/?q=Roma+Norte+CDMX", whatsapp="+52 55 1234 5678",
        instagram="estudio.pilates", email="hola@example.com", environment="produccion",
        service_url="http://127.0.0.1:8131", custom_domain="reservas.estudiocentro.example",
        service_ref="estudio-centro", volume_ref="centro-data", version="main · 2026-12-15",
        payment_provider="mercadopago", payment_status="conectado", seller_ref="MP-4821",
        modules=["citas", "paquetes", "pago_en_linea", "mapa_equipos", "mensajes",
                 "interesados", "nomina", "reportes", "widget"],
        brand_changed=now - timedelta(days=6), brand_published=now - timedelta(days=6), **common,
    )
    version = BrandVersion.objects.create(tenant=centro, actor=team["olga"], data=centro.brand_data())
    BrandVersion.objects.filter(pk=version.pk).update(created=centro.brand_published)
    Tenant.objects.create(
        name="Estudio Norte", slug="norte", stage="pruebas", public_name="Norte Pilates",
        owner_name="Raúl Ortega", owner_email="raul@example.com", manager=team["olga"],
        accent="#8a3b2e", whatsapp="+52 81 5555 0101", instagram="nortepilates",
        service_url="http://127.0.0.1:8139", service_ref="estudio-norte-pruebas",
        volume_ref="norte-pruebas", version="main · 2026-12-12", payment_provider="mercadopago",
        payment_status="pendiente", modules=["citas", "paquetes", "pago_en_linea", "reportes"],
        brand_changed=now - timedelta(days=1), healthy=False, checked_at=now - timedelta(hours=3),
        check_detail="No se pudo conectar con el portal.", **common,
    )
    Tenant.objects.create(
        name="Pilates Roma", slug="roma", stage="alta", public_name="Pilates Roma",
        owner_name="Elena Ríos", owner_email="elena@example.com", manager=team["ada"],
        accent="#3c4a7a", payment_provider="stripe", payment_status="sin_configurar",
        modules=["paquetes", "mensajes"], **common,
    )
    Tenant.objects.create(name="Studio Sur", slug="sur", public_name="Studio Sur",
                          notes="Primera llamada el 18 de diciembre.", **common)
    Tenant.objects.create(
        name="Casa Reformer", slug="casa-reformer", stage="archivado",
        public_name="Casa Reformer", owner_name="Iván Soto", accent="#5b5148", **common,
    )
    for days, who, slug, action, detail in [
        (9, "ada", None, "Miembro añadido", "Saúl Medina (saul) como Soporte."),
        (8, "olga", "centro", "Estudio creado", "Borrador «Estudio Centro» (centro)."),
        (7, "olga", "centro", "Alta técnica actualizada",
         "URL del portal: vacío → http://127.0.0.1:8131\nEntorno: Pruebas → Producción"),
        (6, "olga", "centro", "Marca editada",
         "Color de acento: #212320 → #2f5d50\nInstagram: vacío → estudio.pilates"),
        (6, "olga", "centro", "Marca publicada", "«Estudio de pilates», acento #2f5d50."),
        (5, "olga", "centro", "Cobros actualizados",
         "Estado de la cuenta: Pendiente de vincular → Conectada"),
        (4, "olga", "centro", "Configuración actualizada", "Etapa: En pruebas → Activo"),
        (3, "olga", "norte", "Estudio creado", "Borrador «Estudio Norte» (norte)."),
        (1, "olga", "norte", "Marca editada", "Color de acento: #212320 → #8a3b2e"),
        (1, "ada", "roma", "Estudio creado", "Borrador «Pilates Roma» (roma)."),
    ]:
        entry = AuditEntry.objects.create(
            tenant=Tenant.objects.filter(slug=slug).first(), actor=team[who],
            actor_name=team[who].get_full_name(), action=action, detail=detail,
        )
        AuditEntry.objects.filter(pk=entry.pk).update(created=now - timedelta(days=days))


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
        if role == "plataforma":
            seed_platform()
        serve(
            StaticFilesHandler(get_wsgi_application()),
            host="127.0.0.1",
            port=PORTS[role],
        )
