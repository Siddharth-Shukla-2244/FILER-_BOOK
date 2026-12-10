import re

from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import F, FloatField, Value

_WORD = re.compile(r"[^\W_]+")
MAX_TERMS = 8


def build_query(text):
    """Turn free text into a prefix-matching tsquery, or None if it has no words.

    Every word must match, and each matches as a prefix ("sherl" finds
    "Sherlock"), which suits search-as-you-type. Only letters and digits are
    kept, so user input can never inject tsquery operators.
    """
    terms = _WORD.findall(text.lower())[:MAX_TERMS]
    if not terms:
        return None
    return SearchQuery(" & ".join(f"{term}:*" for term in terms), search_type="raw", config="simple")


def search_books(queryset, text):
    """Filter to books matching ``text`` and annotate each with a ``rank``."""
    query = build_query(text)
    if query is None:
        return queryset.none().annotate(rank=Value(0.0, output_field=FloatField()))
    return queryset.filter(search_vector=query).annotate(rank=SearchRank(F("search_vector"), query))
