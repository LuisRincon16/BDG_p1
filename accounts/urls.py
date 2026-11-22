from django.urls import path

from .views import (
    AccountLoginView,
    AccountLogoutView,
    CustomerRegistrationView,
    dashboard,
)


app_name = "accounts"

urlpatterns = [
    path("ingresar/", AccountLoginView.as_view(), name="login"),
    path("registro/", CustomerRegistrationView.as_view(), name="register"),
    path("inicio/", dashboard, name="dashboard"),
    path("salir/", AccountLogoutView.as_view(), name="logout"),
]
