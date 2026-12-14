from django.contrib import admin

from .models import (
    Category,
    DeliveryCancellation,
    DeliveryRelease,
    Order,
    OrderItem,
    Product,
)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "promo_price", "is_available", "delivery_available", "updated_at")
    list_filter = ("category", "is_available", "delivery_available")
    search_fields = ("name", "description")
    list_editable = ("is_available", "delivery_available")
    readonly_fields = ("created_at", "updated_at")


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product", "product_name", "unit_price", "quantity")
    can_delete = False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer",
        "status",
        "delivery_person",
        "payment_method",
        "total",
        "created_at",
    )
    list_filter = ("status", "payment_method", "delivery_person")
    search_fields = ("customer__email", "delivery_address", "delivery_person__email")
    readonly_fields = ("created_at", "assigned_at")
    inlines = [OrderItemInline]


@admin.register(DeliveryRelease)
class DeliveryReleaseAdmin(admin.ModelAdmin):
    list_display = ("order", "driver", "reason", "created_at")
    list_filter = ("driver",)
    search_fields = ("order__id", "driver__email", "reason")
    readonly_fields = ("created_at",)


@admin.register(DeliveryCancellation)
class DeliveryCancellationAdmin(admin.ModelAdmin):
    list_display = ("order", "driver", "reason", "created_at")
    list_filter = ("driver",)
    search_fields = ("order__id", "driver__email", "reason")
    readonly_fields = ("created_at",)
