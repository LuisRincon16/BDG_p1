from django.urls import path

from .views import (
    AccountLoginView,
    AccountLogoutView,
    AccountPasswordChangeView,
    CustomerRegistrationView,
    dashboard,
    profile_edit,
)


app_name = "accounts"

urlpatterns = [
    path("ingresar/", AccountLoginView.as_view(), name="login"),
    path("registro/", CustomerRegistrationView.as_view(), name="register"),
    path("inicio/", dashboard, name="dashboard"),
    path("mis-datos/", profile_edit, name="profile_edit"),
    path("contrasena/", AccountPasswordChangeView.as_view(), name="password_change"),
    path("salir/", AccountLogoutView.as_view(), name="logout"),
]
