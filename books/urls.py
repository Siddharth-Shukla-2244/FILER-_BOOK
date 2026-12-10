from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import BookViewSet, GenreListView, MyRatingsView, RecommendationsView

router = DefaultRouter()
router.register("books", BookViewSet, basename="book")

urlpatterns = [
    path("genres/", GenreListView.as_view(), name="genre-list"),
    path("recommendations/", RecommendationsView.as_view(), name="recommendations"),
    path("ratings/", MyRatingsView.as_view(), name="my-ratings"),
    path("", include(router.urls)),
]
