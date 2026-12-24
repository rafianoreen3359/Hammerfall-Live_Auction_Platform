import threading
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache as django_cache
from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from auctions import cache, services, tasks
from auctions.models import Auction, Bid
from config.asgi import application


def make_user(name):
    return User.objects.create_user(name, f"{name}@example.com", "Str0ng!pass")


class Base(TransactionTestCase):
    """TransactionTestCase: real commits, so row locks and on_commit behave as in production."""

    def setUp(self):
        cache.client.flushdb()  # database 15 only
        django_cache.clear()
        patcher = mock.patch.object(tasks.close_auction_task, "apply_async")
        self.scheduled = patcher.start()
        self.addCleanup(patcher.stop)
        self.seller, self.ali, self.maria = make_user("seller"), make_user("ali"), make_user("maria")
        self.auction = self.make_auction()

    def make_auction(self, start=-60, end=60):
        now = timezone.now()
        return Auction.objects.create(
            seller=self.seller, title="Camera", description="d", category="art", starting_price=100,
            start_time=now + timedelta(minutes=start), end_time=now + timedelta(minutes=end))

    def bid(self, user, amount, auction=None):
        return services.place_bid((auction or self.auction).pk, user, Decimal(amount))

    def expire(self):
        Auction.objects.filter(pk=self.auction.pk).update(
            start_time=timezone.now() - timedelta(hours=2), end_time=timezone.now() - timedelta(seconds=1))


class BiddingTests(Base):
    def test_rules(self):
        for user, amount in [(self.seller, 200), (self.ali, 99)]:
            with self.assertRaises(services.BidError):
                self.bid(user, amount)
        self.bid(self.ali, 100)
        for amount in (100, 50):
            with self.assertRaises(services.BidError):
                self.bid(self.maria, amount)

    def test_outbid_email_and_cache(self):
        self.bid(self.ali, 100)
        self.bid(self.maria, 150)
        self.assertEqual([m.to for m in mail.outbox], [["ali@example.com"]])
        self.assertEqual(cache.highest(Auction.objects.get(pk=self.auction.pk)), Decimal("150"))
        cache.set_highest(self.auction.pk, Decimal("120"))  # late, lower write
        self.assertEqual(cache.client.get(cache.key(self.auction.pk)), "150")

    def test_rejected_after_end_and_before_start(self):
        self.expire()
        with self.assertRaisesMessage(services.BidError, "ended"):
            self.bid(self.ali, 500)
        with self.assertRaisesMessage(services.BidError, "not opened"):
            self.bid(self.ali, 500, self.make_auction(start=10))

    def test_simultaneous_equal_bids_have_one_winner(self):
        users = [make_user(f"u{i}") for i in range(8)]
        barrier, results = threading.Barrier(len(users)), []

        def attempt(user):
            try:
                barrier.wait()
                self.bid(user, 500)
                results.append("won")
            except services.BidError:
                results.append("rejected")
            finally:
                connection.close()

        threads = [threading.Thread(target=attempt, args=(u,)) for u in users]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ["rejected"] * 7 + ["won"])
        self.assertEqual(Bid.objects.count(), 1)


class ClosingTests(Base):
    def test_close_once_and_email_winner_once(self):
        self.bid(self.ali, 100)
        self.assertFalse(services.close_auction(self.auction.pk))  # too early
        self.expire()
        self.assertTrue(services.close_auction(self.auction.pk))
        self.assertFalse(services.close_auction(self.auction.pk))
        tasks.send_winner_email.delay(self.auction.pk)
        self.auction.refresh_from_db()
        self.assertEqual(self.auction.winner, self.ali)
        self.assertEqual(len(mail.outbox), 1)

    def test_task_and_fallback_command(self):
        other = self.make_auction()
        self.expire()
        tasks.close_auction_task.run(self.auction.pk)
        Auction.objects.filter(pk=other.pk).update(
            start_time=timezone.now() - timedelta(hours=2), end_time=timezone.now() - timedelta(minutes=1))
        call_command("close_expired_auctions", verbosity=0, stdout=mock.MagicMock())
        self.assertFalse(Auction.objects.filter(closed_at=None).exists())


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def test_register_login_create_and_bid(self):
        data = {"username": "new", "email": "new@example.com", "password": "Str0ng!pass9"}
        self.assertEqual(self.client.post("/api/auth/register/", data).status_code, 201)
        token = self.client.post("/api/auth/token/", data).data["access"]
        url = f"/api/auctions/{self.auction.pk}/"
        self.assertEqual(self.client.post(url + "bid/", {"amount": 200}).status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self.client.post(url + "bid/", {"amount": 200}).status_code, 201)
        self.assertEqual(self.client.patch(url, {"title": "Hijack"}).status_code, 403)
        now = timezone.now()
        created = self.client.post("/api/auctions/", {
            "title": "Lamp", "description": "d", "category": "home", "starting_price": 10,
            "start_time": now, "end_time": now + timedelta(days=1)})
        self.assertEqual(created.status_code, 201, created.data)
        self.scheduled.assert_called_once()

    def test_filters_and_locked_listing(self):
        self.make_auction(start=10, end=20)
        self.assertEqual(self.client.get("/api/auctions/?status=upcoming&category=art").data["count"], 1)
        self.bid(self.ali, 100)
        self.client.force_authenticate(self.seller)
        self.assertEqual(self.client.delete(f"/api/auctions/{self.auction.pk}/").status_code, 400)

    def test_pages_render(self):
        for url in ["/", "/login/", "/register/", "/dashboard/", "/auctions/new/", f"/auctions/{self.auction.pk}/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)


class SocketTests(Base):
    async def test_watcher_receives_bid(self):
        ws = WebsocketCommunicator(application, f"/ws/auctions/{self.auction.pk}/",
                                   headers=[(b"origin", b"http://localhost")])
        self.assertTrue((await ws.connect())[0])
        self.assertEqual((await ws.receive_json_from())["type"], "snapshot")
        await database_sync_to_async(self.bid)(self.ali, 300)
        message = await ws.receive_json_from()
        self.assertEqual((message["type"], message["current_price"]), ("bid", "300"))
        await ws.disconnect()
