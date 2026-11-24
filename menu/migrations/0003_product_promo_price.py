import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('menu', '0002_alter_product_price'),
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='promo_price',
            field=models.DecimalField(blank=True, decimal_places=2, help_text='Opcional. Debe ser menor al precio original.', max_digits=10, null=True, validators=[django.core.validators.MinValueValidator(0.01)], verbose_name='precio de promoción'),
        ),
    ]
