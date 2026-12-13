import io
import os
import re
import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from PIL import Image
from rest_framework.test import APIClient, APITestCase

from accounts.models import Profile

from .models import Listing

User = get_user_model()
TEMP_MEDIA = tempfile.mkdtemp(prefix="maks_test_media_")

LIST_URL = "/api/listings/"
MINE_URL = "/api/listings/mine/"


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


def detail_url(pk):
    return f"/api/listings/{pk}/"


def make_user(email, *, status=Profile.ApprovalStatus.APPROVED, can_sell=True, display_name=""):
    user = User.objects.create_user(email=email, password="StrongPass123")
    profile = user.profile
    profile.approval_status = status
    profile.can_sell = can_sell
    profile.display_name = display_name
    profile.save()
    return user


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


def listing_payload(**overrides):
    payload = {
        "title": "Fresh yams",
        "description": "Harvested this week.",
        "category": "goods",
        "price": "1500.00",
        "price_unit": "basket",
        "location": "Ibadan, Oyo",
    }
    payload.update(overrides)
    return payload


def make_listing(owner, **overrides):
    values = {
        "title": "Fresh yams",
        "description": "Harvested this week.",
        "category": Listing.Category.GOODS,
        "price": Decimal("1500.00"),
        "price_unit": Listing.PriceUnit.BASKET,
        "location": "Ibadan",
    }
    values.update(overrides)
    return Listing.objects.create(owner=owner, **values)


def make_image(fmt="PNG", *, size=(40, 30), name=None, orientation=None, noise=False):
    ext = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif"}[fmt]
    if noise:
        image = Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3))
    else:
        image = Image.new("RGB", size, (20, 140, 60))
    kwargs = {}
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        kwargs["exif"] = exif.tobytes()
    buffer = io.BytesIO()
    image.save(buffer, fmt, **kwargs)
    return SimpleUploadedFile(
        name or f"photo.{ext}", buffer.getvalue(), content_type=f"image/{ext}"
    )


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ListingTestBase(APITestCase):
    def setUp(self):
        self.owner = make_user("owner@example.com", display_name="Ade")
        self.other = make_user("other@example.com")


class ListingListTests(ListingTestBase):
    def test_guest_sees_only_active_listings(self):
        make_listing(self.owner, title="Active one")
        make_listing(self.owner, title="Hidden one", status=Listing.Status.HIDDEN)
        make_listing(self.other, title="Sold one", status=Listing.Status.SOLD)
        response = client_for().get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["title"], "Active one")

    def test_list_includes_owner_summary(self):
        make_listing(self.owner)
        item = client_for().get(LIST_URL).data["results"][0]
        self.assertEqual(
            item["owner"], {"id": self.owner.id, "display_name": "Ade", "tier": "novice"}
        )

    def test_blank_display_name_shows_farmer(self):
        make_listing(self.other)
        item = client_for().get(LIST_URL).data["results"][0]
        self.assertEqual(item["owner"]["display_name"], "Farmer")

    def test_list_is_paginated_at_20(self):
        for i in range(21):
            make_listing(self.owner, title=f"Item {i}")
        response = client_for().get(LIST_URL)
        self.assertEqual(response.data["count"], 21)
        self.assertEqual(len(response.data["results"]), 20)

    def test_list_query_count_does_not_grow(self):
        for i in range(2):
            make_listing(make_user(f"a{i}@example.com"))
        with CaptureQueriesContext(connection) as small:
            self.assertEqual(client_for().get(LIST_URL).status_code, 200)
        for i in range(2, 12):
            make_listing(make_user(f"a{i}@example.com"))
        with CaptureQueriesContext(connection) as large:
            self.assertEqual(client_for().get(LIST_URL).status_code, 200)
        self.assertEqual(len(small), len(large))


class ListingDetailTests(ListingTestBase):
    def test_guest_can_view_active_and_sold(self):
        active = make_listing(self.owner)
        sold = make_listing(self.owner, status=Listing.Status.SOLD)
        self.assertEqual(client_for().get(detail_url(active.pk)).status_code, 200)
        self.assertEqual(client_for().get(detail_url(sold.pk)).status_code, 200)

    def test_hidden_listing_is_404_for_guests_and_other_users(self):
        hidden = make_listing(self.owner, status=Listing.Status.HIDDEN)
        self.assertEqual(client_for().get(detail_url(hidden.pk)).status_code, 404)
        self.assertEqual(client_for(self.other).get(detail_url(hidden.pk)).status_code, 404)

    def test_owner_can_view_own_hidden_listing(self):
        hidden = make_listing(self.owner, status=Listing.Status.HIDDEN)
        response = client_for(self.owner).get(detail_url(hidden.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "hidden")

    def test_pending_user_can_read(self):
        pending = make_user("pending@example.com", status=Profile.ApprovalStatus.PENDING)
        listing = make_listing(self.owner)
        self.assertEqual(client_for(pending).get(detail_url(listing.pk)).status_code, 200)


class ListingCreateTests(ListingTestBase):
    def test_approved_user_can_create(self):
        response = client_for(self.owner).post(LIST_URL, listing_payload(), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        listing = Listing.objects.get()
        self.assertEqual(listing.owner, self.owner)
        self.assertEqual(listing.status, Listing.Status.ACTIVE)
        self.assertEqual(response.data["owner"]["id"], self.owner.id)
        self.assertIsNone(response.data["image"])

    def test_text_is_trimmed(self):
        response = client_for(self.owner).post(
            LIST_URL, listing_payload(title="  Fresh yams  ", location=" Ibadan "), format="json"
        )
        self.assertEqual(response.status_code, 201)
        listing = Listing.objects.get()
        self.assertEqual(listing.title, "Fresh yams")
        self.assertEqual(listing.location, "Ibadan")

    def test_length_limits_are_inclusive(self):
        response = client_for(self.owner).post(
            LIST_URL,
            listing_payload(title="t" * 120, description="d" * 2000),
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)

    def test_owner_can_create_hidden_listing(self):
        response = client_for(self.owner).post(
            LIST_URL, listing_payload(status="hidden"), format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Listing.objects.get().status, Listing.Status.HIDDEN)

    def test_guest_gets_401(self):
        response = client_for().post(LIST_URL, listing_payload(), format="json")
        self.assertEqual(response.status_code, 401)

    def test_pending_and_rejected_users_get_403(self):
        for status in (Profile.ApprovalStatus.PENDING, Profile.ApprovalStatus.REJECTED):
            with self.subTest(status=status):
                user = make_user(f"{status}@example.com", status=status)
                response = client_for(user).post(LIST_URL, listing_payload(), format="json")
                self.assertEqual(response.status_code, 403)
        self.assertEqual(Listing.objects.count(), 0)

    def test_user_without_can_sell_gets_clear_403(self):
        user = make_user("nosell@example.com", can_sell=False)
        response = client_for(user).post(LIST_URL, listing_payload(), format="json")
        self.assertEqual(response.status_code, 403)
        self.assertIn("not allowed to create listings", response.data["detail"])
        self.assertEqual(Listing.objects.count(), 0)

    def test_invalid_values_are_rejected(self):
        bad_values = [
            ("title", "   "), ("title", "x" * 121),
            ("description", "  "), ("description", "x" * 2001),
            ("location", "   "),
            ("price", "0"), ("price", "-5"), ("price", "abc"),
            ("price_unit", "bushel"), ("category", "livestock"),
            ("status", "sold"),
        ]
        client = client_for(self.owner)
        for field, value in bad_values:
            with self.subTest(field=field, value=value):
                response = client.post(LIST_URL, listing_payload(**{field: value}), format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
        self.assertEqual(Listing.objects.count(), 0)

    def test_required_fields(self):
        client = client_for(self.owner)
        for field in ("title", "description", "category", "price", "price_unit", "location"):
            with self.subTest(field=field):
                payload = listing_payload()
                del payload[field]
                response = client.post(LIST_URL, payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)


class ListingUpdateTests(ListingTestBase):
    def setUp(self):
        super().setUp()
        self.listing = make_listing(self.owner)

    def test_owner_can_patch(self):
        response = client_for(self.owner).patch(
            detail_url(self.listing.pk), {"price": "1800.00", "title": " New title "}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.price, Decimal("1800.00"))
        self.assertEqual(self.listing.title, "New title")

    def test_owner_and_id_in_body_are_ignored(self):
        response = client_for(self.owner).patch(
            detail_url(self.listing.pk), {"owner": self.other.pk, "id": 999, "title": "X"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.owner, self.owner)
        self.assertNotEqual(self.listing.pk, 999)

    def test_non_owner_gets_403(self):
        response = client_for(self.other).patch(detail_url(self.listing.pk), {"title": "Hack"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.title, "Fresh yams")

    def test_guest_gets_401(self):
        response = client_for().patch(detail_url(self.listing.pk), {"title": "Hack"}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_owner_who_is_no_longer_approved_gets_403(self):
        profile = self.owner.profile
        profile.approval_status = Profile.ApprovalStatus.REJECTED
        profile.save()
        response = client_for(self.owner).patch(detail_url(self.listing.pk), {"title": "X"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_other_users_hidden_listing_is_404(self):
        hidden = make_listing(self.owner, status=Listing.Status.HIDDEN)
        response = client_for(self.other).patch(detail_url(hidden.pk), {"title": "X"}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_put_is_not_allowed(self):
        response = client_for(self.owner).put(detail_url(self.listing.pk), listing_payload(), format="json")
        self.assertEqual(response.status_code, 405)

    def test_owner_can_hide_and_unhide(self):
        client = client_for(self.owner)
        self.assertEqual(client.patch(detail_url(self.listing.pk), {"status": "hidden"}, format="json").status_code, 200)
        self.assertEqual(client_for().get(LIST_URL).data["count"], 0)
        self.assertEqual(client.patch(detail_url(self.listing.pk), {"status": "active"}, format="json").status_code, 200)
        self.assertEqual(client_for().get(LIST_URL).data["count"], 1)

    def test_owner_cannot_set_sold(self):
        response = client_for(self.owner).patch(detail_url(self.listing.pk), {"status": "sold"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("status", response.data)

    def test_sold_listing_status_is_locked_but_other_fields_editable(self):
        sold = make_listing(self.owner, status=Listing.Status.SOLD)
        client = client_for(self.owner)
        locked = client.patch(detail_url(sold.pk), {"status": "active"}, format="json")
        self.assertEqual(locked.status_code, 400)
        self.assertIn("status", locked.data)
        ok = client.patch(detail_url(sold.pk), {"price": "2000"}, format="json")
        self.assertEqual(ok.status_code, 200)
        sold.refresh_from_db()
        self.assertEqual(sold.status, Listing.Status.SOLD)


class ListingDeleteTests(ListingTestBase):
    def test_owner_can_delete(self):
        listing = make_listing(self.owner)
        response = client_for(self.owner).delete(detail_url(listing.pk))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Listing.objects.filter(pk=listing.pk).exists())

    def test_non_owner_gets_403_and_guest_401(self):
        listing = make_listing(self.owner)
        self.assertEqual(client_for(self.other).delete(detail_url(listing.pk)).status_code, 403)
        self.assertEqual(client_for().delete(detail_url(listing.pk)).status_code, 401)
        self.assertTrue(Listing.objects.filter(pk=listing.pk).exists())

    def test_other_users_hidden_listing_is_404(self):
        hidden = make_listing(self.owner, status=Listing.Status.HIDDEN)
        self.assertEqual(client_for(self.other).delete(detail_url(hidden.pk)).status_code, 404)


class MyListingsTests(ListingTestBase):
    def test_guest_gets_401(self):
        self.assertEqual(client_for().get(MINE_URL).status_code, 401)

    def test_returns_only_own_listings_in_every_status(self):
        make_listing(self.owner, title="A", status=Listing.Status.ACTIVE)
        make_listing(self.owner, title="B", status=Listing.Status.HIDDEN)
        make_listing(self.owner, title="C", status=Listing.Status.SOLD)
        make_listing(self.other, title="Not mine")
        response = client_for(self.owner).get(MINE_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual({i["title"] for i in response.data["results"]}, {"A", "B", "C"})

    def test_pending_user_gets_empty_list(self):
        pending = make_user("pending@example.com", status=Profile.ApprovalStatus.PENDING)
        response = client_for(pending).get(MINE_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)


class ListingImageTests(ListingTestBase):
    def create_with_image(self, fmt="JPEG", **image_kwargs):
        response = client_for(self.owner).post(
            LIST_URL, {**listing_payload(), "image": make_image(fmt, **image_kwargs)}, format="multipart"
        )
        self.assertEqual(response.status_code, 201, response.data)
        return Listing.objects.get(pk=response.data["id"])

    def test_allowed_formats_get_uuid_names(self):
        for fmt, ext in (("JPEG", "jpg"), ("PNG", "png"), ("WEBP", "webp")):
            with self.subTest(fmt=fmt):
                listing = self.create_with_image(fmt, name="my holiday photo.jpg" if fmt == "PNG" else None)
                self.assertRegex(listing.image.name, rf"^listings/[0-9a-f]{{32}}\.{ext}$")
                self.assertTrue(default_storage.exists(listing.image.name))

    def test_response_contains_image_url(self):
        listing = self.create_with_image("PNG")
        response = client_for().get(detail_url(listing.pk))
        self.assertIn("/media/listings/", response.data["image"])

    def test_gif_is_rejected(self):
        response = client_for(self.owner).post(
            LIST_URL, {**listing_payload(), "image": make_image("GIF")}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("image", response.data)
        self.assertEqual(Listing.objects.count(), 0)

    def test_non_image_file_is_rejected(self):
        fake = SimpleUploadedFile("evil.jpg", b"not an image at all", content_type="image/jpeg")
        response = client_for(self.owner).post(
            LIST_URL, {**listing_payload(), "image": fake}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("image", response.data)

    def test_image_over_2mb_is_rejected(self):
        big = make_image("PNG", size=(1200, 1200), noise=True)
        self.assertGreater(big.size, 2 * 1024 * 1024)
        response = client_for(self.owner).post(
            LIST_URL, {**listing_payload(), "image": big}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("2 MB", str(response.data["image"]))
        self.assertEqual(Listing.objects.count(), 0)

    def test_orientation_applied_and_exif_stripped(self):
        # 40x30 with EXIF orientation 6 must come out upright as 30x40.
        listing = self.create_with_image("JPEG", size=(40, 30), orientation=6)
        with Image.open(listing.image.path) as stored:
            self.assertEqual(stored.size, (30, 40))
            self.assertEqual(len(stored.getexif()), 0)

    def test_replacing_image_deletes_old_file_after_commit(self):
        listing = self.create_with_image("JPEG")
        old_name = listing.image.name
        with self.captureOnCommitCallbacks(execute=True):
            response = client_for(self.owner).patch(
                detail_url(listing.pk), {"image": make_image("PNG")}, format="multipart"
            )
        self.assertEqual(response.status_code, 200, response.data)
        listing.refresh_from_db()
        self.assertNotEqual(listing.image.name, old_name)
        self.assertTrue(default_storage.exists(listing.image.name))
        self.assertFalse(default_storage.exists(old_name))

    def test_failed_replacement_keeps_old_image(self):
        listing = self.create_with_image("JPEG")
        old_name = listing.image.name
        with self.captureOnCommitCallbacks(execute=True):
            response = client_for(self.owner).patch(
                detail_url(listing.pk), {"image": make_image("GIF")}, format="multipart"
            )
        self.assertEqual(response.status_code, 400)
        listing.refresh_from_db()
        self.assertEqual(listing.image.name, old_name)
        self.assertTrue(default_storage.exists(old_name))

    def test_patch_without_image_keeps_image(self):
        listing = self.create_with_image("JPEG")
        old_name = listing.image.name
        response = client_for(self.owner).patch(detail_url(listing.pk), {"title": "Renamed"}, format="json")
        self.assertEqual(response.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.image.name, old_name)

    def test_removing_image_is_not_supported(self):
        listing = self.create_with_image("JPEG")
        response = client_for(self.owner).patch(detail_url(listing.pk), {"image": None}, format="json")
        self.assertEqual(response.status_code, 400)
        listing.refresh_from_db()
        self.assertTrue(listing.image.name)

    def test_deleting_listing_deletes_image_after_commit(self):
        listing = self.create_with_image("WEBP")
        name = listing.image.name
        with self.captureOnCommitCallbacks(execute=True):
            response = client_for(self.owner).delete(detail_url(listing.pk))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(default_storage.exists(name))