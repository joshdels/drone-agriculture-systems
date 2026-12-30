from django.urls import path

from . import views

app_name = "products"

urlpatterns = [
    path(
        "upload/<uuid:operation_pk>/",
        views.product_upload,
        name="upload",
    ),
    path("<uuid:pk>/", views.product_detail, name="detail"),
    path("<uuid:pk>/download/", views.product_download, name="download"),
    path("<uuid:pk>/preview/", views.product_preview, name="preview"),
    path(
        "<uuid:pk>/withdraw/", views.product_withdraw, name="withdraw"
    ),
    path("<uuid:pk>/analyze/", views.product_analyze, name="analyze"),
]
