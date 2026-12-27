import os

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render

from apps.core.access import admin_required, get_analysis

from .services import run_analysis


@login_required
def analysis_detail(request, pk):
    analysis = get_analysis(request.user, pk)
    return render(request, "analysis/detail.html", {"analysis": analysis})


@login_required
def analysis_download(request, pk):
    """Protected result download, scoped by get_analysis."""
    analysis = get_analysis(request.user, pk)
    result = analysis.result_file
    if not result or not os.path.exists(result.path):
        raise Http404("File not found.")
    return FileResponse(
        open(result.path, "rb"),
        as_attachment=True,
        filename=os.path.basename(result.name),
    )


@login_required
@admin_required
def analysis_run(request, pk):
    analysis = get_analysis(request.user, pk)
    if request.method == "POST":
        run_analysis(analysis)
    return redirect(analysis)
