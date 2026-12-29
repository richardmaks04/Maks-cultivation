from decimal import Decimal

from rest_framework import serializers

from accounts.summaries import user_summary

from .models import Listing


class ListingSerializer(serializers.ModelSerializer):
    # CharField trims whitespace and rejects blanks by default.
    title = serializers.CharField(max_length=120)
    description = serializers.CharField(max_length=2000)
    location = serializers.CharField(max_length=100)
    price = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0.01")
    )
    image = serializers.ImageField(required=False)  # null/removal is not supported
    owner = serializers.SerializerMethodField()

    class Meta:
        model = Listing
        fields = [
            "id", "owner", "title", "description", "category", "price",
            "price_unit", "location", "image", "status", "created_at", "updated_at",
        ]

    def get_owner(self, obj):
        return user_summary(obj.owner)

    def validate_status(self, value):
        if value == Listing.Status.SOLD:
            raise serializers.ValidationError(
                "Status can only be set to 'active' or 'hidden'. "
                "A listing becomes 'sold' when a transaction completes."
            )
        return value
class ListingFilterSerializer(serializers.Serializer):
    """Validates the query parameters of the public listing list."""

    q = serializers.CharField(required=False, max_length=100)
    category = serializers.ChoiceField(required=False, choices=Listing.Category.choices)
    location = serializers.CharField(required=False, max_length=100)
    min_price = serializers.DecimalField(
        required=False, max_digits=12, decimal_places=2, min_value=Decimal("0")
    )
    max_price = serializers.DecimalField(
        required=False, max_digits=12, decimal_places=2, min_value=Decimal("0")
    )

    def validate(self, attrs):
        low, high = attrs.get("min_price"), attrs.get("max_price")
        if low is not None and high is not None and low > high:
            raise serializers.ValidationError("min_price cannot be greater than max_price.")
        return attrs