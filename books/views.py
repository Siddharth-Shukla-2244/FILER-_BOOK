from django.db.models import Count, F
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import recommender
from .models import Book, Genre, Rating
from .search import search_books
from .serializers import (
    BookSerializer,
    GenreSerializer,
    RatingInputSerializer,
    RatingSerializer,
    RecommendationSerializer,
)

ORDERINGS = {
    "popular": None,  # handled by recommender.popular_books()
    "rating": [F("rating_avg").desc(), F("rating_count").desc(), "id"],
    "title": ["title", "id"],
    "newest": [F("first_publish_year").desc(nulls_last=True), "id"],
    "oldest": [F("first_publish_year").asc(nulls_last=True), "id"],
}


def user_ratings_for(user, book_ids):
    """``{book_id: score}`` for the books ``user`` has rated among ``book_ids``."""
    if not user.is_authenticated:
        return {}
    return dict(Rating.objects.filter(user=user, book_id__in=book_ids).values_list("book_id", "score"))


def clamp_limit(request, default, maximum=50):
    try:
        return max(1, min(int(request.query_params.get("limit", default)), maximum))
    except ValueError:
        return default


class BookViewSet(viewsets.ReadOnlyModelViewSet):
    """Browse the catalogue.

    Query parameters for the list: ``search`` (prefix-matching full-text
    search over title, authors and genres), ``genre`` (slug), ``ordering``
    (popular | rating | title | newest | oldest), ``page``, ``page_size``.
    """

    serializer_class = BookSerializer

    def get_queryset(self):
        if self.action in ("rating", "similar"):
            return Book.objects.all()  # only the row itself is needed
        if self.action != "list":
            return Book.objects.prefetch_related("authors", "genres")

        params = self.request.query_params
        queryset = recommender.popular_books()
        search = params.get("search", "").strip()
        if search:
            queryset = search_books(queryset, search)
        genre = params.get("genre", "").strip()
        if genre:
            queryset = queryset.filter(genres__slug=genre)

        ordering = ORDERINGS.get(params.get("ordering", ""))
        if ordering:
            queryset = queryset.order_by(*ordering)
        elif search:
            queryset = queryset.order_by("-rank", "-popularity", "-edition_count", "id")
        return queryset.prefetch_related("authors", "genres")

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "user_ratings": getattr(self, "_user_ratings", {})}

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        self._user_ratings = user_ratings_for(request.user, [book.pk for book in page])
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        book = self.get_object()
        self._user_ratings = user_ratings_for(request.user, [book.pk])
        return Response(self.get_serializer(book).data)

    @action(detail=True, permission_classes=[AllowAny])
    def similar(self, request, pk=None):
        limit = clamp_limit(request, 12, maximum=recommender.MAX_SIMILAR)
        results = recommender.similar_books(self.get_object(), limit=limit)
        return Response(serialize_recommendations(request, results))

    @action(detail=True, methods=["put", "delete"], permission_classes=[IsAuthenticated])
    def rating(self, request, pk=None):
        """PUT ``{"score": 1-5}`` to rate (or re-rate) a book; DELETE to clear it."""
        book = self.get_object()
        if request.method == "DELETE":
            # Fetch-then-delete so the post_delete signal refreshes the book's stats.
            for rating in Rating.objects.filter(user=request.user, book=book):
                rating.delete()
            user_rating = None
        else:
            data = RatingInputSerializer(data=request.data)
            data.is_valid(raise_exception=True)
            user_rating = data.validated_data["score"]
            Rating.objects.update_or_create(user=request.user, book=book, defaults={"score": user_rating})
        book.refresh_from_db(fields=["rating_avg", "rating_count"])
        return Response(
            {"user_rating": user_rating, "rating_avg": book.rating_avg, "rating_count": book.rating_count},
            status=status.HTTP_200_OK,
        )


def serialize_recommendations(request, results):
    ratings = user_ratings_for(request.user, [result.book.pk for result in results])
    context = {"request": request, "user_ratings": ratings}
    return RecommendationSerializer(results, many=True, context=context).data


@method_decorator(cache_page(5 * 60), name="dispatch")
class GenreListView(ListAPIView):
    serializer_class = GenreSerializer
    pagination_class = None
    queryset = Genre.objects.annotate(book_count=Count("books")).order_by("name")


class RecommendationsView(APIView):
    """Personalised picks for the signed-in user; popular books for everyone else."""

    permission_classes = [AllowAny]

    def get(self, request):
        limit = clamp_limit(request, 24, maximum=recommender.MAX_RECOMMENDATIONS)
        user = request.user
        if user.is_authenticated:
            results = recommender.recommend_for_user(user, limit=limit)
            personalised = Rating.objects.filter(user=user).exists()
        else:
            results = recommender.recommend_for_user_anonymous(limit)
            personalised = False
        return Response({"personalised": personalised, "results": serialize_recommendations(request, results)})


class MyRatingsView(ListAPIView):
    """The signed-in user's ratings, most recent first."""

    serializer_class = RatingSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            Rating.objects.filter(user=self.request.user)
            .select_related("book")
            .prefetch_related("book__authors", "book__genres")
        )

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "user_ratings": getattr(self, "_user_ratings", {})}

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        self._user_ratings = {rating.book_id: rating.score for rating in page}
        return self.get_paginated_response(self.get_serializer(page, many=True).data)
