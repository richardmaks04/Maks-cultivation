from django.contrib import admin

from .models import Listing


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "category", "price", "price_unit", "status", "created_at")
    list_filter = ("status", "category")
    search_fields = ("title", "owner__email")
    raw_id_fields = ("owner",)