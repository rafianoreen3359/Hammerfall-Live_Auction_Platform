from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import Auction

RETRY = {"autoretry_for": (SMTPException, OSError), "retry_backoff": True, "max_retries": 5}


def link(auction):
    return f"{settings.SITE_URL}/auctions/{auction.pk}/"


@shared_task(bind=True)
def close_auction_task(self, auction_id):
    from . import services

    auction = Auction.objects.filter(pk=auction_id, closed_at=None).first()
    if not auction:
        return
    if timezone.now() < auction.end_time:
        # Fired early (clock drift or the end time moved): try again on time
        if not self.request.is_eager:
            self.apply_async(args=[auction_id], eta=auction.end_time)
        return
    services.close_auction(auction_id)


@shared_task(**RETRY)
def send_outbid_email(auction_id, user_id, amount):
    auction = Auction.objects.filter(pk=auction_id).first()
    user = User.objects.filter(pk=user_id).first()
    if auction and user and user.email:
        send_mail(
            f"You've been outbid on {auction.title}",
            f"Hi {user.username},\n\nSomeone bid Rs {amount} on {auction.title}.\nBid again: {link(auction)}",
            None, [user.email],
        )


@shared_task(**RETRY)
def send_winner_email(auction_id):
    with transaction.atomic():  # lock so two workers cannot both send
        auction = Auction.objects.select_for_update().get(pk=auction_id)
        winner = auction.winner
        if auction.winner_notified_at or not winner or not winner.email:
            return
        send_mail(
            f"You won {auction.title}",
            f"Congratulations {winner.username}!\n\nYour bid of Rs {auction.current_price} won {auction.title}.\n{link(auction)}",
            None, [winner.email],
        )
        auction.winner_notified_at = timezone.now()
        auction.save(update_fields=["winner_notified_at"])
