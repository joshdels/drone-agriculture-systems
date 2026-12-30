from django.core.exceptions import ValidationError as DjangoValidationError
from django.urls import reverse
from rest_framework import serializers

from apps.accounts.models import Membership, Organization
from apps.core.access import visible_farms, visible_trees
from apps.farms.models import Farm, FarmAssignment
from apps.farms.services import check_organization_change
from apps.flights.models import Flight, FlightTrackPoint
from apps.operations.models import Operation
from apps.operations.services import check_farm_change
from apps.products.models import Product, ProductKind
from apps.products.services import UploadError, ingest_upload
from apps.trees.models import Tree, TreeRevision


def _run_check(field, check, *args):
    """Surface a service-level validation error on one API field."""
    try:
        check(*args)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({field: exc.messages}) from exc


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = "__all__"


class MembershipSerializer(serializers.ModelSerializer):
    class Meta:
        model = Membership
        fields = "__all__"


class FarmSerializer(serializers.ModelSerializer):
    tree_counts = serializers.SerializerMethodField()

    class Meta:
        model = Farm
        exclude = ["managers"]

    def get_tree_counts(self, obj):
        from apps.trees.services import tree_counts

        return tree_counts(
            obj, visible_trees(self.context["request"].user)
        )

    def validate(self, attrs):
        if self.instance and "organization" in attrs:
            _run_check(
                "organization",
                check_organization_change,
                self.instance,
                attrs["organization"],
            )
        return attrs


class FarmAssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = FarmAssignment
        fields = "__all__"


class FlightSerializer(serializers.ModelSerializer):
    """``farms`` is writable, but reads list only the caller's farms."""

    class Meta:
        model = Flight
        fields = "__all__"
        extra_kwargs = {
            "farms": {"write_only": True},
            "owner": {"write_only": True},
        }

    def to_representation(self, instance):
        data = super().to_representation(instance)
        farms = visible_farms(self.context["request"].user)
        data["farms"] = list(
            farms.filter(flights=instance).values_list("id", flat=True)
        )
        return data


class FlightTrackPointSerializer(serializers.ModelSerializer):
    class Meta:
        model = FlightTrackPoint
        fields = "__all__"


class OperationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Operation
        fields = "__all__"

    def validate(self, attrs):
        farm = attrs.get("farm", getattr(self.instance, "farm", None))
        flight = attrs.get("flight", getattr(self.instance, "flight", None))
        if self.instance and "farm" in attrs:
            _run_check(
                "farm", check_farm_change, self.instance, attrs["farm"]
            )
        if flight and farm and not flight.farms.filter(pk=farm.pk).exists():
            raise serializers.ValidationError(
                {"flight": "The flight must cover the survey farm."}
            )
        return attrs


class ProductKindSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductKind
        fields = "__all__"


class ProductSerializer(serializers.ModelSerializer):
    """``output_file`` is accepted on create only and never emitted."""

    download_url = serializers.SerializerMethodField()
    # A plain FileField: ingest_upload owns all content validation.
    output_file = serializers.FileField(write_only=True)

    class Meta:
        model = Product
        # Explicit allowlist. ``preview_file`` is server-generated only.
        fields = [
            "id", "created_at", "operation", "kind", "name", "product_type",
            "output_file", "file_size", "crs", "spatial_metadata",
            "processing_status", "review_status", "review_round",
            "download_url",
        ]
        read_only_fields = [
            "id", "created_at", "file_size", "crs", "spatial_metadata",
            "processing_status", "review_status", "review_round",
        ]

    def get_fields(self):
        fields = super().get_fields()
        if isinstance(self.instance, Product):
            fields["output_file"].required = False
        return fields

    def validate(self, attrs):
        if self.instance:
            if "output_file" in attrs:
                raise serializers.ValidationError(
                    {"output_file": "The original file cannot be replaced."}
                )
            operation = attrs.get("operation", self.instance.operation)
            if operation != self.instance.operation:
                raise serializers.ValidationError(
                    {"operation": "A product cannot move between surveys."}
                )
            for field in ("product_type", "kind"):
                current = getattr(self.instance, field)
                if field in attrs and attrs[field] != current:
                    raise serializers.ValidationError(
                        {field: "This cannot change after upload."}
                    )
        return attrs

    def create(self, validated_data):
        file = validated_data.pop("output_file")
        operation = validated_data.pop("operation")
        try:
            return ingest_upload(
                self.context["request"].user,
                operation,
                file,
                **validated_data,
            )
        except UploadError as exc:
            raise serializers.ValidationError(
                {"output_file": str(exc)}
            ) from exc

    def get_download_url(self, obj):
        url = reverse("products:download", args=[obj.pk])
        return self.context["request"].build_absolute_uri(url)


class TreeSerializer(serializers.ModelSerializer):
    reason = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=300
    )

    class Meta:
        model = Tree
        fields = "__all__"
        read_only_fields = [
            "current_version", "created_at", "updated_at"
        ]

    def create(self, validated_data):
        from apps.trees.services import create_tree

        reason = validated_data.pop("reason", "")
        return create_tree(
            edited_by=self.context["request"].user,
            reason=reason,
            **validated_data,
        )

    def update(self, instance, validated_data):
        from apps.trees.services import revise_tree

        if "farm" in validated_data and validated_data["farm"] != instance.farm:
            raise serializers.ValidationError("A tree cannot move between farms.")
        validated_data.pop("farm", None)
        reason = validated_data.pop("reason", "")
        return revise_tree(
            instance,
            edited_by=self.context["request"].user,
            reason=reason,
            **validated_data,
        )


class TreeRevisionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TreeRevision
        fields = "__all__"

