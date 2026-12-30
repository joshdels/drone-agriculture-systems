from django import forms
from django.contrib import admin

from .models import Operation
from .services import check_farm_change


class OperationAdminForm(forms.ModelForm):
    def clean_farm(self):
        farm = self.cleaned_data["farm"]
        check_farm_change(self.instance, farm)
        return farm


@admin.register(Operation)
class OperationAdmin(admin.ModelAdmin):
    form = OperationAdminForm
    list_display = (
        "name", "farm", "flight", "operation_type", "operation_date"
    )
    list_filter = ("operation_type",)
    search_fields = ("name", "description")
    readonly_fields = ("id", "created_at", "updated_at")
