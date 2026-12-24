"""Redis cache of the highest bid. Display only: validation always reads Postgres."""
import logging
from decimal import Decimal

import redis
from django.conf import settings

log = logging.getLogger(__name__)
client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=1)

# on_commit hooks of two bids can run out of order, so only ever move upwards.
SET_IF_HIGHER = """
local current = redis.call('GET', KEYS[1])
if not current or tonumber(ARGV[1]) > tonumber(current) then
  redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
end
"""


def key(auction_id):
    return f"auction:{auction_id}:highest"


def set_highest(auction_id, amount):
    try:
        client.eval(SET_IF_HIGHER, 1, key(auction_id), str(amount), 60 * 60 * 24 * 14)
    except redis.RedisError:
        log.warning("Could not cache highest bid for auction %s", auction_id)


def highest(auction):
    try:
        value = client.get(key(auction.pk))
    except redis.RedisError:
        value = None
    stored = auction.current_price
    if value is None:
        if stored is not None:
            set_highest(auction.pk, stored)
        return stored
    # never show less than what the database row already says
    return max(Decimal(value).quantize(Decimal("0.01")), stored or Decimal(0))
