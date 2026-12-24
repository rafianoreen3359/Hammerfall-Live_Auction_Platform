from datetime import timedelta
from decimal import Decimal

from django.conf import settings

from django.contrib.auth.models import User
from django.core.files import File
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import Profile
from auctions import services
from auctions.models import Auction

PASSWORD = "Demo!pass123"
# title, category, price, starts (minutes from now), ends, description
ITEMS = [
    ("1978 Yashica Electro 35 camera", "collectibles", 9500, -60, 25, "Tested rangefinder with leather case. Light meter works."),
    ("Hand-knotted Bokhara rug, 6×4 ft", "home", 28000, -120, 2880, "Wool pile, deep red field, lightly used and professionally washed."),
    ("Mechanical keyboard, 75%", "electronics", 7000, -30, 180, "Hot-swap board with tactile switches and spare keycaps."),
    ("Original truck-art panel", "art", 6000, -15, 600, "Hand-painted on steel, signed by the painter."),
    ("Embroidered Sindhi shawl", "fashion", 3500, -200, 5, "Mirror work, never worn. Closing soon."),
    ("Honda CG 125 fuel tank, restored", "vehicles", 8000, 120, 1500, "Repainted in factory red with new decals."),
    ("Brass samovar", "collectibles", 12000, 1440, 4320, "Heavy antique piece with original tap."),
    ("Walnut writing desk", "home", 22000, -600, 4000, "Two drawers, solid wood, small scratch on the left side."),
]

# Photo file names in demo_images/, in the same order as ITEMS
PHOTOS = ["camera", "rug", "keyboard", "truck-art", "shawl", "fuel-tank", "samovar", "desk"]


def attach_photo(auction, name):
    for extension in ("jpg", "jpeg", "png", "webp"):
        path = settings.BASE_DIR / "demo_images" / f"{name}.{extension}"
        if path.exists():
            with path.open("rb") as photo:
                auction.image.save(path.name, File(photo), save=True)
            return True
    return False


class Command(BaseCommand):
    help = "Fill the database with demo users, auctions and bids (safe to run again)."

    def handle(self, *args, **options):
        users = {}
        for name in ("sana_seller", "ali_bidder", "maria_bidder"):
            user, _ = User.objects.get_or_create(username=name, defaults={"email": f"{name}@example.com"})
            user.set_password(PASSWORD)
            user.save()
            Profile.objects.get_or_create(user=user, defaults={"city": "Lahore"})
            users[name] = user

        now = timezone.now()
        Auction.objects.filter(seller=users["sana_seller"]).delete()
        for index, (title, category, price, start, end, text) in enumerate(ITEMS):
            auction = Auction.objects.create(
                seller=users["sana_seller"], title=title, category=category, description=text,
                starting_price=price, start_time=now + timedelta(minutes=start), end_time=now + timedelta(minutes=end),
            )
            if not attach_photo(auction, PHOTOS[index]):
                self.stdout.write(f"No photo: demo_images/{PHOTOS[index]}.jpg")
            services.schedule_close(auction)
            if auction.status == "live" and index % 2 == 0:
                services.place_bid(auction.pk, users["ali_bidder"], Decimal(price))
                services.place_bid(auction.pk, users["maria_bidder"], Decimal(price + 500))
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(ITEMS)} auctions. Log in as ali_bidder / {PASSWORD}"))