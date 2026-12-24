from django.contrib import admin

from .models import Auction, Bid

LOCKED = ["current_price", "highest_bidder", "bid_count", "winner", "closed_at", "winner_notified_at"]


@admin.register(Auction)
class AuctionAdmin(admin.ModelAdmin):
    list_display = ["title", "seller", "category", "status", "current_price", "bid_count", "end_time"]
    list_filter = ["category"]
    search_fields = ["title", "seller__username"]
    readonly_fields = LOCKED


@admin.register(Bid)
class BidAdmin(admin.ModelAdmin):
    list_display = ["auction", "bidder", "amount", "created_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
