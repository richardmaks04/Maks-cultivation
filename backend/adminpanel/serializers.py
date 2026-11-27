from rest_framework import serializers

from accounts.models import Profile


class FarmerAdminSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = Profile
        fields = [
            "id", "email", "display_name", "location", "phone",
            "approval_status", "rejection_reason", "tier", "created_at",
        ]
        read_only_fields = fields


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)