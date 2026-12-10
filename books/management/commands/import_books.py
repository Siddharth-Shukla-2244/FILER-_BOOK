"""Load the book catalogue from the bundled Open Library snapshot.

    python manage.py import_books            # load books/data/openlibrary_books.json
    python manage.py import_books --fetch    # refresh the snapshot from Open Library first

The import is idempotent: books are matched on their Open Library key, so it
can be re-run safely and never touches ratings.
"""

import json
import time
import urllib.request
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from books.models import Author, Book, Genre

SNAPSHOT = Path(__file__).resolve().parents[2] / "data" / "openlibrary_books.json"

# Open Library subject -> genre name shown in the app.
SUBJECTS = {
    "adventure": "Adventure",
    "biography": "Biography",
    "drama": "Drama",
    "fantasy": "Fantasy",
    "historical_fiction": "Historical Fiction",
    "horror": "Horror",
    "humor": "Humor",
    "mystery": "Mystery",
    "poetry": "Poetry",
    "romance": "Romance",
    "science_fiction": "Science Fiction",
    "thriller": "Thriller",
}


def fetch_snapshot(per_subject, stdout):
    """Download the most-published works for each subject and merge them by work."""
    books = {}
    for subject, genre in SUBJECTS.items():
        url = f"https://openlibrary.org/subjects/{subject}.json?limit={per_subject}"
        request = urllib.request.Request(url, headers={"User-Agent": "book-catalog-importer/1.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            works = json.load(response)["works"]
        stdout.write(f"  {genre}: {len(works)} works")
        for work in works:
            record = books.setdefault(
                work["key"],
                {
                    "key": work["key"],
                    "title": work["title"],
                    "authors": [{"key": a["key"], "name": a["name"]} for a in work.get("authors", [])],
                    "genres": [],
                    "year": work.get("first_publish_year"),
                    "cover_id": work.get("cover_id"),
                    "edition_count": work.get("edition_count", 0),
                },
            )
            record["genres"].append(genre)
        time.sleep(1)  # be polite to the public API
    return {"source": "https://openlibrary.org/subjects/", "books": sorted(books.values(), key=lambda b: b["key"])}


def cover_url(cover_id):
    return f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg" if cover_id else ""


class Command(BaseCommand):
    help = "Import books, authors and genres from the Open Library snapshot."

    def add_arguments(self, parser):
        parser.add_argument("--fetch", action="store_true", help="Refresh the snapshot from Open Library first.")
        parser.add_argument("--per-subject", type=int, default=60, help="Works per genre when fetching.")

    def handle(self, *args, **options):
        if options["fetch"]:
            self.stdout.write("Fetching from Open Library...")
            snapshot = fetch_snapshot(options["per_subject"], self.stdout)
            SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
            SNAPSHOT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if not SNAPSHOT.exists():
            raise CommandError(f"{SNAPSHOT} is missing; run with --fetch to download it.")

        records = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["books"]
        created = self.load(records)
        self.stdout.write(
            self.style.SUCCESS(f"Imported {len(records)} books ({created} new, {len(records) - created} updated).")
        )

    @transaction.atomic
    def load(self, records):
        """Upsert the snapshot with a fixed number of statements; returns how many books are new."""
        genres = {
            name: Genre.objects.get_or_create(slug=slugify(name), defaults={"name": name})[0]
            for name in SUBJECTS.values()
        }

        author_names = {a["key"]: a["name"][:255] for record in records for a in record["authors"]}
        Author.objects.bulk_create(
            [Author(openlibrary_key=key, name=name) for key, name in author_names.items()],
            update_conflicts=True,
            unique_fields=["openlibrary_key"],
            update_fields=["name"],
        )
        author_ids = dict(
            Author.objects.filter(openlibrary_key__in=author_names).values_list("openlibrary_key", "id")
        )

        keys = [record["key"] for record in records]
        existing = Book.objects.filter(openlibrary_key__in=keys).count()
        Book.objects.bulk_create(
            [
                Book(
                    openlibrary_key=record["key"],
                    title=record["title"][:500],
                    first_publish_year=record.get("year"),
                    cover_url=cover_url(record.get("cover_id")),
                    link=f"https://openlibrary.org{record['key']}",
                    edition_count=record.get("edition_count") or 0,
                )
                for record in records
            ],
            update_conflicts=True,
            unique_fields=["openlibrary_key"],
            update_fields=["title", "first_publish_year", "cover_url", "link", "edition_count"],
        )
        book_ids = dict(Book.objects.filter(openlibrary_key__in=keys).values_list("openlibrary_key", "id"))

        # Replace the author/genre links of the imported books in bulk.
        book_authors, book_genres = Book.authors.through, Book.genres.through
        book_authors.objects.filter(book_id__in=book_ids.values()).delete()
        book_genres.objects.filter(book_id__in=book_ids.values()).delete()
        book_authors.objects.bulk_create(
            {
                (book_ids[record["key"]], author_ids[a["key"]]): book_authors(
                    book_id=book_ids[record["key"]], author_id=author_ids[a["key"]]
                )
                for record in records
                for a in record["authors"]
            }.values()
        )
        book_genres.objects.bulk_create(
            {
                (book_ids[record["key"]], genres[name].pk): book_genres(
                    book_id=book_ids[record["key"]], genre_id=genres[name].pk
                )
                for record in records
                for name in record["genres"]
                if name in genres
            }.values()
        )

        Book.refresh_search_vectors(Book.objects.filter(pk__in=book_ids.values()))
        return len(records) - existing
