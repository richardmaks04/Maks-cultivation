from rest_framework import status
from rest_framework.exceptions import APIException


class ListingLimitReachedError(APIException):
    """The owner already has as many active listings as their tier allows."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "You have reached your active listing limit."
    default_code = "listing_limit_reached"

class TransactionBlockedError(APIException):
    """The current state of the listing or seller blocks a new transaction."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "A transaction cannot be started on this listing right now."
    default_code = "transaction_blocked"


class OwnListingError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "You cannot start a transaction on your own listing."
    default_code = "own_listing"


class InvalidTransitionError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "This transaction cannot be changed that way."
    default_code = "invalid_transition"


class ListingHasTransactionsError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = (
        "This listing has transactions, so it cannot be deleted. Hide it instead."
    )
    default_code = "listing_has_transactions"