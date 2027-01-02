from decimal import Decimal
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from accounts.models import Profile

from . import services
from .exceptions import (
    InvalidTransitionError,
    ListingHasTransactionsError,
    OwnListingError,
    TransactionBlockedError,
)
from .models import Listing, Transaction
from .test_listings import (
    ListingTestBase, client_for, detail_url, make_listing, make_user,
)

S = Transaction.Status
PRICE = Decimal("5000.00")
HOOK = "marketplace.services.notify_transaction_completed"


class Base(ListingTestBase):
    def setUp(self):
        super().setUp()
        self.seller, self.buyer = self.owner, self.other
        self.staff = make_user("staff@example.com")
        self.staff.is_staff = True
        self.staff.save()

    def deal(self, status=S.AGREED, listing=None, **extra):
        return Transaction.objects.create(
            listing=listing or make_listing(self.seller),
            buyer=self.buyer, seller=self.seller,
            agreed_price=PRICE, status=status, **extra,
        )

    def start(self, listing, buyer=None, price=PRICE):
        return services.start_transaction(
            listing=listing, buyer=buyer or self.buyer, agreed_price=price
        )


class TransitionTests(Base):
    def actions(self):
        return {
            "confirm": lambda d: services.confirm_transaction(deal=d, user=self.buyer),
            "cancel": lambda d: services.cancel_transaction(deal=d, user=self.seller),
            "dispute": lambda d: services.dispute_transaction(deal=d, user=self.buyer),
            "complete": lambda d: services.resolve_as_completed(deal=d, moderator=self.staff),
            "void": lambda d: services.resolve_as_cancelled(deal=d, moderator=self.staff),
        }

    def test_every_status_and_action(self):
        allowed = {
            (S.AGREED, "confirm"): S.AGREED,
            (S.AGREED, "cancel"): S.CANCELLED,
            (S.AGREED, "dispute"): S.DISPUTED,
            (S.DISPUTED, "complete"): S.COMPLETED,
            (S.DISPUTED, "void"): S.CANCELLED,
        }
        for status in S.values:
            for name, action in self.actions().items():
                with self.subTest(status=status, action=name):
                    deal = self.deal(status)
                    expected = allowed.get((status, name))
                    if expected is None:
                        with self.assertRaises(InvalidTransitionError):
                            action(deal)
                        expected = status
                    else:
                        action(deal)
                    deal.refresh_from_db()
                    self.assertEqual(deal.status, expected)

    def test_second_confirmation_completes_in_either_order(self):
        for first, second in ((self.buyer, self.seller), (self.seller, self.buyer)):
            with self.subTest(first=first.email):
                deal = self.deal()
                services.confirm_transaction(deal=deal, user=first)
                self.assertEqual(deal.status, S.AGREED)
                services.confirm_transaction(deal=deal, user=second)
                self.assertEqual(deal.status, S.COMPLETED)

    def test_repeat_confirm_is_rejected(self):
        deal = self.deal()
        services.confirm_transaction(deal=deal, user=self.buyer)
        with self.assertRaises(InvalidTransitionError):
            services.confirm_transaction(deal=deal, user=self.buyer)

    def test_stale_object_cannot_win(self):
        deal = self.deal()
        stale = Transaction.objects.get(pk=deal.pk)
        services.dispute_transaction(deal=deal, user=self.buyer)
        with self.assertRaises(InvalidTransitionError):
            services.cancel_transaction(deal=stale, user=self.seller)

    def test_completion_marks_only_goods_sold(self):
        for category, expected in (
            ("goods", "sold"), ("service", "active"), ("equipment", "active")
        ):
            with self.subTest(category=category):
                listing = make_listing(self.seller, category=category)
                deal = self.deal(S.DISPUTED, listing=listing)
                services.resolve_as_completed(deal=deal, moderator=self.staff)
                listing.refresh_from_db()
                self.assertEqual(listing.status, expected)

    def test_hook_runs_once_after_completion(self):
        deal = self.deal(buyer_confirmed=True)
        with patch(HOOK) as hook:
            with self.captureOnCommitCallbacks(execute=True):
                services.confirm_transaction(deal=deal, user=self.seller)
        hook.assert_called_once_with(deal.pk)

    def test_hook_does_not_run_on_cancel(self):
        with patch(HOOK) as hook:
            with self.captureOnCommitCallbacks(execute=True):
                services.cancel_transaction(deal=self.deal(), user=self.buyer)
        hook.assert_not_called()

    def test_outsiders_cannot_act(self):
        outsider = make_user("outsider@example.com")
        with self.assertRaises(PermissionDenied):
            services.cancel_transaction(deal=self.deal(), user=outsider)
        with self.assertRaises(PermissionDenied):
            services.resolve_as_cancelled(deal=self.deal(S.DISPUTED), moderator=outsider)

    def test_staff_cannot_resolve_their_own_deal(self):
        self.buyer.is_staff = True
        self.buyer.save()
        with self.assertRaises(PermissionDenied):
            services.resolve_as_completed(deal=self.deal(S.DISPUTED), moderator=self.buyer)


class StartTests(Base):
    def test_start(self):
        deal = self.start(make_listing(self.seller))
        self.assertEqual((deal.status, deal.seller), (S.AGREED, self.seller))

    def test_unapproved_buyer(self):
        pending = make_user("p@example.com", status=Profile.ApprovalStatus.PENDING)
        with self.assertRaises(PermissionDenied):
            self.start(make_listing(self.seller), buyer=pending)

    def test_own_listing(self):
        with self.assertRaises(OwnListingError):
            self.start(make_listing(self.seller), buyer=self.seller)

    def test_hidden_is_not_found_and_sold_is_blocked(self):
        with self.assertRaises(NotFound):
            self.start(make_listing(self.seller, status="hidden"))
        with self.assertRaises(TransactionBlockedError):
            self.start(make_listing(self.seller, status="sold"))

    def test_seller_who_cannot_sell(self):
        listing = make_listing(self.seller)
        for change in ({"can_sell": False}, {"can_sell": True, "approval_status": "rejected"}):
            with self.subTest(change=change):
                Profile.objects.filter(user=self.seller).update(**change)
                with self.assertRaises(TransactionBlockedError):
                    self.start(listing)

    def test_bad_price(self):
        for price in (Decimal("0"), Decimal("-1"), Decimal("NaN")):
            with self.subTest(price=price):
                with self.assertRaises(ValidationError):
                    self.start(make_listing(self.seller), price=price)

    def test_goods_allow_one_open_deal(self):
        listing = make_listing(self.seller)
        deal = self.start(listing)
        second = make_user("second@example.com")
        with self.assertRaises(TransactionBlockedError):
            self.start(listing, buyer=second)
        services.cancel_transaction(deal=deal, user=self.seller)
        self.start(listing, buyer=second)

    def test_services_allow_one_open_deal_per_buyer(self):
        listing = make_listing(self.seller, category="service")
        self.start(listing)
        with self.assertRaises(TransactionBlockedError):
            self.start(listing)
        self.start(listing, buyer=make_user("second@example.com"))

    def test_database_blocks_duplicate_open_deal(self):
        deal = self.deal()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.deal(listing=deal.listing)


class DeleteAndUpdateTests(Base):
    def test_listing_with_any_transaction_cannot_be_deleted(self):
        for status in S.values:
            with self.subTest(status=status):
                listing = self.deal(status).listing
                response = client_for(self.seller).delete(detail_url(listing.pk))
                self.assertEqual(response.status_code, 409)
                self.assertTrue(Listing.objects.filter(pk=listing.pk).exists())

    def test_protected_error_backstop(self):
        listing = make_listing(self.seller)
        with patch.object(Listing, "delete", side_effect=ProtectedError("x", set())):
            with self.assertRaises(ListingHasTransactionsError):
                services.delete_listing(listing)

    def test_stale_update_cannot_revive_a_sold_listing(self):
        listing = make_listing(self.seller)
        Listing.objects.filter(pk=listing.pk).update(status="sold")
        with self.assertRaises(ValidationError):
            services.update_listing(listing=listing, data={"status": "active"})