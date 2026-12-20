from django.contrib.gis import admin

from .models import Farm, FarmAssignment


@admin.register(Farm)
class FarmAdmin(admin.GISModelAdmin):
    list_display = (
        "name", "organization", "owner", "crop_type", "area_hectares",
        "created_at",
    )
    search_fields = ("name", "owner_name", "location", "crop_type")
    list_filter = ("crop_type",)
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(FarmAssignment)
class FarmAssignmentAdmin(admin.ModelAdmin):
    list_display = ("user", "farm", "is_active", "assigned_by", "created_at")
    list_filter = ("is_active", "farm")
    readonly_fields = ("id", "created_at", "updated_at")
