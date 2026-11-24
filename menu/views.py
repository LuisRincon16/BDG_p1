from functools import wraps
from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.constants import CASHIER_GROUP, CLIENT_GROUP, KITCHEN_GROUP

from .forms import CategoryForm, ProductForm
from .models import Category, Product


def _can_manage_menu(user):
    """Solo cajeros y administradores pueden editar el menú."""
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name=CASHIER_GROUP).exists()
    )


def _can_see_panel(user):
    """El personal del restaurante (cajeros y cocina) entra al panel."""
    return user.is_authenticated and (
        user.is_superuser
        or user.groups.filter(name__in=[CASHIER_GROUP, KITCHEN_GROUP]).exists()
    )


def menu_manager_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not _can_manage_menu(request.user):
            raise PermissionDenied("Solo las cuentas de cajero pueden gestionar el menú.")
        return view_func(request, *args, **kwargs)

    return wrapped


def panel_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not _can_see_panel(request.user):
            raise PermissionDenied("Esta sección es para el personal del restaurante.")
        return view_func(request, *args, **kwargs)

    return wrapped


def _catalog_products(request, categories):
    """Aplica la búsqueda y el filtro por categoría que llegan en la URL."""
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

    return products, search_query, selected_category


def _grouped_products(products):
    return [
        {"category": category, "products": list(category_products)}
        for category, category_products in groupby(
            products, key=lambda product: product.category
        )
    ]


def _safe_next(request, fallback):
    """URL de regreso enviada en el formulario, solo si es del propio sitio."""
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return reverse(fallback)


def _back_to_manage(request):
    """Vuelve al panel conservando la vista actual."""
    return redirect(_safe_next(request, "menu:manage"))


def catalog(request):
    categories = Category.objects.all()
    products, search_query, selected_category = _catalog_products(request, categories)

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
            "grouped_products": _grouped_products(products),
            "search_query": search_query,
            "selected_category": selected_category,
            "cart_item_count": cart_item_count,
            "can_order": can_order,
            "can_manage": _can_manage_menu(request.user),
        },
    )


@login_required
@require_POST
def add_to_cart(request, product_id):
    # Vuelve a la misma página del menú (con su búsqueda y categoría) y al producto.
    back_url = f"{_safe_next(request, 'home').split('#')[0]}#producto-{product_id}"

    if not request.user.groups.filter(name=CLIENT_GROUP).exists():
        messages.error(request, "Solo las cuentas de cliente pueden agregar productos al pedido.")
        return redirect(back_url)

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

    return redirect(back_url)


@panel_required
def orders(request):
    """Pantalla de pedidos del personal. Los pedidos aún no están implementados."""
    return render(request, "menu/orders.html", {"panel_section": "orders"})


def _manage_context(request, form=None, product=None, modal=None, deleting=None):
    return {
        "panel_section": "manage",
        "products": Product.objects.select_related("category").order_by(
            "category__name", "name"
        ),
        "categories": Category.objects.all(),
        "form": form if form is not None else ProductForm(instance=product),
        "editing_product": product,
        "deleting_product": deleting,
        "modal": modal,
    }


def _product_from_query(request, param):
    value = request.GET.get(param, "")
    return get_object_or_404(Product, pk=int(value)) if value.isdigit() else None


@menu_manager_required
def manage_menu(request):
    """La ventana emergente se elige con ?nuevo=1, ?editar=<id> o ?eliminar=<id>."""
    product = _product_from_query(request, "editar")
    deleting = _product_from_query(request, "eliminar")
    if deleting:
        modal = "delete"
    elif product or "nuevo" in request.GET:
        modal = "product"
    else:
        modal = None

    return render(
        request,
        "menu/manage.html",
        _manage_context(request, product=product, modal=modal, deleting=deleting),
    )


@menu_manager_required
@require_POST
def product_save(request):
    product_id = request.POST.get("product_id", "")
    product = (
        get_object_or_404(Product, pk=int(product_id)) if product_id.isdigit() else None
    )

    form = ProductForm(request.POST, request.FILES, instance=product)
    if form.is_valid():
        saved = form.save()
        messages.success(
            request,
            f"Guardamos {saved.name} en el menú."
            if product
            else f"Agregamos {saved.name} al menú.",
        )
        return redirect("menu:manage")

    return render(
        request,
        "menu/manage.html",
        _manage_context(request, form=form, product=product, modal="product"),
    )


@menu_manager_required
def product_delete(request, product_id):
    product = get_object_or_404(Product, pk=product_id)

    if request.method == "POST":
        name = product.name
        product.delete()
        messages.success(request, f"Eliminamos {name} del menú.")
        return redirect("menu:manage")

    return render(
        request,
        "menu/confirm_delete.html",
        {
            "panel_section": "manage",
            "kind": "producto",
            "object_name": product.name,
            "detail": product.category.name,
            "cancel_url": reverse("menu:manage"),
        },
    )


@menu_manager_required
@require_POST
def product_toggle(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    product.is_available = not product.is_available
    product.save(update_fields=["is_available", "updated_at"])
    messages.success(
        request,
        f"{product.name} quedó {'disponible' if product.is_available else 'agotado'}.",
    )
    return _back_to_manage(request)


def _categories_context(request, form=None, category=None):
    return {
        "panel_section": "manage",
        "categories": Category.objects.annotate(product_count=Count("products")),
        "form": form if form is not None else CategoryForm(instance=category),
        "editing_category": category,
    }


@menu_manager_required
def categories(request):
    category = None
    editing_id = request.GET.get("editar", "")
    if editing_id.isdigit():
        category = get_object_or_404(Category, pk=int(editing_id))

    return render(
        request,
        "menu/categories.html",
        _categories_context(request, category=category),
    )


@menu_manager_required
@require_POST
def category_save(request):
    category_id = request.POST.get("category_id", "")
    category = (
        get_object_or_404(Category, pk=int(category_id)) if category_id.isdigit() else None
    )

    form = CategoryForm(request.POST, instance=category)
    if form.is_valid():
        saved = form.save()
        messages.success(request, f"Guardamos la categoría {saved.name}.")
        return redirect(f"{reverse('menu:categories')}?editar={saved.pk}")

    messages.error(request, "Revisa los campos marcados para poder guardar.")
    return render(
        request,
        "menu/categories.html",
        _categories_context(request, form=form, category=category),
    )


@menu_manager_required
def category_delete(request, category_id):
    category = get_object_or_404(Category, pk=category_id)
    product_count = category.products.count()

    if request.method == "POST":
        if product_count:
            messages.error(
                request,
                "No se puede eliminar una categoría que todavía tiene productos.",
            )
            return redirect("menu:categories")
        name = category.name
        try:
            category.delete()
        except ProtectedError:
            messages.error(
                request,
                "No se puede eliminar la categoría porque tiene productos asociados.",
            )
            return redirect("menu:categories")
        messages.success(request, f"Eliminamos la categoría {name}.")
        return redirect("menu:categories")

    return render(
        request,
        "menu/confirm_delete.html",
        {
            "panel_section": "manage",
            "kind": "categoría",
            "object_name": category.name,
            "detail": f"{product_count} producto{'' if product_count == 1 else 's'}",
            "cancel_url": reverse("menu:categories"),
            "blocked": bool(product_count),
            "warning": (
                "Esta categoría todavía tiene productos. Muévelos a otra categoría o "
                "elimínalos antes de borrarla."
                if product_count
                else ""
            ),
        },
    )
