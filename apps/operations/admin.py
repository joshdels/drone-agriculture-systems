from django.contrib import admin

from .models import Operation


@admin.register(Operation)
class OperationAdmin(admin.ModelAdmin):
    list_display = (
        "name", "farm", "flight", "operation_type", "operation_date"
    )
    list_filter = ("operation_type",)
    search_fields = ("name", "description")
    readonly_fields = ("id", "created_at", "updated_at")
