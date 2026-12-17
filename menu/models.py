from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


EDIT_WINDOW = timedelta(minutes=3)
EDIT_WINDOW_MINUTES = 3


class Category(models.Model):
    name = models.CharField("nombre", max_length=80, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "categoría"
        verbose_name_plural = "categorías"

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name="categoría",
    )
    name = models.CharField("nombre", max_length=120)
    description = models.TextField("descripción", blank=True)
    price = models.DecimalField(
        "precio",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    promo_price = models.DecimalField(
        "precio de promoción",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0.01)],
    )
    image = models.ImageField("imagen", upload_to="products/")
    is_available = models.BooleanField("disponible", default=True)
    delivery_available = models.BooleanField("disponible para domicilio", default=True)
    created_at = models.DateTimeField("creado", auto_now_add=True)
    updated_at = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        ordering = ["category__name", "name"]
        verbose_name = "producto"
        verbose_name_plural = "productos"

    def __str__(self):
        return self.name

    @property
    def current_price(self):
        return self.promo_price if self.promo_price is not None else self.price

    def clean(self):
        super().clean()
        if (
            self.promo_price is not None
            and self.price is not None
            and self.promo_price >= self.price
        ):
            raise ValidationError(
                {"promo_price": "La promoción debe ser menor que el precio normal."}
            )


class Order(models.Model):
    class Status(models.TextChoices):
        RECEIVED = "recibido", "Recibido"
        PREPARING = "en_preparacion", "En preparación"
        READY = "listo_para_despacho", "Listo para despacho"
        ON_THE_WAY = "en_camino", "En camino"
        DELIVERED = "entregado", "Entregado"
        CANCELLED = "cancelado", "Cancelado"

    class PaymentMethod(models.TextChoices):
        CASH = "efectivo", "Efectivo contra entrega"
        ONLINE = "en_linea", "Pago en línea (Mercado Pago)"

    class PaymentStatus(models.TextChoices):
        ON_DELIVERY = "contra_entrega", "Se paga al recibir"
        PENDING = "pendiente", "Pago pendiente"
        PAID = "pagado", "Pagado"
        REJECTED = "rechazado", "Pago rechazado"

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
        verbose_name="cliente",
    )
    status = models.CharField(
        "estado", max_length=20, choices=Status.choices, default=Status.RECEIVED
    )
    payment_method = models.CharField(
        "método de pago",
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CASH,
    )
    payment_status = models.CharField(
        "estado del pago",
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.ON_DELIVERY,
    )
    payment_reference = models.CharField(
        "referencia de pago", max_length=40, blank=True, db_index=True
    )
    payment_transaction_id = models.CharField(
        "pago de Mercado Pago", max_length=60, blank=True
    )
    contact_phone = models.CharField("celular de contacto", max_length=24)
    delivery_address = models.CharField("dirección de entrega", max_length=240)
    delivery_latitude = models.DecimalField(
        "latitud de entrega", max_digits=9, decimal_places=6, null=True, blank=True
    )
    delivery_longitude = models.DecimalField(
        "longitud de entrega", max_digits=9, decimal_places=6, null=True, blank=True
    )
    notes = models.TextField("especificaciones del cliente", blank=True)
    total = models.DecimalField("total", max_digits=12, decimal_places=2)
    delivery_person = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deliveries",
        verbose_name="domiciliario",
    )
    assigned_at = models.DateTimeField("asignado", null=True, blank=True)
    status_changed_at = models.DateTimeField("último cambio de estado", default=timezone.now)
    created_at = models.DateTimeField("creado", auto_now_add=True)
    confirmed_at = models.DateTimeField("confirmado por el cajero", null=True, blank=True)
    ready_at = models.DateTimeField("listo para despacho", null=True, blank=True)
    edited_at = models.DateTimeField("editado por el cliente", null=True, blank=True)
    comanda_edited_at = models.DateTimeField("comanda modificada por el cajero", null=True, blank=True)
    edit_started_at = models.DateTimeField("edición abierta por el cliente", null=True, blank=True)
    annulled_at = models.DateTimeField("anulado por el cajero", null=True, blank=True)
    annulled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="annulled_orders",
        verbose_name="anulado por",
    )
    annul_reason = models.CharField("motivo de la anulación", max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "pedido"
        verbose_name_plural = "pedidos"

    def __str__(self):
        return f"Pedido #{self.pk}"

    @property
    def arrived_at(self):
        return self.confirmed_at or self.created_at

    @classmethod
    def visible_to_staff(cls):
        """Un pedido pagado en línea solo llega al restaurante cuando el pago se aprueba."""
        return cls.objects.exclude(
            payment_method=cls.PaymentMethod.ONLINE,
            payment_status__in=[cls.PaymentStatus.PENDING, cls.PaymentStatus.REJECTED],
        )

    @property
    def edit_deadline(self):
        return self.created_at + EDIT_WINDOW

    @property
    def modify_block_reason(self):
        """Por qué el cliente ya no puede editar ni cancelar; vacío si todavía puede."""
        if self.status == self.Status.CANCELLED:
            return "Este pedido ya está cancelado."
        if self.status != self.Status.RECEIVED:
            return "Tu pedido ya está en preparación o más adelante, así que ya no se puede modificar."
        if self.payment_method != self.PaymentMethod.CASH:
            return (
                "Los pedidos con pago en línea no se pueden modificar desde la página. "
                "Comunícate con el restaurante."
            )
        if timezone.now() > self.edit_deadline:
            return (
                f"Pasaron más de {EDIT_WINDOW_MINUTES} minutos desde que enviaste el pedido, "
                "así que ya no se puede modificar."
            )
        return ""

    @property
    def edit_block_reason(self):
        """Por qué el cliente ya no puede abrir la edición; vacío si todavía puede entrar."""
        reason = self.modify_block_reason
        if reason:
            return reason
        if self.edit_started_at is not None:
            return "Ya usaste la edición de este pedido y no puedes volver a entrar."
        return ""

    @property
    def customer_can_edit(self):
        return not self.edit_block_reason

    @property
    def annulled_by_cashier(self):
        return self.status == self.Status.CANCELLED and self.annulled_at is not None

    @property
    def never_dispatched(self):
        """Cancelado antes de tener domiciliario: por el cliente o anulado por el cajero. No se reasigna."""
        return self.status == self.Status.CANCELLED and self.delivery_person_id is None

    @property
    def cancelled_by_customer(self):
        """Cancelado sin domiciliario y sin anulación del cajero: lo canceló el cliente; el que se cancela en la entrega conserva el suyo."""
        return self.never_dispatched and self.annulled_at is None

    @property
    def comanda_ready(self):
        """La comanda se genera cuando el cliente ya no puede modificar el pedido."""
        if self.status == self.Status.CANCELLED:
            return False
        return self.status != self.Status.RECEIVED or timezone.now() > self.edit_deadline

    @property
    def customer_can_modify(self):
        return not self.modify_block_reason

    @property
    def awaiting_payment(self):
        return self.payment_method == self.PaymentMethod.ONLINE and self.payment_status in (
            self.PaymentStatus.PENDING,
            self.PaymentStatus.REJECTED,
        )

    @property
    def amount_in_cents(self):
        return int(self.total * 100)


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="pedido",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_items",
        verbose_name="producto",
    )
    product_name = models.CharField("nombre del producto", max_length=120)
    notes = models.CharField("especificaciones", max_length=120, blank=True)
    unit_price = models.DecimalField("precio unitario", max_digits=10, decimal_places=2)
    quantity = models.PositiveSmallIntegerField("cantidad")

    class Meta:
        ordering = ["pk"]
        verbose_name = "producto del pedido"
        verbose_name_plural = "productos del pedido"

    def __str__(self):
        return f"{self.quantity} × {self.product_name}"

    @property
    def subtotal(self):
        return self.unit_price * self.quantity


class DeliveryRelease(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="delivery_releases",
        verbose_name="pedido",
    )
    driver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="delivery_releases",
        verbose_name="domiciliario",
    )
    reason = models.CharField("motivo", max_length=240)
    evidence = models.ImageField(
        "evidencia", upload_to="delivery-releases/", blank=True
    )
    created_at = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "liberación de pedido"
        verbose_name_plural = "liberaciones de pedidos"

    def __str__(self):
        return f"Pedido #{self.order_id} liberado por {self.driver}"


class DeliveryCancellation(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="delivery_cancellations",
        verbose_name="pedido",
    )
    driver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="delivery_cancellations",
        verbose_name="domiciliario",
    )
    reason = models.CharField("motivo", max_length=240)
    evidence = models.ImageField(
        "evidencia", upload_to="delivery-cancellations/", blank=True
    )
    created_at = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "cancelación de entrega"
        verbose_name_plural = "cancelaciones de entrega"

    def __str__(self):
        return f"Pedido #{self.order_id} no entregado por {self.driver}"


class OrderSectionRead(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="order_section_reads",
        verbose_name="cuenta",
    )
    section = models.CharField("sección", max_length=32)
    last_seen_at = models.DateTimeField("visto por última vez", default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "section"],
                name="unique_order_section_read",
            )
        ]
        verbose_name = "lectura de sección de pedidos"
        verbose_name_plural = "lecturas de secciones de pedidos"

    def __str__(self):
        return f"{self.user} — {self.section}"
