from django.contrib.auth.models import User
from django.db import models

from requests.models import HelpRequest


class Report(models.Model):
    """Safety and moderation report for inappropriate requests or user behavior."""

    TYPE_REQUEST = 'request'
    TYPE_USER = 'user'
    TYPE_CHOICES = [
        (TYPE_REQUEST, 'Help Request'),
        (TYPE_USER, 'User Account'),
    ]

    REASON_CHOICES = [
        ('illegal_or_harmful', 'Illegal, Dangerous, or Harmful Content'),
        ('fraud', 'Fraud, Scam, or Financial Exploitation'),
        ('harassment', 'Harassment, Abuse, or Hate Speech'),
        ('spam', 'Spam or Misleading Content'),
        ('inappropriate', 'Inappropriate or Off-Topic Content'),
        ('other', 'Other Safety Concern'),
    ]

    STATUS_OPEN = 'open'
    STATUS_REVIEWED = 'reviewed'
    STATUS_RESOLVED = 'resolved'
    STATUS_DISMISSED = 'dismissed'
    STATUS_CHOICES = [
        (STATUS_OPEN, 'Open'),
        (STATUS_REVIEWED, 'Under Review'),
        (STATUS_RESOLVED, 'Resolved'),
        (STATUS_DISMISSED, 'Dismissed'),
    ]

    reporter = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='reports_filed'
    )
    report_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    reported_request = models.ForeignKey(
        HelpRequest,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='reports',
    )
    reported_user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='reports_against',
    )
    reason = models.CharField(max_length=30, choices=REASON_CHOICES)
    details = models.TextField(max_length=1500)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN
    )
    admin_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        target = self.reported_request or self.reported_user
        return f'Report ({self.get_reason_display()}) on {target}'


class ContactMessage(models.Model):
    """Contact Us form submissions stored in the database."""

    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=180)
    message = models.TextField(max_length=2000)
    is_resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.subject} - {self.name}'


class AdminActivityLog(models.Model):
    """Records administrative actions across the Admin Portal for operational accountability."""

    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='admin_activity_logs',
    )
    action = models.CharField(max_length=80)
    target_type = models.CharField(max_length=50, blank=True)
    target_id = models.PositiveIntegerField(null=True, blank=True)
    details = models.TextField(blank=True)
    environment = models.CharField(max_length=20, default='local')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        actor_name = self.actor.username if self.actor else 'system'
        return f'{self.action} by {actor_name} ({self.created_at:%Y-%m-%d %H:%M})'
