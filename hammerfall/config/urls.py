from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import SimpleRouter

from accounts import api as accounts
from auctions import views
from auctions.api import AuctionViewSet

router = SimpleRouter()
router.register("api/auctions", AuctionViewSet, basename="auction")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/register/", accounts.RegisterView.as_view(), name="register"),
    path("api/auth/token/", accounts.LoginView.as_view(), name="token"),
    path("api/auth/token/refresh/", accounts.RefreshView.as_view(), name="refresh"),
    path("api/profile/", accounts.ProfileView.as_view(), name="profile"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("", views.home, name="home"),
    path("login/", views.page("login.html"), name="login"),
    path("register/", views.page("register.html"), name="signup"),
    path("dashboard/", views.page("dashboard.html"), name="dashboard"),
    path("auctions/new/", views.auction_form, name="auction-new"),
    path("auctions/<int:pk>/edit/", views.auction_form, name="auction-edit"),
    path("auctions/<int:pk>/", views.auction_page, name="auction-page"),
    *router.urls,
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
