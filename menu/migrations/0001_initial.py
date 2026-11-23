from decimal import Decimal

import django.core.validators
from django.db import migrations, models
import django.db.models.deletion


def create_initial_categories(apps, schema_editor):
    Category = apps.get_model("menu", "Category")
    database = schema_editor.connection.alias
    for name in ("Hamburguesas", "Perros calientes", "Bebidas"):
        Category.objects.using(database).get_or_create(name=name)


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Category",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80, unique=True, verbose_name="nombre")),
            ],
            options={
                "verbose_name": "categoría",
                "verbose_name_plural": "categorías",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="Product",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120, verbose_name="nombre")),
                ("description", models.TextField(blank=True, verbose_name="descripción")),
                (
                    "price",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=10,
                        validators=[django.core.validators.MinValueValidator(Decimal("0.01"))],
                        verbose_name="precio",
                    ),
                ),
                ("image", models.ImageField(upload_to="products/", verbose_name="imagen")),
                ("is_available", models.BooleanField(default=True, verbose_name="disponible")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="creado")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="actualizado")),
                (
                    "category",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="products",
                        to="menu.category",
                        verbose_name="categoría",
                    ),
                ),
            ],
            options={
                "verbose_name": "producto",
                "verbose_name_plural": "productos",
                "ordering": ["category__name", "name"],
            },
        ),
        migrations.RunPython(create_initial_categories, migrations.RunPython.noop),
    ]
