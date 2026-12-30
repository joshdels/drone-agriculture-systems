from django import forms
from django.contrib import admin

from .models import Product, ProductKind
from .services import UploadError, ingest_upload, validate_upload


@admin.register(ProductKind)
class ProductKindAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "data_type", "is_active")
    list_filter = ("data_type", "is_active")
    search_fields = ("name", "code")


class ProductAdminForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        if self.instance._state.adding and "output_file" not in self.errors:
            try:
                validate_upload(
                    data.get("output_file"),
                    product_type=data.get("product_type", ""),
                    kind=data.get("kind"),
                )
            except UploadError as exc:
                self.add_error("output_file", str(exc))
        return data


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    """Originals are write-once and products are never deleted here."""

    form = ProductAdminForm
    list_display = ("name", "kind", "product_type", "operation", "crs",
                    "file_size")
    list_filter = ("kind", "product_type")
    search_fields = ("name",)
    exclude = ("preview_file",)
    server_managed = (
        "id", "created_at", "file_size", "crs", "spatial_metadata",
        "uploaded_by", "processing_status", "review_status",
        "review_round", "footprint", "current_asset", "approved_asset",
        "withdrawn_at", "withdrawn_by", "withdrawal_reason",
    )

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return self.server_managed
        return self.server_managed + (
            "operation", "output_file", "product_type", "kind",
        )

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if change:
            super().save_model(request, obj, form, change)
            return
        ingest_upload(
            request.user,
            obj.operation,
            form.cleaned_data["output_file"],
            product=obj,
        )
