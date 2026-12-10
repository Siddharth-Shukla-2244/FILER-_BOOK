"""Hybrid book recommender.

Two signals are blended:

* **Collaborative** (item-to-item): books are similar when the same readers
  liked both. ``sim(a, b) = co_likes / (sqrt(likes_a * likes_b) + SHRINKAGE)``
  (cosine similarity over "liked" sets, damped so that a pair liked by one
  shared reader does not look like a perfect match), and a candidate's score
  is the sum of its similarity to every book the user liked.
* **Content**: the user's ratings are turned into genre and author weights
  (a 5 counts +2, a 1 counts -2), and unread books are scored against them.

Collaborative filtering has nothing to say for a new user or an unrated book,
so content scores cover that gap, and popularity fills in when there is no
signal at all.

Results are computed from a handful of queries and cached as lists of book
ids: a user's recommendations until they next rate a book (or ``USER_TTL``
passes, so other readers' new ratings flow in), and a book's similar titles
for ``SIMILAR_TTL``. That is fine for a catalogue of thousands of books;
beyond that, precompute the item-to-item similarities in a periodic job.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import sqrt

from django.core.cache import cache
from django.db.models import Count, ExpressionWrapper, F, FloatField

from .models import Author, Book, Genre, Rating

LIKE_THRESHOLD = 4  # a rating at or above this counts as "liked"
NEUTRAL_SCORE = 3
COLLABORATIVE_WEIGHT = 0.6
CONTENT_WEIGHT = 0.4
POPULARITY_WEIGHT = 0.05  # tie-breaker only
AUTHOR_BONUS = 1.5
SHRINKAGE = 3  # damps similarities that rest on very few readers

# Bayesian average: a book needs several ratings before its own average
# outweighs the prior, so one 5-star rating does not top the chart.
PRIOR_MEAN = 3.5
PRIOR_WEIGHT = 5

# Results are computed at these sizes, cached, and sliced to the requested limit.
MAX_RECOMMENDATIONS = 50
MAX_SIMILAR = 24
USER_TTL = 5 * 60
SIMILAR_TTL = 10 * 60


@dataclass
class Recommendation:
    book: Book
    score: float
    reason: str


def _user_key(user_id):
    return f"recommender:user:{user_id}"


def invalidate_user(user_id):
    """Drop a user's cached recommendations (called when their ratings change)."""
    cache.delete(_user_key(user_id))


def _cached(key, ttl, limit, compute):
    """Serve ``compute()`` (a list of ``(book_id, score, reason)``) through the cache.

    Only ids are cached; books are re-read so titles and rating stats stay fresh.
    """
    rows = cache.get(key)
    if rows is None:
        rows = compute()
        cache.set(key, rows, ttl)
    rows = rows[:limit]
    books = _fetch([book_id for book_id, _, _ in rows])
    return [Recommendation(books[book_id], score, reason) for book_id, score, reason in rows if book_id in books]


def popular_books():
    """Books ordered by Bayesian-average rating, then by edition count."""
    weighted = ExpressionWrapper(
        (PRIOR_WEIGHT * PRIOR_MEAN + F("rating_avg") * F("rating_count")) / (PRIOR_WEIGHT + F("rating_count")),
        output_field=FloatField(),
    )
    return Book.objects.annotate(popularity=weighted).order_by("-popularity", "-edition_count", "id")


def _normalise(scores):
    top = max(scores.values(), default=0)
    return {key: value / top for key, value in scores.items()} if top > 0 else {}


def _like_counts(book_ids):
    rows = (
        Rating.objects.filter(book_id__in=book_ids, score__gte=LIKE_THRESHOLD)
        .values_list("book_id")
        .annotate(n=Count("id"))
    )
    return dict(rows)


def _co_liked(source_ids, exclude_user_id=None, exclude_book_ids=()):
    """Item-to-item similarities from ``source_ids`` to every co-liked book.

    Returns ``{candidate_id: {source_id: similarity}}``.
    """
    if not source_ids:
        return {}
    fans = Rating.objects.filter(book_id__in=source_ids, score__gte=LIKE_THRESHOLD)
    if exclude_user_id is not None:
        fans = fans.exclude(user_id=exclude_user_id)
    sources_by_user = defaultdict(set)
    for user_id, book_id in fans.values_list("user_id", "book_id"):
        sources_by_user[user_id].add(book_id)
    if not sources_by_user:
        return {}

    co_counts = defaultdict(Counter)  # candidate -> source -> readers who liked both
    others = (
        Rating.objects.filter(user_id__in=sources_by_user.keys(), score__gte=LIKE_THRESHOLD)
        .exclude(book_id__in=set(source_ids) | set(exclude_book_ids))
        .values_list("user_id", "book_id")
    )
    for user_id, candidate_id in others:
        for source_id in sources_by_user[user_id]:
            co_counts[candidate_id][source_id] += 1

    likes = _like_counts(set(co_counts) | set(source_ids))
    return {
        candidate_id: {
            source_id: count / (sqrt(likes[candidate_id] * likes[source_id]) + SHRINKAGE)
            for source_id, count in by_source.items()
        }
        for candidate_id, by_source in co_counts.items()
    }


def _m2m_map(through, field, book_ids=None, related_ids=None):
    """``{book_id: {related_id, ...}}`` read straight from an M2M join table."""
    rows = through.objects.all()
    if book_ids is not None:
        rows = rows.filter(book_id__in=book_ids)
    if related_ids is not None:
        rows = rows.filter(**{f"{field}__in": related_ids})
    result = defaultdict(set)
    for book_id, related_id in rows.values_list("book_id", field):
        result[book_id].add(related_id)
    return result


def _fetch(book_ids):
    books = Book.objects.filter(pk__in=book_ids).prefetch_related("authors", "genres")
    return {book.pk: book for book in books}


def _popularity(book_ids):
    rows = Book.objects.filter(pk__in=book_ids).values_list("pk", "edition_count")
    return _normalise({pk: float(editions) for pk, editions in rows})


def similar_books(book, limit=12):
    """Books like ``book``: shared genres/authors blended with co-likes."""
    return _cached(f"recommender:similar:{book.pk}", SIMILAR_TTL, limit, lambda: _similar_rows(book))


def _similar_rows(book):
    genres = Book.genres.through
    authors = Book.authors.through
    genre_ids = set(book.genres.values_list("id", flat=True))
    author_ids = set(book.authors.values_list("id", flat=True))

    shares_author = set(_m2m_map(authors, "author_id", related_ids=author_ids)) - {book.pk}
    candidate_ids = (set(_m2m_map(genres, "genre_id", related_ids=genre_ids)) | shares_author) - {book.pk}
    candidate_genres = _m2m_map(genres, "genre_id", book_ids=candidate_ids)

    content = {}
    for candidate_id in candidate_ids:
        theirs = candidate_genres.get(candidate_id, set())
        union = genre_ids | theirs
        jaccard = len(genre_ids & theirs) / len(union) if union else 0
        content[candidate_id] = jaccard + (AUTHOR_BONUS if candidate_id in shares_author else 0)

    collaborative = {
        candidate_id: by_source[book.pk] for candidate_id, by_source in _co_liked([book.pk]).items()
    }

    content_n, collaborative_n = _normalise(content), _normalise(collaborative)
    all_ids = set(content_n) | set(collaborative_n)
    popularity = _popularity(all_ids)
    scores = {
        candidate_id: COLLABORATIVE_WEIGHT * collaborative_n.get(candidate_id, 0)
        + CONTENT_WEIGHT * content_n.get(candidate_id, 0)
        + POPULARITY_WEIGHT * popularity.get(candidate_id, 0)
        for candidate_id in all_ids
    }
    top = sorted(scores, key=lambda pk: (-scores[pk], pk))[:MAX_SIMILAR]

    results = []
    for candidate_id in top:
        if candidate_id in shares_author:
            reason = "By the same author"
        elif collaborative_n.get(candidate_id, 0) >= content_n.get(candidate_id, 0) and candidate_id in collaborative_n:
            reason = "Readers who liked this also liked it"
        else:
            reason = "Similar genres"
        results.append((candidate_id, round(scores[candidate_id], 4), reason))
    return results


def recommend_for_user_anonymous(limit=24):
    """No user to personalise for: fall back to popular books."""
    return _popular_recommendations(limit)


def _popular_rows(limit, exclude_ids=()):
    ids = popular_books().exclude(pk__in=exclude_ids).values_list("pk", flat=True)[:limit]
    return [(book_id, 0.0, "Popular with readers") for book_id in ids]


def _popular_recommendations(limit):
    books = popular_books().prefetch_related("authors", "genres")[:limit]
    return [Recommendation(book, 0.0, "Popular with readers") for book in books]


def recommend_for_user(user, limit=24):
    """Personalised recommendations for ``user``; popular books if they have no ratings."""
    return _cached(_user_key(user.pk), USER_TTL, limit, lambda: _user_rows(user))


def _user_rows(user):
    limit = MAX_RECOMMENDATIONS
    my_scores = dict(Rating.objects.filter(user=user).values_list("book_id", "score"))
    if not my_scores:
        return _popular_rows(limit)

    rated_ids = set(my_scores)
    liked_ids = {book_id for book_id, score in my_scores.items() if score >= LIKE_THRESHOLD}

    # --- collaborative: similarity to each liked book, summed ---
    similarities = _co_liked(liked_ids, exclude_user_id=user.pk, exclude_book_ids=rated_ids)
    collaborative = {candidate_id: sum(by_source.values()) for candidate_id, by_source in similarities.items()}

    # --- content: genre and author weights learned from the user's ratings ---
    genres = Book.genres.through
    authors = Book.authors.through
    genre_weight, author_weight = Counter(), Counter()
    rated_genres = _m2m_map(genres, "genre_id", book_ids=rated_ids)
    rated_authors = _m2m_map(authors, "author_id", book_ids=rated_ids)
    for book_id, score in my_scores.items():
        delta = score - NEUTRAL_SCORE
        for genre_id in rated_genres.get(book_id, ()):
            genre_weight[genre_id] += delta
        for author_id in rated_authors.get(book_id, ()):
            author_weight[author_id] += delta

    liked_genres = {genre_id for genre_id, weight in genre_weight.items() if weight > 0}
    liked_authors = {author_id for author_id, weight in author_weight.items() if weight > 0}
    by_liked_author = _m2m_map(authors, "author_id", related_ids=liked_authors)
    candidate_ids = (set(_m2m_map(genres, "genre_id", related_ids=liked_genres)) | set(by_liked_author)) - rated_ids
    candidate_genres = _m2m_map(genres, "genre_id", book_ids=candidate_ids)

    content, best_genre, best_author = {}, {}, {}
    for candidate_id in candidate_ids:
        theirs = candidate_genres.get(candidate_id, set())
        # Disliked genres count against a book; sqrt keeps many-genre books from dominating.
        score = sum(genre_weight.get(g, 0) for g in theirs) / sqrt(len(theirs)) if theirs else 0
        favourite = max(theirs & liked_genres, key=lambda g: genre_weight[g], default=None)
        if favourite is not None:
            best_genre[candidate_id] = favourite
        their_authors = by_liked_author.get(candidate_id)
        if their_authors:
            top_author = max(their_authors, key=lambda a: author_weight[a])
            score += AUTHOR_BONUS * author_weight[top_author]
            best_author[candidate_id] = top_author
        if score > 0:
            content[candidate_id] = score

    # --- blend ---
    collaborative_n, content_n = _normalise(collaborative), _normalise(content)
    all_ids = set(collaborative_n) | set(content_n)
    popularity = _popularity(all_ids)
    scores = {
        candidate_id: COLLABORATIVE_WEIGHT * collaborative_n.get(candidate_id, 0)
        + CONTENT_WEIGHT * content_n.get(candidate_id, 0)
        + POPULARITY_WEIGHT * popularity.get(candidate_id, 0)
        for candidate_id in all_ids
    }
    top = sorted(scores, key=lambda pk: (-scores[pk], pk))[:limit]

    # Names needed to explain each pick.
    source_ids = {max(similarities[pk], key=similarities[pk].get) for pk in top if pk in similarities}
    source_titles = dict(Book.objects.filter(pk__in=source_ids).values_list("pk", "title"))
    genre_names = dict(Genre.objects.values_list("pk", "name"))
    author_names = dict(Author.objects.filter(pk__in=set(best_author.values())).values_list("pk", "name"))

    results = []
    for candidate_id in top:
        cf_part = COLLABORATIVE_WEIGHT * collaborative_n.get(candidate_id, 0)
        content_part = CONTENT_WEIGHT * content_n.get(candidate_id, 0)
        if candidate_id in similarities and cf_part >= content_part:
            source = max(similarities[candidate_id], key=similarities[candidate_id].get)
            reason = f"Readers who liked “{source_titles[source]}” also liked this"
        elif candidate_id in best_author:
            reason = f"More from {author_names[best_author[candidate_id]]}"
        elif candidate_id in best_genre:
            reason = f"Matches your taste in {genre_names[best_genre[candidate_id]]}"
        else:
            reason = "Recommended for you"
        results.append((candidate_id, round(scores[candidate_id], 4), reason))

    if len(results) < limit:
        seen = rated_ids | set(top)
        results += _popular_rows(limit - len(results), exclude_ids=seen)
    return results
