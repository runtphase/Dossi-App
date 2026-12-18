"""Paquetes de créditos y pases ilimitados: venta, activación, anulación,
vencimiento y avisos. Los saldos se mueven solo con credits.move."""

from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from . import credits
from .models import Booking, Membership, Policy, Purchase, Studio
from .scheduling import notify, when


class SaleError(Exception):
    pass


def active_pass(user, at):
    """Pase ilimitado pagado que cubre el momento `at`, el que vence antes.
    Una membresía en pausa no cubre ese momento."""
    from .memberships import paused_at

    if paused_at(user, at):
        return None
    return (
        Purchase.objects.filter(
            user=user, status="pagada", unlimited=True, starts__lte=at, expires__gt=at
        )
        .order_by("expires", "pk")
        .first()
    )


def can_pay_lesson(user, lesson):
    return bool(active_pass(user, lesson.starts)) or credits.balance(user) >= 1


def charge_lesson(user, lesson, defaults, reason="", actor=None, moved_from=None):
    """Crea o reactiva la reserva y la cobra: con el pase vigente si lo hay, si no
    con 1 crédito. Lanza credits.InsufficientCredits si no alcanza."""
    pass_ = active_pass(user, lesson.starts)
    if pass_ is None and credits.balance(user) < 1:
        raise credits.InsufficientCredits
    booking, _ = Booking.objects.update_or_create(
        user=user,
        lesson=lesson,
        defaults={
            **defaults, "credits": 0 if pass_ else 1, "purchase": pass_,
            "moved_from": moved_from, "moved_to": None,
        },
    )
    if pass_ is None:
        credits.move(user, -1, "reserva", reason, actor=actor, booking=booking)
    return booking


def payment_label(booking):
    return f"tu pase {booking.purchase.name}" if booking.purchase_id else "1 crédito"


def usable(user, now=None):
    """Paquetes y pases que el alumno puede usar, primero los que vencen antes."""
    now = now or timezone.now()
    credits.expire(user, now)
    return list(
        Purchase.objects.filter(
            Q(expires__isnull=True) | Q(expires__gt=now),
            Q(unlimited=True) | Q(remaining__gt=0),
            user=user,
            status="pagada",
        ).order_by("expires", "pk")
    )


def pool(balance, lots):
    """Créditos del saldo que no pertenecen a ningún paquete y no vencen."""
    return balance - sum(lot.remaining for lot in lots)


def expiring_soon(lots, policy=None, now=None):
    """Paquetes que vencen dentro del plazo de aviso del estudio."""
    policy = policy or Policy.current()
    now = now or timezone.now()
    days = policy.expiry_notice_days or 7
    return [lot for lot in lots if lot.expires and lot.expires <= now + timedelta(days=days)]


def new_purchase(user, package, method, reference="", actor=None):
    return Purchase.objects.create(
        user=user,
        package=package,
        name=package.name,
        unlimited=package.unlimited,
        credits=0 if package.unlimited else package.credits,
        price=package.price,
        currency=Studio.current().currency_code,
        method=method,
        reference=reference[:100],
        actor=actor,
    )


@transaction.atomic
def activate(purchase, actor=None, starts=None, payment_id="", now=None):
    """Marca la venta como pagada, fija su vigencia y carga los créditos.
    Es idempotente: activar dos veces la misma venta no duplica créditos."""
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    if purchase.status != "pendiente":
        return purchase
    now = now or timezone.now()
    purchase.status = "pagada"
    purchase.starts = max(starts, now) if starts else now
    days = purchase.package.validity_days if purchase.package_id else 0
    purchase.expires = purchase.starts + timedelta(days=days) if days else None
    if payment_id:
        purchase.payment_id = payment_id[:64]
    purchase.save(update_fields=["status", "starts", "expires", "payment_id"])
    if purchase.credits:
        credits.move(
            purchase.user, purchase.credits, "compra", purchase.name,
            actor=actor, purchase=purchase, now=now,
        )
    from .leads import convert
    from .memberships import track

    convert(purchase.user, f"Compró {purchase.name}.")
    track(purchase)
    validity = f" Vence el {when(purchase.expires)}." if purchase.expires else ""
    what = (
        "Tu pase ilimitado ya está activo." if purchase.unlimited
        else f"Sumamos {purchase.credits} crédito(s) a tu saldo."
    )
    notify(
        purchase.user,
        "Compra confirmada",
        f"Registramos tu compra de {purchase.name} ({purchase.price_label}). {what}{validity}",
    )
    return purchase


@transaction.atomic
def sell(user, package, method, reference="", actor=None, starts=None):
    """Venta en recepción: queda pagada al momento."""
    if method not in dict(Purchase.METHODS) or method == "en_linea":
        raise SaleError("Elige un método de pago válido.")
    if method != "cortesia" and package.price and method != "efectivo" and not reference.strip():
        raise SaleError("Indica la referencia del pago con tarjeta o transferencia.")
    return activate(new_purchase(user, package, method, reference, actor), actor, starts)


def can_void(purchase):
    if purchase.status == "pendiente":
        return True
    if purchase.status != "pagada":
        return False
    if purchase.unlimited:
        return not purchase.bookings.exists()
    return purchase.remaining == purchase.credits


@transaction.atomic
def void(purchase, actor, reason=""):
    """Anula una venta que no se usó: retira sus créditos o cancela el pase."""
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    if not can_void(purchase):
        raise SaleError(
            "Esta venta ya se usó. Ajusta el saldo desde la ficha si necesitas corregirla."
        )
    if purchase.remaining:
        credits.move(
            purchase.user, -purchase.remaining, "anulacion", reason or purchase.name,
            actor=actor, purchase=purchase,
        )
    purchase.status = "anulada"
    purchase.save(update_fields=["status"])
    return purchase


def expire_all(now=None):
    """Retira los créditos de paquetes vencidos de todos los alumnos."""
    now = now or timezone.now()
    users = list(
        Purchase.objects.filter(
            status="pagada", unlimited=False, remaining__gt=0, expires__lte=now
        )
        .values_list("user", flat=True)
        .distinct()
    )
    for user in get_user_model().objects.filter(pk__in=users):
        credits.expire(user, now)
    return len(users)


def send_expiry_notices(now=None):
    """Avisa una sola vez de cada paquete con créditos sin usar o pase por vencer."""
    now = now or timezone.now()
    policy = Policy.current()
    if not policy.expiry_notice_days:
        return 0
    horizon = now + timedelta(days=policy.expiry_notice_days)
    pending = Purchase.objects.filter(
        Q(unlimited=True) | Q(remaining__gt=0),
        status="pagada",
        notified_at__isnull=True,
        expires__gt=now,
        expires__lte=horizon,
    ).exclude(
        # Las membresías que se renuevan reciben el aviso de renovación.
        pk__in=Membership.objects.filter(status="activa", cancel_at_end=False).values("current")
    ).values_list("pk", flat=True)
    sent = 0
    for pk in list(pending):
        with transaction.atomic():
            lot = (
                Purchase.objects.select_for_update()
                .select_related("user")
                .filter(pk=pk, notified_at__isnull=True)
                .first()
            )
            if lot is None:
                continue
            lot.notified_at = now
            lot.save(update_fields=["notified_at"])
            what = (
                f"Tu pase {lot.name}" if lot.unlimited
                else f"Te quedan {lot.remaining} crédito(s) de {lot.name} que"
            )
            notify(
                lot.user,
                "Tu paquete está por vencer",
                f"{what} vence el {when(lot.expires)}. Reserva tus clases antes de esa "
                "fecha o renueva tu paquete.",
                kind="aviso",
            )
            sent += 1
    return sent


def housekeeping(now=None):
    """Tarea periódica: vencimientos, avisos y renovaciones de membresías."""
    from .memberships import run

    return expire_all(now), send_expiry_notices(now), run(now)
