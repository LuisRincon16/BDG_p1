from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


class Category(models.Model):
    name = models.CharField("nombre", max_length=80, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "categoría"
        verbose_name_plural = "categorías"

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name="categoría",
    )
    name = models.CharField("nombre", max_length=120)
    description = models.TextField("descripción", blank=True)
    price = models.DecimalField(
        "precio",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    promo_price = models.DecimalField(
        "precio de promoción",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0.01)],
        help_text="Opcional. Debe ser menor al precio original.",
    )
    image = models.ImageField("imagen", upload_to="products/")
    is_available = models.BooleanField("disponible", default=True)
    created_at = models.DateTimeField("creado", auto_now_add=True)
    updated_at = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        ordering = ["category__name", "name"]
        verbose_name = "producto"
        verbose_name_plural = "productos"

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if (
            self.promo_price is not None
            and self.price is not None
            and self.promo_price >= self.price
        ):
            raise ValidationError(
                {"promo_price": "El precio de promoción debe ser menor al precio original."}
            )

    @property
    def has_promo(self):
        """True si el producto tiene un precio de promoción válido (menor al original)."""
        return self.promo_price is not None and self.promo_price < self.price

    @property
    def discount_percent(self):
        if not self.has_promo:
            return 0
        return round((self.price - self.promo_price) / self.price * 100)
