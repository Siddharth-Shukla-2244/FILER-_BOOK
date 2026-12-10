from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count, OuterRef, Q, StringAgg, Subquery, Value
from django.db.models.functions import Coalesce, Round


class Genre(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=80, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Author(models.Model):
    name = models.CharField(max_length=255, db_index=True)
    openlibrary_key = models.CharField(max_length=40, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Book(models.Model):
    title = models.CharField(max_length=500)
    authors = models.ManyToManyField(Author, related_name="books", blank=True)
    genres = models.ManyToManyField(Genre, related_name="books", blank=True)
    first_publish_year = models.SmallIntegerField(null=True, blank=True)
    cover_url = models.URLField(max_length=300, blank=True)
    link = models.URLField(max_length=300, blank=True)
    openlibrary_key = models.CharField(max_length=40, unique=True, null=True, blank=True)
    # Number of known editions: a rating-independent popularity signal.
    edition_count = models.PositiveIntegerField(default=0)

    # Filled in from Open Library the first time the book is opened
    # (see books.catalogue.ensure_details).
    description = models.TextField(blank=True)
    # "public" means the full book is free to read; "" means not checked yet.
    ebook_access = models.CharField(
        max_length=16,
        blank=True,
        choices=[
            ("public", "Free to read"),
            # Open Library has no copy, but an open scan was found on the Internet Archive.
            ("public_archive", "Free to read (Internet Archive)"),
            ("borrowable", "Borrowable"),
            ("printdisabled", "Print-disabled access only"),
            ("no_ebook", "No ebook"),
        ],
    )
    archive_id = models.CharField(max_length=100, blank=True)  # Internet Archive scan identifier
    details_fetched_at = models.DateTimeField(null=True, blank=True, editable=False)

    # Denormalised from Rating (kept in sync by books.signals) so lists can be
    # sorted by rating without aggregating on every request.
    rating_count = models.PositiveIntegerField(default=0)
    rating_avg = models.FloatField(default=0)

    # title (A) + author names (B) + genre names (C); see refresh_search_vector.
    search_vector = SearchVectorField(null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["title", "id"]
        indexes = [
            GinIndex(fields=["search_vector"], name="book_search_gin"),
            models.Index(fields=["-rating_avg", "-rating_count"], name="book_rating_idx"),
            models.Index(fields=["-edition_count"], name="book_editions_idx"),
        ]

    def __str__(self):
        return self.title

    @property
    def read_url(self):
        """Embeddable reader URL, only for books that are free to read in full."""
        from .openlibrary import reader_url

        return reader_url(self.archive_id) if self.ebook_access in ("public", "public_archive") else ""

    def refresh_search_vector(self):
        """Rebuild the full-text document. Call after title/authors/genres change."""
        Book.refresh_search_vectors(Book.objects.filter(pk=self.pk))

    def refresh_rating_stats(self):
        Book.refresh_rating_stats_for(Book.objects.filter(pk=self.pk))

    @staticmethod
    def refresh_search_vectors(books=None):
        """Rebuild ``search_vector`` for ``books`` (default: all) in one UPDATE."""

        def names(model):
            joined = (
                model.objects.filter(books=OuterRef("pk"))
                .order_by()
                .values("books")
                .annotate(text=StringAgg("name", Value(" "), order_by="name"))
                .values("text")
            )
            return Coalesce(Subquery(joined), Value(""), output_field=models.TextField())

        books = Book.objects.all() if books is None else books
        return books.update(
            search_vector=SearchVector("title", weight="A", config="simple")
            + SearchVector(names(Author), weight="B", config="simple")
            + SearchVector(names(Genre), weight="C", config="simple")
        )

    @staticmethod
    def refresh_rating_stats_for(books=None):
        """Recompute ``rating_count``/``rating_avg`` for ``books`` (default: all) in one UPDATE."""
        per_book = Rating.objects.filter(book=OuterRef("pk")).order_by().values("book")
        books = Book.objects.all() if books is None else books
        return books.update(
            rating_count=Coalesce(Subquery(per_book.annotate(n=Count("id")).values("n")), 0),
            rating_avg=Coalesce(
                Subquery(per_book.annotate(avg=Round(Avg("score"), 3)).values("avg")),
                0.0,
                output_field=models.FloatField(),
            ),
        )


class Rating(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings")
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="ratings")
    score = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "book"], name="one_rating_per_user_book"),
            models.CheckConstraint(condition=Q(score__gte=1, score__lte=5), name="rating_score_1_to_5"),
        ]
        indexes = [models.Index(fields=["book", "score"], name="rating_book_score_idx")]

    def __str__(self):
        return f"{self.user} rated {self.book} {self.score}"
