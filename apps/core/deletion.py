"""Refuse deletions that would destroy catalog records."""
from django.db import transaction
from django.db.models import ProtectedError


class DeletionBlocked(Exception):
    """The record still has products or other protected history."""


def delete_unless_protected(instance):
    try:
        with transaction.atomic():
            instance.delete()
    except ProtectedError as exc:
        raise DeletionBlocked(
            f"This {instance._meta.verbose_name} still has products or "
            "other protected records, so it cannot be deleted."
        ) from exc
