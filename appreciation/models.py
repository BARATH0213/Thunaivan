import uuid
from django.contrib.auth.models import User
from django.db import models
from django.db.models import Q

from requests.models import HelpCategory, HelpRequest


class AchievementLevel(models.Model):
    """Configurable achievement tiers for verified community contributions."""

    BADGE_BEGINNER = 'beginner'
    BADGE_BRONZE = 'bronze'
    BADGE_SILVER = 'silver'
    BADGE_GOLD = 'gold'
    BADGE_PLATINUM = 'platinum'
    BADGE_CHOICES = [
        (BADGE_BEGINNER, 'Beginner Hand Badge'),
        (BADGE_BRONZE, 'Bronze Badge'),
        (BADGE_SILVER, 'Silver Badge'),
        (BADGE_GOLD, 'Gold Badge'),
        (BADGE_PLATINUM, 'Platinum Star Badge'),
    ]

    level_number = models.PositiveSmallIntegerField(unique=True)
    title = models.CharField(max_length=100)
    min_contributions = models.PositiveIntegerField(
        help_text='Minimum verified contributions (Free + Paid equally) to earn this level.'
    )
    badge_style = models.CharField(
        max_length=20, choices=BADGE_CHOICES, default=BADGE_BEGINNER
    )
    congratulatory_message = models.TextField()
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['level_number']

    def __str__(self):
        return f'Level {self.level_number} – {self.title} ({self.min_contributions}+)'


class UserContribution(models.Model):
    """Verified record of a completed help request credited equally whether Free or Paid."""

    SERVICE_FREE = 'free'
    SERVICE_PAID = 'paid'
    SERVICE_CHOICES = [
        (SERVICE_FREE, 'Free Help'),
        (SERVICE_PAID, 'Paid Help'),
    ]

    STATUS_VERIFIED = 'verified'
    STATUS_DISPUTED = 'disputed'
    STATUS_REVOKED = 'revoked'
    STATUS_CHOICES = [
        (STATUS_VERIFIED, 'Verified'),
        (STATUS_DISPUTED, 'Disputed'),
        (STATUS_REVOKED, 'Revoked'),
    ]

    help_request = models.OneToOneField(
        HelpRequest, on_delete=models.CASCADE, related_name='contribution'
    )
    helper = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='contributions'
    )
    seeker = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='received_contributions'
    )
    service_type = models.CharField(
        max_length=10, choices=SERVICE_CHOICES, default=SERVICE_FREE
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_VERIFIED
    )
    is_verified = models.BooleanField(default=True)
    verified_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-verified_at']

    def __str__(self):
        return (
            f'{self.helper.username} helped {self.seeker.username} '
            f'({self.get_service_type_display()})'
        )


class UserAchievement(models.Model):
    """Tracks each achievement level earned by a helper."""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='achievements'
    )
    level = models.ForeignKey(
        AchievementLevel, on_delete=models.PROTECT, related_name='awarded_users'
    )
    contribution_count_at_award = models.PositiveIntegerField(default=1)
    awarded_at = models.DateTimeField(auto_now_add=True)
    is_revoked = models.BooleanField(default=False)
    revoked_reason = models.TextField(blank=True)

    class Meta:
        ordering = ['level__level_number']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'level'],
                name='unique_user_achievement_level',
            )
        ]

    def __str__(self):
        return f'{self.user.username} – {self.level.title}'


def generate_certificate_id():
    return f'THN-{uuid.uuid4().hex[:10].upper()}'


class AppreciationCertificate(models.Model):
    """Downloadable & publicly verifiable digital certificate for an earned achievement."""

    certificate_id = models.CharField(
        max_length=32, unique=True, default=generate_certificate_id
    )
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='certificates'
    )
    user_achievement = models.ForeignKey(
        UserAchievement, on_delete=models.CASCADE, related_name='certificates'
    )
    level = models.ForeignKey(
        AchievementLevel, on_delete=models.PROTECT, related_name='certificates'
    )
    recipient_name = models.CharField(max_length=150)
    total_contributions = models.PositiveIntegerField(default=0)
    free_contributions = models.PositiveIntegerField(default=0)
    paid_contributions = models.PositiveIntegerField(default=0)
    issued_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)
    is_replacement = models.BooleanField(default=False)

    class Meta:
        ordering = ['-issued_at']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'level'],
                condition=Q(is_active=True),
                name='unique_active_certificate_per_user_level',
            )
        ]

    def __str__(self):
        return f'{self.certificate_id} ({self.recipient_name} - {self.level.title})'


class AchievementNotification(models.Model):
    """THUNAIVAN STAR award messages & one-time level-up celebration records."""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='achievement_notifications'
    )
    achievement = models.ForeignKey(
        UserAchievement,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    contribution = models.ForeignKey(
        UserContribution,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    certificate = models.ForeignKey(
        AppreciationCertificate,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='notifications',
    )
    title = models.CharField(max_length=180)
    message = models.TextField()
    is_level_up = models.BooleanField(default=False)
    is_celebration_shown = models.BooleanField(default=False)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Appreciation for {self.user.username}: {self.title}'


class ImpactStory(models.Model):
    """Curated community kindness stories displayed on the THUNAIVAN Impact Wall."""

    contribution = models.OneToOneField(
        UserContribution,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='impact_story',
    )
    helper = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='impact_stories_as_helper'
    )
    seeker = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='impact_stories_as_seeker'
    )
    category = models.ForeignKey(
        HelpCategory, on_delete=models.PROTECT, related_name='impact_stories'
    )
    service_type = models.CharField(
        max_length=10,
        choices=UserContribution.SERVICE_CHOICES,
        default=UserContribution.SERVICE_FREE,
    )
    thank_you_message = models.TextField(max_length=800)
    seeker_permission_granted = models.BooleanField(default=False)
    helper_permission_granted = models.BooleanField(default=False)
    is_approved = models.BooleanField(default=False)
    is_featured = models.BooleanField(default=False)
    completion_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Impact Stories'
        ordering = ['-is_featured', '-completion_date', '-created_at']

    def __str__(self):
        return f'Story: {self.helper.username} ({self.category.name})'

    @property
    def is_publishable(self):
        return (
            self.is_approved
            and self.seeker_permission_granted
            and self.helper_permission_granted
        )


class MonthlyRecognition(models.Model):
    """Monthly community appreciation highlights managed by administrators."""

    TYPE_HELPER_OF_MONTH = 'helper_of_month'
    TYPE_TOP_CONTRIBUTOR = 'top_contributor'
    TYPE_INSPIRING_STORY = 'inspiring_story'
    TYPE_MILESTONE = 'milestone'
    TYPE_CHOICES = [
        (TYPE_HELPER_OF_MONTH, 'Community Helper of the Month'),
        (TYPE_TOP_CONTRIBUTOR, 'Most Appreciated Contributor'),
        (TYPE_INSPIRING_STORY, 'Inspiring Community Story'),
        (TYPE_MILESTONE, 'Recent Achievement Milestone'),
    ]

    month = models.DateField(help_text='Use the 1st day of the recognized month.')
    recognition_type = models.CharField(max_length=30, choices=TYPE_CHOICES)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='monthly_recognitions'
    )
    title = models.CharField(max_length=160)
    summary = models.TextField(max_length=600)
    verified_contributions_count = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-month', '-created_at']

    def __str__(self):
        return f'{self.get_recognition_type_display()} – {self.user.username} ({self.month:%b %Y})'


class AchievementAuditLog(models.Model):
    """Audit trail for admin verifications, threshold edits, and award revocations."""

    admin_user = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='appreciation_audit_actions',
    )
    target_user = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='appreciation_audit_logs',
    )
    action = models.CharField(max_length=80)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} ({self.created_at:%Y-%m-%d %H:%M})'
