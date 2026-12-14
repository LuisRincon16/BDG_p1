import json
from functools import wraps
from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.deletion import ProtectedError
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from accounts.constants import CASHIER_GROUP, CLIENT_GROUP, KITCHEN_GROUP

from . import mercadopago
from .forms import CategoryForm, CheckoutForm, ProductForm
from .models import Category, Order, OrderItem, Product


MAX_QUANTITY = 10
ITEM_NOTES_MAX = 120
EMPTY_CART_MESSAGE = "Debe añadir al menos un producto al pedido."
INCOMPLETE_ORDER_MESSAGE = (
    "Completa la cantidad y todos los datos obligatorios antes de enviar tu pedido."
)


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


def _can_authorize_orders(user):
    """Solo cajeros y administradores aprueban pedidos."""
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name=CASHIER_GROUP).exists()
    )


def cashier_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not _can_authorize_orders(request.user):
            raise PermissionDenied("Solo las cuentas de cajero pueden aprobar pedidos.")
        return view_func(request, *args, **kwargs)

    return wrapped


def _can_prepare_orders(user):
    """Solo la cocina y los administradores informan pedidos listos."""
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name=KITCHEN_GROUP).exists()
    )


def kitchen_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not _can_prepare_orders(request.user):
            raise PermissionDenied("Solo las cuentas de cocina pueden marcar pedidos listos.")
        return view_func(request, *args, **kwargs)

    return wrapped


def client_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.groups.filter(name=CLIENT_GROUP).exists():
            raise PermissionDenied("Solo las cuentas de cliente pueden hacer pedidos.")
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
    if not product.delivery_available:
        messages.error(request, f"{product.name} solo se vende en el restaurante, no aplica para domicilio.")
        return redirect(back_url)
    cart = request.session.get("cart", {})
    if not isinstance(cart, dict):
        cart = {}

    product_key = str(product.pk)
    try:
        quantity = int(cart.get(product_key, 0))
    except (TypeError, ValueError):
        quantity = 0

    if quantity >= MAX_QUANTITY:
        messages.info(request, "Ya agregaste el máximo permitido de este producto.")
    else:
        cart[product_key] = quantity + 1
        request.session["cart"] = cart
        messages.success(request, f"Agregamos {product.name} a tu pedido.")

    return redirect(back_url)


def _session_cart(request):
    cart = request.session.get("cart", {})
    return cart if isinstance(cart, dict) else {}


def _session_cart_notes(request):
    notes = request.session.get("cart_notes", {})
    return notes if isinstance(notes, dict) else {}


def _sync_cart(request):
    """Quita del carrito lo que ya no se puede pedir y devuelve los nombres quitados."""
    cart = _session_cart(request)
    keys = [int(key) for key in cart if str(key).isdigit()]
    products = Product.objects.in_bulk(keys)
    clean, removed = {}, []
    for key, quantity in cart.items():
        product = products.get(int(key)) if str(key).isdigit() else None
        if product is None:
            continue
        if not product.is_available or not product.delivery_available:
            removed.append(product.name)
            continue
        if isinstance(quantity, int) and 1 <= quantity <= MAX_QUANTITY:
            clean[str(product.pk)] = quantity
    if clean != cart:
        request.session["cart"] = clean

    notes = _session_cart_notes(request)
    clean_notes = {
        key: str(note).strip()[:ITEM_NOTES_MAX]
        for key, note in notes.items()
        if key in clean and str(note).strip()
    }
    if clean_notes != notes:
        request.session["cart_notes"] = clean_notes
    return removed


def _store_cart_notes(request, lines):
    notes = {
        str(line["product"].pk): line["notes"] for line in lines if line["notes"]
    }
    if notes:
        request.session["cart_notes"] = notes
    else:
        request.session.pop("cart_notes", None)


def _cart_lines(request, posted=None):
    """Líneas del carrito; con `posted` toma las cantidades que escribió el cliente."""
    cart = _session_cart(request)
    notes = _session_cart_notes(request)
    products = Product.objects.in_bulk([int(key) for key in cart])
    lines = []
    for key, quantity in cart.items():
        product = products.get(int(key))
        if product is None:
            continue
        line = {
            "product": product,
            "unit_price": product.current_price,
            "input": str(quantity),
            "quantity": quantity,
            "subtotal": product.current_price * quantity,
            "notes": notes.get(str(key), ""),
            "error": "",
        }
        if posted is not None:
            line["input"] = posted.get(f"qty-{key}", "").strip()
            line["quantity"] = None
            line["subtotal"] = None
            line["notes"] = posted.get(f"note-{key}", "").strip()[:ITEM_NOTES_MAX]
        lines.append(line)
    return lines


def _read_quantities(lines):
    """Valida las cantidades escritas; marca el error de cada línea que falle."""
    for line in lines:
        raw = line["input"]
        if not raw:
            line["error"] = "Escribe la cantidad."
        elif not (raw.isascii() and raw.isdecimal()) or not 1 <= int(raw) <= MAX_QUANTITY:
            line["error"] = f"La cantidad debe ser un número entre 1 y {MAX_QUANTITY}."
        else:
            line["quantity"] = int(raw)
            line["subtotal"] = line["unit_price"] * line["quantity"]
    return not any(line["error"] for line in lines)


def _checkout_initial(request, posted=None):
    profile = getattr(request.user, "customer_profile", None)
    initial = {
        "phone": profile.phone if profile else "",
        "delivery_address": profile.delivery_address if profile else "",
        "payment_method": Order.PaymentMethod.CASH,
    }
    if posted is not None:
        for field in initial:
            initial[field] = posted.get(field, initial[field])
    return initial


def _render_cart(request, lines, form, alert=""):
    total = sum(
        (line["subtotal"] for line in lines if line["subtotal"] is not None), start=0
    )
    return render(
        request,
        "menu/cart.html",
        {
            "lines": lines,
            "form": form,
            "total": total,
            "alert": alert,
            "max_quantity": MAX_QUANTITY,
            "max_notes": ITEM_NOTES_MAX,
        },
    )


@client_required
def cart(request):
    removed = _sync_cart(request)
    for name in removed:
        messages.info(request, f"{name} ya no está disponible y lo quitamos de tu pedido.")

    if request.method != "POST":
        return _render_cart(
            request,
            _cart_lines(request),
            CheckoutForm(initial=_checkout_initial(request)),
        )

    action = request.POST.get("action", "")

    if action.startswith("remove:"):
        current = _session_cart(request)
        key = action.split(":", 1)[1]
        if current.pop(key, None) is not None:
            request.session["cart"] = current
            notes = _session_cart_notes(request)
            notes.pop(key, None)
            request.session["cart_notes"] = notes
            messages.success(request, "Quitamos el producto de tu pedido.")
        return redirect("menu:cart")

    lines = _cart_lines(request, posted=request.POST)
    quantities_ok = _read_quantities(lines)
    initial = _checkout_initial(request, posted=request.POST)

    if action == "update":
        if quantities_ok:
            request.session["cart"] = {
                str(line["product"].pk): line["quantity"] for line in lines
            }
            _store_cart_notes(request, lines)
            messages.success(request, "Actualizamos tu pedido.")
            return redirect("menu:cart")
        return _render_cart(
            request,
            lines,
            CheckoutForm(initial=initial),
            alert="Revisa las cantidades marcadas en rojo.",
        )

    if action != "confirm":
        return redirect("menu:cart")

    if not lines:
        return _render_cart(
            request, lines, CheckoutForm(initial=initial), alert=EMPTY_CART_MESSAGE
        )

    if removed:
        return _render_cart(
            request,
            lines,
            CheckoutForm(initial=initial),
            alert="Revisa tu pedido: cambió el menú. Confirma de nuevo cuando estés listo.",
        )

    form = CheckoutForm(request.POST)
    if not (form.is_valid() and quantities_ok):
        return _render_cart(request, lines, form, alert=INCOMPLETE_ORDER_MESSAGE)

    pays_online = form.cleaned_data["payment_method"] == Order.PaymentMethod.ONLINE
    with transaction.atomic():
        order = Order.objects.create(
            customer=request.user,
            payment_method=form.cleaned_data["payment_method"],
            payment_status=(
                Order.PaymentStatus.PENDING if pays_online else Order.PaymentStatus.ON_DELIVERY
            ),
            contact_phone=form.cleaned_data["phone"],
            delivery_address=form.cleaned_data["delivery_address"],
            total=sum(line["subtotal"] for line in lines),
        )
        OrderItem.objects.bulk_create(
            OrderItem(
                order=order,
                product=line["product"],
                product_name=line["product"].name,
                notes=line["notes"],
                unit_price=line["unit_price"],
                quantity=line["quantity"],
            )
            for line in lines
        )
    request.session["cart"] = {}
    request.session.pop("cart_notes", None)
    if pays_online:
        return _pay_or_back(request, order)
    messages.success(request, "¡Recibimos tu pedido! Te avisaremos cuando esté en preparación.")
    return redirect("menu:order_detail", order_id=order.pk)


def _payment_url(request, order):
    return mercadopago.checkout_url(
        order,
        request.build_absolute_uri(reverse("menu:payment_return", args=[order.pk])),
        request.build_absolute_uri(reverse("menu:payment_webhook")),
    )


def _pay_or_back(request, order):
    url = _payment_url(request, order)
    if url:
        return redirect(url)
    messages.error(
        request, "No pudimos conectar con Mercado Pago. Intenta pagar de nuevo en un momento."
    )
    return redirect("menu:order_detail", order_id=order.pk)


@client_required
@require_POST
def order_pay(request, order_id):
    order = get_object_or_404(Order, pk=order_id, customer=request.user)
    if not (order.awaiting_payment and mercadopago.is_enabled()):
        return redirect("menu:order_detail", order_id=order.pk)
    return _pay_or_back(request, order)


@login_required
def payment_return(request, order_id):
    order = get_object_or_404(Order, pk=order_id, customer=request.user)
    payment_id = request.GET.get("payment_id") or request.GET.get("collection_id") or ""
    if payment_id and order.awaiting_payment:
        updated = mercadopago.apply_payment(mercadopago.fetch_payment(payment_id))
        if updated is not None:
            order = updated
    if order.payment_status == Order.PaymentStatus.PAID:
        messages.success(request, "¡Pago aprobado! Recibimos tu pedido y lo enviamos al restaurante.")
    elif order.payment_status == Order.PaymentStatus.REJECTED:
        messages.error(request, "El pago no fue aprobado. Puedes intentarlo de nuevo.")
    else:
        messages.info(request, "Tu pago aún no está confirmado. Si ya pagaste, actualiza esta página en un momento.")
    return redirect("menu:order_detail", order_id=order.pk)


@csrf_exempt
@require_POST
def payment_webhook(request):
    if not mercadopago.is_enabled():
        return HttpResponseBadRequest()
    try:
        body = json.loads(request.body.decode() or "{}")
    except (ValueError, UnicodeDecodeError):
        body = {}
    kind = request.GET.get("type") or body.get("type") or ""
    payment_id = request.GET.get("data.id") or (body.get("data") or {}).get("id") or ""
    if kind != "payment" or not payment_id:
        return HttpResponse(status=200)
    payment = mercadopago.fetch_payment(payment_id)
    if payment is None:
        return HttpResponse(status=502)
    mercadopago.apply_payment(payment)
    return HttpResponse(status=200)


@login_required
def order_detail(request, order_id):
    order = get_object_or_404(
        Order.objects.prefetch_related("items__product"), pk=order_id
    )
    if order.customer_id != request.user.pk and not (
        _can_see_panel(request.user)
        and Order.visible_to_staff().filter(pk=order.pk).exists()
    ):
        raise Http404
    return render(
        request,
        "menu/order_detail.html",
        {"order": order, "online_payments_enabled": mercadopago.is_enabled()},
    )


ORDER_SECTIONS = (
    (Order.Status.RECEIVED, "Nuevos"),
    (Order.Status.PREPARING, "En preparación"),
    (Order.Status.ON_THE_WAY, "En camino"),
    (Order.Status.DELIVERED, "Entregados"),
)
DELIVERED_ORDERS_SHOWN = 20


@panel_required
def orders(request):
    """El cajero ve todos los pedidos; la cocina solo los que ya confirmó el cajero."""
    if not _can_authorize_orders(request.user):
        return _kitchen_orders(request)

    base = Order.visible_to_staff().select_related("customer").annotate(units=Sum("items__quantity"))
    sections = []
    for status, title in ORDER_SECTIONS:
        queryset = base.filter(status=status)
        if status == Order.Status.DELIVERED:
            queryset = queryset.order_by("-created_at")[:DELIVERED_ORDERS_SHOWN]
        else:
            queryset = queryset.order_by("created_at")
        sections.append({"status": status, "title": title, "orders": list(queryset)})

    return render(
        request,
        "menu/orders.html",
        {
            "panel_section": "orders",
            "sections": sections,
            "has_orders": any(section["orders"] for section in sections),
        },
    )


def _kitchen_orders(request):
    pending = list(
        Order.visible_to_staff().filter(status=Order.Status.PREPARING)
        .select_related("customer")
        .annotate(units=Sum("items__quantity"))
        .order_by(Coalesce("confirmed_at", "created_at"), "created_at")
    )
    return render(
        request,
        "menu/kitchen_orders.html",
        {
            "panel_section": "orders",
            "pending_orders": pending,
            "has_orders": bool(pending),
        },
    )


@panel_required
def panel_order(request, order_id):
    order = get_object_or_404(
        Order.visible_to_staff().select_related("customer").prefetch_related("items__product"),
        pk=order_id,
    )
    can_authorize = _can_authorize_orders(request.user)
    can_prepare = _can_prepare_orders(request.user)

    if not can_authorize and order.status == Order.Status.RECEIVED:
        raise Http404

    confirm_ready = (
        can_prepare
        and order.status == Order.Status.PREPARING
        and request.GET.get("listo") == "1"
    )
    return render(
        request,
        "menu/panel_order.html",
        {
            "panel_section": "orders",
            "order": order,
            "can_authorize": can_authorize,
            "can_prepare": can_prepare,
            "kitchen_view": can_prepare and not can_authorize,
            "confirm_ready": confirm_ready,
        },
    )


@cashier_required
@require_POST
def order_approve(request, order_id):
    order = get_object_or_404(Order.visible_to_staff(), pk=order_id)
    approved = Order.objects.filter(pk=order.pk, status=Order.Status.RECEIVED).update(
        status=Order.Status.PREPARING, confirmed_at=timezone.now()
    )
    if approved:
        messages.success(request, f"Aprobamos el pedido #{order.pk}. Ahora está en preparación.")
    else:
        messages.error(request, "Este pedido ya no está pendiente de aprobación.")
    return redirect("menu:panel_order", order_id=order.pk)


@kitchen_required
@require_POST
def order_ready(request, order_id):
    order = get_object_or_404(Order.visible_to_staff(), pk=order_id)
    marked = Order.objects.filter(pk=order.pk, status=Order.Status.PREPARING).update(
        status=Order.Status.READY, ready_at=timezone.now()
    )
    if marked:
        messages.success(
            request, f"El pedido #{order.pk} quedó listo para despacho."
        )
    else:
        messages.error(request, "Este pedido ya no está pendiente en cocina.")
    return redirect("menu:orders")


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
