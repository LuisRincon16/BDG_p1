from django.urls import path

from .views import add_to_cart


app_name = "menu"

urlpatterns = [
    path("carrito/agregar/<int:product_id>/", add_to_cart, name="add_to_cart"),
]
