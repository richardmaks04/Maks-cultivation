from accounts.models import Profile

from .models import Listing
from .test_listings import (
    LIST_URL,
    ListingTestBase,
    client_for,
    detail_url,
    listing_payload,
    make_listing,
)


class ListingLimitTests(ListingTestBase):
    def fill(self, count, **extra):
        return [make_listing(self.owner, **extra) for _ in range(count)]

    def set_tier(self, tier):
        Profile.objects.filter(user=self.owner).update(tier=tier)

    def create(self, **extra):
        return client_for(self.owner).post(
            LIST_URL, listing_payload(**extra), format="json"
        )

    def patch(self, listing, **data):
        return client_for(self.owner).patch(
            detail_url(listing.pk), data, format="json"
        )

    def test_novice_is_limited_to_three(self):
        self.fill(2)
        self.assertEqual(self.create().status_code, 201)
        response = self.create()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["detail"].code, "listing_limit_reached")
        self.assertEqual(Listing.objects.count(), 3)

    def test_intermediate_is_limited_to_ten(self):
        self.set_tier(Profile.Tier.INTERMEDIATE)
        self.fill(9)
        self.assertEqual(self.create().status_code, 201)
        self.assertEqual(self.create().status_code, 409)

    def test_expert_is_unlimited(self):
        self.set_tier(Profile.Tier.EXPERT)
        self.fill(10)
        self.assertEqual(self.create().status_code, 201)

    def test_hidden_and_sold_do_not_count(self):
        self.fill(3, status=Listing.Status.HIDDEN)
        self.fill(3, status=Listing.Status.SOLD)
        self.assertEqual(self.create().status_code, 201)

    def test_can_create_hidden_at_the_limit(self):
        self.fill(3)
        self.assertEqual(self.create(status="hidden").status_code, 201)

    def test_cannot_activate_a_hidden_listing_at_the_limit(self):
        self.fill(3)
        hidden = make_listing(self.owner, status=Listing.Status.HIDDEN)
        self.assertEqual(self.patch(hidden, status="active").status_code, 409)
        hidden.refresh_from_db()
        self.assertEqual(hidden.status, Listing.Status.HIDDEN)

    def test_hiding_one_frees_a_slot(self):
        first = self.fill(3)[0]
        hidden = make_listing(self.owner, status=Listing.Status.HIDDEN)
        self.assertEqual(self.patch(first, status="hidden").status_code, 200)
        self.assertEqual(self.patch(hidden, status="active").status_code, 200)

    def test_over_the_limit_can_still_edit_active_listings(self):
        first = self.fill(5)[0]
        response = self.patch(first, title="Edited", status="active")
        self.assertEqual(response.status_code, 200)