import json
from decimal import Decimal, InvalidOperation
from functools import wraps
from itertools import groupby
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Prefetch, Q, Sum
from django.db.models.deletion import ProtectedError
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from accounts.constants import CASHIER_GROUP, CLIENT_GROUP, DRIVER_GROUP, KITCHEN_GROUP
from accounts.models import DeliveryProfile

from . import comanda, mercadopago
from .dates import selected_date_range
from .dispatch import assign_order, drivers_queryset
from .forms import CategoryForm, CheckoutForm, OrderEditForm, ProductForm
from .templatetags.pesos import pesos
from .models import (
    EDIT_WINDOW_MINUTES,
    Category,
    DeliveryCancellation,
    DeliveryRelease,
    Order,
    OrderItem,
    Product,
)
from .notifications import (
    CASHIER_SECTIONS,
    CUSTOMER_SECTIONS,
    DRIVER_SECTIONS,
    cashier_section_orders,
    cashier_tabs,
    customer_section_orders,
    customer_tabs,
    driver_section_orders,
    driver_tabs,
    mark_section_seen,
)
from . import routing
from .tracking import status_hint, tracking_payload


User = get_user_model()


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


def _can_print_orders(user):
    return _can_authorize_orders(user) or _can_prepare_orders(user)


def printing_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not _can_print_orders(request.user):
            raise PermissionDenied("Solo el cajero y la cocina pueden hacer esto.")
        return view_func(request, *args, **kwargs)

    return wrapped


def kitchen_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not _can_prepare_orders(request.user):
            raise PermissionDenied("Solo las cuentas de cocina pueden marcar pedidos listos.")
        return view_func(request, *args, **kwargs)

    return wrapped


def _can_deliver_orders(user):
    """Solo los domiciliarios y los administradores ven las entregas."""
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name=DRIVER_GROUP).exists()
    )


def driver_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not _can_deliver_orders(request.user):
            raise PermissionDenied("Solo las cuentas de domiciliario pueden ver sus entregas.")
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


def _selected_section(request, definitions):
    keys = [section["key"] for section in definitions]
    selected = request.GET.get("seccion", "")
    return selected if selected in keys else keys[0]


def _driver_options():
    options = []
    for driver in drivers_queryset().order_by("first_name", "last_name", "email"):
        profile = getattr(driver, "delivery_profile", None)
        options.append(
            {
                "user": driver,
                "en_turno": bool(profile and profile.en_turno),
                "load": driver.active_deliveries,
            }
        )
    return options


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
    user = request.user
    if user.is_authenticated and not user.is_superuser:
        names = set(user.groups.values_list("name", flat=True))
        if CASHIER_GROUP not in names:
            if KITCHEN_GROUP in names:
                return redirect("menu:orders")
            if DRIVER_GROUP in names:
                return redirect("menu:driver_orders")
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
    ajax = request.headers.get("X-Requested-With") == "fetch"

    def respond(level, text, added=False):
        if ajax:
            return JsonResponse(
                {"level": level, "message": text, "added": added, "cart": _cart_payload(request)}
            )
        getattr(messages, level)(request, text)
        return redirect(back_url)

    if not request.user.groups.filter(name=CLIENT_GROUP).exists():
        return respond("error", "Solo las cuentas de cliente pueden agregar productos al pedido.")

    product = get_object_or_404(Product, pk=product_id, is_available=True)
    if not product.delivery_available:
        return respond("error", f"{product.name} solo se vende en el restaurante, no aplica para domicilio.")
    cart = request.session.get("cart", {})
    if not isinstance(cart, dict):
        cart = {}

    product_key = str(product.pk)
    try:
        quantity = int(cart.get(product_key, 0))
    except (TypeError, ValueError):
        quantity = 0

    if quantity >= MAX_QUANTITY:
        return respond("info", "Ya agregaste el máximo permitido de este producto.")
    cart[product_key] = quantity + 1
    request.session["cart"] = cart
    return respond("success", f"Agregamos {product.name} a tu pedido.", added=True)


def _cart_payload(request):
    """Estado del carrito para el panel lateral (JSON)."""
    lines = _cart_lines(request)
    items = [
        {
            "key": str(line["product"].pk),
            "name": line["product"].name,
            "unit_price": pesos(line["unit_price"]),
            "quantity": line["quantity"],
            "subtotal": pesos(line["subtotal"]),
            "notes": line["notes"],
            "can_increase": line["quantity"] < MAX_QUANTITY,
            "can_decrease": line["quantity"] > 1,
        }
        for line in lines
    ]
    total = sum((line["subtotal"] for line in lines), start=Decimal(0))
    return {
        "items": items,
        "count": sum(item["quantity"] for item in items),
        "total": pesos(total),
        "max_quantity": MAX_QUANTITY,
    }


@client_required
@require_GET
def cart_data(request):
    _sync_cart(request)
    return JsonResponse(_cart_payload(request))


@client_required
@require_POST
def cart_change(request, product_id):
    _sync_cart(request)
    cart = _session_cart(request)
    key = str(product_id)
    message = ""
    if key in cart:
        action = request.POST.get("action", "")
        quantity = cart[key]
        if action == "inc":
            if quantity >= MAX_QUANTITY:
                message = "Ya agregaste el máximo permitido de este producto."
            else:
                cart[key] = quantity + 1
        elif action == "dec":
            if quantity > 1:
                cart[key] = quantity - 1
        elif action == "remove":
            cart.pop(key)
            notes = _session_cart_notes(request)
            if notes.pop(key, None) is not None:
                request.session["cart_notes"] = notes
        request.session["cart"] = cart
    return JsonResponse({**_cart_payload(request), "message": message})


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
        "delivery_latitude": "",
        "delivery_longitude": "",
    }
    if posted is not None:
        for field in initial:
            initial[field] = posted.get(field, initial[field])
    elif profile and profile.delivery_latitude is not None and profile.delivery_longitude is not None:
        initial["delivery_latitude"] = profile.delivery_latitude
        initial["delivery_longitude"] = profile.delivery_longitude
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
            "map_config": {
                "style_url": settings.MAP_STYLE_URL,
                "attribution": settings.MAP_ATTRIBUTION,
                "latitude": settings.RESTAURANT_LATITUDE,
                "longitude": settings.RESTAURANT_LONGITUDE,
            },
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
            delivery_latitude=form.cleaned_data.get("delivery_latitude"),
            delivery_longitude=form.cleaned_data.get("delivery_longitude"),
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


def _lock_own_order(request, order_id):
    order = get_object_or_404(
        Order.objects.select_for_update().prefetch_related("items__product"),
        pk=order_id,
        customer=request.user,
    )
    return order


@client_required
def order_edit(request, order_id):
    with transaction.atomic():
        order = _lock_own_order(request, order_id)
        reason = order.modify_block_reason
        if not reason and request.method == "POST" and order.edited_at is not None:
            reason = "Ya usaste la edición de este pedido y no puedes volver a entrar."
        if not reason and request.method != "POST" and order.edit_started_at is not None:
            reason = order.edit_block_reason
        if reason:
            messages.error(request, reason)
            return redirect("menu:order_detail", order_id=order.pk)
        if order.edit_started_at is None:
            order.edit_started_at = timezone.now()
            order.save(update_fields=["edit_started_at"])

        items = list(order.items.all())
        errors = {}
        alert = ""
        if request.method == "POST":
            form = OrderEditForm(request.POST)
            kept = []
            for item in items:
                if request.POST.get(f"remove-{item.pk}"):
                    continue
                raw = request.POST.get(f"qty-{item.pk}", "").strip()
                if not raw:
                    errors[item.pk] = "Escribe la cantidad."
                elif not (raw.isascii() and raw.isdecimal()) or not 1 <= int(raw) <= MAX_QUANTITY:
                    errors[item.pk] = f"La cantidad debe ser un número entre 1 y {MAX_QUANTITY}."
                else:
                    item.quantity = int(raw)
                kept.append(item)
                item.notes = request.POST.get(f"note-{item.pk}", "").strip()[:ITEM_NOTES_MAX]
            if not kept:
                alert = "Tu pedido debe tener al menos un producto. Si ya no lo quieres, cancélalo."
            if form.is_valid() and kept and not errors:
                removed_ids = [item.pk for item in items if item not in kept]
                if removed_ids:
                    order.items.filter(pk__in=removed_ids).delete()
                for item in kept:
                    item.save(update_fields=["quantity", "notes"])
                now = timezone.now()
                order.contact_phone = form.cleaned_data["phone"]
                if order.delivery_address != form.cleaned_data["delivery_address"]:
                    order.delivery_latitude = None
                    order.delivery_longitude = None
                order.delivery_address = form.cleaned_data["delivery_address"]
                order.total = sum(item.subtotal for item in kept)
                order.edited_at = now
                order.status_changed_at = now
                order.save(
                    update_fields=[
                        "contact_phone",
                        "delivery_address",
                        "delivery_latitude",
                        "delivery_longitude",
                        "total",
                        "edited_at",
                        "status_changed_at",
                    ]
                )
                messages.success(request, "Guardamos los cambios de tu pedido y avisamos al cajero.")
                return redirect("menu:order_detail", order_id=order.pk)
            if not alert:
                alert = "Revisa los datos marcados en rojo."
            for item in items:
                item.input = request.POST.get(f"qty-{item.pk}", str(item.quantity)).strip()
                item.removed = bool(request.POST.get(f"remove-{item.pk}"))
        else:
            form = OrderEditForm(
                initial={"phone": order.contact_phone, "delivery_address": order.delivery_address}
            )
            for item in items:
                item.input = str(item.quantity)
                item.removed = False
        for item in items:
            item.error = errors.get(item.pk, "")
    return render(
        request,
        "menu/order_edit.html",
        {
            "order": order,
            "items": items,
            "form": form,
            "alert": alert,
            "max_quantity": MAX_QUANTITY,
            "max_notes": ITEM_NOTES_MAX,
        },
    )


@client_required
@require_POST
def order_cancel(request, order_id):
    with transaction.atomic():
        order = _lock_own_order(request, order_id)
        reason = order.modify_block_reason
        if reason:
            messages.error(request, reason)
            return redirect("menu:order_detail", order_id=order.pk)
        now = timezone.now()
        order.status = Order.Status.CANCELLED
        order.status_changed_at = now
        order.save(update_fields=["status", "status_changed_at"])
    messages.success(request, f"Cancelamos tu pedido #{order.pk}.")
    return redirect("menu:order_detail", order_id=order.pk)


@client_required
def customer_orders(request):
    selected_key = _selected_section(request, CUSTOMER_SECTIONS)
    mark_section_seen(request.user, selected_key)
    date_from, date_to = selected_date_range(request)

    base = (
        Order.objects.filter(
            customer=request.user,
            created_at__date__gte=date_from,
            created_at__date__lte=date_to,
        )
        .select_related(
            "customer",
            "delivery_person",
            "delivery_person__delivery_profile",
        )
        .annotate(units=Sum("items__quantity"))
    )
    tabs = customer_tabs(request.user, base)
    selected_tab = next(tab for tab in tabs if tab["key"] == selected_key)

    queryset = customer_section_orders(selected_key, request.user, base)
    if selected_key == "cliente_cancelados":
        queryset = queryset.prefetch_related(
            Prefetch(
                "delivery_cancellations",
                queryset=DeliveryCancellation.objects.select_related("driver"),
            )
        ).order_by("-status_changed_at", "pk")
    else:
        queryset = queryset.prefetch_related("items__product").order_by(
            "-created_at", "pk"
        )

    orders = list(queryset)
    for order in orders:
        order.status_hint = status_hint(order)

    return render(
        request,
        "menu/customer_orders.html",
        {
            "tabs": tabs,
            "selected_tab": selected_tab,
            "orders": orders,
            "has_orders": any(tab["count"] for tab in tabs),
            "date_from": date_from,
            "date_to": date_to,
            "today": timezone.localdate(),
            "map_config": {
                "style_url": settings.MAP_STYLE_URL,
                "attribution": settings.MAP_ATTRIBUTION,
            },
        },
    )


@driver_required
@require_GET
def demo_route(request):
    if not settings.DEMO_MODE:
        raise Http404
    order = (
        Order.objects.filter(
            delivery_person=request.user,
            status__in=(Order.Status.READY, Order.Status.ON_THE_WAY),
        )
        .order_by("-assigned_at", "-pk")
        .first()
    )
    points = routing.demo_route(order)
    return JsonResponse({"points": [[lat, lon] for lat, lon in points]})


@client_required
@require_GET
def order_tracking(request, order_id):
    order = get_object_or_404(
        Order.objects.select_related(
            "delivery_person",
            "delivery_person__delivery_profile",
        ),
        pk=order_id,
        customer=request.user,
    )
    return JsonResponse(tracking_payload(order))


DELIVERED_ORDERS_SHOWN = 20


@panel_required
def orders(request):
    """El cajero ve todos los pedidos; la cocina solo los que ya confirmó el cajero."""
    if not _can_authorize_orders(request.user):
        return _kitchen_orders(request)

    selected_key = _selected_section(request, CASHIER_SECTIONS)
    mark_section_seen(request.user, selected_key)
    date_from, date_to = selected_date_range(request)

    base = (
        Order.visible_to_staff().select_related("customer", "delivery_person")
        .filter(created_at__date__gte=date_from, created_at__date__lte=date_to)
        .annotate(units=Sum("items__quantity"))
    )
    tabs = cashier_tabs(request.user, base)
    selected_tab = next(tab for tab in tabs if tab["key"] == selected_key)

    queryset = cashier_section_orders(selected_key, base)
    if selected_key == "pendientes":
        queryset = queryset.prefetch_related(
            Prefetch(
                "delivery_releases",
                queryset=DeliveryRelease.objects.select_related("driver"),
            )
        ).order_by(Coalesce("ready_at", "created_at"), "pk")
    elif selected_key == "cancelados":
        queryset = queryset.prefetch_related(
            Prefetch(
                "delivery_cancellations",
                queryset=DeliveryCancellation.objects.select_related("driver"),
            )
        ).order_by("-status_changed_at", "pk")
    elif selected_key == "finalizados":
        queryset = queryset.order_by("-created_at")[:DELIVERED_ORDERS_SHOWN]
    else:
        queryset = queryset.order_by("created_at")

    return render(
        request,
        "menu/orders.html",
        {
            "panel_section": "orders",
            "tabs": tabs,
            "selected_tab": selected_tab,
            "orders": list(queryset),
            "drivers": (
                _driver_options()
                if selected_key in ("pendientes", "cancelados")
                else []
            ),
            "has_orders": any(tab["count"] for tab in tabs),
            "is_pending_section": selected_key == "pendientes",
            "date_from": date_from,
            "date_to": date_to,
            "today": timezone.localdate(),
        },
    )


def _kitchen_orders(request):
    mark_section_seen(request.user, "preparacion")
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
            "can_edit_comanda": (
                (can_authorize or can_prepare) and not _comanda_edit_block(order)
            ),
            "can_annul": can_authorize and not _annul_block(order),
            "confirm_ready": confirm_ready,
            "drivers": _driver_options() if can_authorize else [],
            "last_release": (
                order.delivery_releases.select_related("driver").first()
                if can_authorize
                else None
            ),
            "last_cancellation": (
                order.delivery_cancellations.select_related("driver").first()
                if can_authorize
                else None
            ),
        },
    )


@cashier_required
@require_POST
def order_approve(request, order_id):
    order = get_object_or_404(Order.visible_to_staff(), pk=order_id)
    approved = Order.objects.filter(pk=order.pk, status=Order.Status.RECEIVED).update(
        status=Order.Status.PREPARING,
        confirmed_at=timezone.now(),
        status_changed_at=timezone.now(),
    )
    if approved:
        messages.success(request, f"Aprobamos el pedido #{order.pk}. Ahora está en preparación.")
    else:
        messages.error(request, "Este pedido ya no está pendiente de aprobación.")
    return redirect("menu:panel_order", order_id=order.pk)


def _comanda_edit_block(order):
    if order.status not in (Order.Status.RECEIVED, Order.Status.PREPARING):
        return "Solo se puede modificar la comanda mientras el pedido no esté listo para despacho."
    if order.payment_method != Order.PaymentMethod.CASH:
        return "Este pedido es de pago en línea, así que no se puede cambiar el total."
    if not order.comanda_ready:
        hour = timezone.localtime(order.edit_deadline).strftime("%I:%M %p")
        return f"El cliente todavía puede modificar el pedido. Podrás editar la comanda desde las {hour}."
    return ""


def _annul_block(order):
    if order.status not in (Order.Status.RECEIVED, Order.Status.PREPARING):
        return "Solo se puede anular un pedido que todavía no esté listo para despacho."
    if order.payment_method != Order.PaymentMethod.CASH:
        return "Este pedido es de pago en línea, así que no se puede anular desde aquí."
    if not order.comanda_ready:
        hour = timezone.localtime(order.edit_deadline).strftime("%I:%M %p")
        return f"El cliente todavía puede modificar o cancelar el pedido. Podrás anularlo desde las {hour}."
    return ""


@cashier_required
@require_POST
def order_annul(request, order_id):
    reason_text = request.POST.get("reason", "").strip()[:200]
    with transaction.atomic():
        order = get_object_or_404(Order.visible_to_staff().select_for_update(), pk=order_id)
        block = _annul_block(order)
        if block:
            messages.error(request, block)
        elif not reason_text:
            messages.error(request, "Escribe el motivo de la anulación.")
        else:
            now = timezone.now()
            order.status = Order.Status.CANCELLED
            order.status_changed_at = now
            order.annulled_at = now
            order.annulled_by = request.user
            order.annul_reason = reason_text
            order.save(
                update_fields=[
                    "status",
                    "status_changed_at",
                    "annulled_at",
                    "annulled_by",
                    "annul_reason",
                ]
            )
            messages.success(request, f"Anulamos el pedido #{order.pk}.")
    return redirect("menu:panel_order", order_id=order.pk)


@printing_required
def panel_order_edit(request, order_id):
    with transaction.atomic():
        order = get_object_or_404(
            Order.visible_to_staff().select_for_update().prefetch_related("items__product"),
            pk=order_id,
        )
        reason = _comanda_edit_block(order)
        if reason:
            messages.error(request, reason)
            return redirect("menu:panel_order", order_id=order.pk)

        items = list(order.items.all())
        products = Product.objects.filter(is_available=True, delivery_available=True).order_by("name")
        errors = {}
        alert = ""
        new_error = ""
        posted = request.method == "POST"
        if posted:
            kept = []
            for item in items:
                item.input = request.POST.get(f"qty-{item.pk}", "").strip()
                item.removed = bool(request.POST.get(f"remove-{item.pk}"))
                item.notes = request.POST.get(f"note-{item.pk}", "").strip()[:ITEM_NOTES_MAX]
                if item.removed:
                    continue
                raw = item.input
                if not (raw.isascii() and raw.isdecimal()) or not 1 <= int(raw) <= MAX_QUANTITY:
                    errors[item.pk] = f"La cantidad debe ser un número entre 1 y {MAX_QUANTITY}."
                else:
                    item.quantity = int(raw)
                kept.append(item)

            new_product = None
            new_quantity = 1
            new_id = request.POST.get("new_product", "").strip()
            if new_id:
                new_product = products.filter(pk=new_id).first() if new_id.isdigit() else None
                raw_qty = request.POST.get("new_qty", "1").strip()
                if new_product is None:
                    new_error = "Elige un producto de la lista."
                elif not (raw_qty.isascii() and raw_qty.isdecimal()) or not 1 <= int(raw_qty) <= MAX_QUANTITY:
                    new_error = f"La cantidad debe ser un número entre 1 y {MAX_QUANTITY}."
                else:
                    new_quantity = int(raw_qty)
                    match = next((i for i in kept if i.product_id == new_product.pk), None)
                    if match and match.quantity + new_quantity > MAX_QUANTITY:
                        new_error = f"El máximo por producto es {MAX_QUANTITY}."
                    elif match:
                        match.quantity += new_quantity
                        new_product = None

            if not kept and not (new_product and not new_error):
                alert = "La comanda debe tener al menos un producto."
            if not errors and not new_error and not alert:
                removed_ids = [item.pk for item in items if item not in kept]
                if removed_ids:
                    order.items.filter(pk__in=removed_ids).delete()
                for item in kept:
                    item.save(update_fields=["quantity", "notes"])
                if new_product:
                    kept.append(
                        OrderItem.objects.create(
                            order=order,
                            product=new_product,
                            product_name=new_product.name,
                            unit_price=new_product.current_price,
                            quantity=new_quantity,
                        )
                    )
                order.total = sum(item.subtotal for item in kept)
                order.comanda_edited_at = timezone.now()
                order.save(update_fields=["total", "comanda_edited_at"])
                messages.success(request, "Guardamos los cambios de la comanda.")
                return redirect("menu:panel_order", order_id=order.pk)
            if not alert:
                alert = "Revisa los datos marcados en rojo."
        else:
            for item in items:
                item.input = str(item.quantity)
                item.removed = False
        for item in items:
            item.error = errors.get(item.pk, "")
    return render(
        request,
        "menu/panel_order_edit.html",
        {
            "panel_section": "orders",
            "order": order,
            "items": items,
            "products": products,
            "alert": alert,
            "new_error": new_error,
            "new_selected": request.POST.get("new_product", "") if posted else "",
            "new_qty": request.POST.get("new_qty", "1") if posted else "1",
            "max_quantity": MAX_QUANTITY,
            "max_notes": ITEM_NOTES_MAX,
        },
    )


def _pdf_response(content, filename):
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    return response


@printing_required
@require_GET
def order_comanda(request, order_id):
    order = get_object_or_404(
        Order.visible_to_staff().select_related("customer").prefetch_related("items"),
        pk=order_id,
    )
    if order.status == Order.Status.CANCELLED:
        messages.error(request, "Este pedido está cancelado, no tiene comanda.")
        return redirect("menu:panel_order", order_id=order.pk)
    if not order.comanda_ready:
        hour = timezone.localtime(order.edit_deadline).strftime("%I:%M %p")
        messages.error(
            request,
            f"La comanda se genera cuando pasan {EDIT_WINDOW_MINUTES} minutos del pedido, desde las {hour}.",
        )
        return redirect("menu:panel_order", order_id=order.pk)
    pdf = comanda.build_pdf([order], f"Comanda del pedido #{order.pk}")
    return _pdf_response(pdf, f"comanda-{order.pk}.pdf")


INVOICE_STATUSES = (
    Order.Status.PREPARING,
    Order.Status.READY,
    Order.Status.ON_THE_WAY,
    Order.Status.DELIVERED,
)


@printing_required
@require_GET
def order_invoice(request, order_id):
    order = get_object_or_404(
        Order.visible_to_staff().select_related("customer").prefetch_related("items"),
        pk=order_id,
    )
    if order.status not in INVOICE_STATUSES:
        messages.error(request, "La factura se emite cuando el pedido está en preparación.")
        return redirect("menu:panel_order", order_id=order.pk)
    return _pdf_response(comanda.build_invoice(order), f"factura-{order.pk}.pdf")


@cashier_required
@require_GET
def invoices_day(request):
    date_from, date_to = selected_date_range(request)
    orders = list(
        Order.visible_to_staff()
        .filter(
            created_at__date__gte=date_from,
            created_at__date__lte=date_to,
            status__in=INVOICE_STATUSES,
        )
        .select_related("customer")
        .prefetch_related("items")
        .order_by("created_at")
    )
    if not orders:
        messages.error(request, "No hay facturas en las fechas elegidas.")
        return redirect("menu:orders")
    label = date_from.strftime("%d/%m/%Y")
    if date_to != date_from:
        label += f" a {date_to.strftime('%d/%m/%Y')}"
    pdf = comanda.build_invoices(orders, f"Facturas del {label}")
    return _pdf_response(pdf, f"facturas-{date_from.isoformat()}.pdf")


@kitchen_required
@require_POST
def order_ready(request, order_id):
    with transaction.atomic():
        order = (
            Order.visible_to_staff().select_for_update().filter(pk=order_id).first()
        )
        if order is None:
            raise Http404
        if order.status != Order.Status.PREPARING:
            messages.error(request, "Este pedido ya no está pendiente en cocina.")
            return redirect("menu:orders")

        order.status = Order.Status.READY
        order.ready_at = timezone.now()
        order.status_changed_at = order.ready_at
        order.save(update_fields=["status", "ready_at", "status_changed_at"])
        driver = assign_order(order)

    if driver is None:
        messages.success(
            request,
            f"El pedido #{order.pk} quedó listo. No hay domiciliarios en turno, "
            "así que quedó pendiente para que el cajero lo asigne.",
        )
    else:
        messages.success(
            request,
            f"El pedido #{order.pk} quedó listo y se asignó a "
            f"{driver.get_full_name() or driver.email}.",
        )
    return redirect("menu:orders")


@cashier_required
@require_POST
def order_assign(request, order_id):
    driver_id = request.POST.get("driver_id", "")
    driver = None
    if driver_id.isdigit():
        driver = User.objects.filter(
            groups__name=DRIVER_GROUP, is_active=True, pk=int(driver_id)
        ).first()

    if driver is None:
        messages.error(request, "Elige un domiciliario registrado para asignar el pedido.")
        return redirect(_safe_next(request, "menu:orders"))

    with transaction.atomic():
        order = get_object_or_404(Order.objects.select_for_update(), pk=order_id)
        if order.cancelled_by_customer:
            messages.error(request, "El cliente canceló este pedido, así que no se asigna a un domiciliario.")
        elif order.never_dispatched:
            messages.error(request, "Este pedido está anulado, así que no se asigna a un domiciliario.")
        elif order.status not in (Order.Status.READY, Order.Status.CANCELLED):
            messages.error(request, "Solo se puede asignar un pedido listo para despacho.")
        else:
            if order.status == Order.Status.CANCELLED:
                order.status = Order.Status.READY
                order.save(update_fields=["status"])
            assign_order(order, driver)
            messages.success(
                request,
                f"Asignamos el pedido #{order.pk} a "
                f"{driver.get_full_name() or driver.email}.",
            )
    return redirect(_safe_next(request, "menu:orders"))


def _driver_profile(user):
    profile, _ = DeliveryProfile.objects.get_or_create(user=user)
    return profile


@driver_required
@require_POST
def driver_location(request):
    try:
        latitude = Decimal(request.POST.get("latitude", ""))
        longitude = Decimal(request.POST.get("longitude", ""))
    except (InvalidOperation, TypeError, ValueError):
        return JsonResponse({"detail": "Ubicación inválida."}, status=400)

    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return JsonResponse({"detail": "Ubicación inválida."}, status=400)

    profile = _driver_profile(request.user)
    if not profile.en_turno:
        return JsonResponse(
            {"detail": "Inicia turno para compartir tu ubicación."}, status=409
        )

    profile.current_latitude = latitude
    profile.current_longitude = longitude
    profile.location_updated_at = timezone.now()
    profile.save(
        update_fields=[
            "current_latitude",
            "current_longitude",
            "location_updated_at",
        ]
    )
    return JsonResponse(
        {"ok": True, "updated_at": profile.location_updated_at.isoformat()}
    )


@driver_required
def driver_orders(request):
    profile = _driver_profile(request.user)
    selected_key = _selected_section(request, DRIVER_SECTIONS)
    mark_section_seen(request.user, selected_key)
    date_from, date_to = selected_date_range(request)

    base = (
        Order.objects.filter(
            delivery_person=request.user,
            created_at__date__gte=date_from,
            created_at__date__lte=date_to,
        )
        .select_related("customer")
        .annotate(units=Sum("items__quantity"))
    )
    tabs = driver_tabs(request.user, base)
    selected_tab = next(tab for tab in tabs if tab["key"] == selected_key)

    queryset = driver_section_orders(selected_key, request.user, base)
    if selected_key == "driver_finalizados":
        queryset = queryset.order_by("-created_at")[:DELIVERED_ORDERS_SHOWN]
    else:
        queryset = queryset.order_by("assigned_at", "pk")

    return render(
        request,
        "menu/driver_orders.html",
        {
            "panel_section": "deliveries",
            "profile": profile,
            "tabs": tabs,
            "selected_tab": selected_tab,
            "orders": list(queryset),
            "has_orders": any(tab["count"] for tab in tabs),
            "date_from": date_from,
            "date_to": date_to,
            "today": timezone.localdate(),
        },
    )


@driver_required
@require_POST
def driver_shift(request):
    profile = _driver_profile(request.user)
    action = request.POST.get("action", "")

    if action == "start":
        if not profile.en_turno:
            profile.en_turno = True
            profile.current_latitude = None
            profile.current_longitude = None
            profile.location_updated_at = None
            profile.save(
                update_fields=[
                    "en_turno",
                    "current_latitude",
                    "current_longitude",
                    "location_updated_at",
                ]
            )
            messages.success(
                request, "Iniciaste turno. Ya puedes recibir pedidos asignados."
            )
    elif action == "end":
        active = Order.objects.filter(
            delivery_person=request.user,
            status__in=(Order.Status.READY, Order.Status.ON_THE_WAY),
        ).exists()
        if active:
            messages.error(
                request,
                "Antes de terminar el turno entrega o libera los pedidos que tienes asignados.",
            )
        else:
            profile.stop_sharing()
            messages.success(request, "Terminaste tu turno.")
    return redirect("menu:driver_orders")


@driver_required
def driver_order(request, order_id):
    order = get_object_or_404(
        Order.objects.select_related("customer").prefetch_related("items__product"),
        pk=order_id,
        delivery_person=request.user,
    )
    maps_url = routing.maps_directions_url(order)
    return render(
        request,
        "menu/driver_order.html",
        {
            "panel_section": "deliveries",
            "profile": _driver_profile(request.user),
            "order": order,
            "maps_url": maps_url,
            "release_open": request.GET.get("liberar") == "1",
            "cancel_open": request.GET.get("cancelar") == "1",
        },
    )


@driver_required
@require_POST
def driver_pickup(request, order_id):
    order = get_object_or_404(Order, pk=order_id, delivery_person=request.user)
    updated = Order.objects.filter(
        pk=order.pk, status=Order.Status.READY
    ).update(status=Order.Status.ON_THE_WAY, status_changed_at=timezone.now())
    if updated:
        messages.success(
            request, f"Recogiste el pedido #{order.pk}. Ahora está en camino."
        )
    else:
        messages.error(request, "Este pedido ya no está pendiente de recogida.")
    return redirect("menu:driver_order", order_id=order.pk)


@driver_required
@require_POST
def driver_deliver(request, order_id):
    order = get_object_or_404(Order, pk=order_id, delivery_person=request.user)
    updated = Order.objects.filter(
        pk=order.pk, status=Order.Status.ON_THE_WAY
    ).update(status=Order.Status.DELIVERED, status_changed_at=timezone.now())
    if updated:
        messages.success(request, f"Entregaste el pedido #{order.pk}.")
    else:
        messages.error(request, "Marca primero el pedido como recogido.")
    return redirect("menu:driver_orders")


@driver_required
@require_POST
def driver_release(request, order_id):
    order = get_object_or_404(Order, pk=order_id, delivery_person=request.user)
    reason = request.POST.get("reason", "").strip()[:240]

    if order.status not in (Order.Status.READY, Order.Status.ON_THE_WAY):
        messages.error(request, "Este pedido ya no se puede liberar.")
        return redirect("menu:driver_orders")

    if not reason:
        messages.error(request, "Escribe el motivo por el que liberas el pedido.")
        return redirect(f"{reverse('menu:driver_order', args=[order.pk])}?liberar=1")

    with transaction.atomic():
        locked = get_object_or_404(
            Order.objects.select_for_update(),
            pk=order.pk,
            delivery_person=request.user,
        )
        if locked.status not in (Order.Status.READY, Order.Status.ON_THE_WAY):
            messages.error(request, "Este pedido ya no se puede liberar.")
            return redirect("menu:driver_orders")

        DeliveryRelease.objects.create(
            order=locked,
            driver=request.user,
            reason=reason,
            evidence=request.FILES.get("evidence"),
        )
        locked.status = Order.Status.READY
        locked.delivery_person = None
        locked.assigned_at = None
        locked.status_changed_at = timezone.now()
        locked.save(
            update_fields=[
                "status",
                "delivery_person",
                "assigned_at",
                "status_changed_at",
            ]
        )

    messages.success(
        request,
        f"Liberaste el pedido #{order.pk}. Volvió a la lista del cajero para asignarlo de nuevo.",
    )
    return redirect("menu:driver_orders")


@driver_required
@require_POST
def driver_cancel(request, order_id):
    order = get_object_or_404(Order, pk=order_id, delivery_person=request.user)
    reason = request.POST.get("reason", "").strip()[:240]

    if order.status != Order.Status.ON_THE_WAY:
        messages.error(request, "Solo puedes cancelar un pedido que llevas en camino.")
        return redirect("menu:driver_orders")

    if not reason:
        messages.error(request, "Escribe el motivo por el que no pudiste entregar el pedido.")
        return redirect(f"{reverse('menu:driver_order', args=[order.pk])}?cancelar=1")

    with transaction.atomic():
        locked = get_object_or_404(
            Order.objects.select_for_update(),
            pk=order.pk,
            delivery_person=request.user,
        )
        if locked.status != Order.Status.ON_THE_WAY:
            messages.error(request, "Este pedido ya no se puede cancelar.")
            return redirect("menu:driver_orders")

        DeliveryCancellation.objects.create(
            order=locked,
            driver=request.user,
            reason=reason,
            evidence=request.FILES.get("evidence"),
        )
        locked.status = Order.Status.CANCELLED
        locked.status_changed_at = timezone.now()
        locked.save(update_fields=["status", "status_changed_at"])

    messages.success(
        request,
        f"Cancelaste el pedido #{order.pk}. El cajero puede revisarlo y reasignarlo.",
    )
    return redirect("menu:driver_orders")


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
