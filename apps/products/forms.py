from django import forms

from .models import Product
from .services import UploadError, validate_upload

_UPLOAD_TYPES = [
    Product.Type.ORTHOMOSAIC,
    Product.Type.DSM,
    Product.Type.DTM,
    Product.Type.RGB,
    Product.Type.OTHER,
]


class ProductUploadForm(forms.Form):
    name = forms.CharField(max_length=200)
    product_type = forms.ChoiceField(
        label="Type",
        choices=[(t.value, t.label) for t in _UPLOAD_TYPES],
    )
    file = forms.FileField(
        label="GeoTIFF",
        help_text="The original is stored unmodified.",
        widget=forms.ClearableFileInput(attrs={"accept": ".tif,.tiff"}),
    )

    def clean(self):
        data = super().clean()
        file = data.get("file")
        if file:
            try:
                # ingest_upload does the full pixel read; do it only once.
                validate_upload(
                    file,
                    product_type=data.get("product_type", ""),
                    read_pixels=False,
                )
            except UploadError as exc:
                self.add_error("file", str(exc))
        return data


class WithdrawForm(forms.Form):
    reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Recorded with your name and the time.",
    )
