from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .forms import LOGIN_MAX_FAILURES, CustomerRegistrationForm
from .models import CustomerProfile


User = get_user_model()

VALID = {
    "first_name": "maría josé",
    "last_name": "De la Cruz",
    "email": "Maria@Test.local ",
    "phone": "+57 313 395 4463",
    "delivery_address": "Calle 5 # 10-20, barrio Centro",
    "password1": "Hamburguesa2026",
    "password2": "Hamburguesa2026",
}


class RegistrationValidationTests(TestCase):
    def errors_for(self, **changes):
        form = CustomerRegistrationForm(data={**VALID, **changes})
        form.is_valid()
        return form.errors

    def test_valid_data_is_normalized(self):
        form = CustomerRegistrationForm(data=VALID)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["first_name"], "María José")
        self.assertEqual(form.cleaned_data["last_name"], "De la Cruz")
        self.assertEqual(form.cleaned_data["phone"], "3133954463")
        self.assertEqual(form.cleaned_data["email"], "maria@test.local")

    def test_names_reject_numbers_and_symbols(self):
        for bad in ("Pérez3", "Ana!", "J", "123"):
            self.assertIn("last_name", self.errors_for(last_name=bad), bad)
        for good in ("D'Angelo", "Gómez-Ruiz", "Peña"):
            self.assertNotIn("last_name", self.errors_for(last_name=good), good)

    def test_phone_must_be_colombian_mobile(self):
        for bad in ("12345", "6018765432", "31339544"):
            self.assertIn("phone", self.errors_for(phone=bad), bad)

    def test_address_needs_a_number(self):
        self.assertIn("delivery_address", self.errors_for(delivery_address="Barrio centro"))

    def test_password_rules(self):
        self.assertIn("password2", self.errors_for(password1="hamburguesa", password2="hamburguesa"))
        self.assertIn("password2", self.errors_for(password1="Ab1", password2="Ab1"))
        self.assertIn("password2", self.errors_for(password2="Otra2026clave"))

    def test_messages_are_in_spanish_even_with_english_browser(self):
        response = self.client.post(
            reverse("accounts:register"),
            {**VALID, "first_name": "", "password1": "12345678", "password2": "12345678"},
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertContains(response, "Escribe tu nombre.")
        self.assertContains(response, "Revisa los campos marcados en rojo")
        self.assertContains(response, "Tu contraseña debe cumplir")
        self.assertNotContains(response, "This field is required")

    def test_duplicate_email(self):
        User.objects.create_user(email="maria@test.local", password="x")
        self.assertIn("email", self.errors_for())


class AccountFlowTests(TestCase):
    def test_register_shows_success_message(self):
        response = self.client.post(reverse("accounts:register"), VALID, follow=True)
        self.assertContains(response, "¡Bienvenido, María José! Tu cuenta quedó creada")
        self.assertTrue(CustomerProfile.objects.filter(user__email="maria@test.local").exists())

    def test_customer_sees_and_edits_data(self):
        self.client.post(reverse("accounts:register"), VALID)
        dashboard = self.client.get(reverse("accounts:dashboard"))
        self.assertContains(dashboard, "Mis datos")
        self.assertContains(dashboard, "3133954463")

        bad = self.client.post(
            reverse("accounts:profile_edit"),
            {"first_name": "Ana", "last_name": "L0pez", "phone": "3001234567", "delivery_address": "Carrera 7 # 3-15"},
        )
        self.assertContains(bad, "No uses números ni símbolos")

        self.client.post(
            reverse("accounts:profile_edit"),
            {"first_name": "Ana", "last_name": "López", "phone": "3001234567", "delivery_address": "Carrera 7 # 3-15"},
        )
        profile = CustomerProfile.objects.get(user__email="maria@test.local")
        self.assertEqual(profile.phone, "3001234567")
        self.assertEqual(profile.user.last_name, "López")

    def test_staff_without_profile_cannot_open_profile_edit(self):
        staff = User.objects.create_user(email="cajero@test.local", password="x")
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("accounts:profile_edit")).status_code, 403)


class LoginTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user(email="cliente@test.local", password="Clave2026segura")

    def login(self, password):
        return self.client.post(
            reverse("accounts:login"), {"username": "cliente@test.local", "password": password}
        )

    def test_wrong_password_shows_generic_message(self):
        self.assertContains(self.login("mala"), "Correo o contraseña incorrectos")

    def test_locks_after_repeated_failures(self):
        for _ in range(LOGIN_MAX_FAILURES):
            self.login("mala")
        response = self.login("Clave2026segura")
        self.assertContains(response, "demasiados intentos")
        self.assertNotIn("_auth_user_id", self.client.session)


class HealthCheckTests(TestCase):
    def test_health_endpoint_queries_the_database(self):
        response = self.client.get("/salud/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
