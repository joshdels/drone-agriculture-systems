from django import forms
from django.contrib.auth import get_user_model

from .models import Farm
from .services import check_organization_change

User = get_user_model()


class FarmForm(forms.ModelForm):
    # Boundary is uploaded as a file and parsed server-side; the geometry
    # field itself is not edited directly in the form.
    boundary_file = forms.FileField(
        required=False,
        help_text="Optional GeoJSON, KML or zipped shapefile.",
    )
    managers = forms.ModelMultipleChoiceField(
        queryset=User.objects.filter(is_staff=False).order_by("username"),
        required=False,
        widget=forms.SelectMultiple(attrs={"size": 5}),
        help_text="Non-admin users who may view this farm (read-only).",
    )

    def clean_organization(self):
        organization = self.cleaned_data.get("organization")
        check_organization_change(self.instance, organization)
        return organization

    class Meta:
        model = Farm
        fields = [
            "organization", "name", "owner_name", "location", "description",
            "crop_type",
            "managers",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }
