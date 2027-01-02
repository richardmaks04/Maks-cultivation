from rest_framework import status
from rest_framework.exceptions import APIException


class ListingLimitReachedError(APIException):
    """The owner already has as many active listings as their tier allows."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "You have reached your active listing limit."
    default_code = "listing_limit_reached"