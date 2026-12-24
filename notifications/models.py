from django.contrib.auth.models import User
from django.db import models


class Notification(models.Model):
    """Database-backed notification for THUNAIVAN users."""

    TYPE_CHOICES = [
        ('registration', 'Registration Welcome'),
        ('offer_received', 'New Offer Received'),
        ('offer_accepted', 'Offer Accepted'),
        ('offer_rejected', 'Offer Declined'),
        ('nearby_help_alert', 'Nearby Help Alert'),
        ('nearby_request_accepted', 'Nearby Request Accepted'),
        ('new_message', 'New Message'),
        ('status_changed', 'Request Status Changed'),
        ('request_completed', 'Request Completed'),
        ('new_review', 'New Review Received'),
        ('safety_restriction', 'Account Restriction Notice'),
        ('report_update', 'Report Status Update'),
        ('appeal_update', 'Appeal Status Update'),
        ('system', 'Platform Notice'),
    ]

    recipient = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='notifications'
    )
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='triggered_notifications',
    )
    notification_type = models.CharField(
        max_length=30, choices=TYPE_CHOICES, default='system'
    )
    title = models.CharField(max_length=160)
    message = models.TextField(blank=True)
    link = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Notification for {self.recipient.username}: {self.title}'


class AdminNotification(models.Model):
    """Administrator notifications for registrations, safety reports, appeals, and bans."""

    TYPE_NEW_USER = 'new_user_registration'
    TYPE_NEW_REPORT = 'new_report'
    TYPE_HIGH_PRIORITY_REPORT = 'high_priority_report'
    TYPE_CRITICAL_REPORT = 'critical_safety_report'
    TYPE_APPEAL = 'appeal_submitted'
    TYPE_SUSPICIOUS_REPORTING = 'suspicious_reporting'
    TYPE_ACCOUNT_RESTRICTION = 'account_restriction'
    TYPE_ACCOUNT_BAN = 'account_ban'
    TYPE_SYSTEM = 'system'
    TYPE_CHOICES = [
        (TYPE_NEW_USER, 'New User Registration'),
        (TYPE_NEW_REPORT, 'New Safety Report'),
        (TYPE_HIGH_PRIORITY_REPORT, 'High-Priority Safety Report'),
        (TYPE_CRITICAL_REPORT, 'Critical Safety Report'),
        (TYPE_APPEAL, 'Appeal Submitted'),
        (TYPE_SUSPICIOUS_REPORTING, 'Suspicious Reporting Pattern'),
        (TYPE_ACCOUNT_RESTRICTION, 'Account Restriction Applied'),
        (TYPE_ACCOUNT_BAN, 'Account Ban Event'),
        (TYPE_SYSTEM, 'System Alert'),
    ]

    title = models.CharField(max_length=180)
    message = models.TextField()
    notification_type = models.CharField(
        max_length=40, choices=TYPE_CHOICES, default=TYPE_NEW_USER
    )
    priority = models.CharField(max_length=15, default='normal')
    link = models.CharField(max_length=255, blank=True)
    related_user = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='admin_notifications',
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'AdminNotification: {self.title}'


class PushSubscription(models.Model):
    """Stores browser Web Push / PWA alert subscriptions for instant local & online alerts."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='push_subscriptions',
    )
    endpoint = models.URLField(max_length=500, unique=True)
    p256dh = models.CharField(max_length=255, blank=True)
    auth = models.CharField(max_length=255, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f'PushSubscription({self.user.username})'
