"""Membresías que se renuevan cada ciclo sin cargo automático: antes del fin
del ciclo se genera la venta pendiente del siguiente y recepción registra el
pago. El alumno o recepción pueden pausarla (los días se devuelven al ciclo) o
darla de baja al final del ciclo."""

from datetime import datetime, time, timedelta
from django.db import transaction
from django.utils import timezone
from . import packages
from .models import Membership, Policy, Purchase
from .scheduling import notify, when

STAFF_PAUSE_MAX = 90


class MembershipError(Exception):
    pass


def track(purchase):
    """Lo llama la activación de una venta: abre la membresía o avanza su ciclo."""
    if not purchase.package_id or not purchase.package.recurring:
        return None
    membership = Membership.objects.filter(
        user=purchase.user, package=purchase.package, status="activa"
    ).first()
    if membership is None:
        return Membership.objects.create(
            user=purchase.user, package=purchase.package, current=purchase
        )
    membership.current = purchase
    if membership.renewal_id == purchase.pk:
        membership.renewal = None
    membership.save(update_fields=["current", "renewal"])
    return membership


def paused_at(user, at):
    return Membership.objects.filter(
        user=user, status="activa", paused_from__lte=at, paused_until__gt=at
    ).exists()


def _cycle_start(membership, now):
    end = membership.cycle_end
    return end if end and end > now else now


@transaction.atomic
def pay_renewal(membership, method, reference, actor, now=None):
    """Registra el pago de la renovación; el ciclo nuevo empieza donde acaba el actual."""
    membership = Membership.objects.select_for_update().get(pk=membership.pk)
    now = now or timezone.now()
    if membership.status != "activa" or not membership.renewal_id:
        raise MembershipError("No hay una renovación pendiente de pago.")
    if method not in dict(Purchase.METHODS) or method == "en_linea":
        raise MembershipError("Elige un método de pago válido.")
    renewal = membership.renewal
    if method not in ("efectivo", "cortesia") and renewal.price and not reference.strip():
        raise MembershipError("Indica la referencia del pago con tarjeta o transferencia.")
    renewal.method, renewal.reference, renewal.actor = method, reference[:100], actor
    renewal.save(update_fields=["method", "reference", "actor"])
    packages.activate(renewal, actor, starts=_cycle_start(membership, now), now=now)
    membership.refresh_from_db()
    return membership


@transaction.atomic
def pause(membership, starts, days, actor, by_staff=False, now=None):
    """Pausa desde el día `starts` durante `days` días. Mientras dura no se puede
    reservar y el ciclo actual se alarga esos mismos días."""
    membership = Membership.objects.select_for_update().get(pk=membership.pk)
    now = now or timezone.now()
    limit = STAFF_PAUSE_MAX if by_staff else Policy.current().pause_max_days
    if membership.status != "activa":
        raise MembershipError("La membresía no está activa.")
    if not limit:
        raise MembershipError("Para pausar tu membresía, contacta con recepción.")
    if membership.paused(now):
        raise MembershipError("Ya tiene una pausa en curso o programada.")
    if not 1 <= days <= limit:
        raise MembershipError(f"La pausa puede ser de 1 a {limit} días.")
    start = timezone.make_aware(datetime.combine(starts, time.min))
    if starts < timezone.localdate(now):
        raise MembershipError("La pausa no puede empezar en el pasado.")
    end = membership.cycle_end
    if not end or start >= end:
        raise MembershipError("La pausa debe empezar dentro del ciclo actual.")
    blocking = membership.user.booking_set.filter(
        active=True, lesson__starts__gte=max(start, now),
        lesson__starts__lt=start + timedelta(days=days),
    ).count()
    if blocking:
        raise MembershipError(
            f"Tiene {blocking} reserva(s) en esas fechas. Cancélalas antes de pausar."
        )
    membership.paused_from, membership.paused_until = start, start + timedelta(days=days)
    membership.save(update_fields=["paused_from", "paused_until"])
    _shift(membership, timedelta(days=days))
    notify(
        membership.user, "Membresía en pausa",
        f"Tu membresía {membership.package.name} queda en pausa del {when(start)} al "
        f"{when(membership.paused_until)}. Tu ciclo ahora termina el "
        f"{when(membership.cycle_end)}.",
    )
    return membership


def _shift(membership, delta):
    current = membership.current
    current.expires += delta
    current.notified_at = None
    current.save(update_fields=["expires", "notified_at"])


@transaction.atomic
def resume(membership, actor, now=None):
    """Termina la pausa antes de tiempo y descuenta del ciclo los días no usados."""
    membership = Membership.objects.select_for_update().get(pk=membership.pk)
    now = now or timezone.now()
    if not membership.paused(now):
        raise MembershipError("La membresía no está en pausa.")
    unused = membership.paused_until - max(now, membership.paused_from)
    _shift(membership, -unused)
    if membership.paused_from > now:
        membership.paused_from = membership.paused_until = None
    else:
        membership.paused_until = now
    membership.save(update_fields=["paused_from", "paused_until"])
    notify(
        membership.user, "Membresía reanudada",
        f"Tu membresía {membership.package.name} está activa de nuevo. Tu ciclo termina el "
        f"{when(membership.cycle_end)}.",
    )
    return membership


@transaction.atomic
def cancel(membership, actor):
    """Baja al final del ciclo: se conserva lo pagado y no se genera otro cobro."""
    membership = Membership.objects.select_for_update().get(pk=membership.pk)
    if membership.status != "activa" or membership.cancel_at_end:
        raise MembershipError("La membresía ya no se renovará.")
    if membership.renewal_id:
        packages.void(membership.renewal, actor, "Baja de la membresía")
        membership.renewal = None
    membership.cancel_at_end = True
    membership.save(update_fields=["cancel_at_end", "renewal"])
    notify(
        membership.user, "Baja de membresía registrada",
        f"Tu membresía {membership.package.name} termina el {when(membership.cycle_end)} "
        "y no se renovará. Puedes seguir usándola hasta esa fecha.",
    )
    return membership


@transaction.atomic
def keep(membership, actor):
    membership = Membership.objects.select_for_update().get(pk=membership.pk)
    if membership.status != "activa" or not membership.cancel_at_end:
        raise MembershipError("La membresía ya se renueva.")
    membership.cancel_at_end = False
    membership.save(update_fields=["cancel_at_end"])
    return membership


def run(now=None):
    """Tarea periódica: genera cobros de renovación y cierra las bajas."""
    now = now or timezone.now()
    horizon = now + timedelta(days=Policy.current().renewal_notice_days)
    issued = closed = 0
    due = Membership.objects.filter(
        status="activa", cancel_at_end=False, renewal__isnull=True,
        current__status="pagada", current__expires__lte=horizon,
    ).select_related("current", "package", "user")
    for membership in due:
        with transaction.atomic():
            renewal = packages.new_purchase(membership.user, membership.package, "efectivo")
            membership.renewal = renewal
            membership.save(update_fields=["renewal"])
        notify(
            membership.user, "Renovación de tu membresía",
            f"Tu membresía {membership.package.name} termina el "
            f"{when(membership.cycle_end)}. Para seguir sin interrupción, paga "
            f"{renewal.price_label} en recepción. Si prefieres no renovarla, puedes darla "
            "de baja desde tu cuenta.",
            kind="aviso",
        )
        issued += 1
    ending = Membership.objects.filter(
        status="activa", cancel_at_end=True, current__expires__lte=now
    )
    closed = ending.update(status="baja", ended=now)
    return issued, closed
