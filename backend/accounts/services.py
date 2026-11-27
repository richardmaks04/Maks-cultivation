from .models import Profile


def approve_profile(profile):
    profile.approval_status = Profile.ApprovalStatus.APPROVED
    profile.rejection_reason = ""
    profile.save(update_fields=["approval_status", "rejection_reason"])
    return profile


def reject_profile(profile, reason=""):
    profile.approval_status = Profile.ApprovalStatus.REJECTED
    profile.rejection_reason = reason
    profile.save(update_fields=["approval_status", "rejection_reason"])
    return profile