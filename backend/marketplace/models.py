from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Listing(models.Model):
    class Category(models.TextChoices):
        GOODS = "goods", "Goods"
        EQUIPMENT = "equipment", "Equipment"
        SERVICE = "service", "Service"

    class PriceUnit(models.TextChoices):
        KG = "kg", "per kg"
        TONNE = "tonne", "per tonne"
        BAG = "bag", "per bag"
        BASKET = "basket", "per basket"
        BUNCH = "bunch", "per bunch"
        CRATE = "crate", "per crate"
        PIECE = "piece", "per piece"
        LITRE = "litre", "per litre"
        HOUR = "hour", "per hour"
        DAY = "day", "per day"
        JOB = "job", "per job"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SOLD = "sold", "Sold"
        HIDDEN = "hidden", "Hidden"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listings"
    )
    title = models.CharField(max_length=120)
    description = models.TextField(max_length=2000)
    category = models.CharField(max_length=10, choices=Category.choices)
    price = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    price_unit = models.CharField(max_length=10, choices=PriceUnit.choices)
    location = models.CharField(max_length=100)
    image = models.ImageField(upload_to="listings/", blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ACTIVE
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["status", "-created_at"], name="listing_status_created_idx")
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price__gt=0), name="listing_price_positive"
            )
        ]

    def __str__(self):
        return self.title

OPEN_TRANSACTION_STATUSES = ("agreed", "disputed")


class Transaction(models.Model):
    """A deal on a listing. Status changes only through marketplace/services.py."""

    class Status(models.TextChoices):
        AGREED = "agreed", "Agreed"
        COMPLETED = "completed", "Completed"
        DISPUTED = "disputed", "Disputed"
        CANCELLED = "cancelled", "Cancelled"

    listing = models.ForeignKey(
        Listing, on_delete=models.PROTECT, related_name="transactions"
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="purchases"
    )
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales"
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.AGREED
    )
    agreed_price = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    buyer_confirmed = models.BooleanField(default=False)
    seller_confirmed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["listing", "buyer"],
                condition=models.Q(status__in=OPEN_TRANSACTION_STATUSES),
                name="unique_open_transaction_per_buyer",
            ),
            models.CheckConstraint(
                condition=models.Q(agreed_price__gt=0),
                name="transaction_price_positive",
            ),
            models.CheckConstraint(
                condition=~models.Q(buyer=models.F("seller")),
                name="transaction_buyer_not_seller",
            ),
        ]

    def __str__(self):
        return f"Transaction {self.pk} on listing {self.listing_id} ({self.status})"