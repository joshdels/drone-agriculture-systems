from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from apps.accounts.services import portal_destination

from .services import client_portal_data, overview_dashboard_data


def landing_page(request):
    return render(
        request,
        "marketing/landing.html",
        {"demo_request_email": settings.DEMO_REQUEST_EMAIL},
    )


@login_required
def overview(request):
    if not request.user.is_staff:
        return redirect(portal_destination(request.user))
    return render(request, "overview/index.html", {
        "data": overview_dashboard_data(request.user),
        "nav_active": "overview",
    })


@login_required
def client_portal(request):
    destination = portal_destination(request.user)
    if destination != "overview:client":
        return redirect(destination)
    return render(request, "client/index.html", {
        "data": client_portal_data(request.user),
        "nav_active": "client-overview",
    })
