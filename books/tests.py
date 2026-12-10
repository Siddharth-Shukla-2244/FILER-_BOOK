from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APITestCase

from . import recommender
from .models import Author, Book, Genre, Rating

User = get_user_model()


def make_book(title, genres=(), authors=(), editions=0):
    book = Book.objects.create(title=title, edition_count=editions)
    book.genres.set(genres)
    book.authors.set(authors)
    book.refresh_search_vector()
    return book


class CatalogueMixin:
    """Two clear taste clusters: fantasy readers and mystery readers."""

    def setUp(self):
        cache.clear()  # cached recommendations must not leak between tests

    @classmethod
    def setUpTestData(cls):
        cls.fantasy = Genre.objects.create(name="Fantasy", slug="fantasy")
        cls.mystery = Genre.objects.create(name="Mystery", slug="mystery")
        cls.doyle = Author.objects.create(name="Arthur Conan Doyle")
        cls.tolkien = Author.objects.create(name="J. R. R. Tolkien")

        cls.hobbit = make_book("The Hobbit", [cls.fantasy], [cls.tolkien], editions=50)
        cls.rings = make_book("The Lord of the Rings", [cls.fantasy], [cls.tolkien], editions=40)
        cls.earthsea = make_book("A Wizard of Earthsea", [cls.fantasy], editions=10)
        cls.hound = make_book("The Hound of the Baskervilles", [cls.mystery], [cls.doyle], editions=30)
        cls.study = make_book("A Study in Scarlet", [cls.mystery], [cls.doyle], editions=20)
        cls.moonstone = make_book("The Moonstone", [cls.mystery], editions=5)

        cls.fans = [User.objects.create_user(f"fantasy_fan_{i}", password="pw-for-tests-1") for i in range(3)]
        for fan in cls.fans:
            for book in (cls.hobbit, cls.rings, cls.earthsea):
                Rating.objects.create(user=fan, book=book, score=5)
            Rating.objects.create(user=fan, book=cls.hound, score=2)
        cls.sleuths = [User.objects.create_user(f"sleuth_{i}", password="pw-for-tests-1") for i in range(3)]
        for sleuth in cls.sleuths:
            for book in (cls.hound, cls.study, cls.moonstone):
                Rating.objects.create(user=sleuth, book=book, score=5)

        cls.reader = User.objects.create_user("reader", password="pw-for-tests-1")


class RatingStatsTests(CatalogueMixin, APITestCase):
    def test_stats_follow_ratings(self):
        self.hobbit.refresh_from_db()
        self.assertEqual((self.hobbit.rating_count, self.hobbit.rating_avg), (3, 5.0))

        rating = Rating.objects.create(user=self.reader, book=self.hobbit, score=1)
        self.hobbit.refresh_from_db()
        self.assertEqual((self.hobbit.rating_count, self.hobbit.rating_avg), (4, 4.0))

        rating.delete()
        self.hobbit.refresh_from_db()
        self.assertEqual((self.hobbit.rating_count, self.hobbit.rating_avg), (3, 5.0))


class RecommenderTests(CatalogueMixin, APITestCase):
    def test_new_user_gets_popular_books(self):
        results = recommender.recommend_for_user(self.reader, limit=3)
        self.assertEqual(len(results), 3)
        self.assertTrue(all(r.reason == "Popular with readers" for r in results))

    def test_collaborative_signal_follows_similar_readers(self):
        Rating.objects.create(user=self.reader, book=self.hobbit, score=5)
        results = recommender.recommend_for_user(self.reader, limit=2)
        self.assertEqual({r.book for r in results}, {self.rings, self.earthsea})
        self.assertIn("The Hobbit", results[0].reason)

    def test_rated_books_are_never_recommended(self):
        Rating.objects.create(user=self.reader, book=self.hobbit, score=5)
        Rating.objects.create(user=self.reader, book=self.hound, score=1)
        recommended = {r.book for r in recommender.recommend_for_user(self.reader, limit=10)}
        self.assertFalse({self.hobbit, self.hound} & recommended)

    def test_content_signal_works_without_other_readers(self):
        Rating.objects.exclude(user=self.reader).delete()
        Rating.objects.create(user=self.reader, book=self.hound, score=5)
        results = recommender.recommend_for_user(self.reader, limit=2)
        self.assertEqual(results[0].book, self.study)
        self.assertEqual(results[0].reason, "More from Arthur Conan Doyle")
        self.assertEqual(results[1].book, self.moonstone)
        self.assertEqual(results[1].reason, "Matches your taste in Mystery")

    def test_disliked_genre_is_not_recommended_on_content(self):
        Rating.objects.exclude(user=self.reader).delete()
        Rating.objects.create(user=self.reader, book=self.hound, score=1)
        Rating.objects.create(user=self.reader, book=self.hobbit, score=5)
        top = recommender.recommend_for_user(self.reader, limit=2)
        self.assertEqual({r.book for r in top}, {self.rings, self.earthsea})

    def test_similar_books(self):
        results = recommender.similar_books(self.hound, limit=2)
        self.assertEqual(results[0].book, self.study)
        self.assertEqual(results[0].reason, "By the same author")
        self.assertEqual(results[1].book, self.moonstone)
        self.assertNotIn(self.hound, [r.book for r in recommender.similar_books(self.hound)])


@override_settings(
    REST_FRAMEWORK={
        "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.TokenAuthentication"],
        "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticatedOrReadOnly"],
        "DEFAULT_PAGINATION_CLASS": "books.pagination.BookPagination",
    }
)
class ApiTests(CatalogueMixin, APITestCase):
    def titles(self, response):
        return [book["title"] for book in response.data["results"]]

    def test_list_is_public_and_paginated(self):
        response = self.client.get("/api/books/", {"page_size": 4})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 6)
        self.assertEqual(len(response.data["results"]), 4)
        self.assertIsNone(response.data["results"][0]["user_rating"])

    def test_search_matches_prefixes_of_title_and_author(self):
        self.assertEqual(self.titles(self.client.get("/api/books/", {"search": "hob"})), ["The Hobbit"])
        self.assertCountEqual(
            self.titles(self.client.get("/api/books/", {"search": "conan doy"})),
            ["The Hound of the Baskervilles", "A Study in Scarlet"],
        )
        self.assertEqual(self.titles(self.client.get("/api/books/", {"search": "zzzz"})), [])

    def test_search_ignores_query_operators(self):
        response = self.client.get("/api/books/", {"search": "hobbit' | !(:*) & <->"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.titles(response), ["The Hobbit"])
        self.assertEqual(self.client.get("/api/books/", {"search": "&|!"}).data["count"], 0)

    def test_genre_filter_and_ordering(self):
        response = self.client.get("/api/books/", {"genre": "mystery", "ordering": "title"})
        self.assertEqual(
            self.titles(response), ["A Study in Scarlet", "The Hound of the Baskervilles", "The Moonstone"]
        )

    def test_genres_include_counts(self):
        response = self.client.get("/api/genres/")
        self.assertEqual({g["slug"]: g["book_count"] for g in response.data}, {"fantasy": 3, "mystery": 3})

    def test_rating_requires_login(self):
        response = self.client.put(f"/api/books/{self.hobbit.pk}/rating/", {"score": 5}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_rate_rerate_and_clear(self):
        self.client.force_authenticate(self.reader)
        url = f"/api/books/{self.moonstone.pk}/rating/"

        response = self.client.put(url, {"score": 1}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"user_rating": 1, "rating_avg": 4.0, "rating_count": 4})

        self.client.put(url, {"score": 5}, format="json")
        self.assertEqual(Rating.objects.filter(user=self.reader).count(), 1)
        self.assertEqual(self.client.get(f"/api/books/{self.moonstone.pk}/").data["user_rating"], 5)
        self.assertEqual(self.client.get("/api/ratings/").data["results"][0]["score"], 5)

        response = self.client.delete(url)
        self.assertEqual(response.data, {"user_rating": None, "rating_avg": 5.0, "rating_count": 3})

    def test_invalid_scores_are_rejected(self):
        self.client.force_authenticate(self.reader)
        for score in (0, 6, "great", None):
            response = self.client.put(f"/api/books/{self.hobbit.pk}/rating/", {"score": score}, format="json")
            self.assertEqual(response.status_code, 400, score)
        self.assertFalse(Rating.objects.filter(user=self.reader).exists())

    def test_recommendations_endpoint(self):
        anonymous = self.client.get("/api/recommendations/", {"limit": 3})
        self.assertFalse(anonymous.data["personalised"])
        self.assertEqual(len(anonymous.data["results"]), 3)

        self.client.force_authenticate(self.reader)
        self.client.put(f"/api/books/{self.hound.pk}/rating/", {"score": 5}, format="json")
        response = self.client.get("/api/recommendations/", {"limit": 2})
        self.assertTrue(response.data["personalised"])
        self.assertEqual(
            {r["book"]["title"] for r in response.data["results"]}, {"A Study in Scarlet", "The Moonstone"}
        )

    def test_similar_endpoint(self):
        response = self.client.get(f"/api/books/{self.hobbit.pk}/similar/", {"limit": 1})
        self.assertEqual(response.data[0]["book"]["title"], "The Lord of the Rings")

    def test_catalogue_is_read_only(self):
        self.client.force_authenticate(self.reader)
        self.assertEqual(self.client.post("/api/books/", {"title": "x"}, format="json").status_code, 405)
        self.assertEqual(self.client.delete(f"/api/books/{self.hobbit.pk}/").status_code, 405)

    def test_register_login_logout(self):
        weak = self.client.post("/api/auth/register/", {"username": "newbie", "password": "12345"}, format="json")
        self.assertEqual(weak.status_code, 400)
        taken = self.client.post(
            "/api/auth/register/", {"username": "READER", "password": "a-long-passphrase-9"}, format="json"
        )
        self.assertEqual(taken.status_code, 400)

        created = self.client.post(
            "/api/auth/register/", {"username": "newbie", "password": "a-long-passphrase-9"}, format="json"
        )
        self.assertEqual(created.status_code, 201)
        self.assertNotIn("password", created.data["user"])

        bad = self.client.post("/api/auth/login/", {"username": "newbie", "password": "wrong"}, format="json")
        self.assertEqual(bad.status_code, 400)
        login = self.client.post(
            "/api/auth/login/", {"username": "newbie", "password": "a-long-passphrase-9"}, format="json"
        )
        token = login.data["token"]
        self.assertEqual(token, created.data["token"])

        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get("/api/auth/me/").data["username"], "newbie")
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)


class CommandTests(APITestCase):
    def test_import_is_idempotent_and_seeding_can_be_cleared(self):
        call_command("import_books", verbosity=0, stdout=open("/dev/null", "w"))
        count = Book.objects.count()
        self.assertGreater(count, 500)
        self.assertFalse(Book.objects.filter(search_vector__isnull=True).exists())
        call_command("import_books", stdout=open("/dev/null", "w"))
        self.assertEqual(Book.objects.count(), count)

        call_command("seed_demo_ratings", users=5, ratings=10, stdout=open("/dev/null", "w"))
        self.assertEqual(Rating.objects.count(), 50)
        self.assertTrue(Book.objects.filter(rating_count__gt=0).exists())
        call_command("seed_demo_ratings", clear=True, stdout=open("/dev/null", "w"))
        self.assertEqual(Rating.objects.count(), 0)
        self.assertFalse(Book.objects.filter(rating_count__gt=0).exists())


class CacheTests(CatalogueMixin, APITestCase):
    def test_recommendations_refresh_as_soon_as_the_user_rates(self):
        self.client.force_authenticate(self.reader)
        before = self.client.get("/api/recommendations/", {"limit": 2}).data
        self.assertFalse(before["personalised"])  # this popular list is now cached for the user

        self.client.put(f"/api/books/{self.hound.pk}/rating/", {"score": 5}, format="json")
        after = self.client.get("/api/recommendations/", {"limit": 2}).data
        self.assertTrue(after["personalised"])
        self.assertEqual({r["book"]["title"] for r in after["results"]}, {"A Study in Scarlet", "The Moonstone"})

        self.client.delete(f"/api/books/{self.hound.pk}/rating/")
        self.assertFalse(self.client.get("/api/recommendations/").data["personalised"])

    def test_cached_results_show_fresh_book_data(self):
        first = self.client.get(f"/api/books/{self.hobbit.pk}/similar/").data
        self.assertEqual(first[0]["book"]["rating_count"], 3)
        Rating.objects.create(user=self.reader, book=self.rings, score=4)
        again = self.client.get(f"/api/books/{self.hobbit.pk}/similar/").data
        self.assertEqual([r["book"]["id"] for r in again], [r["book"]["id"] for r in first])  # served from cache
        self.assertEqual(again[0]["book"]["rating_count"], 4)  # but with current stats

    def test_limits_slice_the_cached_list(self):
        self.client.force_authenticate(self.reader)
        self.assertEqual(len(self.client.get("/api/recommendations/", {"limit": 1}).data["results"]), 1)
        self.assertEqual(len(self.client.get("/api/recommendations/", {"limit": 4}).data["results"]), 4)
        self.assertEqual(len(self.client.get("/api/recommendations/", {"limit": 999}).data["results"]), 6)

    def test_bulk_refreshes_match_per_book_values(self):
        Rating.objects.bulk_create([Rating(user=self.reader, book=self.moonstone, score=2)])  # no signals
        Book.refresh_rating_stats_for()
        self.moonstone.refresh_from_db()
        self.assertEqual((self.moonstone.rating_count, self.moonstone.rating_avg), (4, 4.25))
        self.earthsea.refresh_from_db()
        self.assertEqual((self.earthsea.rating_count, self.earthsea.rating_avg), (3, 5.0))

        unrated = make_book("Unrated", [self.fantasy])
        Book.objects.update(search_vector=None)
        Book.refresh_search_vectors()
        unrated.refresh_from_db()
        self.assertEqual((unrated.rating_count, unrated.rating_avg), (0, 0.0))
        self.assertEqual(self.client.get("/api/books/", {"search": "tolkien hobbit"}).data["count"], 1)
        self.assertEqual(self.client.get("/api/books/", {"search": "unrated fantasy"}).data["count"], 1)


DRACULA = {
    "key": "/works/OL85892W",
    "title": "Dracula",
    "author_key": ["OL31727A", "OL31727A"],
    "author_name": ["Bram Stoker", "Bram Stoker"],
    "first_publish_year": 1897,
    "cover_i": 12216503,
    "edition_count": 1920,
    "ebook_access": "public",
    "ia": ["dracu00stok"],
    "lending_identifier_s": "dracula00stok_8",
    "subject": ["Horror tales", "Vampires -- Fiction", "Horror stories", "Gothic fiction", "Epistolary fiction"],
}
MODERN = {
    "key": "/works/OL82563W",
    "title": "A Modern Novel",
    "author_key": ["OL1A"],
    "author_name": ["Someone Living"],
    "first_publish_year": 1997,
    "ebook_access": "borrowable",
    "ia": ["modernnovel0000some"],
    "subject": ["Fantasy fiction", "Magic", "Schools"],
}


GODAN = {
    "key": "/works/OL26112603W",
    "title": "Godan",
    "author_key": ["OL9A"],
    "author_name": ["Premchand"],
    "first_publish_year": 1936,
    "ebook_access": "no_ebook",
    "subject": ["Hindi fiction"],
}


class FakeOpenLibrary:
    """Stands in for the network: answers like openlibrary.org and counts calls."""

    def __init__(self, docs=(DRACULA, MODERN, GODAN), descriptions=None, fail=False):
        self.docs = list(docs)
        self.deaths = {"/authors/OL9A": "8 October 1936"}  # Premchand; other authors are unknown
        self.descriptions = descriptions or {"/works/OL85892W": {"type": "/type/text", "value": " A count leaves his castle. "}}
        self.fail = fail
        self.calls = []

    def __call__(self, path, params=None):
        from .openlibrary import OpenLibraryError

        self.calls.append((path, params))
        if self.fail:
            raise OpenLibraryError("down")
        if path == "/search.json":
            query = params["q"]
            docs = [d for d in self.docs if query == f"key:{d['key']}"] if query.startswith("key:") else self.docs[:2]
            return {"numFound": len(docs), "docs": docs}
        if path.startswith("/authors/"):
            return {"death_date": self.deaths.get(path.removesuffix(".json"))}
        return {"description": self.descriptions.get(path.removesuffix(".json"))}


class OpenLibraryTests(CatalogueMixin, APITestCase):
    def setUp(self):
        super().setUp()
        from unittest import mock

        self.remote = FakeOpenLibrary()
        patcher = mock.patch("books.openlibrary._get_json", self.remote)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The Internet Archive search, also faked: a list of results or an exception to raise.
        self.archive_results, self.archive_queries = [], []

        def archive_search(params):
            self.archive_queries.append(params["q"])
            if isinstance(self.archive_results, Exception):
                raise self.archive_results
            return self.archive_results

        patcher = mock.patch("books.archive._search", archive_search)
        patcher.start()
        self.addCleanup(patcher.stop)

    def import_book(self, key="/works/OL85892W"):
        return self.client.post("/api/books/import/", {"openlibrary_key": key}, format="json")

    def test_discover_returns_previews_and_marks_local_books(self):
        Book.objects.filter(pk=self.hobbit.pk).update(openlibrary_key="/works/OL82563W")
        response = self.client.get("/api/books/discover/", {"q": "dracula"})
        self.assertEqual(response.status_code, 200)
        preview, local = response.data["results"]
        self.assertEqual(
            preview,
            {
                "remote": True,
                "openlibrary_key": "/works/OL85892W",
                "title": "Dracula",
                "authors": ["Bram Stoker"],
                "first_publish_year": 1897,
                "cover_url": "https://covers.openlibrary.org/b/id/12216503-M.jpg",
                "ebook_access": "public",
            },
        )
        self.assertFalse(local["remote"])
        self.assertEqual(local["book"]["id"], self.hobbit.pk)
        self.assertEqual(Book.objects.count(), 6)  # searching saves nothing

    def test_discover_is_cached_and_validates_input(self):
        self.client.get("/api/books/discover/", {"q": "Dracula"})
        self.client.get("/api/books/discover/", {"q": "  dracula "})
        self.assertEqual(len(self.remote.calls), 1)
        for params in ({}, {"q": "ab"}, {"q": "dracula", "page": 0}, {"q": "dracula", "page": 11}, {"q": "x" * 201}):
            self.assertEqual(self.client.get("/api/books/discover/", params).status_code, 400, params)

    def test_discover_reports_open_library_outage(self):
        self.remote.fail = True
        response = self.client.get("/api/books/discover/", {"q": "dracula"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("Open Library", response.data["detail"])

    def test_import_saves_the_book_once_and_makes_it_searchable(self):
        self.client.get("/api/books/discover/", {"q": "dracula"})
        calls_before = len(self.remote.calls)
        response = self.import_book()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(self.remote.calls), calls_before)  # reused the search result
        self.assertEqual(response.data["title"], "Dracula")
        self.assertEqual(response.data["authors"], ["Bram Stoker"])
        self.assertEqual([g["name"] for g in response.data["genres"]], ["Horror"])
        self.assertEqual(response.data["ebook_access"], "public")

        again = self.import_book()
        self.assertEqual((again.status_code, again.data["id"]), (200, response.data["id"]))
        self.assertEqual(Book.objects.filter(openlibrary_key="/works/OL85892W").count(), 1)
        self.assertEqual(self.titles_for("stoker drac"), ["Dracula"])

    def titles_for(self, search):
        return [book["title"] for book in self.client.get("/api/books/", {"search": search}).data["results"]]

    def test_import_looks_the_work_up_when_it_was_not_searched_first(self):
        response = self.import_book("/works/OL82563W")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.remote.calls, [("/search.json", mock_any_params("key:/works/OL82563W"))])
        self.assertEqual([g["name"] for g in response.data["genres"]], ["Fantasy"])

    def test_import_rejects_bad_keys_and_unknown_works(self):
        for key in ("", "OL85892W", "/works/OL85892W/../../x", "/books/OL1M", "https://evil.example/works/OL1W", None):
            self.assertEqual(self.import_book(key).status_code, 400, key)
        self.assertEqual(self.remote.calls, [])
        self.assertEqual(self.import_book("/works/OL999W").status_code, 503)
        self.assertEqual(Book.objects.count(), 6)

    def test_imported_book_can_be_rated_and_recommended(self):
        book_id = self.import_book().data["id"]
        self.client.force_authenticate(self.reader)
        response = self.client.put(f"/api/books/{book_id}/rating/", {"score": 5}, format="json")
        self.assertEqual(response.data["rating_count"], 1)
        self.assertEqual(self.client.get(f"/api/books/{book_id}/similar/").status_code, 200)

    def test_details_are_fetched_once_and_expose_a_reader_only_for_public_books(self):
        book_id = self.import_book().data["id"]
        self.remote.calls.clear()
        details = self.client.get(f"/api/books/{book_id}/details/").data
        self.assertEqual(
            details,
            {
                "id": book_id,
                "description": "A count leaves his castle.",
                "ebook_access": "public",
                "read_url": "https://archive.org/embed/dracula00stok_8",
                "borrow_url": "",
                "complete": True,
            },
        )
        self.client.get(f"/api/books/{book_id}/details/")
        self.assertEqual([path for path, _ in self.remote.calls], ["/works/OL85892W.json"])  # one fetch, then stored

        modern = self.client.get(f"/api/books/{self.import_book('/works/OL82563W').data['id']}/details/").data
        self.assertEqual((modern["read_url"], modern["description"]), ("", ""))
        self.assertEqual(modern["borrow_url"], "https://openlibrary.org/works/OL82563W")

    def test_details_survive_an_outage_and_retry_later(self):
        book_id = self.import_book().data["id"]
        self.remote.fail = True
        first = self.client.get(f"/api/books/{book_id}/details/")
        self.assertEqual((first.status_code, first.data["complete"]), (200, False))
        self.assertEqual(first.data["read_url"], "https://archive.org/embed/dracula00stok_8")  # known from the import
        calls = len(self.remote.calls)
        self.client.get(f"/api/books/{book_id}/details/")
        self.assertEqual(len(self.remote.calls), calls)  # backs off instead of hammering

        self.remote.fail = False
        cache.clear()
        self.assertTrue(self.client.get(f"/api/books/{book_id}/details/").data["complete"])

    def test_archive_copy_is_used_when_open_library_has_none(self):
        self.archive_results = [
            {"identifier": "premchand-essays", "title": "Godan and the making of the modern Hindi novel: essays"},
            {"identifier": "bad id!", "title": "Godan"},
            {"identifier": "Godan-Hindi", "title": "GODAN - HINDI"},
            {"identifier": "premchand-godan", "title": "Godan"},
        ]
        book_id = self.import_book("/works/OL26112603W").data["id"]
        details = self.client.get(f"/api/books/{book_id}/details/").data
        self.assertEqual(details["ebook_access"], "public_archive")
        self.assertEqual(details["read_url"], "https://archive.org/embed/Godan-Hindi")
        self.assertEqual((details["borrow_url"], details["complete"]), ("", True))
        self.assertEqual(
            self.archive_queries,
            [
                "title:(godan) AND creator:(premchand) AND mediatype:texts "
                "AND -access-restricted-item:true AND -collection:(inlibrary OR printdisabled)"
            ],
        )
        self.assertEqual(self.client.get(f"/api/books/{book_id}/").data["ebook_access"], "public_archive")
        self.client.get(f"/api/books/{book_id}/details/")
        self.assertEqual(len(self.archive_queries), 1)  # stored, not searched again

    def test_archive_is_not_searched_for_books_that_may_be_in_copyright(self):
        self.archive_results = [{"identifier": "pirated-scan", "title": "A Modern Novel"}]
        modern_id = self.import_book("/works/OL82563W").data["id"]  # author's death unknown
        details = self.client.get(f"/api/books/{modern_id}/details/").data
        self.assertEqual((details["ebook_access"], details["read_url"]), ("borrowable", ""))

        self.remote.deaths["/authors/OL9A"] = "2001"  # died too recently
        godan_id = self.import_book("/works/OL26112603W").data["id"]
        self.assertEqual(self.client.get(f"/api/books/{godan_id}/details/").data["read_url"], "")
        self.assertEqual(self.archive_queries, [])

    def test_archive_without_a_matching_scan_leaves_the_book_unreadable(self):
        self.archive_results = [{"identifier": "other", "title": "Collected stories of village life in north India"}]
        book_id = self.import_book("/works/OL26112603W").data["id"]
        details = self.client.get(f"/api/books/{book_id}/details/").data
        self.assertEqual((details["ebook_access"], details["read_url"], details["complete"]), ("no_ebook", "", True))

    def test_archive_outage_is_retried_later(self):
        from .openlibrary import OpenLibraryError

        self.remote.descriptions["/works/OL26112603W"] = "A farmer longs for a cow."
        self.archive_results = OpenLibraryError("down")
        book_id = self.import_book("/works/OL26112603W").data["id"]
        details = self.client.get(f"/api/books/{book_id}/details/").data
        self.assertEqual((details["complete"], details["description"]), (False, "A farmer longs for a cow."))

        self.archive_results = [{"identifier": "Godan-Hindi", "title": "GODAN - HINDI"}]
        cache.clear()
        details = self.client.get(f"/api/books/{book_id}/details/").data
        self.assertEqual((details["complete"], details["read_url"]), (True, "https://archive.org/embed/Godan-Hindi"))

    def test_archive_title_matching(self):
        from .archive import find_readable_copy, is_same_book

        self.assertTrue(is_same_book("GODAN - HINDI", "Godan", "Premchand"))
        self.assertTrue(is_same_book("Godan By Premchand", "Godan", "Premchand"))
        self.assertTrue(is_same_book("The Gift of a Cow: Godan", "Godan", "Premchand"))
        self.assertFalse(is_same_book("Rangbhumi", "Godan", "Premchand"))
        self.assertFalse(is_same_book("Godan, Gaban, Nirmala and Karmabhumi: four novels", "Godan", "Premchand"))
        self.assertFalse(is_same_book("War", "War and Peace", "Leo Tolstoy"))
        self.assertFalse(is_same_book("anything", "", "Premchand"))
        self.assertEqual(find_readable_copy("Godan", ""), "")  # never matched on title alone
        self.assertEqual(find_readable_copy("The", "Premchand"), "")
        self.assertEqual(self.archive_queries, [])

    def test_details_for_a_book_without_an_open_library_key(self):
        details = self.client.get(f"/api/books/{self.hobbit.pk}/details/").data
        self.assertEqual((details["complete"], details["read_url"], details["description"]), (True, "", ""))
        self.assertEqual(self.remote.calls, [])

    def test_untrusted_open_library_data_is_bounded(self):
        from .openlibrary import normalise, reader_url

        self.assertIsNone(normalise({"key": "/works/OL1W"}))
        self.assertIsNone(normalise({"key": "javascript:alert(1)", "title": "x"}))
        self.assertIsNone(normalise("not a dict"))
        doc = normalise(
            {
                "key": "/works/OL1W",
                "title": "t" * 900,
                "author_key": [f"OL{i}A" for i in range(30)],
                "author_name": [f"Author {i}" for i in range(30)],
                "first_publish_year": "1999",
                "cover_i": "12",
                "edition_count": -4,
                "ebook_access": "<script>",
                "ia": ['x" onload="alert(1)'],
                "subject": [None, 7, "Detective and mystery stories", "Science fiction"],
            }
        )
        self.assertEqual((len(doc["title"]), len(doc["authors"])), (500, 5))
        self.assertEqual((doc["year"], doc["cover_id"], doc["edition_count"]), (None, None, 0))
        self.assertEqual((doc["ebook_access"], doc["archive_id"]), ("no_ebook", ""))
        self.assertCountEqual(doc["genres"], ["Mystery", "Science Fiction"])
        self.assertEqual(reader_url("../../evil"), "")

    def test_descriptions_are_shown_as_plain_text(self):
        from .openlibrary import description

        self.remote.descriptions["/works/OL85892W"] = (
            "Aboard *HMS Beagle*, a **bold** claim ([source][1]) and a [link](https://example.com/x).\r\n\r\n\r\n\r\n"
            "Second paragraph with 2 * 3 * 4 left alone.\n\n[1]: https://en.wikipedia.org/wiki/X"
        )
        self.assertEqual(
            description("/works/OL85892W"),
            "Aboard HMS Beagle, a bold claim (source) and a link.\n\nSecond paragraph with 2 * 3 * 4 left alone.",
        )


def mock_any_params(query):
    class Params(dict):
        def __eq__(self, other):
            return isinstance(other, dict) and other.get("q") == query

    return Params()
