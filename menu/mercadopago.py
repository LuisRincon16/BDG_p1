import json
import secrets
from decimal import Decimal, InvalidOperation
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.conf import settings

from .models import Order


API_BASE = "https://api.mercadopago.com"
APPROVED = "approved"
FAILED_STATUSES = {"rejected", "cancelled", "refunded", "charged_back"}


def is_enabled():
    return bool(settings.MERCADOPAGO_ACCESS_TOKEN)


def new_reference(order):
    return f"BDG-{order.pk}-{secrets.token_hex(4)}"


def _call(method, path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(
        f"{API_BASE}{path}",
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {settings.MERCADOPAGO_ACCESS_TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode())
    except (URLError, ValueError, OSError):
        return None


def _price(value):
    value = Decimal(value)
    return int(value) if value == value.to_integral_value() else float(value)


def checkout_url(order, return_url, notification_url):
    order.payment_reference = new_reference(order)
    order.payment_status = Order.PaymentStatus.PENDING
    order.save(update_fields=["payment_reference", "payment_status"])
    preference = _call(
        "POST",
        "/checkout/preferences",
        {
            "items": [
                {
                    "id": str(item.product_id or item.pk),
                    "title": item.product_name[:120],
                    "quantity": item.quantity,
                    "unit_price": _price(item.unit_price),
                    "currency_id": "COP",
                }
                for item in order.items.all()
            ],
            "external_reference": order.payment_reference,
            "back_urls": {"success": return_url, "failure": return_url, "pending": return_url},
            "auto_return": "approved",
            "notification_url": notification_url,
        },
    )
    if not preference:
        return None
    return preference.get("init_point")


def fetch_payment(payment_id):
    payment_id = str(payment_id).strip()
    if not payment_id.isdigit():
        return None
    return _call("GET", f"/v1/payments/{payment_id}")


def apply_payment(payment):
    if not payment:
        return None
    reference = payment.get("external_reference") or ""
    order = Order.objects.filter(
        payment_reference=reference, payment_method=Order.PaymentMethod.ONLINE
    ).first()
    if order is None:
        return None
    try:
        amount = Decimal(str(payment.get("transaction_amount")))
    except (InvalidOperation, TypeError):
        return None
    if amount != order.total:
        return None

    status = payment.get("status", "")
    payment_id = str(payment.get("id", ""))
    open_states = [Order.PaymentStatus.PENDING, Order.PaymentStatus.REJECTED]
    queryset = Order.objects.filter(pk=order.pk, payment_reference=reference)
    if status == APPROVED:
        queryset.filter(payment_status__in=open_states).update(
            payment_status=Order.PaymentStatus.PAID, payment_transaction_id=payment_id
        )
    elif status in FAILED_STATUSES:
        queryset.filter(payment_status=Order.PaymentStatus.PENDING).update(
            payment_status=Order.PaymentStatus.REJECTED, payment_transaction_id=payment_id
        )
    order.refresh_from_db()
    return order
