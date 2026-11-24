from django import forms

from .models import Category, Product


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
        fields = ("name", "category", "description", "price", "promo_price", "image")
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
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # La foto es opcional: al editar se conserva la actual si no se sube otra,
        # y el menú público muestra un espacio reservado cuando no hay imagen.
        self.fields["image"].required = False
