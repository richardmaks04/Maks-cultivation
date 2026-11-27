from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Profile
from accounts.permissions import IsModerator
from accounts.services import approve_profile, reject_profile

from .serializers import FarmerAdminSerializer, RejectSerializer


class FarmerListView(generics.ListAPIView):
    """Defaults to the pending queue. Use ?status=approved, rejected or all."""

    serializer_class = FarmerAdminSerializer
    permission_classes = [IsModerator]

    def get_queryset(self):
        status_filter = self.request.query_params.get(
            "status", Profile.ApprovalStatus.PENDING
        )
        queryset = Profile.objects.select_related("user").order_by("created_at")
        if status_filter != "all":
            queryset = queryset.filter(approval_status=status_filter)
        return queryset


class FarmerApproveView(APIView):
    permission_classes = [IsModerator]

    def post(self, request, pk):
        profile = get_object_or_404(Profile.objects.select_related("user"), pk=pk)
        approve_profile(profile)
        return Response(FarmerAdminSerializer(profile).data)


class FarmerRejectView(APIView):
    permission_classes = [IsModerator]

    def post(self, request, pk):
        serializer = RejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = get_object_or_404(Profile.objects.select_related("user"), pk=pk)
        reject_profile(profile, serializer.validated_data.get("reason", ""))
        return Response(FarmerAdminSerializer(profile).data)