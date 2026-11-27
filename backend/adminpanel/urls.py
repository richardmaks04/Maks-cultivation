from django.urls import path

from .views import FarmerApproveView, FarmerListView, FarmerRejectView

urlpatterns = [
    path("farmers/", FarmerListView.as_view()),
    path("farmers/<int:pk>/approve/", FarmerApproveView.as_view()),
    path("farmers/<int:pk>/reject/", FarmerRejectView.as_view()),
]