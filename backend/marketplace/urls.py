from django.urls import path

from .views import ListingDetailView, ListingListCreateView, MyListingsView

urlpatterns = [
    path("listings/", ListingListCreateView.as_view(), name="listing-list"),
    path("listings/mine/", MyListingsView.as_view(), name="listing-mine"),
    path("listings/<int:pk>/", ListingDetailView.as_view(), name="listing-detail"),
]