"""Abstract base models shared across Road Ferry apps."""

from django.db import models


class TimeStampedModel(models.Model):
    """Provides indexed creation and update timestamps."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
