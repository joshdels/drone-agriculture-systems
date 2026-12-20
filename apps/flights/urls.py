from django.urls import path

from . import views

app_name = "flights"

urlpatterns = [
    path("", views.flight_list, name="list"),
    path(
        "tiles/<int:zoom>/<int:tile_x>/<int:tile_y>.pbf",
        views.flight_coverage_tile,
        name="coverage-tile",
    ),
    path(
        "track-tiles/<int:zoom>/<int:tile_x>/<int:tile_y>.pbf",
        views.flight_track_tile,
        name="track-tile",
    ),
    path("create/", views.flight_create, name="create"),
    path("<uuid:pk>/", views.flight_detail, name="detail"),
    path("<uuid:pk>/edit/", views.flight_edit, name="edit"),
    path("<uuid:pk>/upload/", views.flight_upload, name="upload"),
    path("<uuid:pk>/delete/", views.flight_delete, name="delete"),
]
