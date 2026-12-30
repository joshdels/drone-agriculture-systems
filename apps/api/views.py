from rest_framework import status, viewsets
from rest_framework.exceptions import APIException

from apps.accounts.models import Membership, Organization
from apps.core.access import (
    visible_farms,
    visible_flights,
    visible_products,
    visible_tree_revisions,
    visible_trees,
)
from apps.core.deletion import DeletionBlocked, delete_unless_protected
from apps.flights.models import FlightTrackPoint
from apps.farms.models import FarmAssignment
from apps.operations.models import Operation
from apps.products.models import ProductKind

from .permissions import AuthenticatedReadAdminWrite
from .serializers import (
    FarmAssignmentSerializer, FarmSerializer, FlightSerializer,
    FlightTrackPointSerializer,
    MembershipSerializer, OperationSerializer, OrganizationSerializer,
    ProductKindSerializer, ProductSerializer, TreeRevisionSerializer,
    TreeSerializer,
)


class ScopedModelViewSet(viewsets.ModelViewSet):
    permission_classes = [AuthenticatedReadAdminWrite]


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"


class ProtectedDestroyMixin:
    """Answer 409 instead of failing when history blocks a delete."""

    def perform_destroy(self, instance):
        try:
            delete_unless_protected(instance)
        except DeletionBlocked as exc:
            raise Conflict(str(exc)) from exc


class OrganizationViewSet(ProtectedDestroyMixin, ScopedModelViewSet):
    serializer_class = OrganizationSerializer

    def get_queryset(self):
        if self.request.user.is_staff:
            return Organization.objects.all()
        return Organization.objects.filter(
            memberships__user=self.request.user,
            memberships__status=Membership.Status.ACTIVE,
        ).distinct()


class MembershipViewSet(ScopedModelViewSet):
    serializer_class = MembershipSerializer

    def get_queryset(self):
        organizations = OrganizationViewSet()
        organizations.request = self.request
        return Membership.objects.filter(
            organization__in=organizations.get_queryset()
        )


class FarmViewSet(ProtectedDestroyMixin, ScopedModelViewSet):
    serializer_class = FarmSerializer

    def get_queryset(self):
        return visible_farms(self.request.user)


class FarmAssignmentViewSet(ScopedModelViewSet):
    serializer_class = FarmAssignmentSerializer

    def get_queryset(self):
        return FarmAssignment.objects.filter(
            farm__in=visible_farms(self.request.user)
        )


class FlightViewSet(ScopedModelViewSet):
    serializer_class = FlightSerializer

    def get_queryset(self):
        return visible_flights(self.request.user)


class FlightTrackPointViewSet(ScopedModelViewSet):
    serializer_class = FlightTrackPointSerializer

    def get_queryset(self):
        return FlightTrackPoint.objects.filter(
            flight__in=visible_flights(self.request.user)
        )


class OperationViewSet(ProtectedDestroyMixin, ScopedModelViewSet):
    serializer_class = OperationSerializer

    def get_queryset(self):
        return Operation.objects.filter(
            farm__in=visible_farms(self.request.user)
        )


class ProductKindViewSet(ScopedModelViewSet):
    serializer_class = ProductKindSerializer

    def get_queryset(self):
        return ProductKind.objects.filter(is_active=True)


class ProductViewSet(ScopedModelViewSet):
    serializer_class = ProductSerializer
    # No DELETE: originals and their provenance are retained.
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        return visible_products(self.request.user)


class TreeViewSet(ScopedModelViewSet):
    serializer_class = TreeSerializer

    def get_queryset(self):
        return visible_trees(self.request.user)


class TreeRevisionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = TreeRevisionSerializer
    permission_classes = [AuthenticatedReadAdminWrite]

    def get_queryset(self):
        return visible_tree_revisions(self.request.user)

