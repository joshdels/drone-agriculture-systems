from django.contrib import admin
from django.contrib.gis import admin as gis_admin

from .models import Flight, FlightImage, FlightTrackPoint


class FlightImageInline(admin.TabularInline):
    model = FlightImage
    extra = 0
    readonly_fields = ("id", "original_filename", "file_size",
                       "latitude", "longitude", "created_at")
    fields = readonly_fields
    can_delete = True


class FlightTrackPointInline(admin.TabularInline):
    model = FlightTrackPoint
    extra = 0
    readonly_fields = ("id",)


@admin.register(Flight)
class FlightAdmin(admin.ModelAdmin):
    list_display = (
        "name", "status", "owner", "flight_date", "image_count"
    )
    list_filter = ("status",)
    search_fields = ("name", "drone_model", "sensor_type")
    readonly_fields = ("id", "created_at", "updated_at")
    filter_horizontal = ("farms",)
    inlines = [FlightImageInline, FlightTrackPointInline]


@admin.register(FlightImage)
class FlightImageAdmin(admin.ModelAdmin):
    list_display = ("original_filename", "flight", "file_size",
                    "latitude", "longitude")
    search_fields = ("original_filename",)
    readonly_fields = ("id", "created_at")


@admin.register(FlightTrackPoint)
class FlightTrackPointAdmin(gis_admin.GISModelAdmin):
    list_display = ("flight", "sequence", "altitude", "captured_at")
    list_filter = ("flight",)
    readonly_fields = ("id",)
