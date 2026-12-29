from django.db import connection
from django.test.utils import CaptureQueriesContext

from .models import Listing
from .test_listings import LIST_URL, MINE_URL, ListingTestBase, client_for, make_listing


class ListingFilterTests(ListingTestBase):
    def setUp(self):
        super().setUp()
        make_listing(
            self.owner, title="Yellow maize", description="Dry grain",
            location="Ibadan, Oyo", price="500",
        )
        make_listing(
            self.owner, title="Tractor hire", description="Ploughing for maize farms",
            category="service", location="Ilorin, Kwara", price="20000",
        )

    def titles(self, **params):
        response = client_for().get(LIST_URL, params)
        self.assertEqual(response.status_code, 200, response.data)
        return [item["title"] for item in response.data["results"]]

    def test_each_filter(self):
        both = ["Tractor hire", "Yellow maize"]
        cases = [
            ({"q": "MAIZE"}, both),
            ({"q": "maize grain"}, ["Yellow maize"]),
            ({"category": "service"}, ["Tractor hire"]),
            ({"location": "oyo"}, ["Yellow maize"]),
            ({"min_price": "500", "max_price": "500"}, ["Yellow maize"]),
            ({"min_price": "501"}, ["Tractor hire"]),
            ({"q": "maize", "category": "goods"}, ["Yellow maize"]),
            ({"q": "  ", "category": "", "min_price": "", "page_size": "1"}, both),
        ]
        for params, expected in cases:
            with self.subTest(params=params):
                self.assertEqual(self.titles(**params), expected)

    def test_invalid_input_returns_400_with_detail(self):
        cases = [
            {"category": "livestock"},
            {"min_price": "abc"},
            {"min_price": "-1"},
            {"max_price": "NaN"},
            {"max_price": "Infinity"},
            {"max_price": "1" * 20},
            {"min_price": "10", "max_price": "5"},
            {"q": "x" * 101},
        ]
        for params in cases:
            with self.subTest(params=params):
                response = client_for().get(LIST_URL, params)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(response.data), ["detail"])

    def test_hidden_and_sold_never_appear(self):
        for status in (Listing.Status.HIDDEN, Listing.Status.SOLD):
            make_listing(self.owner, title=f"Secret {status}", status=status)
        self.assertEqual(self.titles(q="secret"), [])
        response = client_for(self.owner).get(LIST_URL, {"q": "secret"})
        self.assertEqual(response.data["count"], 0)

    def test_mine_is_not_filtered(self):
        response = client_for(self.owner).get(MINE_URL, {"category": "service"})
        self.assertEqual(response.data["count"], 2)

    def test_query_count_does_not_grow(self):
        with CaptureQueriesContext(connection) as few:
            self.titles(q="maize")
        for i in range(8):
            make_listing(self.other, title=f"maize {i}")
        with CaptureQueriesContext(connection) as many:
            self.titles(q="maize")
        self.assertEqual(len(few), len(many))