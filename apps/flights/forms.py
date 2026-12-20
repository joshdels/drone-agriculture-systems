from django import forms

from apps.farms.models import Farm

from .models import Flight


class FlightForm(forms.ModelForm):
    farms = forms.ModelMultipleChoiceField(
        queryset=Farm.objects.all().order_by("name"),
        required=False,
        widget=forms.SelectMultiple(attrs={"size": 6}),
        help_text="The farm(s) this flight covers. A flight may span several.",
    )
    coverage_file = forms.FileField(
        required=False,
        help_text="Optional flown footprint: GeoJSON, KML or zipped shapefile.",
    )

    class Meta:
        model = Flight
        fields = [
            "name", "status", "farms", "flight_date", "drone_model",
            "flight_altitude", "sensor_type", "notes",
        ]
        widgets = {
            "flight_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }
