from accounts.constants import CASHIER_GROUP, DRIVER_GROUP, KITCHEN_GROUP

from .dates import selected_date_range
from .notifications import total_unread


def panel_access(request):
    user = request.user
    if not user.is_authenticated:
        return {}

    groups = set(user.groups.values_list("name", flat=True))
    date_from, date_to = selected_date_range(request)
    return {
        "can_manage_menu": user.is_superuser or CASHIER_GROUP in groups,
        "can_prepare_orders": user.is_superuser or KITCHEN_GROUP in groups,
        "can_deliver_orders": user.is_superuser or DRIVER_GROUP in groups,
        "panel_unread_total": total_unread(user, date_from, date_to),
    }
