from django import forms

from accounts.forms import clean_address, clean_phone_number

from . import mercadopago
from .models import Category, Order, Product


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name",)
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Hamburguesas"}),
        }
        help_texts = {
            "name": "Agrupa los productos en el menú. Por ejemplo: Hamburguesas, Perros, Bebidas.",
        }


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ("name", "category", "description", "price", "promo_price", "image", "delivery_available")
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Hamburguesa mixta"}),
            "description": forms.Textarea(
                attrs={
                    "rows": 2,
                    "placeholder": "Pan artesanal, carne, pollo, queso y salsas de la casa.",
                }
            ),
            "price": forms.NumberInput(attrs={"min": "1", "step": "1", "placeholder": "18000"}),
            "promo_price": forms.NumberInput(attrs={"min": "1", "step": "1", "placeholder": "15000"}),
            "image": forms.FileInput(attrs={"accept": "image/*"}),
        }
        help_texts = {
            "price": "En pesos colombianos, sin puntos ni comas.",
            "promo_price": "Déjalo vacío si el producto no está en promoción.",
            "delivery_available": "Desmárcalo si el producto solo se vende en el restaurante.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # La foto es opcional: al editar se conserva la actual si no se sube otra,
        # y el menú público muestra un espacio reservado cuando no hay imagen.
        self.fields["image"].required = False


class CheckoutForm(forms.Form):
    phone = forms.CharField(
        label="Celular de contacto",
        max_length=24,
        error_messages={"required": "Escribe tu número de celular."},
        widget=forms.TelInput(attrs={"autocomplete": "tel", "placeholder": "313 395 4463"}),
    )
    delivery_address = forms.CharField(
        label="Dirección de entrega",
        max_length=240,
        error_messages={"required": "Escribe la dirección donde quieres recibir tu pedido."},
        widget=forms.TextInput(
            attrs={"autocomplete": "street-address", "placeholder": "Calle 5 # 10-20, barrio Centro"}
        ),
    )
    delivery_latitude = forms.DecimalField(
        required=False, max_digits=9, decimal_places=6, widget=forms.HiddenInput
    )
    delivery_longitude = forms.DecimalField(
        required=False, max_digits=9, decimal_places=6, widget=forms.HiddenInput
    )
    payment_method = forms.ChoiceField(
        label="Método de pago",
        choices=Order.PaymentMethod.choices,
        initial=Order.PaymentMethod.CASH,
        widget=forms.RadioSelect,
        error_messages={
            "required": "Elige cómo vas a pagar.",
            "invalid_choice": "Elige un método de pago de la lista.",
        },
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not mercadopago.is_enabled():
            self.fields["payment_method"].choices = [
                (Order.PaymentMethod.CASH, Order.PaymentMethod.CASH.label)
            ]

    def clean_phone(self):
        return clean_phone_number(self.cleaned_data["phone"])

    def clean_delivery_address(self):
        return clean_address(self.cleaned_data["delivery_address"])

    def clean(self):
        cleaned = super().clean()
        latitude = cleaned.get("delivery_latitude")
        longitude = cleaned.get("delivery_longitude")
        if latitude is None and longitude is None:
            return cleaned
        if (
            latitude is None
            or longitude is None
            or not (1.9 <= latitude <= 2.5 and -76.0 <= longitude <= -75.3)
        ):
            self.add_error(
                "delivery_address", "Marca en el mapa un punto dentro de Garzón."
            )
        return cleaned


class OrderEditForm(forms.Form):
    phone = forms.CharField(
        label="Celular de contacto",
        max_length=24,
        error_messages={"required": "Escribe tu número de celular."},
        widget=forms.TelInput(attrs={"autocomplete": "tel"}),
    )
    delivery_address = forms.CharField(
        label="Dirección de entrega",
        max_length=240,
        error_messages={"required": "Escribe la dirección donde quieres recibir tu pedido."},
        widget=forms.TextInput(attrs={"autocomplete": "street-address"}),
    )

    def clean_phone(self):
        return clean_phone_number(self.cleaned_data["phone"])

    def clean_delivery_address(self):
        return clean_address(self.cleaned_data["delivery_address"])
