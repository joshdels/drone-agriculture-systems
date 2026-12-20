from rest_framework import serializers

from apps.accounts.models import Membership, Organization
from apps.farms.models import Farm, FarmAssignment
from apps.flights.models import Flight, FlightTrackPoint
from apps.operations.models import Operation
from apps.products.models import Product, ProductKind
from apps.trees.models import Tree, TreeRevision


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

        return tree_counts(obj)


class FarmAssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = FarmAssignment
        fields = "__all__"


class FlightSerializer(serializers.ModelSerializer):
    class Meta:
        model = Flight
        fields = "__all__"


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
    class Meta:
        model = Product
        fields = "__all__"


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
        read_only_fields = fields

