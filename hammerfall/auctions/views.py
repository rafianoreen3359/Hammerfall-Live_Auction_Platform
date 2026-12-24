from django.conf import settings
from django.shortcuts import get_object_or_404, render

from .models import Auction


def site_context(request):
    return {"author_name": settings.AUTHOR_NAME, "portfolio_url": settings.PORTFOLIO_URL,
            "categories": Auction.Category.choices}


def page(template):
    return lambda request: render(request, template)


def home(request):
    return render(request, "home.html")


def auction_page(request, pk):
    return render(request, "detail.html", {"auction": get_object_or_404(Auction.objects.select_related("seller"), pk=pk)})


def auction_form(request, pk=None):
    return render(request, "form.html", {"auction_id": pk or ""})
