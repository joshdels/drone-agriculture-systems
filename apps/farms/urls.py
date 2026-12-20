from django.urls import path

from . import views

app_name = "farms"

urlpatterns = [
    path("", views.farm_list, name="list"),
    path(
        "tiles/<int:zoom>/<int:tile_x>/<int:tile_y>.pbf",
        views.farm_boundary_tile,
        name="boundary-tile",
    ),
    path(
        "tree-tiles/<int:zoom>/<int:tile_x>/<int:tile_y>.pbf",
        views.farm_tree_tile,
        name="tree-tile",
    ),
    path("create/", views.farm_create, name="create"),
    path("<uuid:pk>/", views.farm_detail, name="detail"),
    path("<uuid:pk>/edit/", views.farm_edit, name="edit"),
    path("<uuid:pk>/delete/", views.farm_delete, name="delete"),
]
