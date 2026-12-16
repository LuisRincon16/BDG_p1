from django.conf import settings

from accounts.constants import (
    CASHIER_GROUP,
    CLIENT_GROUP,
    DRIVER_GROUP,
    KITCHEN_GROUP,
)

from .dates import selected_date_range
from .notifications import total_unread


def panel_access(request):
    user = request.user
    if not user.is_authenticated:
        return {}

    groups = set(user.groups.values_list("name", flat=True))
    has_staff_role = user.is_superuser or bool(
        groups & {CASHIER_GROUP, KITCHEN_GROUP, DRIVER_GROUP}
    )
    is_customer = CLIENT_GROUP in groups and not has_staff_role
    hide_menu = (
        not user.is_superuser
        and CASHIER_GROUP not in groups
        and bool(groups & {KITCHEN_GROUP, DRIVER_GROUP})
    )
    if has_staff_role:
        date_from, date_to = selected_date_range(request)
        unread_total = total_unread(user, date_from, date_to)
    else:
        unread_total = total_unread(user)

    cart = request.session.get("cart", {}) if is_customer else {}
    cart_count = (
        sum(q for q in cart.values() if isinstance(q, int) and q > 0)
        if isinstance(cart, dict)
        else 0
    )

    return {
        "demo_mode": settings.DEMO_MODE,
        "hide_menu": hide_menu,
        "cart_count": cart_count,
        "can_manage_menu": user.is_superuser or CASHIER_GROUP in groups,
        "can_prepare_orders": user.is_superuser or KITCHEN_GROUP in groups,
        "can_deliver_orders": user.is_superuser or DRIVER_GROUP in groups,
        "is_customer": is_customer,
        "panel_unread_total": unread_total,
    }
