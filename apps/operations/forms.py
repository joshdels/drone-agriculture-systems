from django import forms

from .models import Operation


class OperationForm(forms.ModelForm):
    def __init__(self, *args, farm=None, **kwargs):
        super().__init__(*args, **kwargs)
        farm = farm or getattr(self.instance, "farm", None)
        if farm and farm.pk:
            self.fields["flight"].queryset = farm.flights.all()

    class Meta:
        model = Operation
        fields = ["name", "operation_type", "flight", "description",
                  "operation_date", "notes"]
        widgets = {
            "operation_date": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }
