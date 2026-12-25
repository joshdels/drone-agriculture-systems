"""Root URL configuration."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

from apps.core.views import landing_page

urlpatterns = [
    # Crawler-facing files served as templates so SITE_URL resolves per
    # environment (staging never points crawlers at production).
    path(
        "robots.txt",
        TemplateView.as_view(
            template_name="robots.txt", content_type="text/plain"
        ),
        name="robots",
    ),
    path(
        "sitemap.xml",
        TemplateView.as_view(
            template_name="sitemap.xml",
            content_type="application/xml",
        ),
        name="sitemap",
    ),
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("overview/", include("apps.core.urls")),
    path("farms/", include("apps.farms.urls")),
    path("operations/", include("apps.operations.urls")),
    path("flights/", include("apps.flights.urls")),
    path("products/", include("apps.products.urls")),
    path("analysis/", include("apps.analysis.urls")),
    path("api/", include("apps.api.urls")),
    path("", landing_page, name="landing"),
]

# Serve media locally during development only. In production a protected
# view or an object store with signed URLs replaces this.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
