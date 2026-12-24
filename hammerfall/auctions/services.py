"""All state changes to a running auction happen here, under a row lock."""
from functools import partial
from django.db import transaction
from django.utils import timezone

from . import cache, events, tasks
from .models import Auction, Bid


class BidError(Exception):
    pass


@transaction.atomic
def place_bid(auction_id, user, amount):
    # SELECT ... FOR UPDATE: a second bidder blocks here until we commit,
    # then reads our new price and is judged against it.
    auction = Auction.objects.select_for_update().get(pk=auction_id)
    now = timezone.now()  # read AFTER the lock: waiting may have crossed end_time

    if auction.closed_at or now >= auction.end_time:
        raise BidError("This auction has ended.")
    if now < auction.start_time:
        raise BidError("Bidding has not opened yet.")
    if auction.seller_id == user.pk:
        raise BidError("You cannot bid on your own item.")
    if auction.current_price is None:
        if amount < auction.starting_price:
            raise BidError(f"The first bid must be at least Rs {auction.starting_price}.")
    elif amount <= auction.current_price:
        raise BidError(f"Your bid must be higher than Rs {auction.current_price}.")

    outbid_id = auction.highest_bidder_id
    bid = Bid.objects.create(auction=auction, bidder=user, amount=amount)
    auction.current_price = amount
    auction.highest_bidder = user
    auction.bid_count += 1
    auction.save(update_fields=["current_price", "highest_bidder", "bid_count"])

    # Side effects only once the bid is really committed
    transaction.on_commit(lambda: cache.set_highest(auction.pk, amount), robust=True)
    transaction.on_commit(lambda: events.broadcast(auction, "bid"), robust=True)
    if outbid_id and outbid_id != user.pk:
        transaction.on_commit(lambda: tasks.send_outbid_email.delay(auction.pk, outbid_id, str(amount)), robust=True)
    return bid


@transaction.atomic
def close_auction(auction_id):
    """Idempotent. Returns True only for the call that actually closed it."""
    auction = Auction.objects.select_for_update().filter(pk=auction_id).first()
    now = timezone.now()
    if not auction or auction.closed_at or now < auction.end_time:
        return False
    auction.closed_at = now
    auction.winner_id = auction.highest_bidder_id
    auction.save(update_fields=["closed_at", "winner"])
    transaction.on_commit(lambda: events.broadcast(auction, "closed"), robust=True)
    if auction.winner_id:
        transaction.on_commit(lambda: tasks.send_winner_email.delay(auction.pk), robust=True)
    return True


def schedule_close(auction):
    transaction.on_commit(
        lambda: tasks.close_auction_task.apply_async(args=[auction.pk], eta=auction.end_time), robust=True
    )