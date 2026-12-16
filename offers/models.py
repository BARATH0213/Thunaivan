from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models

from requests.models import HelpRequest


class HelpOffer(models.Model):
    """An offer submitted by a helper to assist with a HelpRequest."""

    STATUS_PENDING = 'pending'
    STATUS_ACCEPTED = 'accepted'
    STATUS_REJECTED = 'rejected'
    STATUS_WITHDRAWN = 'withdrawn'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_ACCEPTED, 'Accepted'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_WITHDRAWN, 'Withdrawn'),
    ]

    help_request = models.ForeignKey(
        HelpRequest, on_delete=models.CASCADE, related_name='offers'
    )
    helper = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='sent_offers'
    )
    message = models.TextField(
        help_text='Explain how you can help and your relevant experience.'
    )
    service_type = models.CharField(
        max_length=10,
        choices=[('free', 'Free Help'), ('paid', 'Paid Help')],
        default='free',
        blank=True,
    )
    proposed_amount = models.CharField(
        max_length=60,
        blank=True,
        help_text='Optional agreed fee or estimate if Paid Help.',
    )
    availability = models.CharField(
        max_length=120,
        blank=True,
        help_text='e.g., Weekdays after 6 PM IST, or Immediately',
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['help_request', 'helper'],
                name='unique_offer_per_helper_request',
            )
        ]

    def __str__(self):
        return f'Offer by {self.helper.username} for "{self.help_request.title}"'

    def clean(self):
        if self.help_request_id and self.helper_id:
            if self.helper_id == self.help_request.seeker_id:
                raise ValidationError('You cannot submit an offer for your own request.')


class HelpConnection(models.Model):
    """Confirmed connection between a seeker and a selected helper for a request."""

    help_request = models.OneToOneField(
        HelpRequest, on_delete=models.CASCADE, related_name='connection'
    )
    offer = models.OneToOneField(
        HelpOffer, on_delete=models.CASCADE, related_name='connection'
    )
    seeker = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='seeker_connections'
    )
    helper = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='helper_connections'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return (
            f'Connection: {self.seeker.username} & {self.helper.username} '
            f'({self.help_request.title})'
        )
