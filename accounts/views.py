from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.generic import CreateView

from .constants import CASHIER_GROUP, CLIENT_GROUP, KITCHEN_GROUP
from .forms import CustomerRegistrationForm, EmailAuthenticationForm


class AccountLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True


class CustomerRegistrationView(CreateView):
    form_class = CustomerRegistrationForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("accounts:dashboard")

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        return response


class AccountLogoutView(LogoutView):
    http_method_names = ["post", "options"]


@login_required
def dashboard(request):
    user = request.user

    if user.is_superuser:
        role = "administrador"
    elif user.groups.filter(name=CASHIER_GROUP).exists():
        role = "cajero"
    elif user.groups.filter(name=KITCHEN_GROUP).exists():
        role = "cocina"
    elif user.groups.filter(name=CLIENT_GROUP).exists():
        role = "cliente"
    else:
        raise PermissionDenied("La cuenta no tiene un rol asignado.")

    return render(request, "accounts/dashboard.html", {"role": role})


def home(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    return redirect("accounts:login")
