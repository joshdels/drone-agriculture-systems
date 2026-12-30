from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render

from apps.core.access import (
    admin_required,
    get_farm,
    is_admin,
    visible_farms,
)
from apps.core.deletion import DeletionBlocked
from apps.core.geospatial.vector import BoundaryParseError

from .forms import FarmForm
from .services import (
    apply_boundary_file,
    delete_farm,
    farm_has_products,
    operations_with_product_counts,
    farm_boundary_vector_tile,
    farm_tree_vector_tile,
    portfolio_dashboard_data,
    portfolio_map_data,
)


@login_required
def farm_list(request):
    farms = visible_farms(request.user)
    initial_view = "map" if request.GET.get("view") == "map" else "list"
    return render(request, "farms/list.html", {
        "data": portfolio_dashboard_data(request.user, farms),
        "map_farms": portfolio_map_data(request.user, farms),
        "map_style_url": settings.MAP_BASE_STYLE_URL,
        "initial_view": initial_view,
        "nav_active": "farms",
    })


@login_required
def farm_boundary_tile(request, zoom, tile_x, tile_y):
    if not 0 <= zoom <= 22:
        raise Http404("Unsupported zoom level.")
    max_coordinate = (1 << zoom) - 1
    if not (0 <= tile_x <= max_coordinate and 0 <= tile_y <= max_coordinate):
        raise Http404("Tile is outside the map.")

    farm_ids = visible_farms(request.user).values_list("id", flat=True)
    tile = farm_boundary_vector_tile(farm_ids, zoom, tile_x, tile_y)
    response = HttpResponse(tile, content_type="application/vnd.mapbox-vector-tile")
    response["Cache-Control"] = "private, max-age=300"
    response["Vary"] = "Cookie"
    return response


@login_required
def farm_tree_tile(request, zoom, tile_x, tile_y):
    if not 0 <= zoom <= 22:
        raise Http404("Unsupported zoom level.")
    max_coordinate = (1 << zoom) - 1
    if not (0 <= tile_x <= max_coordinate and 0 <= tile_y <= max_coordinate):
        raise Http404("Tile is outside the map.")

    farm_ids = visible_farms(request.user).values_list("id", flat=True)
    tile = farm_tree_vector_tile(
        farm_ids, zoom, tile_x, tile_y,
        include_hidden=is_admin(request.user),
    )
    response = HttpResponse(tile, content_type="application/vnd.mapbox-vector-tile")
    response["Cache-Control"] = "private, max-age=300"
    response["Vary"] = "Cookie"
    return response


@login_required
@admin_required
def farm_create(request):
    if request.method == "POST":
        form = FarmForm(request.POST, request.FILES)
        if form.is_valid():
            farm = form.save(commit=False)
            farm.owner = request.user
            farm.save()
            form.save_m2m()
            _handle_boundary(request, form, farm)
            messages.success(request, "Farm created.")
            return redirect(farm)
    else:
        form = FarmForm()
    return render(request, "farms/form.html", {"form": form, "mode": "create"})


@login_required
def farm_detail(request, pk):
    farm = get_farm(request.user, pk)
    return render(request, "farms/detail.html", {
        "farm": farm,
        "operations": operations_with_product_counts(request.user, farm),
        "map_style_url": settings.MAP_BASE_STYLE_URL,
        "farm_bounds": list(farm.boundary.extent) if farm.boundary else None,
    })


@login_required
@admin_required
def farm_edit(request, pk):
    farm = get_farm(request.user, pk)
    if request.method == "POST":
        form = FarmForm(request.POST, request.FILES, instance=farm)
        if form.is_valid():
            farm = form.save()
            _handle_boundary(request, form, farm)
            messages.success(request, "Farm updated.")
            return redirect(farm)
    else:
        form = FarmForm(instance=farm)
    return render(request, "farms/form.html", {
        "form": form, "mode": "edit", "farm": farm,
    })


@login_required
@admin_required
def farm_delete(request, pk):
    farm = get_farm(request.user, pk)
    if request.method == "POST":
        try:
            delete_farm(farm)
        except DeletionBlocked as exc:
            messages.error(request, str(exc))
            return redirect(farm)
        messages.success(request, "Farm deleted.")
        return redirect("farms:list")
    return render(request, "farms/confirm_delete.html", {
        "farm": farm, "blocked": farm_has_products(farm),
    })


def _handle_boundary(request, form, farm):
    boundary_file = form.cleaned_data.get("boundary_file")
    if not boundary_file:
        return
    try:
        apply_boundary_file(farm, boundary_file)
        messages.success(request, "Boundary processed.")
    except BoundaryParseError as exc:
        messages.error(request, f"Boundary ignored: {exc}")
