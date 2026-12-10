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
