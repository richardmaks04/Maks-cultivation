"""Business logic for listings. Views call these; they never touch files or rules directly."""
import io
import uuid
from typing import Any

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q, QuerySet  # new
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import Listing
from .serializers import ListingFilterSerializer  # new

from accounts.models import Profile

from .exceptions import ListingLimitReachedError

MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
ALLOWED_IMAGE_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
_SAVE_OPTIONS = {
    "JPEG": {"quality": 85, "optimize": True},
    "PNG": {"optimize": True},
    "WEBP": {"quality": 85},
}
# Maximum active listings per tier. None means unlimited.
LISTING_LIMITS: dict[str, int | None] = {
    Profile.Tier.NOVICE: 3,
    Profile.Tier.INTERMEDIATE: 10,
    Profile.Tier.EXPERT: None,
}


def _image_error(message: str) -> ValidationError:
    return ValidationError({"image": [message]})


def process_listing_image(upload) -> ContentFile:
    """Validate an uploaded image and return a clean re-encoded copy.

    Accepts JPEG, PNG and WebP up to 2 MB. The result has EXIF/metadata
    stripped, the camera orientation applied, and a random UUID filename.
    """
    if upload.size > MAX_IMAGE_BYTES:
        raise _image_error("Image is too large. The maximum size is 2 MB.")
    try:
        upload.seek(0)
        image = Image.open(upload)
        image_format = image.format
        if image_format not in ALLOWED_IMAGE_FORMATS:
            raise _image_error("Only JPEG, PNG and WebP images are allowed.")
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise _image_error("Image dimensions are too large.")
        image.load()  # decodes fully, so truncated or corrupt files fail here
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        SyntaxError,
        ValueError,
    ):
        raise _image_error("Upload a valid JPEG, PNG or WebP image.")

    image = ImageOps.exif_transpose(image)
    if image_format == "JPEG" and image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    elif image_format == "WEBP" and image.mode not in ("RGB", "RGBA"):
        has_alpha = "A" in image.getbands() or "transparency" in image.info
        image = image.convert("RGBA" if has_alpha else "RGB")

    buffer = io.BytesIO()
    # No exif/icc/pnginfo arguments are passed, so metadata is not written.
    image.save(buffer, image_format, **_SAVE_OPTIONS[image_format])
    extension = ALLOWED_IMAGE_FORMATS[image_format]
    return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.{extension}")


def _lock_profile(owner) -> Profile:
    """Lock the owner's profile so their limit checks run one at a time.

    Must be called inside a transaction.
    """
    return Profile.objects.select_for_update().get(user=owner)


def _assert_under_listing_limit(profile: Profile) -> None:
    """Raise if the owner has no room for one more active listing."""
    limit = LISTING_LIMITS[profile.tier]
    if limit is None:
        return
    active = Listing.objects.filter(
        owner_id=profile.user_id, status=Listing.Status.ACTIVE
    ).count()
    if active >= limit:
        raise ListingLimitReachedError(
            f"Your tier allows {limit} active listings. "
            "Hide one before adding or activating another."
        )


def assert_can_create_listing(owner, status: str = Listing.Status.ACTIVE) -> None:
    """Raise if this user may not create a listing with this status.

    Must be called inside a transaction.
    """
    profile = _lock_profile(owner)
    if not profile.can_sell:
        raise PermissionDenied(
            "Your account is not allowed to create listings. Please contact an admin."
        )
    if status == Listing.Status.ACTIVE:
        _assert_under_listing_limit(profile)


def create_listing(*, owner, data: dict[str, Any]) -> Listing:
    """Create a listing (with an optional image) for an approved user."""
    fields = dict(data)
    upload = fields.pop("image", None)
    stored_name = None
    listing = Listing(owner=owner, **fields)
    try:
        with transaction.atomic():
            assert_can_create_listing(owner, listing.status)
            if upload:
                processed = process_listing_image(upload)
                listing.image.save(processed.name, processed, save=False)
                stored_name = listing.image.name
            listing.save()
    except Exception:
        if stored_name:
            listing.image.storage.delete(stored_name)
        raise
    return listing


def update_listing(*, listing: Listing, data: dict[str, Any]) -> Listing:
    """Update fields and optionally replace the image. The old file is
    deleted only after the database change commits."""
    fields = dict(data)
    upload = fields.pop("image", None)

    new_status = fields.get("status")
    if (
        listing.status == Listing.Status.SOLD
        and new_status is not None
        and new_status != Listing.Status.SOLD
    ):
        raise ValidationError({"status": ["The status of a sold listing cannot be changed."]})

    processed = process_listing_image(upload) if upload else None
    storage = listing.image.storage
    old_name = listing.image.name if listing.image else None
    new_name = None
    try:
        with transaction.atomic():
            if new_status == Listing.Status.ACTIVE:
                profile = _lock_profile(listing.owner)
                # Ask the database: the in-memory status may be stale.
                already_active = Listing.objects.filter(
                    pk=listing.pk, status=Listing.Status.ACTIVE
                ).exists()
                if not already_active:
                    _assert_under_listing_limit(profile)
            for field, value in fields.items():
                setattr(listing, field, value)
            for field, value in fields.items():
                setattr(listing, field, value)
            update_fields = [*fields.keys(), "updated_at"]
            if processed:
                listing.image.save(processed.name, processed, save=False)
                new_name = listing.image.name
                update_fields.append("image")
            # update_fields so a stale full save cannot overwrite a status
            # that a transaction (Task 3.4) changed in the meantime.
            listing.save(update_fields=update_fields)
            if processed and old_name:
                transaction.on_commit(lambda: storage.delete(old_name))
    except Exception:
        if new_name:
            storage.delete(new_name)
        raise
    return listing


def delete_listing(listing: Listing) -> None:
    """Delete a listing and, after commit, its image file."""
    storage = listing.image.storage
    name = listing.image.name if listing.image else None
    with transaction.atomic():
        listing.delete()
        if name:
            transaction.on_commit(lambda: storage.delete(name))



def apply_listing_filters(queryset: QuerySet, params) -> QuerySet:
    """Narrow a listing queryset using query parameters. Blank values are ignored."""
    data = {key: value.strip() for key, value in params.items() if value.strip()}
    serializer = ListingFilterSerializer(data=data)
    if not serializer.is_valid():
        field, messages = next(iter(serializer.errors.items()))
        prefix = "" if field == "non_field_errors" else f"{field}: "
        raise ValidationError({"detail": f"{prefix}{messages[0]}"})

    filters = serializer.validated_data
    for word in filters.get("q", "").split():
        queryset = queryset.filter(
            Q(title__icontains=word) | Q(description__icontains=word)
        )
    lookups = {
        "category": "category",
        "location": "location__icontains",
        "min_price": "price__gte",
        "max_price": "price__lte",
    }
    for name, lookup in lookups.items():
        if name in filters:
            queryset = queryset.filter(**{lookup: filters[name]})
    return queryset