from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from apps.core.access import admin_required, get_farm, get_operation

from .forms import OperationForm


@login_required
@admin_required
def operation_create(request, farm_pk):
    farm = get_farm(request.user, farm_pk)
    if request.method == "POST":
        form = OperationForm(request.POST, farm=farm)
        if form.is_valid():
            op = form.save(commit=False)
            op.farm = farm
            op.save()
            messages.success(request, "Operation created.")
            return redirect(op)
    else:
        form = OperationForm(farm=farm)
    return render(request, "operations/form.html", {
        "form": form, "farm": farm, "mode": "create",
    })


@login_required
def operation_detail(request, pk):
    op = get_operation(request.user, pk)
    return render(request, "operations/detail.html", {
        "operation": op,
        "products": op.products.all(),
    })


@login_required
@admin_required
def operation_edit(request, pk):
    op = get_operation(request.user, pk)
    if request.method == "POST":
        form = OperationForm(request.POST, instance=op, farm=op.farm)
        if form.is_valid():
            form.save()
            messages.success(request, "Operation updated.")
            return redirect(op)
    else:
        form = OperationForm(instance=op, farm=op.farm)
    return render(request, "operations/form.html", {
        "form": form, "farm": op.farm, "mode": "edit", "operation": op,
    })


@login_required
@admin_required
def operation_delete(request, pk):
    op = get_operation(request.user, pk)
    farm = op.farm
    if request.method == "POST":
        op.delete()
        messages.success(request, "Operation deleted.")
        return redirect(farm)
    return render(request, "operations/confirm_delete.html", {"operation": op})
