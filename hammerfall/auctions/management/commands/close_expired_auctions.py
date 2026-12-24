from django.core.management.base import BaseCommand
from django.utils import timezone

from auctions import services, tasks
from auctions.models import Auction


class Command(BaseCommand):
    help = "Fallback: close overdue auctions and re-queue unsent winner emails."

    def handle(self, *args, **options):
        overdue = Auction.objects.filter(closed_at=None, end_time__lte=timezone.now()).values_list("pk", flat=True)
        closed = sum(services.close_auction(pk) for pk in list(overdue))
        unsent = Auction.objects.filter(winner__isnull=False, winner_notified_at=None).exclude(winner__email="")
        for pk in list(unsent.values_list("pk", flat=True)):
            tasks.send_winner_email.delay(pk)
        self.stdout.write(self.style.SUCCESS(f"Closed {closed} expired auction(s)."))
