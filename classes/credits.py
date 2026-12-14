"""Único punto que cambia saldos. Cada cambio queda en CreditMovement.

El saldo del alumno es la suma de lo que queda en sus paquetes vigentes más un
fondo sin vencimiento (saldo inicial, ajustes de recepción y devoluciones cuyo
paquete ya venció). Los cargos salen primero del paquete que vence antes y las
devoluciones vuelven al paquete del que salió el cargo.
"""

from collections import defaultdict
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from .models import CreditMovement, LotEntry, Purchase, Wallet


class InsufficientCredits(Exception):
    pass


def _wallet(user):
    return Wallet.objects.select_for_update().get_or_create(user=user)[0]


def _valid(user, now):
    return Purchase.objects.select_for_update().filter(
        Q(expires__isnull=True) | Q(expires__gt=now),
        user=user,
        status="pagada",
        unlimited=False,
    )


def _apply(wallet, delta, kind, reason, actor, booking, appointment, allocation):
    if wallet.credits + delta < 0:
        raise InsufficientCredits
    wallet.credits += delta
    wallet.save(update_fields=["credits"])
    if not delta:
        return wallet.credits
    movement = CreditMovement.objects.create(
        user=wallet.user,
        kind=kind,
        delta=delta,
        balance=wallet.credits,
        reason=reason[:200],
        actor=actor,
        booking=booking,
        appointment=appointment,
    )
    for lot, amount in allocation:
        if not amount:
            continue
        lot.remaining += amount
        lot.save(update_fields=["remaining"])
        LotEntry.objects.create(movement=movement, purchase=lot, credits=amount)
    return wallet.credits


def _expire(wallet, now):
    expired = Purchase.objects.select_for_update().filter(
        user=wallet.user,
        status="pagada",
        unlimited=False,
        remaining__gt=0,
        expires__lte=now,
    ).order_by("expires", "pk")
    for lot in expired:
        _apply(
            wallet, -lot.remaining, "vencimiento", f"Venció {lot.name}", None, None, None,
            [(lot, -lot.remaining)],
        )


PENALTY_KINDS = ["inasistencia", "condonacion"]


def _allocate(wallet, delta, kind, now, purchase, booking, appointment):
    if purchase is not None:
        if delta < 0 and purchase.remaining < -delta:
            raise InsufficientCredits
        return [(purchase, delta)]
    user = wallet.user
    if delta < 0:
        need, out = -delta, []
        lots = _valid(user, now).filter(remaining__gt=0).order_by(
            F("expires").asc(nulls_last=True), "pk"
        )
        for lot in lots:
            take = min(need, lot.remaining)
            out.append((lot, -take))
            need -= take
            if not need:
                break
        return out
    if booking is None and appointment is None:
        return []
    source = {"movement__booking": booking} if booking else {"movement__appointment": appointment}
    entries = LotEntry.objects.filter(**source).exclude(movement__kind="vencimiento")
    if kind == "condonacion":
        entries = entries.filter(movement__kind__in=PENALTY_KINDS)
    else:
        entries = entries.exclude(movement__kind__in=PENALTY_KINDS)
    net = defaultdict(int)
    for entry in entries:
        net[entry.purchase_id] += entry.credits
    owed = {pk: -amount for pk, amount in net.items() if amount < 0}
    left, out = delta, []
    for lot in _valid(user, now).filter(pk__in=owed).order_by("pk"):
        give = min(left, owed[lot.pk])
        out.append((lot, give))
        left -= give
        if not left:
            break
    return out


@transaction.atomic
def move(
    user, delta, kind, reason="", actor=None, booking=None, appointment=None,
    purchase=None, now=None,
):
    """Suma o resta créditos y registra el movimiento. Devuelve el saldo nuevo.

    Lanza InsufficientCredits si el saldo quedaría negativo. Con `purchase` el
    movimiento entra o sale de ese paquete en concreto (venta, anulación).
    """
    now = now or timezone.now()
    wallet = _wallet(user)
    _expire(wallet, now)
    allocation = _allocate(wallet, delta, kind, now, purchase, booking, appointment)
    return _apply(wallet, delta, kind, reason, actor, booking, appointment, allocation)


@transaction.atomic
def expire(user, now=None):
    """Retira lo que quede en paquetes vencidos. Devuelve el saldo."""
    wallet = _wallet(user)
    _expire(wallet, now or timezone.now())
    return wallet.credits


def balance(user):
    return expire(user)
