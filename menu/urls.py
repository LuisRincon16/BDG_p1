from django.urls import path

from .views import (
    add_to_cart,
    cart,
    categories,
    category_delete,
    category_save,
    customer_orders,
    driver_cancel,
    driver_deliver,
    driver_location,
    driver_order,
    driver_orders,
    driver_pickup,
    driver_release,
    driver_shift,
    manage_menu,
    order_approve,
    order_assign,
    order_detail,
    order_ready,
    order_tracking,
    orders,
    panel_order,
    product_delete,
    product_save,
    product_toggle,
)


app_name = "menu"

urlpatterns = [
    path("carrito/agregar/<int:product_id>/", add_to_cart, name="add_to_cart"),
    path("carrito/", cart, name="cart"),
    path("pedido/<int:order_id>/", order_detail, name="order_detail"),
    path("mis-pedidos/", customer_orders, name="customer_orders"),
    path(
        "mis-pedidos/<int:order_id>/seguimiento/",
        order_tracking,
        name="order_tracking",
    ),
    path("pedidos/", orders, name="orders"),
    path("pedidos/<int:order_id>/", panel_order, name="panel_order"),
    path("pedidos/<int:order_id>/aprobar/", order_approve, name="order_approve"),
    path("pedidos/<int:order_id>/asignar/", order_assign, name="order_assign"),
    path("pedidos/<int:order_id>/listo/", order_ready, name="order_ready"),
    path("domiciliario/", driver_orders, name="driver_orders"),
    path("domiciliario/turno/", driver_shift, name="driver_shift"),
    path("domiciliario/ubicacion/", driver_location, name="driver_location"),
    path("domiciliario/pedido/<int:order_id>/", driver_order, name="driver_order"),
    path(
        "domiciliario/pedido/<int:order_id>/recoger/",
        driver_pickup,
        name="driver_pickup",
    ),
    path(
        "domiciliario/pedido/<int:order_id>/entregar/",
        driver_deliver,
        name="driver_deliver",
    ),
    path(
        "domiciliario/pedido/<int:order_id>/liberar/",
        driver_release,
        name="driver_release",
    ),
    path(
        "domiciliario/pedido/<int:order_id>/cancelar/",
        driver_cancel,
        name="driver_cancel",
    ),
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
