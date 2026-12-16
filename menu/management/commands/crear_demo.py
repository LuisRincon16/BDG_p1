import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.constants import CLIENT_GROUP
from accounts.models import CustomerProfile

DEMO_EMAIL = "cliente.demo@burgerdog.test"
DEMO_PHONE = "3000000000"
DEMO_ADDRESS = "Carrera 10 # 5-20, Centro, Garzón, Huila"
DEMO_LATITUDE = "2.193200"
DEMO_LONGITUDE = "-75.624500"


class Command(BaseCommand):
    help = "Crea o actualiza la cuenta de cliente de prueba para la demostración."

    def add_arguments(self, parser):
        parser.add_argument("--password", default=None)

    @transaction.atomic
    def handle(self, *args, **options):
        password = options["password"] or os.environ.get("DEMO_CLIENT_PASSWORD", "")
        if not password:
            self.stdout.write("DEMO_CLIENT_PASSWORD no está definida. No se crea la cuenta demo.")
            return

        User = get_user_model()
        try:
            group = Group.objects.get(name=CLIENT_GROUP)
        except Group.DoesNotExist as error:
            raise CommandError("Falta el grupo Clientes. Corre las migraciones primero.") from error

        user, created = User.objects.get_or_create(
            email=DEMO_EMAIL,
            defaults={"first_name": "Cliente", "last_name": "Demo"},
        )
        user.set_password(password)
        user.is_active = True
        user.save()
        user.groups.add(group)
        CustomerProfile.objects.update_or_create(
            user=user,
            defaults={
                "phone": DEMO_PHONE,
                "delivery_address": DEMO_ADDRESS,
                "delivery_latitude": DEMO_LATITUDE,
                "delivery_longitude": DEMO_LONGITUDE,
            },
        )
        self.stdout.write(
            f"Cuenta demo {'creada' if created else 'actualizada'}: {DEMO_EMAIL}"
        )
