"""Client for the public Open Library API (https://openlibrary.org/developers/api).

Every request goes to the fixed Open Library host with a short timeout, and
work keys are validated before they are put in a URL, so nothing a user
types can make the server call another address.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

from django.core.cache import cache

BASE_URL = "https://openlibrary.org"
USER_AGENT = "book-catalog-importer/1.0"
TIMEOUT = 8  # seconds

WORK_KEY = re.compile(r"^/works/OL\d{1,12}W$")
ARCHIVE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
SEARCH_FIELDS = (
    "key,title,author_name,author_key,first_publish_year,cover_i,edition_count,"
    "ebook_access,ia,lending_identifier_s,subject"
)
EBOOK_ACCESS = {"public", "borrowable", "printdisabled", "no_ebook"}
MAX_AUTHORS = 5
MAX_GENRES = 4
MAX_DESCRIPTION = 6000
SEARCH_TTL = 10 * 60
DOC_TTL = 60 * 60

# Open Library subjects are free text; these words map them onto our genres.
GENRE_KEYWORDS = {
    "Adventure": ["adventure", "adventures"],
    "Biography": ["biography", "biographies", "autobiography", "memoir", "memoirs"],
    "Drama": ["drama", "plays", "tragedies"],
    "Fantasy": ["fantasy", "fairy tales", "magic"],
    "Historical Fiction": ["historical fiction", "historical novel"],
    "Horror": ["horror", "ghost stories", "vampires"],
    "Humor": ["humor", "humour", "humorous", "comedy", "satire"],
    "Mystery": ["mystery", "detective", "crime"],
    "Poetry": ["poetry", "poems"],
    "Romance": ["romance", "love stories"],
    "Science Fiction": ["science fiction", "sci-fi"],
    "Thriller": ["thriller", "thrillers", "suspense"],
}
_GENRE_PATTERNS = {
    genre: re.compile(r"\b(?:" + "|".join(re.escape(word) for word in words) + r")\b")
    for genre, words in GENRE_KEYWORDS.items()
}


class OpenLibraryError(Exception):
    """Open Library could not be reached or returned something unusable."""


def is_work_key(value):
    return isinstance(value, str) and bool(WORK_KEY.match(value))


def _get_json(path, params=None):
    return fetch_json(BASE_URL + path, params)


def fetch_json(url, params=None):
    """GET a JSON document from a fixed, trusted URL (never one built from user input)."""
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.load(response)
    except (urllib.error.URLError, OSError, ValueError) as error:  # includes timeouts and bad JSON
        raise OpenLibraryError(str(error)) from error


def genres_for(subjects):
    """Our genre names for a list of Open Library subjects, most-mentioned first."""
    counts = Counter()
    for subject in subjects or []:
        if isinstance(subject, str):
            text = subject.lower()
            counts.update(genre for genre, pattern in _GENRE_PATTERNS.items() if pattern.search(text))
    return [genre for genre, _ in counts.most_common(MAX_GENRES)]


def _as_int(value, low, high):
    return value if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high else None


def normalise(doc):
    """Reduce a search result to the fields we store, or None if it is unusable.

    Open Library data is user-edited, so every field is type-checked and
    bounded rather than trusted.
    """
    if not isinstance(doc, dict):
        return None
    key, title = doc.get("key"), doc.get("title")
    if not is_work_key(key) or not isinstance(title, str) or not title.strip():
        return None

    authors, seen = [], set()
    names, keys = doc.get("author_name") or [], doc.get("author_key") or []
    for author_key, name in zip(keys, names):
        if isinstance(author_key, str) and isinstance(name, str) and name.strip() and author_key not in seen:
            seen.add(author_key)
            authors.append({"key": f"/authors/{author_key}"[:40], "name": name.strip()[:255]})
        if len(authors) == MAX_AUTHORS:
            break

    access = doc.get("ebook_access")
    archive_id = doc.get("lending_identifier_s") or next(iter(doc.get("ia") or []), "")
    return {
        "key": key,
        "title": title.strip()[:500],
        "authors": authors,
        "year": _as_int(doc.get("first_publish_year"), -5000, 3000),
        "cover_id": _as_int(doc.get("cover_i"), 1, 10**12),
        "edition_count": _as_int(doc.get("edition_count"), 0, 10**9) or 0,
        "ebook_access": access if access in EBOOK_ACCESS else "no_ebook",
        "archive_id": archive_id if isinstance(archive_id, str) and ARCHIVE_ID.match(archive_id) else "",
        "genres": genres_for(doc.get("subject")),
    }


def search(query, page=1, limit=24):
    """Search every book on Open Library. Returns ``(total, [normalised docs])``."""
    query = " ".join(query.split())[:200]
    cache_key = "openlibrary:search:" + urllib.parse.quote(f"{query.lower()}|{page}|{limit}", safe="")
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    data = _get_json("/search.json", {"q": query, "page": page, "limit": limit, "fields": SEARCH_FIELDS})
    if not isinstance(data, dict):
        raise OpenLibraryError("unexpected search response")
    docs = [doc for doc in map(normalise, data.get("docs") or []) if doc]
    result = (_as_int(data.get("numFound"), 0, 10**9) or len(docs), docs)
    cache.set(cache_key, result, SEARCH_TTL)
    # Remember each result so opening one does not need a second lookup.
    cache.set_many({_doc_key(doc["key"]): doc for doc in docs}, DOC_TTL)
    return result


def _doc_key(work_key):
    return "openlibrary:doc:" + work_key


def work(work_key):
    """The normalised record for one work, from cache or a lookup by key."""
    if not is_work_key(work_key):
        raise OpenLibraryError("invalid work key")
    doc = cache.get(_doc_key(work_key))
    if doc is None:
        data = _get_json("/search.json", {"q": f"key:{work_key}", "limit": 1, "fields": SEARCH_FIELDS})
        docs = data.get("docs") if isinstance(data, dict) else None
        doc = normalise(docs[0]) if docs else None
        if doc is None or doc["key"] != work_key:
            raise OpenLibraryError("work not found")
        cache.set(_doc_key(work_key), doc, DOC_TTL)
    return doc


def description(work_key):
    """The work's description as plain text ('' when it has none)."""
    if not is_work_key(work_key):
        raise OpenLibraryError("invalid work key")
    data = _get_json(f"{work_key}.json")
    value = data.get("description") if isinstance(data, dict) else None
    if isinstance(value, dict):  # {"type": "/type/text", "value": "..."}
        value = value.get("value")
    return _plain_text(value)[:MAX_DESCRIPTION] if isinstance(value, str) else ""


def _plain_text(markdown):
    """Open Library descriptions are light Markdown; we display plain text."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", markdown)  # [label](url) -> label
    text = re.sub(r"\[([^\]]*)\]\[[^\]]*\]", r"\1", text)  # [label][1] -> label
    text = re.sub(r"(?m)^\s*\[[^\]]+\]:\s*\S+.*$", "", text)  # [1]: http://... reference lines
    text = re.sub(r"(\*\*|__|\*)(?=\S)(.+?)(?<=\S)\1", r"\2", text)  # **bold**, *italic*
    text = re.sub(r"\r\n?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def author_death_year(author_key):
    """The year an author died according to Open Library, or None if unknown."""
    if not isinstance(author_key, str) or not re.match(r"^/authors/OL\d{1,12}A$", author_key):
        return None
    cache_key = "openlibrary:death:" + author_key
    cached = cache.get(cache_key)
    if cached is not None:
        return cached or None
    data = _get_json(f"{author_key}.json")
    value = data.get("death_date") if isinstance(data, dict) else None
    years = re.findall(r"\b(\d{3,4})\b", value) if isinstance(value, str) else []
    year = int(years[-1]) if years else None  # "8 October 1936" -> 1936
    cache.set(cache_key, year or 0, DOC_TTL)
    return year


def cover_url(cover_id):
    return f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg" if cover_id else ""


def reader_url(archive_id):
    """Internet Archive's embeddable book reader for a scanned book."""
    return f"https://archive.org/embed/{archive_id}" if archive_id and ARCHIVE_ID.match(archive_id) else ""
