from django.shortcuts import render

# Create your views here.
from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.constants import CLIENT_GROUP

from .models import Category, Product


def catalog(request):
    categories = Category.objects.all()
    products = Product.objects.select_related("category").order_by(
        "category__name", "name"
    )

    search_query = request.GET.get("q", "").strip()[:100]
    if search_query:
        products = products.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
        )

    selected_category = None
    category_id = request.GET.get("categoria", "")
    if category_id.isdigit():
        selected_category = categories.filter(pk=int(category_id)).first()
        if selected_category:
            products = products.filter(category=selected_category)

    grouped_products = [
        {"category": category, "products": list(category_products)}
        for category, category_products in groupby(
            products, key=lambda product: product.category
        )
    ]

    cart = request.session.get("cart", {})
    cart_item_count = (
        sum(quantity for quantity in cart.values() if isinstance(quantity, int) and quantity > 0)
        if isinstance(cart, dict)
        else 0
    )
    can_order = (
        request.user.is_authenticated
        and request.user.groups.filter(name=CLIENT_GROUP).exists()
    )

    return render(
        request,
        "menu/catalog.html",
        {
            "categories": categories,
            "grouped_products": grouped_products,
            "search_query": search_query,
            "selected_category": selected_category,
            "cart_item_count": cart_item_count,
            "can_order": can_order,
        },
    )


@login_required
@require_POST
def add_to_cart(request, product_id):
    if not request.user.groups.filter(name=CLIENT_GROUP).exists():
        messages.error(request, "Solo las cuentas de cliente pueden agregar productos al pedido.")
        return redirect("home")

    product = get_object_or_404(Product, pk=product_id, is_available=True)
    cart = request.session.get("cart", {})
    if not isinstance(cart, dict):
        cart = {}

    product_key = str(product.pk)
    try:
        quantity = int(cart.get(product_key, 0))
    except (TypeError, ValueError):
        quantity = 0

    if quantity >= 99:
        messages.info(request, "Ya agregaste el máximo permitido de este producto.")
    else:
        cart[product_key] = quantity + 1
        request.session["cart"] = cart
        messages.success(request, f"Agregamos {product.name} a tu pedido.")

    return redirect("home")
