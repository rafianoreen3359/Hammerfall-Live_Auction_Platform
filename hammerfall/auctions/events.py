import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

log = logging.getLogger(__name__)


def group_name(auction_id):
    return f"auction_{auction_id}"


def state(auction):
    return {
        "status": auction.status,
        "current_price": str(auction.current_price) if auction.current_price is not None else None,
        "bid_count": auction.bid_count,
        "highest_bidder": auction.highest_bidder.username if auction.highest_bidder else None,
        "start_time": auction.start_time.isoformat(),
        "end_time": auction.end_time.isoformat(),
        "server_time": timezone.now().isoformat(),
    }


def broadcast(auction, kind):
    """A failed push must never undo a saved bid, so errors are only logged."""
    try:
        async_to_sync(get_channel_layer().group_send)(
            group_name(auction.pk), {"type": "auction.event", "data": {"type": kind, **state(auction)}}
        )
    except Exception:
        log.exception("Broadcast failed for auction %s", auction.pk)
