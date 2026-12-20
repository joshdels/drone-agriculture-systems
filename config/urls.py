"""Root URL configuration."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("overview/", include("apps.core.urls")),
    path("farms/", include("apps.farms.urls")),
    path("operations/", include("apps.operations.urls")),
    path("flights/", include("apps.flights.urls")),
    path("products/", include("apps.products.urls")),
    path("analysis/", include("apps.analysis.urls")),
    path("api/", include("apps.api.urls")),
    path("", RedirectView.as_view(pattern_name="overview:index", permanent=False)),
]

# Serve media locally during development only. In production a protected
# view or an object store with signed URLs replaces this.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
