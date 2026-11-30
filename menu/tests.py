from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from accounts.constants import CASHIER_GROUP, CLIENT_GROUP, KITCHEN_GROUP
from accounts.models import CustomerProfile

from .models import Category, Order, OrderItem, Product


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
        for bad in ("0", "100", "-1", "abc", "1.5", "²"):
            response = self._confirm(**{f"qty-{self.burger.pk}": bad})
            self.assertContains(response, "La cantidad debe ser un número entre 1 y 99.")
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

    def test_panel_groups_orders_by_status_and_lists_oldest_new_order_first(self):
        first = self._order(name="Primero")
        second = self._order(name="Segundo")
        preparing = self._order(status=Order.Status.PREPARING)
        self.client.force_login(self.cashier)
        response = self.client.get(reverse("menu:orders"))
        sections = {section["status"]: section["orders"] for section in response.context["sections"]}
        self.assertEqual([o.pk for o in sections[Order.Status.RECEIVED]], [first.pk, second.pk])
        self.assertEqual([o.pk for o in sections[Order.Status.PREPARING]], [preparing.pk])
        self.assertEqual(sections[Order.Status.DELIVERED], [])
        self.assertContains(response, "En preparación")
        self.assertNotContains(response, "Entregados")

    def test_cashier_sees_the_full_order_with_its_status(self):
        order = self._order()
        self.client.force_login(self.cashier)
        response = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertContains(response, "Hamburguesa mixta")
        self.assertContains(response, "Calle 5 # 10-20, barrio Centro")
        self.assertContains(response, "3133954463")
        self.assertContains(response, "Efectivo contra entrega")
        self.assertContains(response, "Recibido")
        self.assertContains(response, "Aprobar pedido")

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

    def test_kitchen_can_see_orders_but_not_approve_them(self):
        order = self._order()
        self.client.force_login(self.kitchen)
        self.assertContains(self.client.get(reverse("menu:orders")), f"#{order.pk}")
        detail = self.client.get(reverse("menu:panel_order", args=[order.pk]))
        self.assertNotContains(detail, "Aprobar pedido")
        self.assertContains(detail, "El cajero debe aprobar este pedido")

    def test_customers_cannot_open_the_panel_order_screens(self):
        order = self._order()
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("menu:orders")).status_code, 403)
        self.assertEqual(self.client.get(reverse("menu:panel_order", args=[order.pk])).status_code, 403)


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
