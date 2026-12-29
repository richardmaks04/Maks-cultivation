from django.db.models import Q
from rest_framework import generics, permissions

from accounts.permissions import IsApproved

from . import services
from .models import Listing
from .permissions import IsListingOwner
from .serializers import ListingSerializer


def _listings():
    return Listing.objects.select_related("owner__profile")


class ListingListCreateView(generics.ListCreateAPIView):
    """GET: active listings, open to everyone. POST: approved users only."""

    serializer_class = ListingSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsApproved()]
        return [permissions.AllowAny()]

    def get_queryset(self):
        active = _listings().filter(status=Listing.Status.ACTIVE)
        return services.apply_listing_filters(active, self.request.query_params)

    def perform_create(self, serializer):
        serializer.instance = services.create_listing(
            owner=self.request.user, data=serializer.validated_data
        )


class MyListingsView(generics.ListAPIView):
    """The signed-in user's own listings, in every status."""

    serializer_class = ListingSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return _listings().filter(owner=self.request.user)


class ListingDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ListingSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]  # no PUT

    def get_permissions(self):
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        return [IsApproved(), IsListingOwner()]

    def get_queryset(self):
        visible = Q(status__in=[Listing.Status.ACTIVE, Listing.Status.SOLD])
        user = self.request.user
        if user.is_authenticated:
            visible |= Q(owner=user)  # owners also see their own hidden listings
        return _listings().filter(visible)

    def perform_update(self, serializer):
        serializer.instance = services.update_listing(
            listing=serializer.instance, data=serializer.validated_data
        )

    def perform_destroy(self, instance):
        services.delete_listing(instance)