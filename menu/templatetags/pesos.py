from decimal import Decimal, ROUND_HALF_UP

from django import template

register = template.Library()


@register.filter
def pesos(value):
    """Formato fijo de pesos colombianos ($18.000), sin importar el idioma del navegador."""
    if value in (None, ""):
        return ""
    amount = int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return "$" + f"{amount:,}".replace(",", ".")
