"""Survey business logic."""
from django.core.exceptions import ValidationError

from apps.core.deletion import delete_unless_protected


def delete_operation(operation):
    """Delete a survey, or raise DeletionBlocked while products exist."""
    delete_unless_protected(operation)


def check_farm_change(operation, farm):
    """A survey with imagery cannot be moved to another farm."""
    if operation._state.adding or farm.pk == operation.farm_id:
        return
    if operation.products.exists():
        raise ValidationError(
            "The farm cannot change once the survey has products."
        )
