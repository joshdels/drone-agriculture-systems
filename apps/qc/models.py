"""Two-stage quality-control records (QC1 then QC2)."""
from django.conf import settings
from django.db import models

from apps.core.models import UUIDModel, UUIDTimeStampedModel


class Stage(models.TextChoices):
    QC1 = "qc1", "QC1"
    QC2 = "qc2", "QC2"


class QCAssignment(UUIDTimeStampedModel):
    """Permission for one staff user to review one organization at a stage.

    Revoked rows are kept as history; a new grant is a new row.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="qc_assignments",
    )
    stage = models.CharField(max_length=8, choices=Stage.choices)
    organization = models.ForeignKey(
        "accounts.Organization",
        on_delete=models.PROTECT,
        related_name="qc_assignments",
    )
    is_active = models.BooleanField(default=True)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="qc_assignments_granted",
    )
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="qc_assignments_revoked",
        null=True,
        blank=True,
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["organization", "stage", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "stage", "organization"],
                condition=models.Q(is_active=True),
                name="unique_active_qc_assignment",
            ),
            models.CheckConstraint(
                condition=models.Q(stage__in=Stage.values),
                name="qc_assignment_stage_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    is_active=True,
                    revoked_by__isnull=True,
                    revoked_at__isnull=True,
                )
                | models.Q(
                    is_active=False,
                    revoked_by__isnull=False,
                    revoked_at__isnull=False,
                ),
                name="qc_assignment_revocation_audited",
            ),
        ]

    def __str__(self):
        return f"{self.user} {self.get_stage_display()} {self.organization}"


class AppendOnlyError(Exception):
    """Raised on any attempt to change or remove a recorded review."""


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError("QC reviews cannot be changed.")

    def delete(self):
        raise AppendOnlyError("QC reviews cannot be deleted.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise AppendOnlyError("QC reviews cannot be changed.")

    def bulk_create(self, objs, *args, **kwargs):
        # update_conflicts is the fourth positional-or-keyword argument.
        if kwargs.get("update_conflicts") or (len(args) > 2 and args[2]):
            raise AppendOnlyError("QC reviews cannot be changed.")
        return super().bulk_create(objs, *args, **kwargs)


class QCReview(UUIDModel):
    """One reviewer's decision on one exact file (identified by checksum)."""

    class Decision(models.TextChoices):
        APPROVED = "approved", "Approved"
        RETURNED = "returned", "Returned"
        REJECTED = "rejected", "Rejected"

    product = models.ForeignKey(
        "products.Product",
        on_delete=models.PROTECT,
        related_name="qc_reviews",
    )
    asset = models.ForeignKey(
        "products.ProductAsset",
        on_delete=models.PROTECT,
        related_name="qc_reviews",
    )
    sha256 = models.CharField(max_length=64)
    manifest = models.JSONField(default=dict)
    stage = models.CharField(max_length=8, choices=Stage.choices)
    round = models.PositiveIntegerField()
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="qc_reviews",
    )
    decision = models.CharField(max_length=16, choices=Decision.choices)
    notes = models.TextField(blank=True)
    acknowledgements = models.JSONField(default=dict, blank=True)
    checklist_version = models.CharField(max_length=40)
    # Stored in UTC (USE_TZ); displayed in Asia/Manila.
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "stage", "round"],
                name="unique_review_per_stage_round",
            ),
            # One person cannot hold two stages of the same round.
            models.UniqueConstraint(
                fields=["product", "round", "reviewer"],
                name="unique_reviewer_per_round",
            ),
            models.CheckConstraint(
                condition=models.Q(stage__in=Stage.values),
                name="qc_review_stage_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    decision__in=["approved", "returned", "rejected"]
                ),
                name="qc_review_decision_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(round__gte=1),
                name="qc_review_round_from_one",
            ),
        ]

    def __str__(self):
        return f"{self.get_stage_display()} round {self.round}: {self.decision}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError("QC reviews cannot be changed.")
        # Never fall back to UPDATE for an already-used primary key.
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("QC reviews cannot be deleted.")
