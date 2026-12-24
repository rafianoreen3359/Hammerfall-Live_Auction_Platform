from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend, FilterSet, filters
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from . import services
from .models import Auction
from .serializers import AuctionSerializer, BidSerializer


class AuctionFilter(FilterSet):
    status = filters.ChoiceFilter(choices=[(s, s) for s in ("upcoming", "live", "ended")],
                                  method=lambda qs, name, value: qs.with_status(value))
    mine = filters.ChoiceFilter(choices=[(s, s) for s in ("selling", "bidding", "won")], method="filter_mine")

    class Meta:
        model = Auction
        fields = ["category"]

    def filter_mine(self, qs, name, value):
        user = self.request.user
        if not user.is_authenticated:
            return qs.none()
        if value == "selling":
            return qs.filter(seller=user)
        if value == "won":
            return qs.filter(winner=user)
        return qs.filter(pk__in=user.bids.values("auction_id"))


class IsSellerOrReadOnly(permissions.IsAuthenticatedOrReadOnly):
    def has_object_permission(self, request, view, obj):
        if view.action == "bid" or request.method in permissions.SAFE_METHODS:
            return True
        return obj.seller_id == request.user.pk


class AuctionViewSet(viewsets.ModelViewSet):
    queryset = Auction.objects.select_related("seller", "highest_bidder", "winner")
    throttle_scope = None  # set per action
    serializer_class = AuctionSerializer
    permission_classes = [IsSellerOrReadOnly]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = AuctionFilter
    search_fields = ["title", "description"]
    ordering_fields = ["end_time", "created_at", "current_price", "bid_count"]

    def perform_create(self, serializer):
        with transaction.atomic():
            services.schedule_close(serializer.save(seller=self.request.user))

    # Lock during edit/delete so a bid cannot arrive between the check and the write
    def _lock_unbid(self, pk):
        auction = Auction.objects.select_for_update().get(pk=pk)
        if auction.bid_count or auction.closed_at:
            raise ValidationError({"detail": "Auctions with bids, or already ended, cannot be changed."})
        return auction

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self.get_object()  # permission check
        self._lock_unbid(kwargs["pk"])
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        services.schedule_close(serializer.save())

    @transaction.atomic
    def perform_destroy(self, instance):
        self._lock_unbid(instance.pk).delete()

    @extend_schema(request=BidSerializer, responses={201: BidSerializer})
    @action(detail=True, methods=["post"], permission_classes=[permissions.IsAuthenticated],
            throttle_classes=[ScopedRateThrottle], throttle_scope="bids", filter_backends=[])
    def bid(self, request, pk=None):
        auction = self.get_object()
        serializer = BidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            bid = services.place_bid(auction.pk, request.user, serializer.validated_data["amount"])
        except services.BidError as error:
            raise ValidationError({"detail": str(error)})
        return Response(BidSerializer(bid).data, status=201)

    @extend_schema(responses=BidSerializer(many=True))
    @action(detail=True, filter_backends=[], pagination_class=None)
    def bids(self, request, pk=None):
        bids = self.get_object().bids.select_related("bidder")[:20]
        return Response(BidSerializer(bids, many=True).data)
