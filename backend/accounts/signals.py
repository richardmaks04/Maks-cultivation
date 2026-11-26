from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Profile, User


@receiver(post_save, sender=User)
def create_profile(sender, instance, created, **kwargs):
    if created:
        status = (
            Profile.ApprovalStatus.APPROVED
            if instance.is_superuser
            else Profile.ApprovalStatus.PENDING
        )
        Profile.objects.create(user=instance, approval_status=status)