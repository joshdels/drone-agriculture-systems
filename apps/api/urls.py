from rest_framework.routers import DefaultRouter

from .views import (
    FarmAssignmentViewSet, FarmViewSet, FlightTrackPointViewSet,
    FlightViewSet, MembershipViewSet,
    OperationViewSet, OrganizationViewSet, ProductKindViewSet, ProductViewSet,
    TreeRevisionViewSet, TreeViewSet,
)

router = DefaultRouter()
router.register("organizations", OrganizationViewSet, basename="organization")
router.register("memberships", MembershipViewSet, basename="membership")
router.register("farms", FarmViewSet, basename="farm")
router.register("farm-assignments", FarmAssignmentViewSet, basename="assignment")
router.register("flights", FlightViewSet, basename="flight")
router.register(
    "flight-track-points", FlightTrackPointViewSet,
    basename="flight-track-point",
)
router.register("surveys", OperationViewSet, basename="survey")
router.register("product-kinds", ProductKindViewSet, basename="product-kind")
router.register("products", ProductViewSet, basename="product")
router.register("trees", TreeViewSet, basename="tree")
router.register("tree-revisions", TreeRevisionViewSet, basename="tree-revision")

urlpatterns = router.urls

