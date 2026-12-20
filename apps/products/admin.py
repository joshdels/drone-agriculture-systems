from django.contrib import admin

from .models import Product, ProductKind


@admin.register(ProductKind)
class ProductKindAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "data_type", "is_active")
    list_filter = ("data_type", "is_active")
    search_fields = ("name", "code")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "product_type", "operation", "crs",
                    "file_size")
    list_filter = ("kind", "product_type")
    search_fields = ("name",)
    readonly_fields = ("id", "created_at")
