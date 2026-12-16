from datetime import timedelta

from django.utils import timezone

from .models import Order
from .routing import order_route


LOCATION_MAX_AGE = timedelta(seconds=180)
ACTIVE_STATUSES = (
    Order.Status.RECEIVED,
    Order.Status.PREPARING,
    Order.Status.READY,
    Order.Status.ON_THE_WAY,
)
TRACKABLE_STATUSES = (Order.Status.READY, Order.Status.ON_THE_WAY)


def status_hint(order):
    if order.status == Order.Status.RECEIVED:
        return "Recibimos tu pedido y pronto lo revisará el cajero."
    if order.status == Order.Status.PREPARING:
        return "Estamos preparando tu pedido."
    if order.status == Order.Status.READY:
        if order.delivery_person_id:
            return "Tu pedido está listo. El domiciliario lo recogerá pronto."
        return "Tu pedido está listo. Estamos asignando un domiciliario."
    if order.status == Order.Status.ON_THE_WAY:
        return "Tu pedido va en camino."
    if order.status == Order.Status.DELIVERED:
        return "Tu pedido fue entregado."
    if order.status == Order.Status.CANCELLED:
        return "Tu pedido no se pudo entregar."
    return ""


def driver_location(driver):
    profile = getattr(driver, "delivery_profile", None)
    if (
        profile is None
        or not profile.en_turno
        or profile.current_latitude is None
        or profile.current_longitude is None
        or profile.location_updated_at is None
    ):
        return None

    if timezone.now() - profile.location_updated_at > LOCATION_MAX_AGE:
        return None

    return {
        "latitude": float(profile.current_latitude),
        "longitude": float(profile.current_longitude),
        "updated_at": profile.location_updated_at.isoformat(),
    }


def tracking_payload(order):
    driver = order.delivery_person
    active = order.status in ACTIVE_STATUSES
    location = (
        driver_location(driver)
        if active and order.status in TRACKABLE_STATUSES
        else None
    )
    destination = None
    route = None
    if (
        location is not None
        and order.delivery_latitude is not None
        and order.delivery_longitude is not None
    ):
        destination = {
            "latitude": float(order.delivery_latitude),
            "longitude": float(order.delivery_longitude),
        }
        route = [[lat, lon] for lat, lon in order_route(order)]
    return {
        "order": order.pk,
        "status": order.status,
        "status_display": order.get_status_display(),
        "status_hint": status_hint(order),
        "active": active,
        "tracking": location is not None,
        "driver": (
            {"name": driver.get_full_name() or driver.email}
            if driver is not None
            else None
        ),
        "location": location,
        "destination": destination,
        "route": route,
    }
