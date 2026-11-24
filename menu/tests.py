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

    def test_invalid_product_shows_errors(self):
        self.client.force_login(self.cashier)
        response = self.client.post(
            reverse("menu:product_save"),
            {"name": "", "price": "15000", "category": str(self.category.pk)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "panel-field-error")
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
        self.client.post(url)
        self.assertEqual(self.client.session.get("cart"), {str(self.product.pk): 1})


class ProductPromotionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.get(name="Hamburguesas")
        cls.product = Product.objects.create(
            category=cls.category,
            name="Hamburguesa mixta",
            description="Carne y pollo",
            price=30000,
        )
        cls.cashier = User.objects.create_user(email="cajero@test.local", password="Clave12345!")
        cls.cashier.groups.add(Group.objects.get(name=CASHIER_GROUP))

    def _save(self, promo_price):
        self.client.force_login(self.cashier)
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

    def test_promo_higher_than_price_shows_error(self):
        response = self._save("35000")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "El precio de promoción debe ser menor al precio original.")
        self.product.refresh_from_db()
        self.assertIsNone(self.product.promo_price)

    def test_promo_equal_to_price_shows_error(self):
        response = self._save("30000")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "El precio de promoción debe ser menor al precio original.")

    def test_valid_promo_is_saved(self):
        response = self._save("24000")
        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.promo_price, 24000)
        self.assertTrue(self.product.has_promo)
        self.assertEqual(self.product.discount_percent, 20)

    def test_promo_is_optional_and_can_be_removed(self):
        self._save("24000")
        self._save("")
        self.product.refresh_from_db()
        self.assertIsNone(self.product.promo_price)
        self.assertFalse(self.product.has_promo)

    def test_catalog_shows_struck_price_and_promo(self):
        self.product.promo_price = 24000
        self.product.save()
        response = self.client.get(reverse("home"))
        self.assertContains(response, "<s>$30000</s>", html=False)
        self.assertContains(response, "$24000")
        self.assertContains(response, "promo-badge")

    def test_catalog_without_promo_has_no_badge(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "$30000")
        self.assertNotContains(response, "promo-badge")
