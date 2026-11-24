import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction

from .constants import CLIENT_GROUP
from .models import CustomerProfile, User


NAME_RE = re.compile(r"^[^\W\d_]+(?:[ '’-][^\W\d_]+)*$")
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 15 * 60


def clean_person_name(value, label):
    value = " ".join(value.split())
    if not NAME_RE.match(value):
        raise ValidationError(
            f"El {label} solo puede tener letras, espacios, guion (-) o apóstrofo ('). No uses números ni símbolos."
        )
    if sum(char.isalpha() for char in value) < 2:
        raise ValidationError(f"El {label} debe tener al menos 2 letras.")
    # Solo corrige si todo vino en minúscula o en mayúscula; respeta "de la Cruz".
    return value.title() if value.islower() or value.isupper() else value


def clean_phone_number(value):
    digits = re.sub(r"[\s().-]", "", value)
    if digits.startswith("+57"):
        digits = digits[3:]
    elif digits.startswith("57") and len(digits) == 12:
        digits = digits[2:]
    if not re.fullmatch(r"3\d{9}", digits):
        raise ValidationError(
            "Escribe un celular colombiano de 10 dígitos que empiece por 3, por ejemplo 313 395 4463."
        )
    return digits


def clean_address(value):
    value = " ".join(value.split())
    if len(value) < 8 or not re.search(r"\d", value):
        raise ValidationError(
            "Escribe la dirección completa con su número, por ejemplo: Calle 5 # 10-20, barrio Centro."
        )
    return value


class CustomerDataForm(forms.Form):
    """Datos personales del cliente: se usan al registrarse y al editar su cuenta."""

    first_name = forms.CharField(
        label="Nombre",
        max_length=150,
        error_messages={"required": "Escribe tu nombre."},
        widget=forms.TextInput(attrs={"autocomplete": "given-name", "placeholder": "Tu nombre"}),
    )
    last_name = forms.CharField(
        label="Apellido",
        max_length=150,
        error_messages={"required": "Escribe tu apellido."},
        widget=forms.TextInput(attrs={"autocomplete": "family-name", "placeholder": "Tu apellido"}),
    )
    phone = forms.CharField(
        label="Número de celular",
        max_length=24,
        error_messages={"required": "Escribe tu número de celular."},
        widget=forms.TelInput(attrs={"autocomplete": "tel", "placeholder": "313 395 4463"}),
    )
    delivery_address = forms.CharField(
        label="Dirección de entrega",
        max_length=240,
        error_messages={"required": "Escribe la dirección donde quieres recibir tus pedidos."},
        widget=forms.TextInput(
            attrs={"autocomplete": "street-address", "placeholder": "Calle 5 # 10-20, barrio Centro"}
        ),
    )

    def clean_first_name(self):
        return clean_person_name(self.cleaned_data["first_name"], "nombre")

    def clean_last_name(self):
        return clean_person_name(self.cleaned_data["last_name"], "apellido")

    def clean_phone(self):
        return clean_phone_number(self.cleaned_data["phone"])

    def clean_delivery_address(self):
        return clean_address(self.cleaned_data["delivery_address"])

    def save_to(self, user):
        data = self.cleaned_data
        user.first_name = data["first_name"]
        user.last_name = data["last_name"]
        user.save(update_fields=["first_name", "last_name"])
        CustomerProfile.objects.update_or_create(
            user=user,
            defaults={"phone": data["phone"], "delivery_address": data["delivery_address"]},
        )


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Correo electrónico",
        error_messages={
            "required": "Escribe tu correo electrónico.",
            "invalid": "Escribe un correo válido, por ejemplo tu@correo.com.",
        },
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "autofocus": True, "placeholder": "tu@correo.com"}
        ),
    )
    error_messages = {
        "invalid_login": "Correo o contraseña incorrectos. Revisa los datos e inténtalo de nuevo.",
        "inactive": "Esta cuenta está desactivada. Comunícate con el restaurante.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password"].error_messages["required"] = "Escribe tu contraseña."

    def clean(self):
        email = (self.cleaned_data.get("username") or "").strip().lower()
        # ponytail: contador en la caché por correo; con varios workers de gunicorn
        # cada uno cuenta aparte. Pasar a Redis o django-axes si se necesita exactitud.
        key = f"login-failures:{email}"
        if email and cache.get(key, 0) >= LOGIN_MAX_FAILURES:
            raise ValidationError(
                "Hiciste demasiados intentos fallidos. Espera 15 minutos antes de volver a intentarlo.",
                code="locked",
            )
        try:
            cleaned = super().clean()
        except ValidationError:
            if email:
                cache.set(key, cache.get(key, 0) + 1, LOGIN_LOCK_SECONDS)
            raise
        cache.delete(key)
        return cleaned


class CustomerRegistrationForm(CustomerDataForm, UserCreationForm):
    email = forms.EmailField(
        label="Correo electrónico",
        error_messages={
            "required": "Escribe tu correo electrónico.",
            "invalid": "Escribe un correo válido, por ejemplo tu@correo.com.",
        },
        widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "tu@correo.com"}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email", "first_name", "last_name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(
            ["first_name", "last_name", "email", "phone", "delivery_address", "password1", "password2"]
        )
        self.fields["password1"].label = "Contraseña"
        self.fields["password1"].help_text = ""
        self.fields["password1"].error_messages["required"] = "Crea una contraseña."
        self.fields["password1"].widget.attrs["autocomplete"] = "new-password"
        self.fields["password2"].label = "Confirmar contraseña"
        self.fields["password2"].help_text = ""
        self.fields["password2"].error_messages["required"] = "Vuelve a escribir la contraseña."
        self.fields["password2"].widget.attrs["autocomplete"] = "new-password"
        self.error_messages["password_mismatch"] = "Las dos contraseñas no coinciden. Escríbelas igual."

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise ValidationError("Ya existe una cuenta con este correo. Inicia sesión o usa otro correo.")
        return email

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]

        if commit:
            user.save()
            self.save_to(user)
            user.groups.add(Group.objects.get(name=CLIENT_GROUP))

        return user
