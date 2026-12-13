"""Small shared representations of users for API output."""

DELETED_USER_NAME = "Deleted user"
DEFAULT_AUTHOR_NAME = "Farmer"


def user_summary(user) -> dict:
    """Return public {id, display_name, tier} for a user. Never includes email or phone.

    A deleted user (None) becomes "Deleted user"; a blank display name becomes
    "Farmer"; a user with no profile gets tier None. Callers should
    select_related("<field>__profile") to avoid one query per row.
    """
    if user is None:
        return {"id": None, "display_name": DELETED_USER_NAME, "tier": None}
    profile = getattr(user, "profile", None)
    display_name = ((profile.display_name if profile else "") or "").strip()
    return {
        "id": user.id,
        "display_name": display_name or DEFAULT_AUTHOR_NAME,
        "tier": profile.tier if profile else None,
    }