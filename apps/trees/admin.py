from django.contrib.gis import admin

from .models import Tree, TreeRevision


@admin.register(Tree)
class TreeAdmin(admin.GISModelAdmin):
    list_display = ("id", "farm", "status", "current_version", "updated_at")
    list_filter = ("status", "farm")
    readonly_fields = ("id", "current_version", "created_at", "updated_at")


@admin.register(TreeRevision)
class TreeRevisionAdmin(admin.GISModelAdmin):
    list_display = ("tree", "version", "status", "edited_by", "created_at")
    list_filter = ("status",)
    readonly_fields = (
        "id", "tree", "version", "location", "status", "edited_by",
        "reason", "source_product", "created_at", "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

