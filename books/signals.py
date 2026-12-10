from contextlib import contextmanager

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from . import recommender
from .models import Book, Rating


@receiver([post_save, post_delete], sender=Rating)
def on_rating_changed(sender, instance, **kwargs):
    # One UPDATE; a no-op if the book was just deleted along with its ratings.
    Book.refresh_rating_stats_for(Book.objects.filter(pk=instance.book_id))
    recommender.invalidate_user(instance.user_id)


@contextmanager
def rating_signals_paused():
    """Skip per-rating bookkeeping during bulk changes.

    The caller must then run ``Book.refresh_rating_stats_for()`` and clear the
    cache itself, once, instead of paying one UPDATE per rating.
    """
    signals = (post_save, post_delete)
    for signal in signals:
        signal.disconnect(on_rating_changed, sender=Rating)
    try:
        yield
    finally:
        for signal in signals:
            signal.connect(on_rating_changed, sender=Rating)
