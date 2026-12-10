"""Growing the catalogue from Open Library: save-on-open and book details."""

from datetime import timedelta

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.text import slugify

from . import archive, openlibrary
from .models import Author, Book, Genre

DETAILS_MAX_AGE = timedelta(days=30)  # availability changes over time; refresh occasionally
RETRY_AFTER = 5 * 60  # after a failed lookup, do not ask Open Library again for this long
AUTHOR_DEAD_YEARS = 70  # copyright has lapsed in most countries this long after the author's death


def import_work(work_key):
    """Return the local Book for an Open Library work, saving it first if it is new.

    Returns ``(book, created)``. Raises ``OpenLibraryError`` if the work
    cannot be looked up.
    """
    existing = Book.objects.filter(openlibrary_key=work_key).first()
    if existing:
        return existing, False

    doc = openlibrary.work(work_key)
    try:
        with transaction.atomic():
            book = Book.objects.create(
                openlibrary_key=doc["key"],
                title=doc["title"],
                first_publish_year=doc["year"],
                cover_url=openlibrary.cover_url(doc["cover_id"]),
                link=f"{openlibrary.BASE_URL}{doc['key']}",
                edition_count=doc["edition_count"],
                ebook_access=doc["ebook_access"],
                archive_id=doc["archive_id"],
            )
            book.authors.set(
                Author.objects.update_or_create(openlibrary_key=author["key"], defaults={"name": author["name"]})[0]
                for author in doc["authors"]
            )
            book.genres.set(
                Genre.objects.get_or_create(slug=slugify(name), defaults={"name": name})[0] for name in doc["genres"]
            )
            book.refresh_search_vector()
    except IntegrityError:
        # Two people opened the same new book at once; the other request saved it.
        return Book.objects.get(openlibrary_key=work_key), False
    return book, True


def ensure_details(book):
    """Fetch the description and reading availability the first time a book is opened.

    Returns True when the stored details are complete, False when Open
    Library could not be reached (what we already have is still usable).
    """
    if not book.openlibrary_key:
        return True
    fresh = book.details_fetched_at and timezone.now() - book.details_fetched_at < DETAILS_MAX_AGE
    if fresh:
        return True
    retry_key = f"openlibrary:details-failed:{book.pk}"
    if cache.get(retry_key):
        return False
    try:
        book.description = openlibrary.description(book.openlibrary_key)
        doc = openlibrary.work(book.openlibrary_key)
    except openlibrary.OpenLibraryError:
        cache.set(retry_key, True, RETRY_AFTER)
        return False
    book.ebook_access = doc["ebook_access"]
    book.archive_id = doc["archive_id"]
    if book.ebook_access != "public":
        # Open Library has nothing to read; an open scan may still exist on the Internet Archive.
        try:
            found = find_archive_copy(book)
        except openlibrary.OpenLibraryError:
            # Keep the description, but try again later rather than settling for "no copy".
            book.save(update_fields=["description", "ebook_access", "archive_id"])
            cache.set(retry_key, True, RETRY_AFTER)
            return False
        if found:
            book.ebook_access, book.archive_id = "public_archive", found
    book.details_fetched_at = timezone.now()
    book.save(update_fields=["description", "ebook_access", "archive_id", "details_fetched_at"])
    return True


def likely_public_domain(book):
    """True when every listed author is known to have died long enough ago.

    Unknown means "no": a wrong "yes" could show a book that is still
    protected. Open Library's publication years are not used, because they
    are often wrong (a 1936 novel listed as 1899, or a reprint date).
    """
    latest_death = timezone.now().year - AUTHOR_DEAD_YEARS
    authors = list(book.authors.all())
    if not authors:
        return False
    for author in authors:
        died = openlibrary.author_death_year(author.openlibrary_key)
        if died is None or died > latest_death:
            return False
    return True


def find_archive_copy(book):
    """Internet Archive identifier of an open scan of ``book``, or ''."""
    author = book.authors.first()
    if author is None or not likely_public_domain(book):
        return ""
    return archive.find_readable_copy(book.title, author.name)
