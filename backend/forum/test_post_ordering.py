from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from forum.factories import make_post, make_user
from forum.models import Post


class PostOrderingTests(APITestCase):
    def test_list_is_newest_first(self):
        author = make_user("author@example.com")
        a, b, c = (make_post(author, title=t) for t in "abc")
        now = timezone.now()
        for post, age in ((b, 1), (c, 2), (a, 3)):
            Post.objects.filter(pk=post.pk).update(created_at=now - timedelta(days=age))

        results = self.client.get(reverse("post-list")).data["results"]
        self.assertEqual([p["title"] for p in results], ["b", "c", "a"])