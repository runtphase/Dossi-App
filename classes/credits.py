"""Único punto que cambia saldos. Cada cambio queda en CreditMovement."""

from django.db import transaction
from .models import CreditMovement, Wallet


class InsufficientCredits(Exception):
    pass


@transaction.atomic
def move(user, delta, kind, reason="", actor=None, booking=None, appointment=None):
    """Suma o resta créditos y registra el movimiento. Devuelve el saldo nuevo.

    Lanza InsufficientCredits si el saldo quedaría negativo.
    """
    wallet, _ = Wallet.objects.select_for_update().get_or_create(user=user)
    if wallet.credits + delta < 0:
        raise InsufficientCredits
    wallet.credits += delta
    wallet.save(update_fields=["credits"])
    if delta:
        CreditMovement.objects.create(
            user=user,
            kind=kind,
            delta=delta,
            balance=wallet.credits,
            reason=reason[:200],
            actor=actor,
            booking=booking,
            appointment=appointment,
        )
    return wallet.credits


def balance(user):
    return Wallet.objects.get_or_create(user=user)[0].credits
