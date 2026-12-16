from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from offers.models import HelpConnection


class Review(models.Model):
    """Rating and written feedback exchanged after a help request is completed."""

    connection = models.ForeignKey(
        HelpConnection, on_delete=models.CASCADE, related_name='reviews'
    )
    reviewer = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='reviews_given'
    )
    reviewee = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='reviews_received'
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['connection', 'reviewer'],
                name='unique_review_per_connection_reviewer',
            )
        ]

    def __str__(self):
        return f'{self.rating}/5 by {self.reviewer.username} for {self.reviewee.username}'
