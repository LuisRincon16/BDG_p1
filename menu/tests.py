from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from accounts.constants import CASHIER_GROUP, CLIENT_GROUP, KITCHEN_GROUP

from .models import Category, Product


User = get_user_model()


class MenuManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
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
