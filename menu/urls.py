from django.urls import path

from .views import (
    add_to_cart,
    cart,
    categories,
    category_delete,
    category_save,
    manage_menu,
    order_approve,
    order_pay,
    order_detail,
    order_ready,
    orders,
    panel_order,
    payment_return,
    product_delete,
    product_save,
    product_toggle,
    payment_webhook,
)


app_name = "menu"

urlpatterns = [
    path("carrito/agregar/<int:product_id>/", add_to_cart, name="add_to_cart"),
    path("carrito/", cart, name="cart"),
    path("pedido/<int:order_id>/", order_detail, name="order_detail"),
    path("pedido/<int:order_id>/pagar/", order_pay, name="order_pay"),
    path("pago/retorno/<int:order_id>/", payment_return, name="payment_return"),
    path("pago/notificaciones/", payment_webhook, name="payment_webhook"),
    path("pedidos/", orders, name="orders"),
    path("pedidos/<int:order_id>/", panel_order, name="panel_order"),
    path("pedidos/<int:order_id>/aprobar/", order_approve, name="order_approve"),
    path("pedidos/<int:order_id>/listo/", order_ready, name="order_ready"),
    path("gestionar/", manage_menu, name="manage"),
    path("gestionar/guardar/", product_save, name="product_save"),
    path(
        "gestionar/producto/<int:product_id>/eliminar/",
        product_delete,
        name="product_delete",
    ),
    path(
        "gestionar/producto/<int:product_id>/disponibilidad/",
        product_toggle,
        name="product_toggle",
    ),
    path("gestionar/categorias/", categories, name="categories"),
    path("gestionar/categorias/guardar/", category_save, name="category_save"),
    path(
        "gestionar/categoria/<int:category_id>/eliminar/",
        category_delete,
        name="category_delete",
    ),
]
