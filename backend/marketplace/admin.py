from django.contrib import admin

from .models import Listing, Transaction


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "category", "price", "price_unit", "status", "created_at")
    list_filter = ("status", "category")
    search_fields = ("title", "owner__email")
    raw_id_fields = ("owner",)

@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    """Read-only: status changes must go through the services."""

    list_display = ("id", "listing", "buyer", "seller", "status", "agreed_price", "created_at")
    list_filter = ("status",)
    search_fields = ("listing__title", "buyer__email", "seller__email")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False