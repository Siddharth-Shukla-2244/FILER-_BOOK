"""Create synthetic readers and ratings so recommendations work out of the box.

    python manage.py seed_demo_ratings             # 60 demo readers
    python manage.py seed_demo_ratings --clear     # remove them again

Demo readers are named ``demo_reader_NN`` and cannot log in. Each one favours
two or three genres, rates those books highly and everything else lower,
which gives the collaborative filter realistic overlapping tastes to learn
from. This is fake data for development: remove it before real users arrive.
"""

import random

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from books.models import Book, Genre, Rating
from books.signals import rating_signals_paused

PREFIX = "demo_reader_"


class Command(BaseCommand):
    help = "Seed synthetic readers and ratings for development."

    def add_arguments(self, parser):
        parser.add_argument("--users", type=int, default=60)
        parser.add_argument("--ratings", type=int, default=30, help="Ratings per reader.")
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--clear", action="store_true", help="Delete the demo readers and their ratings.")

    def handle(self, *args, **options):
        User = get_user_model()
        demo_users = User.objects.filter(username__startswith=PREFIX)
        with transaction.atomic():
            removed = demo_users.count()
            with rating_signals_paused():
                demo_users.delete()  # cascades to their ratings
            cache.clear()  # cached recommendations were built from the old ratings
            if options["clear"]:
                Book.refresh_rating_stats_for()
                self.stdout.write(self.style.SUCCESS(f"Removed {removed} demo readers."))
                return

            genre_ids = list(Genre.objects.values_list("id", flat=True))
            books_by_genre = {
                genre_id: list(Book.objects.filter(genres=genre_id).values_list("id", flat=True))
                for genre_id in genre_ids
            }
            all_books = list(Book.objects.values_list("id", flat=True))
            if len(genre_ids) < 3 or not all_books:
                raise CommandError("No catalogue found; run `python manage.py import_books` first.")

            rng = random.Random(options["seed"])
            ratings = []
            for number in range(1, options["users"] + 1):
                user = User(username=f"{PREFIX}{number:02d}")
                user.set_unusable_password()
                user.save()

                favourites = rng.sample(genre_ids, rng.choice([2, 3]))
                favourite_books = {book for genre in favourites for book in books_by_genre[genre]}
                wanted = min(options["ratings"], len(all_books))
                # ~70% of what a reader rates comes from their favourite genres.
                from_favourites = rng.sample(sorted(favourite_books), min(len(favourite_books), wanted * 7 // 10))
                others = [book for book in all_books if book not in favourite_books]
                from_others = rng.sample(others, min(len(others), wanted - len(from_favourites)))

                for book in from_favourites:
                    ratings.append(Rating(user=user, book_id=book, score=rng.choices([3, 4, 5], [1, 4, 5])[0]))
                for book in from_others:
                    ratings.append(Rating(user=user, book_id=book, score=rng.choices([1, 2, 3, 4], [2, 4, 3, 1])[0]))

            # bulk_create skips signals, so refresh the denormalised stats once at the end
            # (a single UPDATE over the whole catalogue).
            Rating.objects.bulk_create(ratings)
            Book.refresh_rating_stats_for()

        self.stdout.write(
            self.style.SUCCESS(f"Created {options['users']} demo readers with {len(ratings)} ratings.")
        )
