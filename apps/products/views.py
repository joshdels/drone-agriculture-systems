import mimetypes
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.utils.text import slugify

from apps.analysis.services import default_analyses_for_product, run_analysis
from apps.core.access import admin_required, get_operation, get_product

from .forms import ProductUploadForm, WithdrawForm
from .services import UploadError, ingest_upload, withdraw_product

# Only these may be rendered inline; anything else could execute as markup.
PREVIEW_CONTENT_TYPES = {
    "image/gif", "image/jpeg", "image/png", "image/webp",
}

# Python 3.12 has no built-in .webp mapping, and the slim container may lack
# /etc/mime.types, so register it explicitly to keep WebP previews working.
mimetypes.add_type("image/webp", ".webp")


@login_required
def product_detail(request, pk):
    product = get_product(request.user, pk)
    return render(request, "products/detail.html", {
        "product": product,
        "analyses": product.analyses.all(),
    })


@login_required
@admin_required
def product_upload(request, operation_pk):
    operation = get_operation(request.user, operation_pk)
    form = ProductUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            product = ingest_upload(
                request.user,
                operation,
                data["file"],
                name=data["name"],
                product_type=data["product_type"],
            )
        except UploadError as exc:
            form.add_error("file", str(exc))
        else:
            messages.success(request, "Product uploaded.")
            return redirect(product)
    return render(request, "products/upload.html", {
        "form": form, "operation": operation,
    })


@login_required
def product_download(request, pk):
    """Protected download. Ownership is enforced by get_product; the file is
    streamed from its stored path (never a client-supplied path)."""
    product = get_product(request.user, pk)
    if not product.output_file or not os.path.exists(product.output_file.path):
        raise Http404("File not found.")
    return FileResponse(
        open(product.output_file.path, "rb"),
        as_attachment=True,
        filename=_download_name(product.name, product.output_file.name),
    )


@login_required
def product_preview(request, pk):
    """Protected inline preview image, scoped like product_download."""
    product = get_product(request.user, pk)
    preview = product.preview_file
    if not preview or not os.path.exists(preview.path):
        raise Http404("File not found.")
    content_type, _ = mimetypes.guess_type(preview.name)
    if content_type not in PREVIEW_CONTENT_TYPES:
        raise Http404("Preview not available.")
    response = FileResponse(
        open(preview.path, "rb"), content_type=content_type
    )
    response["Cache-Control"] = "private, max-age=300"
    response["Vary"] = "Cookie"
    return response


@login_required
@admin_required
def product_withdraw(request, pk):
    product = get_product(request.user, pk)
    form = WithdrawForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        withdraw_product(request.user, product, form.cleaned_data["reason"])
        messages.success(request, "Product withdrawn.")
        return redirect(product)
    return render(request, "products/withdraw.html", {
        "form": form, "product": product,
    })


@login_required
@admin_required
def product_analyze(request, pk):
    """Run the default analyses for this product."""
    product = get_product(request.user, pk)
    if request.method == "POST":
        for analysis_type, name in default_analyses_for_product(product):
            run_analysis(product, analysis_type, name)
    return redirect(product)


def _download_name(label, stored_name):
    """Readable attachment name; storage keys themselves are UUIDs."""
    extension = os.path.splitext(stored_name)[1]
    return f"{slugify(label) or 'download'}{extension}"
