import os
import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.utils import timezone

from offers.models import HelpOffer
from requests.models import HelpRequest

# Private storage outside MEDIA_ROOT so uploaded evidence is never publicly served
evidence_storage = FileSystemStorage(
    location=str(getattr(settings, 'PRIVATE_EVIDENCE_ROOT', settings.BASE_DIR / 'private_evidence'))
)


def evidence_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f'reports/{uuid.uuid4().hex}{ext}'


def appeal_evidence_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f'appeals/{uuid.uuid4().hex}{ext}'


class ModeratorRole(models.Model):
    """Role-based access control for Trust & Safety moderators and admins."""

    ROLE_SUPER_ADMIN = 'super_admin'
    ROLE_SENIOR_MODERATOR = 'senior_moderator'
    ROLE_SAFETY_MODERATOR = 'safety_moderator'
    ROLE_SUPPORT_ADMIN = 'support_admin'

    ROLE_CHOICES = [
        (ROLE_SUPER_ADMIN, 'Super Admin'),
        (ROLE_SENIOR_MODERATOR, 'Senior Safety Moderator'),
        (ROLE_SAFETY_MODERATOR, 'Safety Moderator'),
        (ROLE_SUPPORT_ADMIN, 'Support Admin'),
    ]

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='moderator_role'
    )
    role = models.CharField(
        max_length=30, choices=ROLE_CHOICES, default=ROLE_SAFETY_MODERATOR
    )
    can_view_confidential_evidence = models.BooleanField(
        default=False,
        help_text='Explicit authorization for Support Admins when needed.',
    )
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='assigned_moderator_roles',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'


class UserReport(models.Model):
    """Internal Trust & Safety user report (never public, never auto-guilty)."""

    CATEGORY_CHOICES = [
        ('harassment', 'Harassment'),
        ('inappropriate_behaviour', 'Inappropriate Behaviour'),
        ('threatening_behaviour', 'Threatening Behaviour'),
        ('stalking', 'Stalking'),
        ('physical_misconduct', 'Physical Misconduct'),
        ('fraud_or_scam', 'Fraud or Scam'),
        ('impersonation', 'Impersonation'),
        ('misuse_of_personal_info', 'Misuse of Personal Information'),
        ('repeated_unwanted_contact', 'Repeated Unwanted Contact'),
        ('unsafe_behaviour_during_help', 'Unsafe Behaviour During Help'),
        ('discrimination_or_abuse', 'Discrimination or Abusive Language'),
        ('other', 'Other'),
    ]

    STATUS_SUBMITTED = 'submitted'
    STATUS_UNDER_REVIEW = 'under_review'
    STATUS_AWAITING_INFO = 'awaiting_info'
    STATUS_TEMP_RESTRICTED = 'temporarily_restricted'
    STATUS_ESCALATED = 'escalated'
    STATUS_VIOLATION_ESTABLISHED = 'violation_established'
    STATUS_NOT_SUBSTANTIATED = 'not_substantiated'
    STATUS_CLOSED = 'closed'
    STATUS_APPEALED = 'appealed'

    STATUS_CHOICES = [
        (STATUS_SUBMITTED, 'Submitted'),
        (STATUS_UNDER_REVIEW, 'Under Review'),
        (STATUS_AWAITING_INFO, 'Awaiting Information'),
        (STATUS_TEMP_RESTRICTED, 'Temporarily Restricted'),
        (STATUS_ESCALATED, 'Escalated'),
        (STATUS_VIOLATION_ESTABLISHED, 'Violation Established'),
        (STATUS_NOT_SUBSTANTIATED, 'Not Substantiated'),
        (STATUS_CLOSED, 'Closed'),
        (STATUS_APPEALED, 'Appealed'),
    ]

    PRIORITY_LOW = 'low'
    PRIORITY_NORMAL = 'normal'
    PRIORITY_HIGH = 'high'
    PRIORITY_CRITICAL = 'critical'
    PRIORITY_CHOICES = [
        (PRIORITY_LOW, 'Low'),
        (PRIORITY_NORMAL, 'Normal'),
        (PRIORITY_HIGH, 'High'),
        (PRIORITY_CRITICAL, 'Critical'),
    ]

    LEVEL_CHOICES = [
        (1, 'Level 1 – Normal Report'),
        (2, 'Level 2 – Serious Safety Concern'),
        (3, 'Level 3 – Severe or Established Violation'),
    ]

    incident_id = models.CharField(max_length=25, unique=True, db_index=True)
    reporter = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='submitted_user_reports'
    )
    reported_user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='received_user_reports'
    )
    category = models.CharField(max_length=40, choices=CATEGORY_CHOICES)
    incident_description = models.TextField(max_length=2500)
    related_request = models.ForeignKey(
        HelpRequest,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='user_reports',
    )
    related_offer = models.ForeignKey(
        HelpOffer,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='user_reports',
    )
    incident_datetime = models.DateTimeField(null=True, blank=True)
    location_text = models.CharField(max_length=200, blank=True)
    additional_info = models.TextField(max_length=1500, blank=True)
    immediate_safety_concern = models.BooleanField(default=False)

    priority = models.CharField(
        max_length=15, choices=PRIORITY_CHOICES, default=PRIORITY_NORMAL, db_index=True
    )
    moderation_level = models.PositiveSmallIntegerField(
        choices=LEVEL_CHOICES, default=1
    )
    status = models.CharField(
        max_length=30, choices=STATUS_CHOICES, default=STATUS_SUBMITTED, db_index=True
    )
    assigned_moderator = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='assigned_safety_reports',
    )

    # Private internal fake/coordinated report prevention flags (never exposed to users)
    is_duplicate_flag = models.BooleanField(default=False)
    suspicious_pattern_flag = models.BooleanField(default=False, db_index=True)
    suspicious_pattern_notes = models.TextField(blank=True)
    is_fabricated_malicious = models.BooleanField(default=False)

    public_status_note = models.TextField(
        blank=True,
        help_text='Safe status message shown to reporter without leaking confidential investigation notes.',
    )
    outcome_summary = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.incident_id} ({self.get_category_display()})'


class ReportEvidence(models.Model):
    """Confidential evidence files stored outside public media access."""

    report = models.ForeignKey(
        UserReport, on_delete=models.CASCADE, related_name='evidences'
    )
    uploaded_by = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='uploaded_report_evidences'
    )
    file = models.FileField(
        storage=evidence_storage, upload_to=evidence_upload_path
    )
    original_filename = models.CharField(max_length=255)
    file_size = models.PositiveIntegerField(default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'Evidence for {self.report.incident_id}: {self.original_filename}'


class ReportAssignment(models.Model):
    """Assignment history for Trust & Safety reports."""

    report = models.ForeignKey(
        UserReport, on_delete=models.CASCADE, related_name='assignments'
    )
    assigned_to = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='report_assignments_received'
    )
    assigned_by = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name='report_assignments_made'
    )
    notes = models.TextField(blank=True)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-assigned_at']


class ModerationAction(models.Model):
    """Recorded investigation notes, protective separations, and decisions."""

    report = models.ForeignKey(
        UserReport, on_delete=models.CASCADE, related_name='moderation_actions'
    )
    moderator = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name='moderation_actions'
    )
    moderation_level = models.PositiveSmallIntegerField(default=1)
    action_type = models.CharField(max_length=60)
    notes = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class UserRestriction(models.Model):
    """Temporary or scoped account restrictions with automatic expiry."""

    TYPE_MESSAGING = 'messaging'
    TYPE_NEARBY_HELP = 'nearby_help'
    TYPE_HELP_OFFER = 'help_offer'
    TYPE_HELP_REQUEST = 'help_request'
    TYPE_FULL_SUSPENSION = 'full_suspension'

    TYPE_CHOICES = [
        (TYPE_MESSAGING, 'Messaging Restriction'),
        (TYPE_NEARBY_HELP, 'Nearby Help Restriction'),
        (TYPE_HELP_OFFER, 'Help Offer Restriction'),
        (TYPE_HELP_REQUEST, 'Help Request Restriction'),
        (TYPE_FULL_SUSPENSION, 'Full Account Suspension'),
    ]

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='restrictions'
    )
    report = models.ForeignKey(
        UserReport,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='restrictions',
    )
    restriction_type = models.CharField(max_length=30, choices=TYPE_CHOICES, db_index=True)
    reason = models.TextField()
    moderator_notes = models.TextField(blank=True)
    starts_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    applied_by = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name='restrictions_applied'
    )
    lifted_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='restrictions_lifted',
    )
    lifted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user.username} – {self.get_restriction_type_display()}'

    @property
    def is_currently_effective(self):
        if not self.is_active:
            return False
        now = timezone.now()
        if self.starts_at and self.starts_at > now:
            return False
        if self.expires_at and self.expires_at <= now:
            return False
        return True


class AccountBan(models.Model):
    """Permanent ban requiring incident linkage, evidence ref, and 2 approvals (or emergency exception)."""

    STATUS_PENDING_APPROVAL = 'pending_second_approval'
    STATUS_ACTIVE = 'active'
    STATUS_OVERTURNED = 'overturned'

    STATUS_CHOICES = [
        (STATUS_PENDING_APPROVAL, 'Pending Second Moderator Approval'),
        (STATUS_ACTIVE, 'Permanently Banned'),
        (STATUS_OVERTURNED, 'Overturned on Appeal'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bans')
    report = models.ForeignKey(
        UserReport, on_delete=models.PROTECT, related_name='bans'
    )
    investigation_outcome = models.CharField(max_length=150)
    reason = models.TextField()
    evidence_references = models.TextField(blank=True)
    requested_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='bans_requested'
    )
    approved_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='bans_approved',
    )
    is_emergency_exception = models.BooleanField(default=False)
    emergency_justification = models.TextField(blank=True)
    pending_independent_review = models.BooleanField(default=False)
    independent_reviewed_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='bans_independently_reviewed',
    )
    status = models.CharField(
        max_length=30, choices=STATUS_CHOICES, default=STATUS_PENDING_APPROVAL, db_index=True
    )
    activated_at = models.DateTimeField(null=True, blank=True)
    overturned_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Ban({self.user.username}, {self.report.incident_id}, {self.status})'


class UserAppeal(models.Model):
    """Appeals submitted by restricted, suspended, or permanently banned users."""

    STATUS_SUBMITTED = 'submitted'
    STATUS_UNDER_REVIEW = 'under_review'
    STATUS_ADDITIONAL_INFO = 'additional_info_required'
    STATUS_ACCEPTED = 'accepted'
    STATUS_REJECTED = 'rejected'
    STATUS_CLOSED = 'closed'

    STATUS_CHOICES = [
        (STATUS_SUBMITTED, 'Submitted'),
        (STATUS_UNDER_REVIEW, 'Under Review'),
        (STATUS_ADDITIONAL_INFO, 'Additional Information Required'),
        (STATUS_ACCEPTED, 'Accepted'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_CLOSED, 'Closed'),
    ]

    appellant = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='appeals'
    )
    report = models.ForeignKey(
        UserReport,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='appeals',
    )
    restriction = models.ForeignKey(
        UserRestriction,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='appeals',
    )
    ban = models.ForeignKey(
        AccountBan,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='appeals',
    )
    incident_id_input = models.CharField(max_length=30, blank=True)
    appeal_reason = models.CharField(max_length=200)
    additional_explanation = models.TextField(max_length=2500)
    supporting_evidence = models.FileField(
        storage=evidence_storage,
        upload_to=appeal_evidence_upload_path,
        blank=True,
        null=True,
    )
    status = models.CharField(
        max_length=30, choices=STATUS_CHOICES, default=STATUS_SUBMITTED, db_index=True
    )
    assigned_moderator = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='assigned_appeals',
    )
    decision_notes = models.TextField(blank=True)
    decided_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='decided_appeals',
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']


class UserBlock(models.Model):
    """Independent user-to-user blocking (no guilt implication)."""

    blocker = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='blocking'
    )
    blocked = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='blocked_by'
    )
    reason = models.CharField(max_length=255, blank=True)
    is_protective_separation = models.BooleanField(
        default=False,
        help_text='True if created automatically as Level 2 temporary safety separation.',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['blocker', 'blocked'], name='unique_user_block_pair'
            )
        ]

    def __str__(self):
        return f'{self.blocker.username} blocked {self.blocked.username}'


class ModerationAuditLog(models.Model):
    """Append-only moderation & evidence access audit trail."""

    action = models.CharField(max_length=80, db_index=True)
    actor = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='moderation_audit_actions',
    )
    related_user = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='moderation_audit_targets',
    )
    incident_id = models.CharField(max_length=30, blank=True, db_index=True)
    reason = models.TextField(blank=True)
    details = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} ({self.incident_id or "-"}) at {self.created_at:%Y-%m-%d %H:%M}'


class SafetyNotification(models.Model):
    """Dedicated safety alerts for users, senior moderators, and trusted contacts."""

    recipient = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='safety_notifications',
    )
    title = models.CharField(max_length=180)
    message = models.TextField()
    incident_id = models.CharField(max_length=30, blank=True)
    is_admin_alert = models.BooleanField(default=False)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class EmergencyContactConfig(models.Model):
    """Configurable emergency helpline numbers per country/region."""

    country = models.CharField(max_length=100, default='India', db_index=True)
    service_name = models.CharField(max_length=140)
    phone_number = models.CharField(max_length=30)
    description = models.CharField(max_length=255, blank=True)
    display_order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['country', 'display_order', 'service_name']

    def __str__(self):
        return f'{self.country}: {self.phone_number} – {self.service_name}'


class TrustedContact(models.Model):
    """Up to 3 voluntary trusted contacts configured by a user in Safety Centre."""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='trusted_contacts'
    )
    name = models.CharField(max_length=120)
    relationship = models.CharField(max_length=80, blank=True)
    email = models.EmailField(blank=True)
    phone_number = models.CharField(max_length=25, blank=True)
    notify_on_checkin_miss = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'{self.name} (Trusted contact for {self.user.username})'


class SafetyCheckIn(models.Model):
    """User-initiated safety check-in timer with optional trusted contact alerts."""

    STATUS_ACTIVE = 'active'
    STATUS_CHECKED_IN = 'checked_in'
    STATUS_MISSED_NOTIFIED = 'missed_alert_sent'
    STATUS_CANCELLED = 'cancelled'

    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_CHECKED_IN, 'Checked In Safely'),
        (STATUS_MISSED_NOTIFIED, 'Missed – Trusted Contacts Notified'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='safety_checkins'
    )
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    note = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=25, choices=STATUS_CHOICES, default=STATUS_ACTIVE
    )
    due_at = models.DateTimeField()
    checked_in_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def is_overdue(self):
        return self.status == self.STATUS_ACTIVE and timezone.now() >= self.due_at
