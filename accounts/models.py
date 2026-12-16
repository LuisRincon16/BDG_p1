from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models


class UserManager(BaseUserManager):
    """Normalize email addresses consistently when accounts are created."""

    @classmethod
    def normalize_email(cls, email):
        if not email:
            return email
        return super().normalize_email(email).lower()

    def get_by_natural_key(self, email):
        return self.get(**{self.model.USERNAME_FIELD: self.normalize_email(email)})

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("El correo electrónico es obligatorio.")
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Una cuenta administradora debe tener is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Una cuenta administradora debe tener is_superuser=True.")

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None
    email = models.EmailField("correo electrónico", unique=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def save(self, *args, **kwargs):
        if self.email:
            self.email = UserManager.normalize_email(self.email.strip())
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email


class CustomerProfile(models.Model):
    """Contact and delivery details that only belong to customer accounts."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="customer_profile",
        verbose_name="cuenta",
    )
    phone = models.CharField(
        "número de contacto",
        max_length=24,
        validators=[
            RegexValidator(
                regex=r"^[0-9+()\s.-]{7,24}$",
                message="Ingresa un número de contacto válido.",
            )
        ],
    )
    delivery_address = models.CharField("dirección de entrega", max_length=240)
    delivery_latitude = models.DecimalField(
        "latitud de entrega", max_digits=9, decimal_places=6, null=True, blank=True
    )
    delivery_longitude = models.DecimalField(
        "longitud de entrega", max_digits=9, decimal_places=6, null=True, blank=True
    )

    class Meta:
        verbose_name = "perfil de cliente"
        verbose_name_plural = "perfiles de clientes"

    def __str__(self):
        return f"{self.user.get_full_name()} — {self.phone}"


class DeliveryProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="delivery_profile",
        verbose_name="cuenta",
    )
    en_turno = models.BooleanField("en turno", default=False)
    ultima_asignacion = models.DateTimeField(
        "última asignación", null=True, blank=True
    )
    current_latitude = models.DecimalField(
        "latitud actual", max_digits=9, decimal_places=6, null=True, blank=True
    )
    current_longitude = models.DecimalField(
        "longitud actual", max_digits=9, decimal_places=6, null=True, blank=True
    )
    location_updated_at = models.DateTimeField(
        "ubicación actualizada", null=True, blank=True
    )

    class Meta:
        verbose_name = "perfil de domiciliario"
        verbose_name_plural = "perfiles de domiciliarios"

    def __str__(self):
        return self.user.get_full_name() or self.user.email

    def stop_sharing(self):
        self.en_turno = False
        self.current_latitude = None
        self.current_longitude = None
        self.location_updated_at = None
        self.save(
            update_fields=[
                "en_turno",
                "current_latitude",
                "current_longitude",
                "location_updated_at",
            ]
        )
