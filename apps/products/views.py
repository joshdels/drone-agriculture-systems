import mimetypes
import os

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404

from apps.analysis.services import default_analyses_for_product
from apps.core.access import admin_required, get_product
from django.shortcuts import redirect, render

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
def product_download(request, pk):
    """Protected download. Ownership is enforced by get_product; the file is
    streamed from its stored path (never a client-supplied path)."""
    product = get_product(request.user, pk)
    if not product.output_file or not os.path.exists(product.output_file.path):
        raise Http404("File not found.")
    return FileResponse(
        open(product.output_file.path, "rb"),
        as_attachment=True,
        filename=os.path.basename(product.output_file.name),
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
def product_analyze(request, pk):
    """Queue the default analyses for this product."""
    product = get_product(request.user, pk)
    if request.method == "POST":
        from apps.analysis.services import run_analysis

        analyses = default_analyses_for_product(product)
        for analysis in analyses:
            run_analysis(analysis)
    return redirect(product)
