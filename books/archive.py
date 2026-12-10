"""Find a freely readable scan on the Internet Archive for a book that Open
Library has no copy of (common for non-English titles such as Hindi novels).

Uploads on archive.org are made by the public, so two guards apply:

* the caller only asks for books that are very likely out of copyright
  (see ``books.catalogue.likely_public_domain``);
* a result is accepted only if its title is essentially the book's title and
  its creator matches the author, and it is not a lending-only item.
"""

import re

from . import openlibrary

SEARCH_URL = "https://archive.org/advancedsearch.php"
ROWS = 10
MAX_EXTRA_WORDS = 2
# Words uploaders add around a title that do not make it a different book.
NOISE = {
    "a", "an", "and", "the", "of", "by", "in", "book", "novel", "pdf", "complete", "full", "edition",
    "hindi", "english", "urdu", "bengali", "marathi", "tamil", "telugu", "gujarati", "sanskrit", "translation",
    "upanyas", "vol", "volume", "part",
}  # fmt: skip
_WORD = re.compile(r"[^\W_]+")


def _words(text):
    return [word for word in _WORD.findall(text.lower()) if len(word) > 1 or word.isdigit()]


def _search(params):
    """Run an archive.org search; separate so tests can replace the network call."""
    data = openlibrary.fetch_json(SEARCH_URL, params)
    docs = data.get("response", {}).get("docs") if isinstance(data, dict) else None
    return docs if isinstance(docs, list) else []


def is_same_book(candidate_title, title, author):
    title_words, candidate_words = set(_words(title)) - NOISE, set(_words(candidate_title))
    if not title_words or not title_words <= candidate_words:
        return False
    extra = candidate_words - title_words - set(_words(author)) - NOISE
    return len(extra) <= MAX_EXTRA_WORDS


def find_readable_copy(title, author):
    """Identifier of the most-downloaded open scan of the book, or ''.

    Raises ``OpenLibraryError`` if archive.org cannot be reached.
    """
    title_words, author_words = [w for w in _words(title) if w not in NOISE], _words(author)
    if not title_words or not author_words:
        return ""
    query = (
        f"title:({' AND '.join(title_words[:8])}) AND creator:({' AND '.join(author_words[:4])}) "
        "AND mediatype:texts AND -access-restricted-item:true AND -collection:(inlibrary OR printdisabled)"
    )
    docs = _search(
        {"q": query, "fl[]": ["identifier", "title"], "sort[]": "downloads desc", "rows": ROWS, "output": "json"}
    )
    for doc in docs:
        identifier, found = (doc.get("identifier"), doc.get("title")) if isinstance(doc, dict) else (None, None)
        if (
            isinstance(identifier, str)
            and openlibrary.ARCHIVE_ID.match(identifier)
            and isinstance(found, str)
            and is_same_book(found, title, author)
        ):
            return identifier
    return ""
