from django.db.models import Count, Q
from django.utils import timezone

from accounts.constants import CASHIER_GROUP, CLIENT_GROUP, DRIVER_GROUP, KITCHEN_GROUP

from .models import Order, OrderSectionRead


CUSTOMER_SECTIONS = (
    {"key": "cliente_en_curso", "title": "En curso"},
    {"key": "cliente_finalizados", "title": "Finalizados"},
    {"key": "cliente_cancelados", "title": "Cancelados"},
)
CASHIER_SECTIONS = (
    {"key": "nuevos", "title": "Nuevos"},
    {"key": "preparacion", "title": "En preparación"},
    {"key": "pendientes", "title": "Pendientes de despacho"},
    {"key": "asignados", "title": "Asignados a domiciliario"},
    {"key": "en_camino", "title": "En camino"},
    {"key": "finalizados", "title": "Finalizados"},
    {"key": "cancelados", "title": "Pedidos cancelados"},
)
KITCHEN_SECTIONS = ({"key": "preparacion", "title": "En preparación"},)
DRIVER_SECTIONS = (
    {"key": "driver_asignados", "title": "Asignados"},
    {"key": "driver_en_camino", "title": "En camino"},
    {"key": "driver_finalizados", "title": "Finalizados"},
)

CUSTOMER_SECTION_FILTERS = {
    "cliente_en_curso": Q(
        status__in=(
            Order.Status.RECEIVED,
            Order.Status.PREPARING,
            Order.Status.READY,
            Order.Status.ON_THE_WAY,
        )
    ),
    "cliente_finalizados": Q(status=Order.Status.DELIVERED),
    "cliente_cancelados": Q(status=Order.Status.CANCELLED),
}

SECTION_FILTERS = {
    **CUSTOMER_SECTION_FILTERS,
    "nuevos": Q(status=Order.Status.RECEIVED),
    "preparacion": Q(status=Order.Status.PREPARING),
    "pendientes": Q(status=Order.Status.READY, delivery_person__isnull=True),
    "asignados": Q(status=Order.Status.READY, delivery_person__isnull=False),
    "en_camino": Q(status=Order.Status.ON_THE_WAY),
    "finalizados": Q(status=Order.Status.DELIVERED),
    "cancelados": Q(status=Order.Status.CANCELLED),
    "driver_asignados": Q(status=Order.Status.READY),
    "driver_en_camino": Q(status=Order.Status.ON_THE_WAY),
    "driver_finalizados": Q(status=Order.Status.DELIVERED),
}


def _section_keys(definitions):
    return tuple(section["key"] for section in definitions)


CUSTOMER_KEYS = _section_keys(CUSTOMER_SECTIONS)
CASHIER_KEYS = _section_keys(CASHIER_SECTIONS)
KITCHEN_KEYS = _section_keys(KITCHEN_SECTIONS)
DRIVER_KEYS = _section_keys(DRIVER_SECTIONS)


def _base_orders(base=None):
    return base if base is not None else Order.objects.all()


def customer_section_orders(section, customer, base=None):
    return (
        _base_orders(base)
        .filter(customer=customer)
        .filter(CUSTOMER_SECTION_FILTERS[section])
    )


def cashier_section_orders(section, base=None):
    return _base_orders(base).filter(SECTION_FILTERS[section])


def kitchen_section_orders(section, base=None):
    return _base_orders(base).filter(SECTION_FILTERS[section])


def driver_section_orders(section, driver, base=None):
    return _base_orders(base).filter(delivery_person=driver).filter(
        SECTION_FILTERS[section]
    )


def _seen_map(user, keys):
    return dict(
        OrderSectionRead.objects.filter(user=user, section__in=keys).values_list(
            "section", "last_seen_at"
        )
    )


def _section_stats(queryset, seen_at):
    if seen_at is None:
        total = queryset.count()
        return total, total
    stats = queryset.aggregate(
        total=Count("pk"),
        unread=Count("pk", filter=Q(status_changed_at__gt=seen_at)),
    )
    return stats["total"] or 0, stats["unread"] or 0


def _build_tabs(user, definitions, queryset_for):
    seen = _seen_map(user, _section_keys(definitions))
    tabs = []
    for definition in definitions:
        key = definition["key"]
        total, unread = _section_stats(queryset_for(key), seen.get(key))
        tabs.append({**definition, "count": total, "unread": unread})
    return tabs


def customer_tabs(user, base=None):
    return _build_tabs(
        user,
        CUSTOMER_SECTIONS,
        lambda key: customer_section_orders(key, user, base),
    )


def cashier_tabs(user, base=None):
    return _build_tabs(
        user,
        CASHIER_SECTIONS,
        lambda key: cashier_section_orders(key, base),
    )


def driver_tabs(user, base=None):
    return _build_tabs(
        user,
        DRIVER_SECTIONS,
        lambda key: driver_section_orders(key, user, base),
    )


def mark_section_seen(user, section):
    OrderSectionRead.objects.update_or_create(
        user=user,
        section=section,
        defaults={"last_seen_at": timezone.now()},
    )


def _total_unread(
    user, keys, driver=None, customer=None, date_from=None, date_to=None
):
    seen = _seen_map(user, keys)
    combined = Q(pk__in=[])
    for key in keys:
        section_filter = SECTION_FILTERS[key]
        seen_at = seen.get(key)
        if seen_at is not None:
            section_filter &= Q(status_changed_at__gt=seen_at)
        combined |= section_filter

    orders = Order.objects.all()
    if date_from is not None and date_to is not None:
        orders = orders.filter(
            created_at__date__gte=date_from,
            created_at__date__lte=date_to,
        )
    if driver is not None:
        orders = orders.filter(delivery_person=driver)
    if customer is not None:
        orders = orders.filter(customer=customer)
    return orders.filter(combined).count()


def total_unread(user, date_from=None, date_to=None):
    if not user.is_authenticated:
        return 0

    groups = set(user.groups.values_list("name", flat=True))
    if user.is_superuser or CASHIER_GROUP in groups:
        return _total_unread(user, CASHIER_KEYS, date_from=date_from, date_to=date_to)
    if DRIVER_GROUP in groups:
        return _total_unread(
            user,
            DRIVER_KEYS,
            driver=user,
            date_from=date_from,
            date_to=date_to,
        )
    if KITCHEN_GROUP in groups:
        return _total_unread(user, KITCHEN_KEYS, date_from=date_from, date_to=date_to)
    if CLIENT_GROUP in groups:
        return _total_unread(user, CUSTOMER_KEYS, customer=user)
    return 0
