from django.urls import path

from . import views

app_name = "overview"

urlpatterns = [
    path("", views.overview, name="index"),
    path("client/", views.client_portal, name="client"),
]
