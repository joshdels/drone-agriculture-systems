from rest_framework import viewsets

from apps.accounts.models import Membership, Organization
from apps.core.access import visible_farms, visible_flights
from apps.flights.models import FlightTrackPoint
from apps.farms.models import FarmAssignment
from apps.operations.models import Operation
from apps.products.models import Product, ProductKind
from apps.trees.models import Tree, TreeRevision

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


class OrganizationViewSet(ScopedModelViewSet):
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


class FarmViewSet(ScopedModelViewSet):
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


class OperationViewSet(ScopedModelViewSet):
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

    def get_queryset(self):
        return Product.objects.filter(
            operation__farm__in=visible_farms(self.request.user)
        )


class TreeViewSet(ScopedModelViewSet):
    serializer_class = TreeSerializer

    def get_queryset(self):
        return Tree.objects.filter(farm__in=visible_farms(self.request.user))


class TreeRevisionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = TreeRevisionSerializer
    permission_classes = [AuthenticatedReadAdminWrite]

    def get_queryset(self):
        return TreeRevision.objects.filter(
            tree__farm__in=visible_farms(self.request.user)
        )

