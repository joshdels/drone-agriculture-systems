from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render

from apps.core.access import (
    admin_required,
    get_flight,
    visible_farms,
    visible_flights,
)
from apps.core.geospatial.vector import BoundaryParseError

from .forms import FlightForm
from .services import (
    add_images,
    apply_coverage_file,
    flight_coverage_vector_tile,
    flight_track_vector_tile,
    flight_map_data,
    visible_flight_catalog,
)


@login_required
def flight_list(request):
    flights = visible_flight_catalog(request.user)
    initial_view = "map" if request.GET.get("view") == "map" else "list"
    return render(request, "flights/list.html", {
        "flights": flights,
        "map_flights": flight_map_data(flights),
        "map_style_url": settings.MAP_BASE_STYLE_URL,
        "initial_view": initial_view,
        "nav_active": "flights",
    })


@login_required
def flight_coverage_tile(request, zoom, tile_x, tile_y):
    if not 0 <= zoom <= 22:
        raise Http404("Unsupported zoom level.")
    max_coordinate = (1 << zoom) - 1
    if not (0 <= tile_x <= max_coordinate and 0 <= tile_y <= max_coordinate):
        raise Http404("Tile is outside the map.")

    flight_ids = visible_flights(request.user).values_list("id", flat=True)
    tile = flight_coverage_vector_tile(flight_ids, zoom, tile_x, tile_y)
    response = HttpResponse(tile, content_type="application/vnd.mapbox-vector-tile")
    response["Cache-Control"] = "private, max-age=300"
    response["Vary"] = "Cookie"
    return response


@login_required
def flight_track_tile(request, zoom, tile_x, tile_y):
    if not 0 <= zoom <= 22:
        raise Http404("Unsupported zoom level.")
    max_coordinate = (1 << zoom) - 1
    if not (0 <= tile_x <= max_coordinate and 0 <= tile_y <= max_coordinate):
        raise Http404("Tile is outside the map.")

    flight_ids = visible_flights(request.user).values_list("id", flat=True)
    tile = flight_track_vector_tile(flight_ids, zoom, tile_x, tile_y)
    response = HttpResponse(tile, content_type="application/vnd.mapbox-vector-tile")
    response["Cache-Control"] = "private, max-age=300"
    response["Vary"] = "Cookie"
    return response


@login_required
@admin_required
def flight_create(request):
    if request.method == "POST":
        form = FlightForm(request.POST, request.FILES)
        if form.is_valid():
            flight = form.save(commit=False)
            flight.owner = request.user
            flight.save()
            form.save_m2m()
            _handle_coverage(request, form, flight)
            messages.success(request, "Flight created.")
            return redirect(flight)
    else:
        initial = {}
        farm_pk = request.GET.get("farm")
        if farm_pk:
            initial["farms"] = visible_farms(request.user).filter(pk=farm_pk)
        form = FlightForm(initial=initial)
    return render(request, "flights/form.html", {"form": form, "mode": "create"})


@login_required
def flight_detail(request, pk):
    flight = get_flight(request.user, pk)
    # Managers only see the covered farms they are allowed to see.
    covered_farms = flight.farms.filter(
        pk__in=visible_farms(request.user).values("pk")
    )
    return render(request, "flights/detail.html", {
        "flight": flight,
        "covered_farms": covered_farms,
        "map_style_url": settings.MAP_BASE_STYLE_URL,
        "flight_bounds": list(flight.coverage.extent) if flight.coverage else None,
        "nav_active": "flights",
    })


@login_required
@admin_required
def flight_edit(request, pk):
    flight = get_flight(request.user, pk)
    if request.method == "POST":
        form = FlightForm(request.POST, request.FILES, instance=flight)
        if form.is_valid():
            flight = form.save()
            _handle_coverage(request, form, flight)
            messages.success(request, "Flight updated.")
            return redirect(flight)
    else:
        form = FlightForm(instance=flight)
    return render(request, "flights/form.html", {
        "form": form, "mode": "edit", "flight": flight,
    })


@login_required
@admin_required
def flight_upload(request, pk):
    flight = get_flight(request.user, pk)
    if request.method == "POST":
        files = request.FILES.getlist("images")
        if not files:
            messages.warning(request, "No files selected.")
            return redirect("flights:upload", pk=flight.pk)
        created, errors = add_images(flight, files)
        if created:
            messages.success(request, f"Uploaded {len(created)} image(s).")
        for err in errors:
            messages.error(request, err)
        return redirect(flight)
    return render(request, "flights/upload.html", {"flight": flight})


@login_required
@admin_required
def flight_delete(request, pk):
    flight = get_flight(request.user, pk)
    if request.method == "POST":
        flight.delete()
        messages.success(request, "Flight deleted.")
        return redirect("flights:list")
    return render(request, "flights/confirm_delete.html", {"flight": flight})


def _handle_coverage(request, form, flight):
    coverage_file = form.cleaned_data.get("coverage_file")
    if not coverage_file:
        return
    try:
        apply_coverage_file(flight, coverage_file)
        messages.success(request, "Coverage footprint processed.")
    except BoundaryParseError as exc:
        messages.error(request, f"Coverage ignored: {exc}")
