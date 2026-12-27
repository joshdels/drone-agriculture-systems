from django.urls import path

from . import views

app_name = "analysis"

urlpatterns = [
    path("<uuid:pk>/", views.analysis_detail, name="detail"),
    path(
        "<uuid:pk>/download/",
        views.analysis_download,
        name="download",
    ),
    path("<uuid:pk>/run/", views.analysis_run, name="run"),
]
