from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from . import events
from .models import Auction


class AuctionConsumer(AsyncJsonWebsocketConsumer):
    """Read-only public feed. Bids go through the authenticated REST API."""

    async def connect(self):
        auction_id = self.scope["url_route"]["kwargs"]["pk"]
        self.group = events.group_name(auction_id)
        # join first, then snapshot, so no bid can slip between the two
        await self.channel_layer.group_add(self.group, self.channel_name)
        snapshot = await self.snapshot(auction_id)
        if snapshot is None:
            await self.close(code=4404)
            return
        await self.accept()
        await self.send_json({"type": "snapshot", **snapshot})

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.group, self.channel_name)

    async def auction_event(self, event):
        await self.send_json(event["data"])

    @database_sync_to_async
    def snapshot(self, pk):
        auction = Auction.objects.select_related("highest_bidder").filter(pk=pk).first()
        return events.state(auction) if auction else None
