from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers

from .models import Profile, User


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = [
            "display_name", "location", "bio", "phone",
            "approval_status", "tier", "can_sell",
            "completed_transactions", "avg_rating", "articles_count",
            "created_at",
        ]
        # Users can edit only display_name, location, bio and phone
        read_only_fields = [
            "approval_status", "tier", "can_sell",
            "completed_transactions", "avg_rating", "articles_count",
            "created_at",
        ]


class MeSerializer(serializers.ModelSerializer):
    profile = ProfileSerializer()

    class Meta:
        model = User
        fields = ["id", "email", "profile"]
        read_only_fields = ["id", "email"]

    def update(self, instance, validated_data):
        profile_data = validated_data.pop("profile", {})
        for attr, value in profile_data.items():
            setattr(instance.profile, attr, value)
        instance.profile.save()
        return instance


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])
    display_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    location = serializers.CharField(required=False, allow_blank=True, max_length=100)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=20)

    class Meta:
        model = User
        fields = ["email", "password", "display_name", "location", "phone"]

    def create(self, validated_data):
        profile_data = {
            key: validated_data.pop(key)
            for key in ("display_name", "location", "phone")
            if key in validated_data
        }
        with transaction.atomic():
            user = User.objects.create_user(**validated_data)
            for attr, value in profile_data.items():
                setattr(user.profile, attr, value)
            user.profile.save()
        return user