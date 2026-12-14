from django.contrib.auth import get_user_model
from django.db.models import Count, F, Q
from django.utils import timezone

from accounts.constants import DRIVER_GROUP
from accounts.models import DeliveryProfile

from .models import Order


User = get_user_model()
ACTIVE_DELIVERY_STATUSES = (Order.Status.READY, Order.Status.ON_THE_WAY)


def drivers_queryset():
    return (
        User.objects.filter(groups__name=DRIVER_GROUP, is_active=True)
        .annotate(
            active_deliveries=Count(
                "deliveries",
                filter=Q(deliveries__status__in=ACTIVE_DELIVERY_STATUSES),
            )
        )
        .select_related("delivery_profile")
    )


def on_shift_drivers():
    return (
        drivers_queryset()
        .filter(delivery_profile__en_turno=True)
        .order_by(
            "active_deliveries",
            F("delivery_profile__ultima_asignacion").asc(nulls_first=True),
            "pk",
        )
    )


def assign_order(order, driver=None):
    if driver is None:
        driver = on_shift_drivers().first()
        if driver is None:
            return None

    now = timezone.now()
    order.delivery_person = driver
    order.assigned_at = now
    order.status_changed_at = now
    order.save(
        update_fields=["delivery_person", "assigned_at", "status_changed_at"]
    )

    profile, _ = DeliveryProfile.objects.get_or_create(user=driver)
    profile.ultima_asignacion = now
    profile.save(update_fields=["ultima_asignacion"])
    return driver
