"""QC assignment business logic."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.access import is_admin

from .models import QCAssignment


def _require_staff(user):
    if not (is_admin(user) and user.is_active):
        raise PermissionDenied("Administrator access required.")


@transaction.atomic
def grant_assignment(*, granted_by, user, stage, organization):
    """Give a staff user a QC stage for an organization (idempotent)."""
    _require_staff(granted_by)
    if not (user.is_staff and user.is_active):
        raise ValidationError("QC reviewers must be active staff users.")
    assignment = QCAssignment.objects.filter(
        user=user, stage=stage, organization=organization, is_active=True
    ).first()
    if assignment:
        return assignment
    assignment = QCAssignment(
        user=user,
        stage=stage,
        organization=organization,
        granted_by=granted_by,
    )
    assignment.full_clean()
    assignment.save()
    return assignment


@transaction.atomic
def revoke_assignment(*, revoked_by, assignment):
    """Deactivate an assignment while keeping who revoked it and when."""
    _require_staff(revoked_by)
    assignment = QCAssignment.objects.select_for_update().get(
        pk=assignment.pk
    )
    if assignment.is_active:
        assignment.is_active = False
        assignment.revoked_by = revoked_by
        assignment.revoked_at = timezone.now()
        assignment.save(update_fields=[
            "is_active", "revoked_by", "revoked_at", "updated_at",
        ])
    return assignment
