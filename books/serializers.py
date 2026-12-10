from rest_framework import serializers

from .models import Book, Genre, Rating


class GenreSerializer(serializers.ModelSerializer):
    book_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Genre
        fields = ["id", "name", "slug", "book_count"]


class BookSerializer(serializers.ModelSerializer):
    authors = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")
    genres = GenreSerializer(many=True, read_only=True)
    user_rating = serializers.SerializerMethodField()

    class Meta:
        model = Book
        fields = [
            "id",
            "title",
            "authors",
            "genres",
            "first_publish_year",
            "cover_url",
            "link",
            "rating_avg",
            "rating_count",
            "user_rating",
            "ebook_access",
        ]

    def get_user_rating(self, book):
        """The requesting user's score, from the ``user_ratings`` context map."""
        return self.context.get("user_ratings", {}).get(book.pk)


class BookDetailsSerializer(serializers.ModelSerializer):
    """The parts of a book that are fetched from Open Library on first open."""

    read_url = serializers.CharField(read_only=True)
    borrow_url = serializers.SerializerMethodField()

    class Meta:
        model = Book
        fields = ["id", "description", "ebook_access", "read_url", "borrow_url"]

    def get_borrow_url(self, book):
        return book.link if book.ebook_access == "borrowable" and not book.read_url else ""


class DiscoverQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=3, max_length=200)
    page = serializers.IntegerField(min_value=1, max_value=10, default=1)


class ImportSerializer(serializers.Serializer):
    openlibrary_key = serializers.RegexField(r"^/works/OL\d{1,12}W$")


class RecommendationSerializer(serializers.Serializer):
    book = BookSerializer()
    score = serializers.FloatField()
    reason = serializers.CharField()


class RatingInputSerializer(serializers.Serializer):
    score = serializers.IntegerField(min_value=1, max_value=5)


class RatingSerializer(serializers.ModelSerializer):
    book = BookSerializer(read_only=True)

    class Meta:
        model = Rating
        fields = ["id", "book", "score", "updated_at"]
