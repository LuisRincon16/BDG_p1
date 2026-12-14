from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeView
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.generic import CreateView

from .constants import CASHIER_GROUP, CLIENT_GROUP, DRIVER_GROUP, KITCHEN_GROUP
from .forms import CustomerDataForm, CustomerRegistrationForm, EmailAuthenticationForm
from .models import DeliveryProfile


class AccountLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True


class CustomerRegistrationView(CreateView):
    form_class = CustomerRegistrationForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        messages.success(
            self.request,
            f"¡Bienvenido, {self.object.first_name}! Tu cuenta quedó creada y ya puedes hacer tu pedido.",
        )
        return response


class AccountLogoutView(LogoutView):
    http_method_names = ["post", "options"]

    def post(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            DeliveryProfile.objects.filter(user=request.user).update(
                en_turno=False,
                current_latitude=None,
                current_longitude=None,
                location_updated_at=None,
            )
        return super().post(request, *args, **kwargs)


@login_required
def dashboard(request):
    user = request.user

    if user.is_superuser:
        role = "administrador"
    elif user.groups.filter(name=CASHIER_GROUP).exists():
        role = "cajero"
    elif user.groups.filter(name=KITCHEN_GROUP).exists():
        role = "cocina"
    elif user.groups.filter(name=DRIVER_GROUP).exists():
        role = "domiciliario"
    elif user.groups.filter(name=CLIENT_GROUP).exists():
        role = "cliente"
    else:
        raise PermissionDenied("La cuenta no tiene un rol asignado.")

    profile = getattr(user, "customer_profile", None)
    delivery_profile = getattr(user, "delivery_profile", None)
    return render(
        request,
        "accounts/dashboard.html",
        {
            "role": role,
            "profile": profile,
            "delivery_profile": delivery_profile,
        },
    )


@login_required
def profile_edit(request):
    profile = getattr(request.user, "customer_profile", None)
    if profile is None:
        raise PermissionDenied("Solo los clientes tienen datos de entrega.")

    if request.method == "POST":
        form = CustomerDataForm(request.POST)
        if form.is_valid():
            form.save_to(request.user)
            messages.success(request, "Guardamos tus datos.")
            return redirect("accounts:dashboard")
    else:
        form = CustomerDataForm(
            initial={
                "first_name": request.user.first_name,
                "last_name": request.user.last_name,
                "phone": profile.phone,
                "delivery_address": profile.delivery_address,
            }
        )
    return render(request, "accounts/profile_form.html", {"form": form})


class AccountPasswordChangeView(PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:dashboard")

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["old_password"].error_messages["required"] = "Escribe tu contraseña actual."
        form.error_messages["password_incorrect"] = "La contraseña actual no es correcta."
        form.error_messages["password_mismatch"] = "Las dos contraseñas no coinciden. Escríbelas igual."
        for name in ("new_password1", "new_password2"):
            form.fields[name].help_text = ""
        form.fields["new_password1"].error_messages["required"] = "Escribe la contraseña nueva."
        form.fields["new_password2"].error_messages["required"] = "Vuelve a escribir la contraseña nueva."
        return form

    def form_valid(self, form):
        messages.success(self.request, "Cambiamos tu contraseña.")
        return super().form_valid(form)


