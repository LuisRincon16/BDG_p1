from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import Group
from django.db import transaction

from .constants import CLIENT_GROUP
from .models import CustomerProfile, User


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Correo electrónico",
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "autofocus": True,
                "placeholder": "tu@correo.com",
            }
        ),
    )


class CustomerRegistrationForm(UserCreationForm):
    email = forms.EmailField(
        label="Correo electrónico",
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "tu@correo.com"}
        ),
    )
    first_name = forms.CharField(
        label="Nombre",
        max_length=150,
        widget=forms.TextInput(
            attrs={"autocomplete": "given-name", "placeholder": "Tu nombre"}
        ),
    )
    last_name = forms.CharField(
        label="Apellido",
        max_length=150,
        widget=forms.TextInput(
            attrs={"autocomplete": "family-name", "placeholder": "Tu apellido"}
        ),
    )
    phone = forms.CharField(
        label="Número de contacto",
        max_length=24,
        validators=CustomerProfile._meta.get_field("phone").validators,
        widget=forms.TelInput(
            attrs={"autocomplete": "tel", "placeholder": "+57 300 123 4567"}
        ),
    )
    delivery_address = forms.CharField(
        label="Dirección de entrega",
        max_length=240,
        widget=forms.TextInput(
            attrs={"autocomplete": "street-address", "placeholder": "Calle, carrera y número"}
        ),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email", "first_name", "last_name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "Contraseña"
        self.fields["password1"].widget.attrs["autocomplete"] = "new-password"
        self.fields["password2"].label = "Confirmar contraseña"
        self.fields["password2"].widget.attrs["autocomplete"] = "new-password"

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]

        if commit:
            user.save()
            CustomerProfile.objects.create(
                user=user,
                phone=self.cleaned_data["phone"].strip(),
                delivery_address=self.cleaned_data["delivery_address"].strip(),
            )
            client_group = Group.objects.get(name=CLIENT_GROUP)
            user.groups.add(client_group)

        return user
