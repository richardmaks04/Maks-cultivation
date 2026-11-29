from rest_framework.routers import SimpleRouter

from forum.views import PostViewSet

router = SimpleRouter()
router.register("posts", PostViewSet, basename="post")

urlpatterns = router.urls