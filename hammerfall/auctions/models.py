from django.conf import settings
from django.db import models
from django.utils import timezone

User = settings.AUTH_USER_MODEL


class AuctionQuerySet(models.QuerySet):
    def with_status(self, status):
        now = timezone.now()
        if status == "upcoming":
            return self.filter(closed_at=None, start_time__gt=now)
        if status == "live":
            return self.filter(closed_at=None, start_time__lte=now, end_time__gt=now)
        if status == "ended":
            return self.filter(models.Q(closed_at__isnull=False) | models.Q(end_time__lte=now))
        return self


class Auction(models.Model):
    class Category(models.TextChoices):
        ART = "art", "Art"
        ELECTRONICS = "electronics", "Electronics"
        FASHION = "fashion", "Fashion"
        COLLECTIBLES = "collectibles", "Collectibles"
        HOME = "home", "Home"
        VEHICLES = "vehicles", "Vehicles"
        OTHER = "other", "Other"

    seller = models.ForeignKey(User, models.CASCADE, related_name="auctions")
    title = models.CharField(max_length=120)
    description = models.TextField(max_length=4000)
    category = models.CharField(max_length=20, choices=Category.choices, db_index=True)
    image = models.ImageField(upload_to="auctions/", blank=True)
    starting_price = models.DecimalField(max_digits=12, decimal_places=2)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField(db_index=True)
    # Written only while the row is locked (see services.py)
    current_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    highest_bidder = models.ForeignKey(User, models.SET_NULL, null=True, blank=True, related_name="+")
    bid_count = models.PositiveIntegerField(default=0)
    winner = models.ForeignKey(User, models.SET_NULL, null=True, blank=True, related_name="won_auctions")
    closed_at = models.DateTimeField(null=True, blank=True)
    winner_notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AuctionQuerySet.as_manager()

    class Meta:
        ordering = ["end_time", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(end_time__gt=models.F("start_time")), name="ends_after_start"),
            models.CheckConstraint(condition=models.Q(starting_price__gt=0), name="positive_start_price"),
        ]

    def __str__(self):
        return self.title

    @property
    def status(self):
        now = timezone.now()
        if self.closed_at or self.end_time <= now:
            return "ended"
        return "upcoming" if self.start_time > now else "live"


class Bid(models.Model):
    auction = models.ForeignKey(Auction, models.CASCADE, related_name="bids")
    bidder = models.ForeignKey(User, models.CASCADE, related_name="bids")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-amount"]
        constraints = [models.UniqueConstraint(fields=["auction", "amount"], name="one_bid_per_amount")]
