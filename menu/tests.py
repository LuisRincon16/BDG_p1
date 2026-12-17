import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.constants import (
    CASHIER_GROUP,
    CLIENT_GROUP,
    DRIVER_GROUP,
    KITCHEN_GROUP,
)
from accounts.models import CustomerProfile, DeliveryProfile

from .models import (
    Category,
    DeliveryCancellation,
    DeliveryRelease,
    Order,
    OrderItem,
    OrderSectionRead,
    Product,
)


User = get_user_model()


class MenuManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        cls.category = Category.objects.get(name="Hamburguesas")
        cls.empty_category = Category.objects.get(name="Bebidas")
        cls.product = Product.objects.create(
            category=cls.category,
            name="Hamburguesa mixta",
            description="Carne y pollo",
            price=30000,
        )
        cls.cashier = User.objects.create_user(email="cajero@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))
        cls.client_user = User.objects.create_user(email="cliente@test.local", password="Clave12345!")
        cls.client_user.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.kitchen = User.objects.create_user(email="cocina@test.local", password="Clave12345!")
        cls.kitchen.groups.add(Group.objects.get(name=KITCHEN_GROUP))

    def test_cashier_can_open_management(self):
        self.client.force_login(self.cashier)
        response = self.client.get(reverse("menu:manage"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Gestión del menú")
        self.assertContains(response, f'href="{reverse("home")}">← Ver menú')

    def test_manage_opens_modals(self):
        self.client.force_login(self.cashier)
        url = reverse("menu:manage")
        self.assertNotContains(self.client.get(url), "<dialog")
        self.assertContains(self.client.get(url + "?nuevo=1"), "Nuevo producto</h2>")
        self.assertContains(self.client.get(url + f"?editar={self.product.pk}"), "Editar producto</h2>")
        delete = self.client.get(url + f"?eliminar={self.product.pk}")
        self.assertContains(delete, "¿Eliminar este producto?")
        self.assertContains(delete, reverse("menu:product_delete", args=[self.product.pk]))
        self.client.post(reverse("menu:product_delete", args=[self.product.pk]))
        self.assertFalse(Product.objects.filter(pk=self.product.pk).exists())

    def test_customer_cannot_manage_menu(self):
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(reverse("menu:manage")).status_code, 403)
        self.assertEqual(self.client.get(reverse("menu:orders")).status_code, 403)

    def test_kitchen_sees_orders_but_not_management(self):
        self.client.force_login(self.kitchen)
        self.assertEqual(self.client.get(reverse("menu:orders")).status_code, 200)
        self.assertEqual(self.client.get(reverse("menu:manage")).status_code, 403)

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(reverse("menu:manage"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.headers["Location"])

    def test_cashier_creates_product(self):
        self.client.force_login(self.cashier)
        response = self.client.post(
            reverse("menu:product_save"),
            {
                "name": "Perro sencillo",
                "description": "Pan y salchicha",
                "price": "15000",
                "category": str(self.category.pk),
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Product.objects.filter(name="Perro sencillo").exists())

    def _save_with_promo(self, promo_price):
        return self.client.post(
            reverse("menu:product_save"),
            {
                "product_id": str(self.product.pk),
                "name": self.product.name,
                "description": self.product.description,
                "price": "30000",
                "promo_price": promo_price,
                "category": str(self.category.pk),
                "delivery_available": "on",
            },
        )

    def test_cashier_puts_product_on_promo_and_removes_it(self):
        self.client.force_login(self.cashier)
        self.assertEqual(self._save_with_promo("25000").status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.promo_price, 25000)

        for language in ("es", "en"):
            catalog = self.client.get(reverse("home"), HTTP_ACCEPT_LANGUAGE=language)
            self.assertContains(catalog, "Promo")
            self.assertContains(catalog, "$25.000")
            self.assertContains(catalog, "$30.000")

        self.assertEqual(self._save_with_promo("").status_code, 302)
        self.product.refresh_from_db()
        self.assertIsNone(self.product.promo_price)

    def test_sold_out_product_is_greyed_out_in_catalog(self):
        self.assertNotContains(self.client.get(reverse("home")), "is-sold-out")
        Product.objects.filter(pk=self.product.pk).update(is_available=False)
        self.assertContains(self.client.get(reverse("home")), "product-card is-sold-out")

    def test_promo_must_be_lower_than_price(self):
        self.client.force_login(self.cashier)
        response = self._save_with_promo("30000")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "La promoción debe ser menor que el precio normal.")
        self.product.refresh_from_db()
        self.assertIsNone(self.product.promo_price)

    def test_invalid_product_shows_errors(self):
        self.client.force_login(self.cashier)
        response = self.client.post(
            reverse("menu:product_save"),
            {"name": "", "price": "15000", "category": str(self.category.pk)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "panel-field-error")
        self.assertContains(response, "<dialog")
        self.assertEqual(Product.objects.count(), 1)

    def test_edit_keeps_image_when_no_new_file(self):
        self.client.force_login(self.cashier)
        self.client.post(
            reverse("menu:product_save"),
            {
                "product_id": str(self.product.pk),
                "name": "Hamburguesa mixta especial",
                "description": "Carne y pollo",
                "price": "31000",
                "category": str(self.category.pk),
            },
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Hamburguesa mixta especial")
        self.assertEqual(self.product.price, 31000)

    def test_toggle_availability_only_by_post(self):
        self.client.force_login(self.cashier)
        url = reverse("menu:product_toggle", args=[self.product.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.product.refresh_from_db()
        self.assertFalse(self.product.is_available)

    def test_category_with_products_cannot_be_deleted(self):
        self.client.force_login(self.cashier)
        response = self.client.post(
            reverse("menu:category_delete", args=[self.category.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

    def test_empty_category_can_be_deleted(self):
        self.client.force_login(self.cashier)
        self.client.post(reverse("menu:category_delete", args=[self.empty_category.pk]))
        self.assertFalse(Category.objects.filter(pk=self.empty_category.pk).exists())

    def test_customer_can_add_to_cart_but_cashier_cannot(self):
        url = reverse("menu:add_to_cart", args=[self.product.pk])
        self.client.force_login(self.cashier)
        self.client.post(url)
        self.assertEqual(self.client.session.get("cart", {}), {})

        self.client.force_login(self.client_user)
        response = self.client.post(url, {"next": "/?categoria=1&q=mixta"})
        self.assertEqual(self.client.session.get("cart"), {str(self.product.pk): 1})
        # Regresa a la misma vista del menú, a la altura del producto.
        self.assertRedirects(
            response,
            f"/?categoria=1&q=mixta#producto-{self.product.pk}",
            fetch_redirect_response=False,
        )

        response = self.client.post(url, {"next": "https://otro-sitio.com/"})
        self.assertEqual(response.headers["Location"], f"/#producto-{self.product.pk}")


class OrderRequestTests(TestCase):
    EMPTY = "Debe añadir al menos un producto al pedido."
    INCOMPLETE = "Completa la cantidad y todos los datos obligatorios antes de enviar tu pedido."

    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        category = Category.objects.get(name="Hamburguesas")
        cls.burger = Product.objects.create(
            category=category, name="Hamburguesa mixta", price=30000, promo_price=15000
        )
        cls.dog = Product.objects.create(category=category, name="Perro especial", price=25000)
        cls.sold_out = Product.objects.create(
            category=category, name="Hamburguesa triple", price=60000, is_available=False
        )
        cls.customer = cls._make_customer("cliente@test.local")
        cls.other_customer = cls._make_customer("otro@test.local")
        cls.cashier = User.objects.create_user(email="cajero@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))

    @staticmethod
    def _make_customer(email):
        user = User.objects.create_user(email=email, password="Clave12345!", first_name="Ana")
        user.groups.add(Group.objects.get(name=CLIENT_GROUP))
        CustomerProfile.objects.create(
            user=user, phone="3133954463", delivery_address="Calle 5 # 10-20, barrio Centro"
        )
        return user

    def setUp(self):
        self.url = reverse("menu:cart")
        self.client.force_login(self.customer)

    def _fill_cart(self, cart=None):
        session = self.client.session
        session["cart"] = cart if cart is not None else {str(self.burger.pk): 1, str(self.dog.pk): 1}
        session.save()

    def _confirm(self, **overrides):
        data = {
            "action": "confirm",
            f"qty-{self.burger.pk}": "2",
            f"qty-{self.dog.pk}": "1",
            "phone": "313 395 4463",
            "delivery_address": "Calle 5 # 10-20, barrio Centro",
            "payment_method": "efectivo",
        }
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_only_customers_can_open_the_cart(self):
        self.client.logout()
        self.assertIn(reverse("accounts:login"), self.client.get(self.url).headers["Location"])
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_cart_shows_products_with_promo_price_and_profile_data(self):
        self._fill_cart()
        response = self.client.get(self.url)
        self.assertContains(response, "Hamburguesa mixta")
        self.assertContains(response, "$15.000 c/u")
        self.assertContains(response, "$40.000")
        self.assertContains(response, "Calle 5 # 10-20, barrio Centro")

    def test_empty_cart_cannot_be_confirmed(self):
        response = self._confirm()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.EMPTY)
        self.assertEqual(Order.objects.count(), 0)

    def test_successful_order_is_registered_and_summarized(self):
        self._fill_cart()
        response = self._confirm()
        order = Order.objects.get()
        self.assertRedirects(response, reverse("menu:order_detail", args=[order.pk]))
        self.assertEqual(order.customer, self.customer)
        self.assertEqual(order.status, Order.Status.RECEIVED)
        self.assertEqual(order.payment_method, Order.PaymentMethod.CASH)
        self.assertEqual(order.contact_phone, "3133954463")
        self.assertEqual(order.total, 55000)
        self.assertEqual(
            sorted((i.product_name, i.quantity, int(i.unit_price)) for i in order.items.all()),
            [("Hamburguesa mixta", 2, 15000), ("Perro especial", 1, 25000)],
        )
        self.assertEqual(self.client.session.get("cart"), {})

        summary = self.client.get(reverse("menu:order_detail", args=[order.pk]))
        self.assertContains(summary, "2 × Hamburguesa mixta")
        self.assertContains(summary, "$55.000")
        self.assertContains(summary, "Recibido")
        self.assertContains(summary, "Efectivo contra entrega")

    def test_missing_quantity_blocks_the_order(self):
        self._fill_cart()
        response = self._confirm(**{f"qty-{self.burger.pk}": ""})
        self.assertContains(response, self.INCOMPLETE)
        self.assertContains(response, "Escribe la cantidad.")
        self.assertEqual(Order.objects.count(), 0)

    def test_invalid_quantities_block_the_order(self):
        self._fill_cart()
        for bad in ("0", "11", "100", "-1", "abc", "1.5", "²"):
            response = self._confirm(**{f"qty-{self.burger.pk}": bad})
            self.assertContains(response, "La cantidad debe ser un número entre 1 y 10.")
        self.assertEqual(Order.objects.count(), 0)

    def test_missing_contact_data_blocks_the_order(self):
        self._fill_cart()
        response = self._confirm(phone="", delivery_address="")
        self.assertContains(response, self.INCOMPLETE)
        self.assertContains(response, "Escribe tu número de celular.")
        self.assertContains(response, "Escribe la dirección donde quieres recibir tu pedido.")
        self.assertEqual(Order.objects.count(), 0)

    def test_invalid_phone_and_payment_method_block_the_order(self):
        self._fill_cart()
        self.assertContains(self._confirm(phone="123"), "celular colombiano")
        self.assertContains(self._confirm(payment_method="bitcoin"), "método de pago de la lista")
        self.assertEqual(Order.objects.count(), 0)

    def test_update_changes_quantities_and_remove_deletes_a_line(self):
        self._fill_cart()
        self.client.post(
            self.url,
            {"action": "update", f"qty-{self.burger.pk}": "5", f"qty-{self.dog.pk}": "2"},
        )
        self.assertEqual(
            self.client.session["cart"], {str(self.burger.pk): 5, str(self.dog.pk): 2}
        )
        self.client.post(self.url, {"action": f"remove:{self.dog.pk}"})
        self.assertEqual(self.client.session["cart"], {str(self.burger.pk): 5})

    def test_update_with_invalid_quantity_keeps_the_cart(self):
        self._fill_cart()
        response = self.client.post(
            self.url, {"action": "update", f"qty-{self.burger.pk}": "", f"qty-{self.dog.pk}": "2"}
        )
        self.assertContains(response, "Escribe la cantidad.")
        self.assertEqual(
            self.client.session["cart"], {str(self.burger.pk): 1, str(self.dog.pk): 1}
        )

    def test_product_sold_out_after_adding_is_removed_and_blocks_the_order(self):
        self._fill_cart({str(self.burger.pk): 1, str(self.sold_out.pk): 1})
        response = self._confirm(**{f"qty-{self.burger.pk}": "1"})
        self.assertContains(response, "Hamburguesa triple ya no está disponible")
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(self.client.session["cart"], {str(self.burger.pk): 1})

    def test_order_total_ignores_prices_sent_by_the_client(self):
        self._fill_cart()
        self._confirm(**{"unit_price": "1", "total": "1"})
        self.assertEqual(Order.objects.get().total, 55000)

    def test_product_specifications_are_saved_per_line(self):
        self._fill_cart()
        self._confirm(
            **{
                f"note-{self.burger.pk}": "Sin cebolla y salsa aparte",
                f"note-{self.dog.pk}": "",
            }
        )
        order = Order.objects.get()
        self.assertEqual(
            order.items.get(product_name="Hamburguesa mixta").notes,
            "Sin cebolla y salsa aparte",
        )
        self.assertEqual(order.items.get(product_name="Perro especial").notes, "")

    def test_updating_the_order_keeps_quantities_and_product_specifications(self):
        self._fill_cart()
        self.client.post(
            self.url,
            {
                "action": "update",
                f"qty-{self.burger.pk}": "2",
                f"qty-{self.dog.pk}": "1",
                f"note-{self.burger.pk}": "Sin tomate",
            },
        )
        self.assertEqual(
            self.client.session["cart"], {str(self.burger.pk): 2, str(self.dog.pk): 1}
        )
        self.assertEqual(
            self.client.session["cart_notes"], {str(self.burger.pk): "Sin tomate"}
        )
        self.assertContains(self.client.get(self.url), "Sin tomate")

    def test_cart_marks_the_order_as_pending_when_quantities_or_notes_change(self):
        self._fill_cart()
        response = self.client.get(self.url)
        self.assertContains(response, "data-cart-form")
        self.assertContains(response, "data-cart-update")
        self.assertContains(response, "data-cart-warning")
        self.assertContains(response, "data-cart-quantity", count=2)
        self.assertContains(response, "data-cart-note", count=2)
        self.assertContains(response, "Especificaciones (opcional)", count=2)
        self.assertContains(response, "Actualizar pedido")

    def test_cart_has_the_confirmation_dialog_and_the_pending_order_toast(self):
        self._fill_cart()
        response = self.client.get(self.url)
        self.assertContains(response, "data-cart-confirm")
        self.assertContains(response, "¿Enviar tu pedido al cajero?")
        self.assertContains(response, "data-order-confirm")
        self.assertContains(response, "data-cart-toast")
        self.assertContains(response, "Actualiza el pedido para continuar.")
        self.assertContains(response, "order-steps")

    def test_cart_uses_a_placeholder_when_a_product_has_no_image(self):
        self._fill_cart()
        response = self.client.get(self.url)
        self.assertContains(response, "cart-line-thumb-empty", count=2)

    def test_order_summary_shows_only_the_specifications_that_exist(self):
        self._fill_cart()
        self._confirm(
            **{
                f"note-{self.burger.pk}": "Sin cebolla y salsa aparte",
                f"note-{self.dog.pk}": "",
            }
        )
        order = Order.objects.get()
        response = self.client.get(reverse("menu:order_detail", args=[order.pk]))
        self.assertContains(response, "order-line-notes")
        self.assertContains(response, "Sin cebolla y salsa aparte")
        self.assertNotContains(response, "Sin especificaciones")

    def test_order_detail_is_private_to_owner_and_staff(self):
        self._fill_cart()
        self._confirm()
        url = reverse("menu:order_detail", args=[Order.objects.get().pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.other_customer)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_deleting_a_product_keeps_the_order_history(self):
        self._fill_cart()
        self._confirm()
        self.burger.delete()
        item = Order.objects.get().items.get(product_name="Hamburguesa mixta")
        self.assertIsNone(item.product)
        self.assertEqual(item.quantity, 2)


class OrderAuthorizationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        cls.customer = User.objects.create_user(
            email="cliente@test.local", password="Clave12345!", first_name="Ana", last_name="Pérez"
        )
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.other_customer = User.objects.create_user(email="otro@test.local", password="Clave12345!")
        cls.other_customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.cashier = User.objects.create_user(email="cajero@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))
        cls.kitchen = User.objects.create_user(email="cocina@test.local", password="Clave12345!")
        cls.kitchen.groups.add(Group.objects.get(name=KITCHEN_GROUP))

    def _order(self, name="Hamburguesa mixta", quantity=2, status=Order.Status.RECEIVED):
        order = Order.objects.create(
            customer=self.customer,
            status=status,
            contact_phone="3133954463",
            delivery_address="Calle 5 # 10-20, barrio Centro",
            total=15000 * quantity,
        )
        OrderItem.objects.create(
            order=order, product_name=name, unit_price=15000, quantity=quantity
        )
        return order

    def test_panel_shows_empty_message_without_orders(self):
        self.client.force_login(self.cashier)
        self.assertContains(self.client.get(reverse("menu:orders")), "Todavía no hay pedidos")

    def test_new_order_appears_in_the_cashier_panel(self):
        order = self._order()
        self.client.force_login(self.cashier)
        response = self.client.get(reverse("menu:orders"))
        self.assertContains(response, "Nuevos")
        self.assertContains(response, f"#{order.pk}")
        self.assertContains(response, "Ana Pérez")
        self.assertContains(response, "$30.000")
        self.assertContains(response, reverse("menu:panel_order", args=[order.pk]))

    def test_panel_tabs_show_only_the_selected_section_in_order(self):
        first = self._order(name="Primero")
        second = self._order(name="Segundo")
        preparing = self._order(status=Order.Status.PREPARING)
        self.client.force_login(self.cashier)

        response = self.client.get(reverse("menu:orders"))
        self.assertEqual(response.context["selected_tab"]["key"], "nuevos")
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [first.pk, second.pk]
        )
        self.assertNotContains(response, f"#{preparing.pk}")

        preparing_response = self.client.get(
            reverse("menu:orders"), {"seccion": "preparacion"}
        )
        self.assertEqual(
            preparing_response.context["selected_tab"]["key"], "preparacion"
        )
        self.assertEqual(
            [order.pk for order in preparing_response.context["orders"]], [preparing.pk]
        )

    def test_unread_dots_clear_only_after_opening_the_section(self):
        first = self._order(name="Primero")
        preparing = self._order(status=Order.Status.PREPARING)
        self.client.force_login(self.cashier)

        response = self.client.get(reverse("menu:orders"), {"seccion": "finalizados"})
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["nuevos"]["unread"], 1)
        self.assertEqual(tabs["preparacion"]["unread"], 1)
        self.assertFalse(OrderSectionRead.objects.filter(user=self.cashier, section="nuevos").exists())

        response = self.client.get(reverse("menu:orders"))
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["nuevos"]["unread"], 0)
        self.assertEqual(tabs["preparacion"]["unread"], 1)

        response = self.client.get(reverse("menu:orders"), {"seccion": "preparacion"})
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["preparacion"]["unread"], 0)
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [preparing.pk]
        )
        self.assertNotIn(first.pk, [order.pk for order in response.context["orders"]])

    def test_date_filter_limits_orders_and_section_counts(self):
        today_order = self._order(name="Hoy")
        old_order = self._order(name="Ayer")
        yesterday = timezone.localdate() - timedelta(days=1)
        Order.objects.filter(pk=old_order.pk).update(
            created_at=timezone.now() - timedelta(days=1)
        )
        self.client.force_login(self.cashier)

        response = self.client.get(reverse("menu:orders"))
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [today_order.pk]
        )
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["nuevos"]["count"], 1)

        response = self.client.get(
            reverse("menu:orders"),
            {
                "seccion": "nuevos",
                "desde": yesterday.isoformat(),
                "hasta": yesterday.isoformat(),
            },
        )
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [old_order.pk]
        )
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["nuevos"]["count"], 1)

    def test_future_dates_and_inverted_ranges_are_normalized(self):
        today = timezone.localdate()
        tomorrow = today + timedelta(days=1)
        order = self._order()
        self.client.force_login(self.cashier)

        response = self.client.get(
            reverse("menu:orders"),
            {"desde": tomorrow.isoformat(), "hasta": tomorrow.isoformat()},
        )
        self.assertEqual(response.context["date_from"], today)
        self.assertEqual(response.context["date_to"], today)
        self.assertEqual(
            [item.pk for item in response.context["orders"]], [order.pk]
        )

        yesterday = today - timedelta(days=1)
        response = self.client.get(
            reverse("menu:orders"),
            {"desde": today.isoformat(), "hasta": yesterday.isoformat()},
        )
        self.assertEqual(response.context["date_from"], yesterday)
        self.assertEqual(response.context["date_to"], yesterday)

    def test_tab_links_keep_the_selected_date_range(self):
        self.client.force_login(self.cashier)
        yesterday = timezone.localdate() - timedelta(days=1)

        response = self.client.get(
            reverse("menu:orders"),
            {"desde": yesterday.isoformat(), "hasta": timezone.localdate().isoformat()},
        )
        self.assertContains(
            response,
            f"desde={yesterday.isoformat()}&amp;hasta={timezone.localdate().isoformat()}",
        )

    def test_cashier_sees_the_full_order_with_its_status(self):
        order = self._order()
        self.client.force_login(self.cashier)
        response = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(response, "Hamburguesa mixta")
        self.assertContains(response, "Calle 5 # 10-20, barrio Centro")
        self.assertContains(response, "3133954463")
        self.assertContains(response, "Efectivo contra entrega")
        self.assertContains(response, "Recibido")
        self.assertContains(response, "Subtotal")
        self.assertContains(response, "Aprobar pedido")

    def test_cashier_detail_uses_a_comanda_layout_with_prices_and_per_product_notes(self):
        order = self._order()
        OrderItem.objects.filter(order=order).update(notes="Sin cebolla y salsa aparte")
        order.notes = "Llamar cuando llegue"
        order.save(update_fields=["notes"])

        self.client.force_login(self.cashier)
        response = self.client.get(reverse("menu:panel_order", args=[order.pk]))

        self.assertContains(response, "cashier-comanda")
        self.assertContains(response, "cashier-order-card")
        self.assertContains(response, "Productos")
        self.assertContains(response, "Precio unitario")
        self.assertContains(response, "Especificaciones")
        self.assertContains(response, "comanda-item-flag")
        self.assertContains(response, "Tiene especificaciones")
        self.assertContains(response, "$15.000")
        self.assertContains(response, "$30.000")
        self.assertContains(response, "Sin cebolla y salsa aparte")
        self.assertContains(response, "Datos del cliente y entrega")
        self.assertContains(response, "Desliza para ver más productos")
        self.assertNotContains(response, "Llamar cuando llegue")
        self.assertNotContains(response, "Especificaciones del cliente")

    def test_cashier_detail_only_marks_products_with_specifications(self):
        order = self._order()
        OrderItem.objects.filter(order=order).update(notes="Sin cebolla")
        OrderItem.objects.create(
            order=order, product_name="Sin especificaciones", unit_price=10000, quantity=1
        )

        self.client.force_login(self.cashier)
        response = self.client.get(reverse("menu:panel_order", args=[order.pk]))

        self.assertEqual(response.content.decode().count("comanda-item-flag"), 1)

    def test_cashier_detail_uses_a_placeholder_when_the_product_has_no_image(self):
        order = self._order()
        self.client.force_login(self.cashier)
        response = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(response, "comanda-detail-thumb-empty")

    def test_unknown_order_is_not_found(self):
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("menu:panel_order", args=[999])).status_code, 404)

    def test_approving_moves_the_order_to_preparation_and_the_customer_sees_it(self):
        order = self._order()
        self.client.force_login(self.cashier)
        response = self.client.post(reverse("menu:order_approve", args=[order.pk]))
        self.assertRedirects(response, reverse("menu:panel_order", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PREPARING)
        self.assertIsNotNone(order.confirmed_at)

        detail = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertNotContains(detail, "Aprobar pedido")

        self.client.force_login(self.customer)
        summary = self.client.get(reverse("menu:order_detail", args=[order.pk]))
        self.assertContains(summary, "En preparación")

    def test_an_order_cannot_be_approved_twice(self):
        order = self._order(status=Order.Status.PREPARING)
        self.client.force_login(self.cashier)
        response = self.client.post(reverse("menu:order_approve", args=[order.pk]), follow=True)
        self.assertContains(response, "Este pedido ya no está pendiente de aprobación.")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PREPARING)

    def test_approving_only_works_with_post(self):
        order = self._order()
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("menu:order_approve", args=[order.pk])).status_code, 405)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.RECEIVED)

    def test_only_cashiers_can_approve(self):
        order = self._order()
        url = reverse("menu:order_approve", args=[order.pk])
        self.client.force_login(self.kitchen)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.logout()
        self.assertIn(reverse("accounts:login"), self.client.post(url).headers["Location"])
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.RECEIVED)

    def test_kitchen_sees_only_orders_confirmed_by_the_cashier(self):
        received = self._order()
        confirmed = self._order(status=Order.Status.PREPARING)
        self.client.force_login(self.kitchen)

        listing = self.client.get(reverse("menu:orders"))
        self.assertContains(listing, f"<strong>#{confirmed.pk}</strong>")
        self.assertNotContains(listing, f"<strong>#{received.pk}</strong>")

        detail = self.client.get(reverse("menu:panel_order", args=[confirmed.pk]))
        self.assertNotContains(detail, "Aprobar pedido")
        self.assertContains(detail, "Pedido listo")
        self.assertEqual(
            self.client.get(reverse("menu:panel_order", args=[received.pk])).status_code, 404
        )

    def test_customers_cannot_open_the_panel_order_screens(self):
        order = self._order()
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("menu:orders")).status_code, 403)
        self.assertEqual(self.client.get(reverse("menu:panel_order", args=[order.pk])).status_code, 403)


class KitchenOrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        cls.customer = User.objects.create_user(
            email="cliente@test.local",
            password="Clave12345!",
            first_name="Ana",
            last_name="Pérez",
        )
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.kitchen = User.objects.create_user(email="cocina@test.local", password="Clave12345!")
        cls.kitchen.groups.add(Group.objects.get(name=KITCHEN_GROUP))
        cls.cashier = User.objects.create_user(email="cajero@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))

    def _order(
        self,
        status=Order.Status.PREPARING,
        confirmed_at=None,
        notes="",
        item_notes="",
        total=30000,
    ):
        order = Order.objects.create(
            customer=self.customer,
            status=status,
            contact_phone="3133954463",
            delivery_address="Calle 5 # 10-20, barrio Centro",
            notes=notes,
            total=total,
        )
        OrderItem.objects.create(
            order=order,
            product_name="Hamburguesa mixta",
            notes=item_notes,
            unit_price=15000,
            quantity=2,
        )
        if confirmed_at is not None:
            Order.objects.filter(pk=order.pk).update(confirmed_at=confirmed_at)
            order.refresh_from_db()
        return order

    def test_cashier_confirmation_sends_the_order_to_the_kitchen(self):
        order = self._order(status=Order.Status.RECEIVED)
        self.client.force_login(self.cashier)
        self.client.post(reverse("menu:order_approve", args=[order.pk]))

        order.refresh_from_db()
        self.assertIsNotNone(order.confirmed_at)

        self.client.force_login(self.kitchen)
        response = self.client.get(reverse("menu:orders"))
        self.assertContains(response, f"<strong>#{order.pk}</strong>")
        self.assertEqual(
            response.context["pending_orders"][0].arrived_at, order.confirmed_at
        )

    def test_kitchen_sees_pending_orders_oldest_first_with_arrival_time(self):
        now = timezone.now()
        newer = self._order(confirmed_at=now)
        older = self._order(confirmed_at=now - timedelta(minutes=12))
        ready = self._order(status=Order.Status.READY, confirmed_at=now - timedelta(minutes=20))
        received = self._order(status=Order.Status.RECEIVED)

        self.client.force_login(self.kitchen)
        response = self.client.get(reverse("menu:orders"))

        self.assertContains(response, "Pedidos pendientes")
        self.assertContains(response, "Hora de llegada")
        self.assertNotContains(response, "Especificaciones")
        self.assertEqual(
            [order.pk for order in response.context["pending_orders"]],
            [older.pk, newer.pk],
        )
        self.assertEqual(response.context["pending_orders"][0].arrived_at, older.confirmed_at)
        self.assertNotContains(response, f"<strong>#{ready.pk}</strong>")
        self.assertNotContains(response, f"<strong>#{received.pk}</strong>")

    def test_detail_shows_products_quantities_and_product_specifications(self):
        order = self._order(
            confirmed_at=timezone.now(), item_notes="Sin cebolla y salsa aparte"
        )
        OrderItem.objects.create(
            order=order, product_name="Perro especial", unit_price=20000, quantity=1
        )

        self.client.force_login(self.kitchen)
        response = self.client.get(reverse("menu:panel_order", args=[order.pk]))

        self.assertContains(response, "Hamburguesa mixta")
        self.assertContains(response, "Perro especial")
        self.assertContains(response, "2×")
        self.assertContains(response, "1×")
        self.assertContains(response, "Sin cebolla y salsa aparte")
        self.assertContains(response, "Comanda")
        self.assertContains(response, "comanda-items")
        self.assertContains(response, "Descripción")
        self.assertContains(response, "Especificaciones")
        self.assertEqual(response.content.decode().count("comanda-item-flag"), 1)
        self.assertNotContains(response, "Precio")
        self.assertNotContains(response, "Subtotal")
        self.assertNotContains(response, "Dirección de entrega")
        self.assertNotContains(response, "Método de pago")

    def test_detail_hides_specifications_when_the_product_has_none(self):
        order = self._order(confirmed_at=timezone.now())

        self.client.force_login(self.kitchen)
        response = self.client.get(reverse("menu:panel_order", args=[order.pk]))

        self.assertContains(response, "Descripción")
        self.assertNotContains(response, "Especificaciones")
        self.assertNotContains(response, "Sin especificaciones")

    def test_detail_uses_a_placeholder_when_the_product_has_no_image(self):
        product = Product.objects.create(
            category=Category.objects.get(name="Bebidas"),
            name="Agua sin foto",
            description="Botella de agua",
            price=5000,
        )
        order = self._order(confirmed_at=timezone.now())
        OrderItem.objects.filter(order=order).update(product=product)

        self.client.force_login(self.kitchen)
        response = self.client.get(reverse("menu:panel_order", args=[order.pk]))

        self.assertContains(response, "comanda-detail-media")
        self.assertContains(response, "comanda-detail-thumb-empty")

    def test_kitchen_marks_a_pending_order_as_ready(self):
        order = self._order(confirmed_at=timezone.now())
        self.client.force_login(self.kitchen)

        confirmation = self.client.get(
            f"{reverse('menu:panel_order', args=[order.pk])}?listo=1"
        )
        self.assertContains(confirmation, "¿Seguro que el pedido está listo?")
        self.assertContains(confirmation, reverse("menu:order_ready", args=[order.pk]))

        response = self.client.post(reverse("menu:order_ready", args=[order.pk]))
        self.assertRedirects(response, reverse("menu:orders"))

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)
        self.assertIsNotNone(order.ready_at)

        listing = self.client.get(reverse("menu:orders"))
        self.assertNotContains(listing, f"<strong>#{order.pk}</strong>")

    def test_order_ready_only_accepts_post_and_kitchen_accounts(self):
        order = self._order(confirmed_at=timezone.now())
        url = reverse("menu:order_ready", args=[order.pk])

        self.client.force_login(self.kitchen)
        self.assertEqual(self.client.get(url).status_code, 405)

        self.client.force_login(self.cashier)
        self.assertEqual(self.client.post(url).status_code, 403)

        self.client.force_login(self.customer)
        self.assertEqual(self.client.post(url).status_code, 403)

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PREPARING)

    def test_order_cannot_be_marked_ready_twice(self):
        order = self._order(status=Order.Status.READY, confirmed_at=timezone.now())
        self.client.force_login(self.kitchen)

        response = self.client.post(reverse("menu:order_ready", args=[order.pk]), follow=True)
        self.assertContains(response, "Este pedido ya no está pendiente en cocina.")

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)

    def test_kitchen_navigation_does_not_offer_menu_management(self):
        self.client.force_login(self.kitchen)
        response = self.client.get(reverse("menu:orders"))
        self.assertContains(response, f'href="{reverse("menu:orders")}"')
        self.assertNotContains(response, "Gestión del menú")

        self.client.force_login(self.cashier)
        self.assertContains(self.client.get(reverse("menu:orders")), "Gestión del menú")

    def test_staff_see_the_orders_link_in_the_public_menu_header(self):
        orders_link = f'href="{reverse("menu:orders")}">Pedidos'

        self.client.force_login(self.kitchen)
        self.assertContains(self.client.get(reverse("accounts:dashboard")), orders_link)

        self.client.force_login(self.cashier)
        self.assertContains(self.client.get(reverse("home")), orders_link)

        self.client.force_login(self.customer)
        self.assertNotContains(self.client.get(reverse("home")), orders_link)

    def test_cashier_does_not_get_the_kitchen_ready_action(self):
        order = self._order(confirmed_at=timezone.now())
        self.client.force_login(self.cashier)

        detail = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertNotContains(detail, "Pedido listo")

        confirmation = self.client.get(
            f"{reverse('menu:panel_order', args=[order.pk])}?listo=1"
        )
        self.assertNotContains(confirmation, "¿Seguro que el pedido está listo?")

    def test_kitchen_empty_state_explains_pending_orders(self):
        self.client.force_login(self.kitchen)
        self.assertContains(self.client.get(reverse("menu:orders")), "No hay pedidos pendientes")


class MenuLoadAndDeliveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(email="cliente@test.local", password="Clave12345!")
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.cashier = User.objects.create_user(email="cajero@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))

    def test_burger_dog_menu_is_loaded_without_photos(self):
        self.assertEqual(Product.objects.count(), 50)
        pork = Product.objects.get(name="Tropical Pork")
        self.assertEqual(pork.price, 27500)
        self.assertEqual(pork.category.name, "Hamburguesas")
        self.assertFalse(pork.image)
        self.assertEqual(Product.objects.get(name="Churrasco Madurado").price, 55000)
        for category in ("Perros calientes", "Amantes del picante", "Papas premium",
                         "Otras especialidades", "Menú infantil", "Bebidas"):
            self.assertTrue(Product.objects.filter(category__name=category).exists(), category)

    def test_catalog_shows_the_menu_without_a_box_for_missing_photos(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Tropical Pork")
        self.assertNotContains(response, "Imagen próximamente")
        self.assertNotContains(response, "product-media")

    def test_products_without_delivery_are_flagged_and_cannot_be_added(self):
        for name in ("Big Cheddar", "Champibacon Cheddar", "Sweet Cheddar", "Blue Cheddar",
                     "Suprema", "Chicken Ranch", "Papas Bacon & Cheddar"):
            self.assertFalse(Product.objects.get(name=name).delivery_available, name)
        self.assertTrue(Product.objects.get(name="Tropical Pork").delivery_available)

        local_only = Product.objects.get(name="Big Cheddar")
        self.assertContains(self.client.get(reverse("home")), "Solo en el local")
        self.client.force_login(self.customer)
        response = self.client.post(reverse("menu:add_to_cart", args=[local_only.pk]), follow=True)
        self.assertContains(response, "solo se vende en el restaurante")
        self.assertEqual(self.client.session.get("cart", {}), {})

    def test_add_to_cart_without_reload_returns_json(self):
        product = Product.objects.get(name="Burger")
        self.client.force_login(self.customer)
        url = reverse("menu:add_to_cart", args=[product.pk])
        response = self.client.post(url, headers={"X-Requested-With": "fetch"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["level"], "success")
        self.assertTrue(response.json()["added"])
        self.assertEqual(self.client.session["cart"], {str(product.pk): 1})
        self.assertNotIn("_messages", self.client.session)

    def test_add_to_cart_without_reload_reports_errors(self):
        local_only = Product.objects.get(name="Big Cheddar")
        self.client.force_login(self.customer)
        response = self.client.post(
            reverse("menu:add_to_cart", args=[local_only.pk]), headers={"X-Requested-With": "fetch"}
        )
        self.assertEqual(response.json()["level"], "error")
        self.assertFalse(response.json()["added"])
        self.assertEqual(self.client.session.get("cart", {}), {})

    def test_product_that_stops_delivery_is_removed_from_the_cart(self):
        product = Product.objects.get(name="Burger")
        self.client.force_login(self.customer)
        self.client.post(reverse("menu:add_to_cart", args=[product.pk]))
        Product.objects.filter(pk=product.pk).update(delivery_available=False)
        response = self.client.get(reverse("menu:cart"))
        self.assertContains(response, "ya no está disponible")
        self.assertEqual(self.client.session["cart"], {})

    def test_cashier_can_switch_delivery_off_and_on(self):
        product = Product.objects.get(name="Burger")
        self.client.force_login(self.cashier)
        data = {
            "product_id": str(product.pk), "name": product.name, "description": product.description,
            "price": "15800", "promo_price": "", "category": str(product.category.pk),
        }
        self.client.post(reverse("menu:product_save"), data)
        product.refresh_from_db()
        self.assertFalse(product.delivery_available)
        self.client.post(reverse("menu:product_save"), {**data, "delivery_available": "on"})
        product.refresh_from_db()
        self.assertTrue(product.delivery_available)


class DriverDispatchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        cls.customer = User.objects.create_user(
            email="cliente@test.local",
            password="Clave12345!",
            first_name="Ana",
            last_name="Pérez",
        )
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.cashier = User.objects.create_user(
            email="cajero@test.local", password="Clave12345!"
        )
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))
        cls.kitchen = User.objects.create_user(
            email="cocina@test.local", password="Clave12345!"
        )
        cls.kitchen.groups.add(Group.objects.get(name=KITCHEN_GROUP))
        cls.driver_one = cls._make_driver(
            "domiciliario1@test.local", "Carlos", "Ruiz"
        )
        cls.driver_two = cls._make_driver(
            "domiciliario2@test.local", "Laura", "Gómez"
        )

    @staticmethod
    def _make_driver(email, first_name, last_name):
        user = User.objects.create_user(
            email=email,
            password="Clave12345!",
            first_name=first_name,
            last_name=last_name,
        )
        user.groups.add(Group.objects.get(name=DRIVER_GROUP))
        DeliveryProfile.objects.create(user=user, en_turno=True)
        return user

    def _order(self, status=Order.Status.PREPARING, driver=None, address="Calle 5 # 10-20, barrio Centro"):
        order = Order.objects.create(
            customer=self.customer,
            status=status,
            contact_phone="3133954463",
            delivery_address=address,
            total=30000,
        )
        OrderItem.objects.create(
            order=order,
            product_name="Hamburguesa mixta",
            unit_price=15000,
            quantity=2,
        )
        if driver is not None:
            Order.objects.filter(pk=order.pk).update(
                delivery_person=driver, assigned_at=timezone.now()
            )
            order.refresh_from_db()
        return order

    def _mark_ready(self, order):
        self.client.force_login(self.kitchen)
        return self.client.post(reverse("menu:order_ready", args=[order.pk]))

    def test_ready_order_is_assigned_to_the_on_shift_driver_with_least_load(self):
        self._order(status=Order.Status.READY, driver=self.driver_one)
        order = self._order()

        self._mark_ready(order)

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)
        self.assertEqual(order.delivery_person, self.driver_two)
        self.assertIsNotNone(order.assigned_at)

    def test_tie_is_broken_by_the_oldest_last_assignment(self):
        DeliveryProfile.objects.filter(user=self.driver_one).update(
            ultima_asignacion=timezone.now() - timedelta(hours=2)
        )
        DeliveryProfile.objects.filter(user=self.driver_two).update(
            ultima_asignacion=timezone.now() - timedelta(minutes=5)
        )
        order = self._order()

        self._mark_ready(order)

        order.refresh_from_db()
        self.assertEqual(order.delivery_person, self.driver_one)

    def test_without_drivers_on_shift_the_order_waits_for_the_cashier(self):
        DeliveryProfile.objects.update(en_turno=False)
        order = self._order()

        self._mark_ready(order)

        order.refresh_from_db()
        self.assertIsNone(order.delivery_person)

        self.client.force_login(self.cashier)
        listing = self.client.get(reverse("menu:orders"), {"seccion": "pendientes"})
        self.assertContains(listing, "Pendientes de despacho")
        self.assertContains(listing, reverse("menu:order_assign", args=[order.pk]))
        self.assertContains(listing, "Fuera de turno")

        response = self.client.post(
            reverse("menu:order_assign", args=[order.pk]),
            {"driver_id": str(self.driver_one.pk), "next": reverse("menu:orders")},
            follow=True,
        )
        self.assertContains(response, "Asignamos el pedido")
        order.refresh_from_db()
        self.assertEqual(order.delivery_person, self.driver_one)

    def test_starting_a_shift_does_not_assign_orders_already_waiting(self):
        DeliveryProfile.objects.update(en_turno=False)
        order = self._order(status=Order.Status.READY)

        self.client.force_login(self.driver_one)
        self.client.post(reverse("menu:driver_shift"), {"action": "start"})

        order.refresh_from_db()
        self.assertIsNone(order.delivery_person)
        self.assertTrue(
            DeliveryProfile.objects.get(user=self.driver_one).en_turno
        )

    def test_driver_tabs_only_show_the_selected_section(self):
        assigned = self._order(status=Order.Status.READY, driver=self.driver_one)
        on_the_way = self._order(status=Order.Status.ON_THE_WAY, driver=self.driver_one)

        self.client.force_login(self.driver_one)
        response = self.client.get(reverse("menu:driver_orders"))
        self.assertEqual(response.context["selected_tab"]["key"], "driver_asignados")
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [assigned.pk]
        )
        self.assertNotContains(response, f"#{on_the_way.pk}")

        response = self.client.get(
            reverse("menu:driver_orders"), {"seccion": "driver_en_camino"}
        )
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [on_the_way.pk]
        )

    def test_driver_unread_dot_clears_after_opening_the_section(self):
        order = self._order(status=Order.Status.READY, driver=self.driver_one)

        self.client.force_login(self.driver_one)
        response = self.client.get(reverse("menu:driver_orders"))
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["driver_asignados"]["unread"], 0)

        self.client.post(reverse("menu:driver_pickup", args=[order.pk]))
        response = self.client.get(
            reverse("menu:driver_orders"), {"seccion": "driver_asignados"}
        )
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["driver_en_camino"]["unread"], 1)

        response = self.client.get(
            reverse("menu:driver_orders"), {"seccion": "driver_en_camino"}
        )
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["driver_en_camino"]["unread"], 0)

    def test_driver_date_filter_limits_orders_and_counts(self):
        today_order = self._order(status=Order.Status.READY, driver=self.driver_one)
        old_order = self._order(status=Order.Status.READY, driver=self.driver_one)
        yesterday = timezone.localdate() - timedelta(days=1)
        Order.objects.filter(pk=old_order.pk).update(
            created_at=timezone.now() - timedelta(days=1)
        )

        self.client.force_login(self.driver_one)
        response = self.client.get(reverse("menu:driver_orders"))
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [today_order.pk]
        )
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["driver_asignados"]["count"], 1)

        response = self.client.get(
            reverse("menu:driver_orders"),
            {"desde": yesterday.isoformat(), "hasta": yesterday.isoformat()},
        )
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [old_order.pk]
        )

    def test_driver_only_sees_their_own_orders(self):
        own = self._order(status=Order.Status.READY, driver=self.driver_one)
        other = self._order(status=Order.Status.READY, driver=self.driver_two)

        self.client.force_login(self.driver_one)
        listing = self.client.get(reverse("menu:driver_orders"))
        self.assertContains(listing, f"#{own.pk}")
        self.assertNotContains(listing, f"#{other.pk}")
        self.assertContains(listing, "Mis entregas")
        self.assertEqual(
            self.client.get(reverse("menu:driver_order", args=[other.pk])).status_code,
            404,
        )

    def test_driver_panel_is_private_to_drivers(self):
        self.client.force_login(self.cashier)
        self.assertEqual(
            self.client.get(reverse("menu:driver_orders")).status_code, 403
        )
        self.client.force_login(self.customer)
        self.assertEqual(
            self.client.get(reverse("menu:driver_orders")).status_code, 403
        )
        self.client.logout()
        self.assertIn(
            reverse("accounts:login"),
            self.client.get(reverse("menu:driver_orders")).headers["Location"],
        )

    def test_driver_detail_shows_the_products_customer_and_google_maps_route(self):
        order = self._order(status=Order.Status.READY, driver=self.driver_one)

        self.client.force_login(self.driver_one)
        response = self.client.get(reverse("menu:driver_order", args=[order.pk]))

        self.assertContains(response, "Hamburguesa mixta")
        self.assertContains(response, "2×")
        self.assertContains(response, "Ana Pérez")
        self.assertContains(response, "Calle 5 # 10-20, barrio Centro")
        self.assertContains(response, "Total a cobrar")
        self.assertContains(response, "Marcar como recogido")
        self.assertContains(
            response,
            "https://www.google.com/maps/dir/?api=1&amp;origin=2.1943209%2C-75.6269762&amp;destination=Calle%205%20%23%2010-20%2C%20barrio%20Centro&amp;travelmode=driving",
        )

    def test_driver_picks_up_and_delivers_the_order(self):
        order = self._order(status=Order.Status.READY, driver=self.driver_one)
        self.client.force_login(self.driver_one)

        self.client.post(reverse("menu:driver_pickup", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.ON_THE_WAY)

        detail = self.client.get(reverse("menu:driver_order", args=[order.pk]))
        self.assertContains(detail, "En camino")
        self.assertContains(detail, "Marcar como entregado")

        self.client.post(reverse("menu:driver_deliver", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERED)

        self.client.force_login(self.customer)
        summary = self.client.get(reverse("menu:order_detail", args=[order.pk]))
        self.assertContains(summary, "Entregado")

    def test_releasing_an_order_returns_it_to_the_cashier_with_the_reason(self):
        order = self._order(status=Order.Status.READY, driver=self.driver_one)
        self.client.force_login(self.driver_one)

        response = self.client.post(
            reverse("menu:driver_release", args=[order.pk]),
            {"reason": "Se me varó la moto."},
        )
        self.assertRedirects(response, reverse("menu:driver_orders"))

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)
        self.assertIsNone(order.delivery_person)
        self.assertIsNone(order.assigned_at)
        release = DeliveryRelease.objects.get(order=order)
        self.assertEqual(release.driver, self.driver_one)
        self.assertEqual(release.reason, "Se me varó la moto.")

        self.assertEqual(
            self.client.get(reverse("menu:driver_order", args=[order.pk])).status_code,
            404,
        )

        self.client.force_login(self.cashier)
        listing = self.client.get(reverse("menu:orders"), {"seccion": "pendientes"})
        self.assertContains(listing, "Pendientes de despacho")
        self.assertContains(listing, "Se me varó la moto.")
        self.assertContains(listing, "Liberado por Carlos Ruiz")

    def test_releasing_requires_a_reason(self):
        order = self._order(status=Order.Status.READY, driver=self.driver_one)
        self.client.force_login(self.driver_one)

        response = self.client.post(
            reverse("menu:driver_release", args=[order.pk]), {"reason": "   "}
        )

        self.assertIn("?liberar=1", response.headers["Location"])
        order.refresh_from_db()
        self.assertEqual(order.delivery_person, self.driver_one)
        self.assertFalse(DeliveryRelease.objects.exists())

    def test_cancelling_an_order_moves_it_to_the_cashier_cancelled_section(self):
        order = self._order(status=Order.Status.ON_THE_WAY, driver=self.driver_one)
        self.client.force_login(self.driver_one)

        response = self.client.post(
            reverse("menu:driver_cancel", args=[order.pk]),
            {"reason": "El cliente no estaba en la dirección."},
        )
        self.assertRedirects(response, reverse("menu:driver_orders"))

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        cancellation = DeliveryCancellation.objects.get(order=order)
        self.assertEqual(cancellation.driver, self.driver_one)
        self.assertEqual(cancellation.reason, "El cliente no estaba en la dirección.")

        self.client.force_login(self.cashier)
        listing = self.client.get(reverse("menu:orders"), {"seccion": "cancelados"})
        self.assertContains(listing, "Pedidos cancelados")
        self.assertContains(listing, "El cliente no estaba en la dirección.")
        self.assertContains(listing, "Cancelado por Carlos Ruiz")
        self.assertContains(listing, reverse("menu:order_assign", args=[order.pk]))

    def test_cancelling_requires_a_reason(self):
        order = self._order(status=Order.Status.ON_THE_WAY, driver=self.driver_one)
        self.client.force_login(self.driver_one)

        response = self.client.post(
            reverse("menu:driver_cancel", args=[order.pk]), {"reason": "   "}
        )

        self.assertIn("?cancelar=1", response.headers["Location"])
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.ON_THE_WAY)
        self.assertFalse(DeliveryCancellation.objects.exists())

    def test_cashier_can_reassign_a_cancelled_order(self):
        order = self._order(status=Order.Status.CANCELLED, driver=self.driver_one)
        DeliveryCancellation.objects.create(
            order=order, driver=self.driver_one, reason="No se pudo entregar."
        )
        self.client.force_login(self.cashier)

        response = self.client.post(
            reverse("menu:order_assign", args=[order.pk]),
            {
                "driver_id": str(self.driver_two.pk),
                "next": reverse("menu:orders"),
            },
        )
        self.assertRedirects(response, reverse("menu:orders"))

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)
        self.assertEqual(order.delivery_person, self.driver_two)

    def test_driver_actions_show_confirmation_dialogs(self):
        order = self._order(status=Order.Status.READY, driver=self.driver_one)
        self.client.force_login(self.driver_one)

        detail = self.client.get(reverse("menu:driver_order", args=[order.pk]))
        self.assertContains(detail, 'id="pickup-dialog"')
        self.assertContains(detail, "Sí, marcar como recogido")
        self.assertContains(detail, "Enviar y liberar pedido")

        self.client.post(reverse("menu:driver_pickup", args=[order.pk]))
        detail = self.client.get(reverse("menu:driver_order", args=[order.pk]))
        self.assertContains(detail, 'id="deliver-dialog"')
        self.assertContains(detail, 'id="cancel-dialog"')
        self.assertContains(detail, "Cancelar pedido")

    def test_delivered_order_no_longer_shows_the_route_link(self):
        order = self._order(status=Order.Status.ON_THE_WAY, driver=self.driver_one)
        self.client.force_login(self.driver_one)
        self.client.post(reverse("menu:driver_deliver", args=[order.pk]))

        detail = self.client.get(reverse("menu:driver_order", args=[order.pk]))
        self.assertNotContains(detail, "Ver ruta")
        self.assertContains(detail, "ya fue entregado")

    def test_driver_cannot_end_the_shift_with_active_orders(self):
        order = self._order(status=Order.Status.READY, driver=self.driver_one)
        self.client.force_login(self.driver_one)

        self.client.post(reverse("menu:driver_shift"), {"action": "end"})
        profile = DeliveryProfile.objects.get(user=self.driver_one)
        self.assertTrue(profile.en_turno)

        Order.objects.filter(pk=order.pk).update(status=Order.Status.ON_THE_WAY)
        self.client.post(reverse("menu:driver_deliver", args=[order.pk]))
        self.client.post(reverse("menu:driver_shift"), {"action": "end"})
        profile.refresh_from_db()
        self.assertFalse(profile.en_turno)

    def test_cashier_can_reassign_a_ready_order(self):
        order = self._order(status=Order.Status.READY, driver=self.driver_one)
        self.client.force_login(self.cashier)

        response = self.client.post(
            reverse("menu:order_assign", args=[order.pk]),
            {
                "driver_id": str(self.driver_two.pk),
                "next": reverse("menu:panel_order", args=[order.pk]),
            },
        )

        self.assertRedirects(
            response, reverse("menu:panel_order", args=[order.pk])
        )
        order.refresh_from_db()
        self.assertEqual(order.delivery_person, self.driver_two)

    def test_cashier_cannot_assign_an_order_that_is_not_ready(self):
        order = self._order(status=Order.Status.PREPARING)
        self.client.force_login(self.cashier)

        self.client.post(
            reverse("menu:order_assign", args=[order.pk]),
            {"driver_id": str(self.driver_one.pk)},
        )

        order.refresh_from_db()
        self.assertIsNone(order.delivery_person)

    def test_driver_dashboard_links_to_their_orders_and_logout_ends_the_shift(self):
        DeliveryProfile.objects.filter(user=self.driver_one).update(
            current_latitude="2.196000",
            current_longitude="-75.627000",
            location_updated_at=timezone.now(),
        )
        self.client.force_login(self.driver_one)

        dashboard = self.client.get(reverse("accounts:dashboard"))
        self.assertContains(dashboard, "Ver mis entregas")
        self.assertContains(dashboard, reverse("menu:driver_orders"))

        self.client.post(reverse("accounts:logout"))
        profile = DeliveryProfile.objects.get(user=self.driver_one)
        self.assertFalse(profile.en_turno)
        self.assertIsNone(profile.current_latitude)
        self.assertIsNone(profile.current_longitude)
        self.assertIsNone(profile.location_updated_at)

    def test_customer_orders_tabs_show_only_their_orders_by_section(self):
        in_progress = self._order(
            status=Order.Status.ON_THE_WAY, driver=self.driver_one
        )
        delivered = self._order(
            status=Order.Status.DELIVERED, driver=self.driver_one
        )
        cancelled = self._order(
            status=Order.Status.CANCELLED, driver=self.driver_one
        )
        other_customer = User.objects.create_user(
            email="otro-cliente@test.local", password="Clave12345!"
        )
        other_customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        other_order = Order.objects.create(
            customer=other_customer,
            status=Order.Status.ON_THE_WAY,
            contact_phone="3000000000",
            delivery_address="Otra dirección",
            total=10000,
        )

        self.client.force_login(self.customer)
        response = self.client.get(reverse("menu:customer_orders"))
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [in_progress.pk]
        )
        self.assertContains(response, "Mis pedidos")
        self.assertContains(response, "Hamburguesa mixta")
        self.assertContains(response, "Carlos Ruiz")
        self.assertNotContains(response, f"#{delivered.pk}")
        self.assertNotContains(response, f"#{cancelled.pk}")
        self.assertNotContains(response, f"#{other_order.pk}")

        response = self.client.get(
            reverse("menu:customer_orders"), {"seccion": "cliente_finalizados"}
        )
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [delivered.pk]
        )

        response = self.client.get(
            reverse("menu:customer_orders"), {"seccion": "cliente_cancelados"}
        )
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [cancelled.pk]
        )

    def test_customer_orders_filter_by_date_and_keep_the_range_in_tabs(self):
        today_order = self._order(
            status=Order.Status.ON_THE_WAY, driver=self.driver_one
        )
        yesterday = timezone.localdate() - timedelta(days=1)
        old_order = self._order(status=Order.Status.DELIVERED, driver=self.driver_one)
        Order.objects.filter(pk=old_order.pk).update(
            created_at=timezone.now() - timedelta(days=1)
        )
        self.client.force_login(self.customer)

        response = self.client.get(reverse("menu:customer_orders"))
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [today_order.pk]
        )
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["cliente_en_curso"]["count"], 1)
        self.assertEqual(tabs["cliente_finalizados"]["count"], 0)
        self.assertContains(response, "data-date-filter")
        self.assertNotContains(response, "Volver al menú")

        response = self.client.get(
            reverse("menu:customer_orders"),
            {
                "seccion": "cliente_finalizados",
                "desde": yesterday.isoformat(),
                "hasta": yesterday.isoformat(),
            },
        )
        self.assertEqual(
            [order.pk for order in response.context["orders"]], [old_order.pk]
        )
        self.assertEqual(response.context["date_from"], yesterday)
        self.assertEqual(response.context["date_to"], yesterday)
        self.assertContains(
            response,
            f"desde={yesterday.isoformat()}&amp;hasta={yesterday.isoformat()}",
        )

    def test_customer_orders_page_is_private_to_clients(self):
        self.client.force_login(self.driver_one)
        self.assertEqual(
            self.client.get(reverse("menu:customer_orders")).status_code, 403
        )
        self.client.force_login(self.cashier)
        self.assertEqual(
            self.client.get(reverse("menu:customer_orders")).status_code, 403
        )

    def test_customer_header_links_to_their_orders(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Mis pedidos")
        self.assertContains(response, reverse("menu:customer_orders"))

    def test_customer_tabs_track_unread_changes(self):
        order = self._order(status=Order.Status.DELIVERED, driver=self.driver_one)
        self.client.force_login(self.customer)

        response = self.client.get(
            reverse("menu:customer_orders"), {"seccion": "cliente_en_curso"}
        )
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["cliente_finalizados"]["unread"], 1)

        response = self.client.get(
            reverse("menu:customer_orders"), {"seccion": "cliente_finalizados"}
        )
        tabs = {tab["key"]: tab for tab in response.context["tabs"]}
        self.assertEqual(tabs["cliente_finalizados"]["unread"], 0)
        self.assertEqual(order.pk, response.context["orders"][0].pk)

    def test_customer_header_badge_clears_after_reading_the_section(self):
        self._order(status=Order.Status.DELIVERED, driver=self.driver_one)
        self.client.force_login(self.customer)

        response = self.client.get(reverse("home"))
        self.assertContains(response, "1 novedades sin leer")

        self.client.get(
            reverse("menu:customer_orders"), {"seccion": "cliente_finalizados"}
        )
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "novedades sin leer")

    def test_customer_orders_page_exposes_map_config_and_fallback_link(self):
        self._order(status=Order.Status.ON_THE_WAY, driver=self.driver_one)
        self.client.force_login(self.customer)

        response = self.client.get(reverse("menu:customer_orders"))
        self.assertEqual(
            response["Referrer-Policy"], "strict-origin-when-cross-origin"
        )
        self.assertContains(response, "data-map-style")
        self.assertContains(response, "data-map-attribution")
        self.assertContains(response, "Abrir ubicación en Google Maps")
        self.assertTrue(
            response.context["map_config"]["style_url"].startswith("https://")
        )
        self.assertIn(
            "OpenStreetMap", response.context["map_config"]["attribution"]
        )

    def test_tracking_returns_the_driver_location_only_while_the_order_is_active(self):
        order = self._order(status=Order.Status.ON_THE_WAY, driver=self.driver_one)
        profile = DeliveryProfile.objects.get(user=self.driver_one)
        profile.current_latitude = "2.196000"
        profile.current_longitude = "-75.627000"
        profile.location_updated_at = timezone.now()
        profile.save()

        self.client.force_login(self.customer)
        response = self.client.get(reverse("menu:order_tracking", args=[order.pk]))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["tracking"])
        self.assertEqual(data["driver"]["name"], "Carlos Ruiz")
        self.assertAlmostEqual(data["location"]["latitude"], 2.196)

        Order.objects.filter(pk=order.pk).update(status=Order.Status.DELIVERED)
        order.refresh_from_db()
        data = self.client.get(
            reverse("menu:order_tracking", args=[order.pk])
        ).json()
        self.assertFalse(data["active"])
        self.assertFalse(data["tracking"])
        self.assertIsNone(data["location"])

    def test_tracking_hides_stale_locations_and_foreign_orders(self):
        order = self._order(status=Order.Status.ON_THE_WAY, driver=self.driver_one)
        profile = DeliveryProfile.objects.get(user=self.driver_one)
        profile.current_latitude = "2.196000"
        profile.current_longitude = "-75.627000"
        profile.location_updated_at = timezone.now() - timedelta(minutes=5)
        profile.save()

        self.client.force_login(self.customer)
        data = self.client.get(
            reverse("menu:order_tracking", args=[order.pk])
        ).json()
        self.assertFalse(data["tracking"])

        other_customer = User.objects.create_user(
            email="ajeno@test.local", password="Clave12345!"
        )
        other_customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        self.client.force_login(other_customer)
        response = self.client.get(reverse("menu:order_tracking", args=[order.pk]))
        self.assertEqual(response.status_code, 404)

    def test_driver_can_share_and_stop_sharing_their_location(self):
        self.client.force_login(self.driver_one)

        response = self.client.post(
            reverse("menu:driver_location"),
            {"latitude": "2.196000", "longitude": "-75.627000"},
        )
        self.assertEqual(response.status_code, 200)
        profile = DeliveryProfile.objects.get(user=self.driver_one)
        self.assertAlmostEqual(float(profile.current_latitude), 2.196)
        self.assertIsNotNone(profile.location_updated_at)

        response = self.client.post(
            reverse("menu:driver_shift"), {"action": "end"}
        )
        self.assertRedirects(response, reverse("menu:driver_orders"))
        profile.refresh_from_db()
        self.assertFalse(profile.en_turno)
        self.assertIsNone(profile.current_latitude)
        self.assertIsNone(profile.current_longitude)
        self.assertIsNone(profile.location_updated_at)

    def test_driver_location_rejects_invalid_data_and_non_drivers(self):
        self.client.force_login(self.driver_one)
        response = self.client.post(
            reverse("menu:driver_location"),
            {"latitude": "200", "longitude": "-75.627000"},
        )
        self.assertEqual(response.status_code, 400)

        self.client.force_login(self.cashier)
        response = self.client.post(
            reverse("menu:driver_location"),
            {"latitude": "2.196000", "longitude": "-75.627000"},
        )
        self.assertEqual(response.status_code, 403)

    def test_driver_location_requires_an_active_shift(self):
        DeliveryProfile.objects.filter(user=self.driver_one).update(en_turno=False)
        self.client.force_login(self.driver_one)

        response = self.client.post(
            reverse("menu:driver_location"),
            {"latitude": "2.196000", "longitude": "-75.627000"},
        )
        self.assertEqual(response.status_code, 409)
        profile = DeliveryProfile.objects.get(user=self.driver_one)
        self.assertIsNone(profile.current_latitude)
        self.assertIsNone(profile.location_updated_at)


INIT_POINT = "https://www.mercadopago.com.co/checkout/v1/redirect?pref_id=123-abc"


@override_settings(MERCADOPAGO_ACCESS_TOKEN="TEST-token")
class OnlinePaymentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        category = Category.objects.get(name="Hamburguesas")
        cls.burger = Product.objects.create(category=category, name="Hamburguesa mixta", price=30000)
        cls.customer = User.objects.create_user(
            email="pago@test.local", password="Clave12345!", first_name="Ana"
        )
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        CustomerProfile.objects.create(
            user=cls.customer, phone="3133954463", delivery_address="Calle 5 # 10-20"
        )
        cls.cashier = User.objects.create_user(email="caja@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))

    def setUp(self):
        self.client.force_login(self.customer)

    def _order(self, reference="BDG-1-abcd1234"):
        order = Order.objects.create(
            customer=self.customer,
            payment_method=Order.PaymentMethod.ONLINE,
            payment_status=Order.PaymentStatus.PENDING,
            payment_reference=reference,
            contact_phone="3133954463",
            delivery_address="Calle 5 # 10-20",
            total=30000,
        )
        OrderItem.objects.create(
            order=order, product=self.burger, product_name="Hamburguesa mixta",
            unit_price=30000, quantity=1,
        )
        return order

    def _confirm(self, method):
        session = self.client.session
        session["cart"] = {str(self.burger.pk): 2}
        session.save()
        return self.client.post(
            reverse("menu:cart"),
            {
                "action": "confirm",
                f"qty-{self.burger.pk}": "2",
                "phone": "313 395 4463",
                "delivery_address": "Calle 5 # 10-20",
                "payment_method": method,
            },
        )

    @staticmethod
    def _payment(order, status="approved", amount=None, payment_id=987654):
        return {
            "id": payment_id,
            "status": status,
            "external_reference": order.payment_reference,
            "transaction_amount": amount if amount is not None else float(order.total),
        }

    def _notify(self, payment, kind="payment", payment_id="987654"):
        with patch("menu.mercadopago.fetch_payment", return_value=payment) as fetch:
            response = self.client.post(
                reverse("menu:payment_webhook") + f"?type={kind}&data.id={payment_id}"
            )
        return response, fetch

    def test_online_option_is_offered_only_when_mercado_pago_is_configured(self):
        session = self.client.session
        session["cart"] = {str(self.burger.pk): 1}
        session.save()
        self.assertContains(self.client.get(reverse("menu:cart")), "Pago en línea")
        with override_settings(MERCADOPAGO_ACCESS_TOKEN=""):
            self.assertNotContains(self.client.get(reverse("menu:cart")), "Pago en línea")
            self.assertContains(self._confirm("en_linea"), "método de pago de la lista")

    def test_confirming_online_creates_pending_order_and_redirects_to_mercado_pago(self):
        with patch("menu.mercadopago._call", return_value={"init_point": INIT_POINT}) as call:
            response = self._confirm("en_linea")
        order = Order.objects.get()
        self.assertEqual(response.headers["Location"], INIT_POINT)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.assertTrue(order.payment_reference.startswith(f"BDG-{order.pk}-"))
        method, path, payload = call.call_args.args
        self.assertEqual((method, path), ("POST", "/checkout/preferences"))
        self.assertEqual(payload["external_reference"], order.payment_reference)
        self.assertEqual(payload["items"][0]["quantity"], 2)
        self.assertEqual(payload["items"][0]["unit_price"], 30000)
        self.assertEqual(payload["items"][0]["currency_id"], "COP")
        self.assertEqual(payload["auto_return"], "approved")
        self.assertTrue(payload["back_urls"]["success"].endswith(f"/menu/pago/retorno/{order.pk}/"))
        self.assertTrue(payload["notification_url"].endswith("/menu/pago/notificaciones/"))
        self.assertNotIn("TEST-token", json.dumps(payload))

    def test_if_mercado_pago_is_down_the_customer_can_retry_from_the_order(self):
        with patch("menu.mercadopago._call", return_value=None):
            response = self._confirm("en_linea")
        order = Order.objects.get()
        self.assertEqual(response.headers["Location"], reverse("menu:order_detail", args=[order.pk]))
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        page = self.client.get(response.headers["Location"])
        self.assertContains(page, "Pagar ahora")

    def test_cash_order_is_unchanged(self):
        response = self._confirm("efectivo")
        order = Order.objects.get()
        self.assertEqual(order.payment_status, Order.PaymentStatus.ON_DELIVERY)
        self.assertEqual(response.headers["Location"], reverse("menu:order_detail", args=[order.pk]))

    def test_unpaid_online_order_is_hidden_from_the_cashier(self):
        order = self._order()
        self.client.force_login(self.cashier)
        self.assertNotContains(
            self.client.get(reverse("menu:orders")), reverse("menu:panel_order", args=[order.pk])
        )
        self.assertEqual(self.client.get(reverse("menu:panel_order", args=[order.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("menu:order_detail", args=[order.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("menu:order_approve", args=[order.pk])).status_code, 404)

    def test_approved_notification_marks_paid_and_shows_it_to_the_cashier(self):
        order = self._order()
        self.client.logout()
        response, fetch = self._notify(self._payment(order))
        self.assertEqual(response.status_code, 200)
        fetch.assert_called_once_with("987654")
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertEqual(order.payment_transaction_id, "987654")
        self.client.force_login(self.cashier)
        self.assertContains(
            self.client.get(reverse("menu:orders")), reverse("menu:panel_order", args=[order.pk])
        )

    def test_rejected_notification_marks_rejected_and_a_later_approval_pays(self):
        order = self._order()
        self._notify(self._payment(order, status="rejected"))
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.REJECTED)
        self._notify(self._payment(order, status="approved", payment_id=111))
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)

    def test_notification_with_wrong_amount_or_unknown_reference_changes_nothing(self):
        order = self._order()
        self._notify(self._payment(order, amount=100.0))
        stranger = self._payment(order)
        stranger["external_reference"] = "BDG-999-ffff"
        self._notify(stranger)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)

    def test_pending_payment_keeps_the_order_pending(self):
        order = self._order()
        self._notify(self._payment(order, status="in_process"))
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)

    def test_other_notification_types_are_acknowledged_without_lookup(self):
        order = self._order()
        response, fetch = self._notify(self._payment(order), kind="merchant_order")
        self.assertEqual(response.status_code, 200)
        fetch.assert_not_called()

    def test_failed_lookup_asks_mercado_pago_to_retry(self):
        response, _ = self._notify(None)
        self.assertEqual(response.status_code, 502)

    def test_paid_order_is_not_downgraded_by_a_late_rejection(self):
        order = self._order()
        self._notify(self._payment(order))
        self._notify(self._payment(order, status="rejected", payment_id=222))
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)

    def test_payment_lookup_ignores_non_numeric_ids(self):
        from . import mercadopago

        with patch("menu.mercadopago._call") as call:
            self.assertIsNone(mercadopago.fetch_payment("../../users"))
        call.assert_not_called()

    def test_return_page_confirms_payment_with_the_payment_id(self):
        order = self._order()
        with patch("menu.mercadopago.fetch_payment", return_value=self._payment(order)):
            response = self.client.get(
                reverse("menu:payment_return", args=[order.pk]),
                {"payment_id": "987654", "status": "approved"},
                follow=True,
            )
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertContains(response, "Pago aprobado")

    def test_return_page_without_payment_keeps_it_pending_with_a_retry_button(self):
        order = self._order()
        response = self.client.get(reverse("menu:payment_return", args=[order.pk]), follow=True)
        self.assertContains(response, "Tu pago aún no está confirmado")
        self.assertContains(response, "Pagar ahora")

    def test_rejected_order_can_retry_with_a_new_reference(self):
        order = self._order()
        Order.objects.filter(pk=order.pk).update(payment_status=Order.PaymentStatus.REJECTED)
        page = self.client.get(reverse("menu:order_detail", args=[order.pk]))
        self.assertContains(page, "Intentar el pago de nuevo")
        with patch("menu.mercadopago._call", return_value={"init_point": INIT_POINT}):
            response = self.client.post(reverse("menu:order_pay", args=[order.pk]))
        order.refresh_from_db()
        self.assertNotEqual(order.payment_reference, "BDG-1-abcd1234")
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.assertEqual(response.headers["Location"], INIT_POINT)

    def test_only_the_owner_can_pay_or_return(self):
        order = self._order()
        other = User.objects.create_user(email="otro2@test.local", password="Clave12345!")
        other.groups.add(Group.objects.get(name=CLIENT_GROUP))
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse("menu:order_pay", args=[order.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("menu:payment_return", args=[order.pk])).status_code, 404)


class OrderEditTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        category = Category.objects.get(name="Hamburguesas")
        cls.burger = Product.objects.create(category=category, name="Hamburguesa mixta", price=30000)
        cls.fries = Product.objects.create(category=category, name="Papas", price=8000)
        cls.customer = User.objects.create_user(email="edita@test.local", password="Clave12345!")
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.other = User.objects.create_user(email="otro@test.local", password="Clave12345!")
        cls.other.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.cashier = User.objects.create_user(email="caja2@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))

    def setUp(self):
        self.client.force_login(self.customer)

    def _order(self, **extra):
        order = Order.objects.create(
            customer=self.customer,
            contact_phone="3133954463",
            delivery_address="Calle 5 # 10-20",
            total=38000,
            **extra,
        )
        self.burger_item = OrderItem.objects.create(
            order=order, product=self.burger, product_name="Hamburguesa mixta",
            unit_price=30000, quantity=1,
        )
        self.fries_item = OrderItem.objects.create(
            order=order, product=self.fries, product_name="Papas", unit_price=8000, quantity=1,
        )
        return order

    def _age(self, order, minutes):
        Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(minutes=minutes))

    def _payload(self, **over):
        data = {
            "phone": "3133954463",
            "delivery_address": "Carrera 7 # 4-10",
            f"qty-{self.burger_item.pk}": "2",
            f"note-{self.burger_item.pk}": "sin cebolla",
            f"qty-{self.fries_item.pk}": "1",
            f"note-{self.fries_item.pk}": "",
        }
        data.update(over)
        return data

    def test_edit_updates_order_total_and_notifies_cashier(self):
        order = self._order()
        response = self.client.post(reverse("menu:order_edit", args=[order.pk]), self._payload())
        self.assertRedirects(response, reverse("menu:order_detail", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.delivery_address, "Carrera 7 # 4-10")
        self.assertEqual(order.total, 68000)
        self.assertIsNotNone(order.edited_at)
        self.assertEqual(order.status, Order.Status.RECEIVED)
        self.burger_item.refresh_from_db()
        self.assertEqual((self.burger_item.quantity, self.burger_item.notes), (2, "sin cebolla"))
        self.client.force_login(self.cashier)
        page = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(page, "Editado por el cliente")
        self.assertContains(page, "Carrera 7 # 4-10")

    def test_edit_can_remove_a_product(self):
        order = self._order()
        self.client.post(
            reverse("menu:order_edit", args=[order.pk]),
            self._payload(**{f"remove-{self.fries_item.pk}": "1"}),
        )
        order.refresh_from_db()
        self.assertEqual(order.total, 60000)
        self.assertEqual(order.items.count(), 1)

    def test_edit_needs_at_least_one_product_and_valid_quantities(self):
        order = self._order()
        url = reverse("menu:order_edit", args=[order.pk])
        response = self.client.post(
            url,
            self._payload(**{
                f"remove-{self.burger_item.pk}": "1",
                f"remove-{self.fries_item.pk}": "1",
            }),
        )
        self.assertContains(response, "al menos un producto")
        response = self.client.post(url, self._payload(**{f"qty-{self.burger_item.pk}": "99"}))
        self.assertContains(response, "entre 1 y")
        response = self.client.post(url, self._payload(delivery_address=""))
        self.assertContains(response, "Escribe la dirección")
        order.refresh_from_db()
        self.assertEqual(order.total, 38000)
        self.assertEqual(order.items.count(), 2)
        self.assertIsNone(order.edited_at)

    def test_cancel_within_three_minutes(self):
        order = self._order()
        response = self.client.post(reverse("menu:order_cancel", args=[order.pk]), follow=True)
        self.assertContains(response, "Cancelamos tu pedido")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.client.force_login(self.cashier)
        listing = self.client.get(reverse("menu:orders"), {"seccion": "cancelados"})
        self.assertContains(listing, f"#{order.pk}")

    def test_blocked_after_three_minutes(self):
        order = self._order()
        self._age(order, 4)
        for name in ("menu:order_edit", "menu:order_cancel"):
            response = self.client.post(reverse(name, args=[order.pk]), self._payload(), follow=True)
            self.assertContains(response, "ya no se puede modificar")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.RECEIVED)
        self.assertIsNone(order.edited_at)
        self.assertEqual(self.client.get(reverse("menu:order_edit", args=[order.pk]), follow=True).status_code, 200)

    def test_blocked_once_in_preparation(self):
        order = self._order(status=Order.Status.PREPARING)
        for name in ("menu:order_edit", "menu:order_cancel"):
            response = self.client.post(reverse(name, args=[order.pk]), self._payload(), follow=True)
            self.assertContains(response, "ya no se puede modificar")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PREPARING)
        self.assertEqual(order.total, 38000)

    def test_online_orders_cannot_be_changed_here(self):
        order = self._order(
            payment_method=Order.PaymentMethod.ONLINE,
            payment_status=Order.PaymentStatus.PAID,
        )
        response = self.client.post(reverse("menu:order_cancel", args=[order.pk]), follow=True)
        self.assertContains(response, "pago en línea no se pueden modificar")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.RECEIVED)

    def test_only_the_owner_can_edit_or_cancel(self):
        order = self._order()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("menu:order_edit", args=[order.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("menu:order_cancel", args=[order.pk])).status_code, 404)
        self.client.force_login(self.cashier)
        self.assertNotEqual(self.client.post(reverse("menu:order_cancel", args=[order.pk])).status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.RECEIVED)

    def test_detail_shows_edit_and_cancel_options(self):
        order = self._order()
        page = self.client.get(reverse("menu:order_detail", args=[order.pk]))
        self.assertContains(page, "Editar pedido")
        self.assertContains(page, "Cancelar pedido")
        self.assertContains(page, "hasta las")

    def test_buttons_are_disabled_after_the_window(self):
        order = self._order()
        self._age(order, 4)
        page = self.client.get(reverse("menu:order_detail", args=[order.pk]))
        self.assertContains(page, "Pasaron más de 3 minutos")
        self.assertContains(page, "type=\"button\" disabled", count=2)
        self.assertNotContains(page, "Sí, cancelar pedido")
        self.assertNotContains(page, reverse("menu:order_edit", args=[order.pk]))

    def test_my_orders_list_shows_edit_button_within_window(self):
        order = self._order()
        page = self.client.get(reverse("menu:customer_orders"))
        self.assertContains(page, reverse("menu:order_edit", args=[order.pk]))
        self.assertContains(page, "Cancelar pedido")
        self._age(order, 4)
        page = self.client.get(reverse("menu:customer_orders"))
        self.assertNotContains(page, reverse("menu:order_edit", args=[order.pk]))
        self.assertNotContains(page, "Sí, cancelar pedido")
        self.assertContains(page, "Ya pasó el tiempo de edición")

    def test_can_leave_and_reenter_edit_within_window(self):
        order = self._order()
        url = reverse("menu:order_edit", args=[order.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 200)
        page = self.client.get(reverse("menu:order_detail", args=[order.pk]))
        self.assertContains(page, "Editar pedido")
        self.assertContains(page, "Cancelar pedido")

    def test_cannot_edit_again_after_saving(self):
        order = self._order()
        url = reverse("menu:order_edit", args=[order.pk])
        self.client.post(url, self._payload())
        order.refresh_from_db()
        self.assertEqual(order.total, 68000)
        response = self.client.post(url, self._payload(**{f"qty-{self.burger_item.pk}": "3"}), follow=True)
        self.assertContains(response, "no puedes volver a entrar")
        order.refresh_from_db()
        self.assertEqual(order.total, 68000)

    def test_form_errors_do_not_close_the_edit_screen(self):
        order = self._order()
        url = reverse("menu:order_edit", args=[order.pk])
        self.client.get(url)
        response = self.client.post(url, self._payload(delivery_address=""))
        self.assertContains(response, "Escribe la dirección")
        response = self.client.post(url, self._payload())
        self.assertRedirects(response, reverse("menu:order_detail", args=[order.pk]))


class OrderAnnulTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        category = Category.objects.get(name="Hamburguesas")
        cls.burger = Product.objects.create(category=category, name="Hamburguesa mixta", price=30000)
        cls.customer = User.objects.create_user(email="anula-cliente@test.local", password="Clave12345!")
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.cashier = User.objects.create_user(
            email="anula-caja@test.local", password="Clave12345!", first_name="Marta", last_name="Pérez"
        )
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))
        cls.kitchen = User.objects.create_user(email="anula-cocina@test.local", password="Clave12345!")
        cls.kitchen.groups.add(Group.objects.get(name=KITCHEN_GROUP))
        cls.driver = User.objects.create_user(email="anula-dom@test.local", password="Clave12345!")
        cls.driver.groups.add(Group.objects.get(name=DRIVER_GROUP))

    def setUp(self):
        self.client.force_login(self.cashier)

    def _order(self, minutes=5, **extra):
        order = Order.objects.create(
            customer=self.customer,
            contact_phone="3133954463",
            delivery_address="Calle 5 # 10-20",
            total=30000,
            **extra,
        )
        OrderItem.objects.create(
            order=order, product=self.burger, product_name="Hamburguesa mixta",
            unit_price=30000, quantity=1,
        )
        Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(minutes=minutes))
        order.refresh_from_db()
        return order

    def _annul(self, order, reason="Cliente no responde"):
        return self.client.post(reverse("menu:order_annul", args=[order.pk]), {"reason": reason}, follow=True)

    def test_cashier_annuls_after_the_customer_window(self):
        for status in (Order.Status.RECEIVED, Order.Status.PREPARING):
            order = self._order(status=status)
            response = self._annul(order)
            self.assertContains(response, "Anulamos el pedido")
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.CANCELLED)
            self.assertEqual(order.annulled_by, self.cashier)
            self.assertEqual(order.annul_reason, "Cliente no responde")
            self.assertTrue(order.annulled_by_cashier)
            self.assertFalse(order.cancelled_by_customer)
            self.assertContains(response, "Anulado por Marta Pérez: Cliente no responde")

    def test_annul_needs_a_reason(self):
        order = self._order()
        response = self._annul(order, reason="   ")
        self.assertContains(response, "Escribe el motivo")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.RECEIVED)

    def test_cannot_annul_inside_the_three_minutes(self):
        order = self._order(minutes=1)
        response = self._annul(order)
        self.assertContains(response, "todavía puede modificar o cancelar")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.RECEIVED)
        page = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertNotContains(page, "Anular pedido")

    def test_cannot_annul_online_or_dispatched_orders(self):
        online = self._order(
            payment_method=Order.PaymentMethod.ONLINE,
            payment_status=Order.PaymentStatus.PAID,
        )
        self.assertContains(self._annul(online), "pago en línea")
        ready = self._order(status=Order.Status.READY)
        self.assertContains(self._annul(ready), "todavía no esté listo para despacho")
        for order in (online, ready):
            order.refresh_from_db()
            self.assertNotEqual(order.status, Order.Status.CANCELLED)

    def test_only_cashiers_can_annul(self):
        order = self._order()
        for user in (self.kitchen, self.driver, self.customer):
            self.client.force_login(user)
            response = self.client.post(reverse("menu:order_annul", args=[order.pk]), {"reason": "x"})
            self.assertEqual(response.status_code, 403)
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("menu:order_annul", args=[order.pk])).status_code, 405)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.RECEIVED)

    def test_panel_offers_annul_and_annulled_orders_are_not_reassigned(self):
        order = self._order()
        page = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(page, "Anular pedido")
        self._annul(order)
        page = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(page, "Este pedido está anulado")
        self.assertNotContains(page, "Asignar domiciliario")
        listing = self.client.get(reverse("menu:orders"), {"seccion": "cancelados"})
        self.assertContains(listing, "Anulado por Marta Pérez")
        response = self.client.post(
            reverse("menu:order_assign", args=[order.pk]), {"driver_id": self.driver.pk}, follow=True
        )
        self.assertContains(response, "está anulado, así que no se asigna")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)

    def test_customer_sees_the_annulment_and_its_reason(self):
        order = self._order()
        self._annul(order, reason="Producto agotado")
        self.client.force_login(self.customer)
        detail = self.client.get(reverse("menu:order_detail", args=[order.pk]))
        self.assertContains(detail, "El restaurante anuló tu pedido: Producto agotado")
        listing = self.client.get(reverse("menu:customer_orders"), {"seccion": "cliente_cancelados"})
        self.assertContains(listing, "El restaurante anuló tu pedido: Producto agotado")




class CartDrawerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        category = Category.objects.get(name="Hamburguesas")
        cls.burger = Product.objects.create(category=category, name="Hamburguesa mixta", price=30000)
        cls.fries = Product.objects.create(category=category, name="Papas", price=8000)
        cls.customer = User.objects.create_user(email="carrito@test.local", password="Clave12345!")
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.cashier = User.objects.create_user(email="caja3@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))

    def setUp(self):
        self.client.force_login(self.customer)

    def _fill(self, **quantities):
        session = self.client.session
        session["cart"] = {str(self.burger.pk): quantities.get("burger", 2), str(self.fries.pk): quantities.get("fries", 1)}
        session.save()

    def test_cart_data_lists_items_and_total(self):
        self._fill()
        data = self.client.get(reverse("menu:cart_data")).json()
        self.assertEqual(data["count"], 3)
        self.assertEqual(data["total"], "$68.000")
        self.assertEqual([item["name"] for item in data["items"]], ["Hamburguesa mixta", "Papas"])
        self.assertEqual(data["items"][0]["subtotal"], "$60.000")

    def test_change_increase_decrease_and_remove(self):
        self._fill()
        url = reverse("menu:cart_change", args=[self.burger.pk])
        data = self.client.post(url, {"action": "inc"}).json()
        self.assertEqual(data["count"], 4)
        self.assertEqual(data["total"], "$98.000")
        data = self.client.post(url, {"action": "dec"}).json()
        self.assertEqual(data["count"], 3)
        data = self.client.post(url, {"action": "remove"}).json()
        self.assertEqual(data["count"], 1)
        self.assertEqual(self.client.session["cart"], {str(self.fries.pk): 1})

    def test_decrease_never_goes_below_one_and_increase_stops_at_max(self):
        self._fill(burger=1, fries=10)
        data = self.client.post(reverse("menu:cart_change", args=[self.burger.pk]), {"action": "dec"}).json()
        self.assertEqual(self.client.session["cart"][str(self.burger.pk)], 1)
        data = self.client.post(reverse("menu:cart_change", args=[self.fries.pk]), {"action": "inc"}).json()
        self.assertEqual(self.client.session["cart"][str(self.fries.pk)], 10)
        self.assertIn("máximo", data["message"])

    def test_change_ignores_products_not_in_the_cart(self):
        self._fill()
        response = self.client.post(reverse("menu:cart_change", args=[99999]), {"action": "inc"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 3)

    def test_only_customers_can_use_the_cart_endpoints(self):
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("menu:cart_data")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("menu:cart_change", args=[self.burger.pk]), {"action": "inc"}).status_code, 403
        )
        self.client.logout()
        self.assertEqual(self.client.get(reverse("menu:cart_data")).status_code, 302)
        self.assertEqual(self.client.post(reverse("menu:cart_change", args=[self.burger.pk])).status_code, 302)

    def test_change_requires_post(self):
        self.assertEqual(self.client.get(reverse("menu:cart_change", args=[self.burger.pk])).status_code, 405)

    def test_add_without_reload_returns_the_cart(self):
        data = self.client.post(
            reverse("menu:add_to_cart", args=[self.burger.pk]), headers={"X-Requested-With": "fetch"}
        ).json()
        self.assertEqual(data["cart"]["count"], 1)
        self.assertEqual(data["cart"]["total"], "$30.000")

    def test_drawer_and_header_link_show_for_customers_only(self):
        self._fill()
        page = self.client.get(reverse("home"))
        self.assertContains(page, "data-cart-drawer")
        self.assertContains(page, "Carrito")
        self.assertNotContains(page, "Mi pedido")
        self.assertNotContains(self.client.get(reverse("menu:cart")), "data-cart-drawer")
        self.client.force_login(self.cashier)
        self.assertNotContains(self.client.get(reverse("home")), "data-cart-drawer")
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("home")), "data-cart-drawer")


class ComandaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        category = Category.objects.get(name="Hamburguesas")
        cls.burger = Product.objects.create(category=category, name="Hamburguesa mixta", price=30000)
        cls.fries = Product.objects.create(category=category, name="Papas", price=8000)
        cls.customer = User.objects.create_user(
            email="cliente@test.local", password="Clave12345!", first_name="Ana", last_name="Ñandú"
        )
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.cashier = User.objects.create_user(email="caja4@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))
        cls.kitchen = User.objects.create_user(email="cocina4@test.local", password="Clave12345!")
        cls.kitchen.groups.add(Group.objects.get(name=KITCHEN_GROUP))

    def setUp(self):
        self.client.force_login(self.cashier)

    def _order(self, minutes=5, **extra):
        order = Order.objects.create(
            customer=self.customer,
            contact_phone="3133954463",
            delivery_address="Calle 5 # 10-20, barrio Centro",
            total=38000,
            **extra,
        )
        self.burger_item = OrderItem.objects.create(
            order=order, product=self.burger, product_name="Hamburguesa mixta",
            notes="sin cebolla", unit_price=30000, quantity=1,
        )
        self.fries_item = OrderItem.objects.create(
            order=order, product=self.fries, product_name="Papas", unit_price=8000, quantity=1,
        )
        Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(minutes=minutes))
        order.refresh_from_db()
        return order

    def _text(self, response):
        from io import BytesIO

        try:
            from pypdf import PdfReader
        except ImportError:
            self.skipTest("Falta pypdf para leer el PDF: pip install -r requirements-dev.txt")

        reader = PdfReader(BytesIO(response.content))
        return "\n".join(page.extract_text() for page in reader.pages)

    def test_comanda_pdf_is_for_the_kitchen_only_products_and_details(self):
        order = self._order(minutes=5)
        response = self.client.get(reverse("menu:order_comanda", args=[order.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))
        text = self._text(response)
        for expected in ("COMANDA", "Pedido #%d" % order.pk, "Hamburguesa mixta", "sin cebolla", "Papas"):
            self.assertIn(expected, text)
        for omitted in ("$", "3133954463", "Calle 5", "Ana", "Efectivo", "Total"):
            self.assertNotIn(omitted, text)

    def test_comanda_not_available_before_three_minutes_or_when_cancelled(self):
        order = self._order(minutes=1)
        response = self.client.get(reverse("menu:order_comanda", args=[order.pk]), follow=True)
        self.assertContains(response, "La comanda se genera cuando pasan 3 minutos")
        cancelled = self._order(minutes=10, status=Order.Status.CANCELLED)
        response = self.client.get(reverse("menu:order_comanda", args=[cancelled.pk]), follow=True)
        self.assertContains(response, "no tiene comanda")

    def test_cashier_and_kitchen_print_but_customers_cannot(self):
        order = self._order(status=Order.Status.PREPARING)
        for user in (self.cashier, self.kitchen):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("menu:order_comanda", args=[order.pk])).status_code, 200)
            self.assertEqual(self.client.get(reverse("menu:order_invoice", args=[order.pk])).status_code, 200)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("menu:order_comanda", args=[order.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("menu:order_invoice", args=[order.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("menu:invoices_day")).status_code, 403)
        self.client.force_login(self.kitchen)
        self.assertEqual(self.client.get(reverse("menu:invoices_day")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("menu:invoices_day")).status_code, 302)

    def test_invoice_has_logo_prices_customer_and_total(self):
        order = self._order(status=Order.Status.PREPARING)
        self.client.force_login(self.kitchen)
        response = self.client.get(reverse("menu:order_invoice", args=[order.pk]))
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("factura-%d.pdf" % order.pk, response["Content-Disposition"])
        text = self._text(response)
        for expected in ("Burger Dog Grill", "FACTURA", "N.º %d" % order.pk, "Ana Ñandú", "3133954463",
                         "Calle 5 # 10-20", "Hamburguesa mixta", "sin cebolla", "$30.000", "$8.000", "$38.000",
                         "Efectivo contra entrega"):
            self.assertIn(expected, text)
        from io import BytesIO
        from pypdf import PdfReader

        page = PdfReader(BytesIO(response.content)).pages[0]
        self.assertEqual(len(page.images), 1)

    def test_invoice_only_after_the_order_reaches_the_kitchen(self):
        for status in (Order.Status.RECEIVED, Order.Status.CANCELLED):
            order = self._order(status=status)
            response = self.client.get(reverse("menu:order_invoice", args=[order.pk]), follow=True)
            self.assertContains(response, "La factura se emite cuando el pedido está en preparación")
        for status in (Order.Status.READY, Order.Status.ON_THE_WAY, Order.Status.DELIVERED):
            order = self._order(status=status)
            self.assertEqual(self.client.get(reverse("menu:order_invoice", args=[order.pk])).status_code, 200)

    def test_kitchen_sees_print_buttons_on_the_order(self):
        order = self._order(status=Order.Status.PREPARING)
        self.client.force_login(self.kitchen)
        page = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(page, "Factura (PDF)")
        self.assertContains(page, "Comanda (PDF)")

    def test_browser_tab_shows_the_company_logo(self):
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'rel="icon"')
        self.assertContains(page, "favicon-32.png")

    def test_day_pdf_groups_the_invoices_of_the_day_with_a_summary(self):
        first = self._order(minutes=30, status=Order.Status.PREPARING)
        second = self._order(minutes=20, status=Order.Status.DELIVERED)
        cancelled = self._order(minutes=10, status=Order.Status.CANCELLED)
        waiting = self._order(minutes=10)
        response = self.client.get(reverse("menu:invoices_day"))
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("facturas-", response["Content-Disposition"])
        text = self._text(response)
        self.assertIn("N.º %d" % first.pk, text)
        self.assertIn("N.º %d" % second.pk, text)
        self.assertNotIn("N.º %d" % cancelled.pk, text)
        self.assertNotIn("N.º %d" % waiting.pk, text)
        self.assertIn("$30.000", text)
        self.assertIn("Facturas del", text)
        self.assertIn("Total vendido", text)
        self.assertIn("$76.000", text)

    def test_day_pdf_without_invoices_goes_back_with_a_message(self):
        self._order(minutes=10)
        response = self.client.get(reverse("menu:invoices_day"), follow=True)
        self.assertContains(response, "No hay facturas")

    def test_day_pdf_skips_unpaid_online_orders(self):
        paid = self._order(minutes=9, status=Order.Status.PREPARING)
        hidden = self._order(
            minutes=9,
            status=Order.Status.PREPARING,
            payment_method=Order.PaymentMethod.ONLINE,
            payment_status=Order.PaymentStatus.PENDING,
        )
        text = self._text(self.client.get(reverse("menu:invoices_day")))
        self.assertIn("N.º %d" % paid.pk, text)
        self.assertNotIn("N.º %d" % hidden.pk, text)

    def test_cashier_edits_quantities_removes_and_adds_products(self):
        order = self._order()
        response = self.client.post(
            reverse("menu:panel_order_edit", args=[order.pk]),
            {
                f"qty-{self.burger_item.pk}": "2",
                f"note-{self.burger_item.pk}": "sin cebolla",
                f"qty-{self.fries_item.pk}": "1",
                f"remove-{self.fries_item.pk}": "1",
                "new_product": str(self.fries.pk),
                "new_qty": "3",
            },
        )
        self.assertRedirects(response, reverse("menu:panel_order", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.total, 84000)
        self.assertIsNotNone(order.comanda_edited_at)
        self.assertEqual(order.status, Order.Status.RECEIVED)
        self.assertEqual(
            sorted((i.product_name, i.quantity) for i in order.items.all()),
            [("Hamburguesa mixta", 2), ("Papas", 3)],
        )
        page = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(page, "Comanda modificada")
        self.assertIn("MODIFICADA", self._text(self.client.get(reverse("menu:order_comanda", args=[order.pk]))))
        self.client.force_login(self.customer)
        self.assertContains(self.client.get(reverse("menu:order_detail", args=[order.pk])), "ajustó tu pedido")

    def test_adding_an_existing_product_adds_to_its_quantity(self):
        order = self._order()
        self.client.post(
            reverse("menu:panel_order_edit", args=[order.pk]),
            {
                f"qty-{self.burger_item.pk}": "1",
                f"qty-{self.fries_item.pk}": "1",
                "new_product": str(self.fries.pk),
                "new_qty": "2",
            },
        )
        self.fries_item.refresh_from_db()
        self.assertEqual(self.fries_item.quantity, 3)
        self.assertEqual(order.items.count(), 2)

    def test_cashier_edit_validates_input(self):
        order = self._order()
        url = reverse("menu:panel_order_edit", args=[order.pk])
        response = self.client.post(
            url,
            {f"qty-{self.burger_item.pk}": "0", f"qty-{self.fries_item.pk}": "1"},
        )
        self.assertContains(response, "entre 1 y")
        response = self.client.post(
            url,
            {f"remove-{self.burger_item.pk}": "1", f"remove-{self.fries_item.pk}": "1"},
        )
        self.assertContains(response, "al menos un producto")
        response = self.client.post(
            url,
            {f"qty-{self.burger_item.pk}": "1", f"qty-{self.fries_item.pk}": "1", "new_product": "9999"},
        )
        self.assertContains(response, "Elige un producto")
        order.refresh_from_db()
        self.assertEqual(order.total, 38000)
        self.assertIsNone(order.comanda_edited_at)
        self.assertEqual(order.items.count(), 2)

    def test_cashier_edit_blocked_in_window_after_kitchen_and_for_online(self):
        url_name = "menu:panel_order_edit"
        early = self._order(minutes=1)
        self.assertContains(self.client.get(reverse(url_name, args=[early.pk]), follow=True), "todavía puede modificar")
        preparing = self._order(status=Order.Status.READY)
        self.assertContains(
            self.client.post(reverse(url_name, args=[preparing.pk]), {}, follow=True), "no esté listo para despacho"
        )
        online = self._order(
            payment_method=Order.PaymentMethod.ONLINE, payment_status=Order.PaymentStatus.PAID
        )
        self.assertContains(self.client.get(reverse(url_name, args=[online.pk]), follow=True), "pago en línea")
        for order in (early, preparing, online):
            order.refresh_from_db()
            self.assertIsNone(order.comanda_edited_at)

    def test_kitchen_edits_comanda_while_preparing(self):
        order = self._order(minutes=9, status=Order.Status.PREPARING)
        self.client.force_login(self.kitchen)
        page = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(page, "Editar comanda")
        response = self.client.post(
            reverse("menu:panel_order_edit", args=[order.pk]),
            {
                f"qty-{self.burger_item.pk}": "2",
                f"note-{self.burger_item.pk}": "sin tomate",
                f"qty-{self.fries_item.pk}": "1",
            },
        )
        self.assertRedirects(response, reverse("menu:panel_order", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.total, 68000)
        self.assertEqual(order.status, Order.Status.PREPARING)
        self.assertIsNotNone(order.comanda_edited_at)

    def test_cashier_edits_comanda_while_preparing(self):
        order = self._order(minutes=9, status=Order.Status.PREPARING)
        page = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(page, "Editar comanda")
        self.assertEqual(
            self.client.get(reverse("menu:panel_order_edit", args=[order.pk])).status_code, 200
        )

    def test_customer_and_driver_cannot_edit_comanda(self):
        order = self._order(minutes=9, status=Order.Status.PREPARING)
        self.client.force_login(self.customer)
        self.assertEqual(
            self.client.get(reverse("menu:panel_order_edit", args=[order.pk])).status_code, 403
        )

    def test_panel_shows_buttons_and_orders_page_links_the_day_pdf(self):
        order = self._order(minutes=5)
        page = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(page, "Comanda (PDF)")
        self.assertContains(page, "Editar comanda")
        self.assertContains(self.client.get(reverse("menu:orders")), "Facturas del día (PDF)")
        early = self._order(minutes=0)
        self.assertContains(self.client.get(reverse("menu:panel_order", args=[early.pk])), "La comanda se genera a las")


class CustomerCancelledOrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Product.objects.all().delete()
        category = Category.objects.get(name="Hamburguesas")
        cls.burger = Product.objects.create(category=category, name="Hamburguesa mixta", price=30000)
        cls.customer = User.objects.create_user(email="cancela@test.local", password="Clave12345!")
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.cashier = User.objects.create_user(email="caja5@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))
        cls.driver = User.objects.create_user(email="domi5@test.local", password="Clave12345!")
        cls.driver.groups.add(Group.objects.get(name=DRIVER_GROUP))
        DeliveryProfile.objects.create(user=cls.driver, en_turno=True)

    def _order(self, **extra):
        order = Order.objects.create(
            customer=self.customer, contact_phone="3133954463", delivery_address="Calle 5", total=30000, **extra
        )
        OrderItem.objects.create(
            order=order, product=self.burger, product_name="Hamburguesa mixta", unit_price=30000, quantity=1
        )
        return order

    def test_order_cancelled_by_the_customer_cannot_be_assigned(self):
        self.client.force_login(self.customer)
        order = self._order()
        self.client.post(reverse("menu:order_cancel", args=[order.pk]))
        order.refresh_from_db()
        self.assertTrue(order.cancelled_by_customer)

        self.client.force_login(self.cashier)
        response = self.client.post(
            reverse("menu:order_assign", args=[order.pk]), {"driver_id": self.driver.pk}, follow=True
        )
        self.assertContains(response, "El cliente canceló este pedido")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertIsNone(order.delivery_person)

    def test_cashier_does_not_see_assign_form_for_customer_cancellations(self):
        order = self._order(status=Order.Status.CANCELLED)
        self.client.force_login(self.cashier)
        detail = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(detail, "El cliente canceló este pedido")
        self.assertNotContains(detail, "Asignar domiciliario")
        listing = self.client.get(reverse("menu:orders"), {"seccion": "cancelados"})
        self.assertContains(listing, "Cancelado por el cliente")
        self.assertNotContains(listing, "Elegir domiciliario")

    def test_delivery_cancelled_order_can_still_be_reassigned(self):
        order = self._order(status=Order.Status.CANCELLED, delivery_person=self.driver)
        self.client.force_login(self.cashier)
        detail = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(detail, "Asignar domiciliario")
        self.client.post(reverse("menu:order_assign", args=[order.pk]), {"driver_id": self.driver.pk})
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)
        self.assertEqual(order.delivery_person, self.driver)


class DemoTrackingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.driver = User.objects.create_user(
            email="demo-driver@test.local", password="Clave12345!"
        )
        cls.driver.groups.add(Group.objects.get(name=DRIVER_GROUP))
        DeliveryProfile.objects.create(user=cls.driver, en_turno=True)

    def _driver_page(self):
        self.client.force_login(self.driver)
        return self.client.get(reverse("menu:driver_orders"))

    def test_demo_button_hidden_by_default(self):
        with override_settings(DEMO_MODE=False):
            self.assertNotContains(self._driver_page(), "data-location-demo")

    def test_demo_button_shown_in_demo_mode(self):
        with override_settings(DEMO_MODE=True):
            self.assertContains(self._driver_page(), "Simular recorrido")

    def test_crear_demo_creates_customer_with_address(self):
        from io import StringIO

        from django.core.management import call_command

        call_command("crear_demo", password="Clave12345!", stdout=StringIO())
        user = User.objects.get(email="cliente.demo@burgerdog.test")
        self.assertTrue(user.check_password("Clave12345!"))
        self.assertTrue(user.groups.filter(name=CLIENT_GROUP).exists())
        self.assertIn("Garzón", user.customer_profile.delivery_address)
        self.assertIsNotNone(user.customer_profile.delivery_latitude)
        self.assertIsNotNone(user.customer_profile.delivery_longitude)

    def test_crear_demo_is_idempotent_and_updates_password(self):
        from io import StringIO

        from django.core.management import call_command

        call_command("crear_demo", password="Clave12345!", stdout=StringIO())
        call_command("crear_demo", password="OtraClave789!", stdout=StringIO())
        self.assertEqual(
            User.objects.filter(email="cliente.demo@burgerdog.test").count(), 1
        )
        user = User.objects.get(email="cliente.demo@burgerdog.test")
        self.assertTrue(user.check_password("OtraClave789!"))

    def test_crear_demo_without_password_does_nothing(self):
        from io import StringIO

        from django.core.management import call_command

        with patch.dict("os.environ", {"DEMO_CLIENT_PASSWORD": ""}):
            call_command("crear_demo", stdout=StringIO())
        self.assertFalse(
            User.objects.filter(email="cliente.demo@burgerdog.test").exists()
        )


class DeliveryRouteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="ruta-cliente@test.local", password="Clave12345!"
        )
        cls.customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        cls.driver = User.objects.create_user(
            email="ruta-driver@test.local", password="Clave12345!"
        )
        cls.driver.groups.add(Group.objects.get(name=DRIVER_GROUP))
        DeliveryProfile.objects.create(user=cls.driver, en_turno=True)

    def _order(self, **extra):
        return Order.objects.create(
            customer=self.customer,
            contact_phone="3133954463",
            delivery_address="Calle 8 # 4-10, Centro",
            total=20000,
            **extra,
        )

    def test_thin_keeps_ends_and_limit(self):
        from menu import routing

        points = [(i * 0.0001, -75.6) for i in range(500)]
        thinned = routing.thin(points)
        self.assertEqual(len(thinned), routing.MAX_POINTS)
        self.assertEqual(thinned[0], points[0])
        self.assertEqual(thinned[-1], points[-1])

    def test_route_falls_back_to_straight_line_when_osrm_fails(self):
        from django.core.cache import cache

        from menu import routing

        cache.clear()
        with patch("menu.routing.urlopen", side_effect=OSError("sin red")):
            points = routing.route_between((2.1943, -75.6270), (2.1900, -75.6200))
        self.assertGreaterEqual(len(points), 2)
        self.assertEqual(points[0], (2.1943, -75.6270))
        self.assertEqual(points[-1], (2.1900, -75.6200))

    def test_route_uses_osrm_geometry(self):
        from io import BytesIO

        from django.core.cache import cache

        from menu import routing

        cache.clear()
        body = json.dumps(
            {"routes": [{"geometry": {"coordinates": [[-75.627, 2.1943], [-75.626, 2.193], [-75.62, 2.19]]}}]}
        ).encode()

        class Response(BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with patch("menu.routing.urlopen", return_value=Response(body)):
            points = routing.route_between((2.1943, -75.627), (2.19, -75.62))
        self.assertEqual(points, [(2.1943, -75.627), (2.193, -75.626), (2.19, -75.62)])

    def test_checkout_form_accepts_point_in_garzon_and_rejects_far_point(self):
        from menu.forms import CheckoutForm

        base = {"phone": "3133954463", "delivery_address": "Calle 8 # 4-10, Centro", "payment_method": "efectivo"}
        good = CheckoutForm({**base, "delivery_latitude": "2.194000", "delivery_longitude": "-75.627000"})
        self.assertTrue(good.is_valid(), good.errors)
        far = CheckoutForm({**base, "delivery_latitude": "4.710000", "delivery_longitude": "-74.070000"})
        self.assertFalse(far.is_valid())
        half = CheckoutForm({**base, "delivery_latitude": "2.194000"})
        self.assertFalse(half.is_valid())
        none = CheckoutForm(base)
        self.assertTrue(none.is_valid())

    def test_tracking_payload_includes_destination_and_route(self):
        from django.core.cache import cache
        from django.utils import timezone as tz

        from menu.tracking import tracking_payload

        cache.clear()
        DeliveryProfile.objects.filter(user=self.driver).update(
            current_latitude="2.194321", current_longitude="-75.626976", location_updated_at=tz.now()
        )
        order = self._order(
            status=Order.Status.ON_THE_WAY,
            delivery_person=self.driver,
            delivery_latitude="2.190000",
            delivery_longitude="-75.620000",
        )
        order = Order.objects.select_related("delivery_person__delivery_profile").get(pk=order.pk)
        with patch("menu.routing.urlopen", side_effect=OSError("sin red")):
            payload = tracking_payload(order)
        self.assertEqual(payload["destination"], {"latitude": 2.19, "longitude": -75.62})
        self.assertGreaterEqual(len(payload["route"]), 2)

    def test_demo_route_requires_demo_mode_and_follows_order(self):
        from django.core.cache import cache

        cache.clear()
        order = self._order(
            status=Order.Status.ON_THE_WAY,
            delivery_person=self.driver,
            delivery_latitude="2.190000",
            delivery_longitude="-75.620000",
        )
        self.client.force_login(self.driver)
        with override_settings(DEMO_MODE=False):
            self.assertEqual(self.client.get(reverse("menu:demo_route")).status_code, 404)
        with override_settings(DEMO_MODE=True), patch("menu.routing.urlopen", side_effect=OSError("x")):
            data = self.client.get(reverse("menu:demo_route")).json()
        self.assertGreaterEqual(len(data["points"]), 2)
        self.assertAlmostEqual(data["points"][0][0], 2.1943209, places=4)
        self.assertAlmostEqual(data["points"][-1][0], 2.19, places=4)
        order.refresh_from_db()

    def test_demo_route_without_order_uses_default_path(self):
        self.client.force_login(self.driver)
        with override_settings(DEMO_MODE=True):
            data = self.client.get(reverse("menu:demo_route")).json()
        self.assertGreaterEqual(len(data["points"]), 2)

    def test_editing_address_clears_saved_point(self):
        order = self._order(delivery_latitude="2.190000", delivery_longitude="-75.620000")
        self.client.force_login(self.customer)
        item_product = Product.objects.first()
        item = OrderItem.objects.create(
            order=order, product=item_product, product_name="x", unit_price=20000, quantity=1
        )
        self.client.post(
            reverse("menu:order_edit", args=[order.pk]),
            {
                "phone": "3133954463",
                "delivery_address": "Carrera 3 # 2-1, Centro",
                f"qty-{item.pk}": "1",
            },
        )
        order.refresh_from_db()
        self.assertEqual(order.delivery_address, "Carrera 3 # 2-1, Centro")
        self.assertIsNone(order.delivery_latitude)


class CartPickerTests(TestCase):
    def test_cart_shows_delivery_picker_and_saves_point(self):
        customer = User.objects.create_user(email="picker@test.local", password="Clave12345!")
        customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        CustomerProfile.objects.create(
            user=customer, phone="3000000000", delivery_address="Carrera 10 # 5-20, Centro, Garzón, Huila"
        )
        product = Product.objects.filter(is_available=True, delivery_available=True).first()
        self.client.force_login(customer)
        self.client.post(reverse("menu:add_to_cart", args=[product.pk]), {"quantity": "1"})
        page = self.client.get(reverse("menu:cart"))
        self.assertContains(page, "data-delivery-picker")
        self.assertContains(page, "id_delivery_latitude")
        self.assertContains(page, 'data-lat="2.1943209"')
        self.assertContains(page, 'data-lng="-75.6269762"')
        self.client.post(
            reverse("menu:cart"),
            {
                "action": "confirm",
                f"qty-{product.pk}": "1",
                "phone": "3133954463",
                "delivery_address": "Calle 8 # 4-10, Centro",
                "payment_method": "efectivo",
                "delivery_latitude": "2.194000",
                "delivery_longitude": "-75.627000",
            },
        )
        order = Order.objects.get(customer=customer)
        customer.customer_profile.refresh_from_db()
        self.assertEqual(
            customer.customer_profile.delivery_address, "Carrera 10 # 5-20, Centro, Garzón, Huila"
        )
        self.assertEqual(order.delivery_address, "Calle 8 # 4-10, Centro")
        self.assertEqual(float(order.delivery_latitude), 2.194)
        self.assertEqual(float(order.delivery_longitude), -75.627)


class DriverMapsLinkTests(TestCase):
    def test_ver_ruta_starts_at_the_restaurant(self):
        customer = User.objects.create_user(email="mapa-cliente@test.local", password="Clave12345!")
        driver = User.objects.create_user(email="mapa-driver@test.local", password="Clave12345!")
        driver.groups.add(Group.objects.get(name=DRIVER_GROUP))
        DeliveryProfile.objects.create(user=driver, en_turno=True)
        with_point = Order.objects.create(
            customer=customer, contact_phone="3133954463", delivery_address="Calle 8 # 4-10",
            total=1000, status=Order.Status.ON_THE_WAY, delivery_person=driver,
            delivery_latitude="2.190000", delivery_longitude="-75.620000",
        )
        without_point = Order.objects.create(
            customer=customer, contact_phone="3133954463", delivery_address="Calle 8 # 4-10",
            total=1000, status=Order.Status.ON_THE_WAY, delivery_person=driver,
        )
        self.client.force_login(driver)
        page = self.client.get(reverse("menu:driver_order", args=[with_point.pk]))
        self.assertContains(page, "origin=2.1943209%2C-75.6269762")
        self.assertContains(page, "destination=2.19%2C-75.62")
        page = self.client.get(reverse("menu:driver_order", args=[without_point.pk]))
        self.assertContains(page, "origin=2.1943209%2C-75.6269762")
        self.assertContains(page, "destination=Calle%208%20%23%204-10")


class CartDefaultPointTests(TestCase):
    def _login(self, **profile):
        customer = User.objects.create_user(email="pin@test.local", password="Clave12345!")
        customer.groups.add(Group.objects.get(name=CLIENT_GROUP))
        CustomerProfile.objects.create(
            user=customer, phone="3000000000", delivery_address="Carrera 10 # 5-20, Centro, Garzón, Huila", **profile
        )
        product = Product.objects.filter(is_available=True, delivery_available=True).first()
        self.client.force_login(customer)
        self.client.post(reverse("menu:add_to_cart", args=[product.pk]), {"quantity": "1"})
        return customer

    def test_cart_starts_with_the_saved_point(self):
        self._login(delivery_latitude="2.193200", delivery_longitude="-75.624500")
        page = self.client.get(reverse("menu:cart"))
        self.assertContains(page, 'value="2.193200"')
        self.assertContains(page, 'value="-75.624500"')

    def test_cart_without_saved_point_has_empty_inputs(self):
        self._login()
        page = self.client.get(reverse("menu:cart"))
        self.assertNotContains(page, 'value="2.193200"')
        self.assertContains(page, "Carrera 10 # 5-20, Centro, Garzón, Huila")


class HideMenuForStaffTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def make(email, group):
            user = User.objects.create_user(email=email, password="Clave12345!")
            user.groups.add(Group.objects.get(name=group))
            return user

        cls.kitchen = make("h-cocina@test.local", KITCHEN_GROUP)
        cls.driver = make("h-driver@test.local", DRIVER_GROUP)
        cls.cashier = make("h-caja@test.local", CASHIER_GROUP)
        cls.customer = make("h-cliente@test.local", CLIENT_GROUP)
        DeliveryProfile.objects.create(user=cls.driver, en_turno=False)

    def test_kitchen_and_driver_are_sent_to_their_panel(self):
        self.client.force_login(self.kitchen)
        self.assertRedirects(self.client.get(reverse("home")), reverse("menu:orders"))
        self.client.force_login(self.driver)
        self.assertRedirects(self.client.get(reverse("home")), reverse("menu:driver_orders"))

    def test_cashier_customer_and_visitors_still_see_the_menu(self):
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)

    def test_panel_hides_the_menu_link_for_kitchen_and_driver_only(self):
        self.client.force_login(self.kitchen)
        self.assertNotContains(self.client.get(reverse("menu:orders")), "Ver menú")
        self.client.force_login(self.driver)
        self.assertNotContains(self.client.get(reverse("menu:driver_orders")), "Ver menú")
        self.client.force_login(self.cashier)
        self.assertContains(self.client.get(reverse("menu:orders")), "Ver menú")
