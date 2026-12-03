from accounts.constants import CASHIER_GROUP, KITCHEN_GROUP


def panel_access(request):
    user = request.user
    if not user.is_authenticated:
        return {}

    groups = set(user.groups.values_list("name", flat=True))
    return {
        "can_manage_menu": user.is_superuser or CASHIER_GROUP in groups,
        "can_prepare_orders": user.is_superuser or KITCHEN_GROUP in groups,
    }
