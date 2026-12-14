"""Pago en línea con Mercado Pago (Checkout Pro).

Se activa con MERCADOPAGO_ACCESS_TOKEN. El alumno elige un paquete, se crea una
venta pendiente y se le envía al checkout. La venta solo se acredita después de
consultar el pago a la API de Mercado Pago: nunca con los datos que llegan en el
aviso o en la URL de regreso, que cualquiera puede inventar.
"""

import json
import logging
import urllib.request
from decimal import Decimal
from django.conf import settings
from .models import Purchase, Studio
from .packages import activate

API = "https://api.mercadopago.com"
log = logging.getLogger(__name__)


class PaymentError(Exception):
    pass


def enabled():
    return bool(settings.MERCADOPAGO_ACCESS_TOKEN)


def _call(method, path, payload=None, idempotency=None):
    request = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={
            "Authorization": f"Bearer {settings.MERCADOPAGO_ACCESS_TOKEN}",
            "Content-Type": "application/json",
            **({"X-Idempotency-Key": idempotency} if idempotency else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode())
    except Exception as error:  # red, HTTP o JSON
        log.warning("Mercado Pago %s %s falló: %s", method, path, error)
        raise PaymentError("No pudimos conectar con el pago en línea.") from error


def checkout_url(purchase, return_url, notification_url):
    """Crea la preferencia de pago y devuelve la URL del checkout."""
    payload = {
        "items": [
            {
                "id": str(purchase.package_id or purchase.pk),
                "title": f"{Studio.current().name} · {purchase.name}",
                "quantity": 1,
                "unit_price": float(purchase.price),
                "currency_id": purchase.currency,
            }
        ],
        "external_reference": str(purchase.pk),
        "back_urls": {"success": return_url, "pending": return_url, "failure": return_url},
        "auto_return": "approved",
        "notification_url": notification_url,
    }
    if purchase.user.email:
        payload["payer"] = {"email": purchase.user.email}
    data = _call("POST", "/checkout/preferences", payload, f"dossi-{purchase.pk}")
    url = data.get("init_point")
    if not url:
        raise PaymentError("El pago en línea no devolvió un enlace de pago.")
    return url


def confirm(payment_id):
    """Consulta el pago y, si está aprobado y cuadra con la venta, la activa.
    Devuelve la venta o None."""
    payment_id = str(payment_id or "").strip()
    if not payment_id.isdigit():
        return None
    data = _call("GET", f"/v1/payments/{payment_id}")
    reference = str(data.get("external_reference") or "")
    if not reference.isdigit():
        return None
    purchase = Purchase.objects.filter(pk=int(reference), method="en_linea").first()
    if purchase is None:
        return None
    if data.get("status") != "approved":
        return purchase
    paid = Decimal(str(data.get("transaction_amount") or "0"))
    if data.get("currency_id") != purchase.currency or paid < purchase.price:
        log.warning("Pago %s no cuadra con la venta %s", payment_id, purchase.pk)
        return purchase
    return activate(purchase, payment_id=payment_id)
