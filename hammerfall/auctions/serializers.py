from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

from . import cache
from .models import Auction, Bid


class AuctionSerializer(serializers.ModelSerializer):
    seller = serializers.CharField(source="seller.username", read_only=True)
    highest_bidder = serializers.CharField(source="highest_bidder.username", read_only=True, default=None)
    winner = serializers.CharField(source="winner.username", read_only=True, default=None)
    status = serializers.CharField(read_only=True)
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    current_price = serializers.SerializerMethodField()
    starting_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("1"))

    class Meta:
        model = Auction
        fields = ["id", "title", "description", "category", "category_label", "image", "starting_price",
                  "current_price", "bid_count", "start_time", "end_time", "status", "seller",
                  "highest_bidder", "winner"]
        read_only_fields = ["bid_count"]

    def get_current_price(self, obj) -> str | None:
        value = cache.highest(obj)
        return None if value is None else str(value)

    def validate_image(self, image):
        if image and image.size > 3 * 1024 * 1024:
            raise serializers.ValidationError("Choose an image under 3 MB.")
        return image

    def validate(self, attrs):
        start = attrs.get("start_time", getattr(self.instance, "start_time", None))
        end = attrs.get("end_time", getattr(self.instance, "end_time", None))
        if end <= start:
            raise serializers.ValidationError({"end_time": "End time must be after the start time."})
        if end <= timezone.now():
            raise serializers.ValidationError({"end_time": "End time must be in the future."})
        if end - start > timedelta(days=settings.MAX_AUCTION_DAYS) or \
                end - timezone.now() > timedelta(days=settings.MAX_AUCTION_DAYS):
            raise serializers.ValidationError(
                {"end_time": f"An auction must end within {settings.MAX_AUCTION_DAYS} days."})
        return attrs


class BidSerializer(serializers.ModelSerializer):
    bidder = serializers.CharField(source="bidder.username", read_only=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("1"))

    class Meta:
        model = Bid
        fields = ["id", "bidder", "amount", "created_at"]
