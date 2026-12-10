from django.contrib import admin

from .models import Author, Book, Genre, Rating


@admin.register(Genre)
class GenreAdmin(admin.ModelAdmin):
    list_display = ["name", "slug"]
    prepopulated_fields = {"slug": ["name"]}
    search_fields = ["name"]


@admin.register(Author)
class AuthorAdmin(admin.ModelAdmin):
    list_display = ["name", "openlibrary_key"]
    search_fields = ["name"]


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ["title", "first_publish_year", "rating_avg", "rating_count", "edition_count"]
    list_filter = ["ebook_access", "genres"]
    search_fields = ["title", "authors__name"]
    autocomplete_fields = ["authors", "genres"]
    readonly_fields = ["rating_avg", "rating_count", "details_fetched_at", "created_at"]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # Authors/genres are saved after the book itself, so index here.
        form.instance.refresh_search_vector()


@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    list_display = ["user", "book", "score", "updated_at"]
    list_filter = ["score"]
    search_fields = ["user__username", "book__title"]
    autocomplete_fields = ["book"]
    raw_id_fields = ["user"]
