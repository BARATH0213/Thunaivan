from datetime import timedelta

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class HelpCategory(models.Model):
    """Categories of help available on THUNAIVAN."""

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True)
    icon = models.CharField(
        max_length=60,
        default='bi-life-preserver',
        help_text='Bootstrap Icon class, e.g., bi-book, bi-code-slash',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Help Categories'
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name) or 'category'
            slug = base_slug
            counter = 1
            while HelpCategory.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f'{base_slug}-{counter}'
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)


class HelpRequest(models.Model):
    """A help request posted by a community member (standard or nearby GPS)."""

    STATUS_OPEN = 'open'
    STATUS_HELPERS_NOTIFIED = 'helpers_notified'
    STATUS_OFFERS_RECEIVED = 'offers_received'
    STATUS_HELPER_SELECTED = 'helper_selected'
    STATUS_HELPER_ACCEPTED = 'helper_accepted'
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_COMPLETED = 'completed'
    STATUS_CANCELLED = 'cancelled'
    STATUS_EXPIRED = 'expired'

    STATUS_CHOICES = [
        (STATUS_OPEN, 'Open'),
        (STATUS_HELPERS_NOTIFIED, 'Helpers Notified'),
        (STATUS_OFFERS_RECEIVED, 'Offers Received'),
        (STATUS_HELPER_SELECTED, 'Helper Selected'),
        (STATUS_HELPER_ACCEPTED, 'Helper Accepted'),
        (STATUS_IN_PROGRESS, 'Help In Progress'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_CANCELLED, 'Cancelled'),
        (STATUS_EXPIRED, 'Expired'),
    ]

    STATUS_BADGES = {
        STATUS_OPEN: 'badge-status-open',
        STATUS_HELPERS_NOTIFIED: 'badge-status-offers',
        STATUS_OFFERS_RECEIVED: 'badge-status-offers',
        STATUS_HELPER_SELECTED: 'badge-status-selected',
        STATUS_HELPER_ACCEPTED: 'badge-status-selected',
        STATUS_IN_PROGRESS: 'badge-status-progress',
        STATUS_COMPLETED: 'badge-status-completed',
        STATUS_CANCELLED: 'badge-status-cancelled',
        STATUS_EXPIRED: 'badge-status-cancelled',
    }

    RADIUS_CHOICES = [
        (5, '5 KM'),
        (7, '7 KM'),
        (10, '10 KM'),
    ]
    MAX_NEARBY_RADIUS_KM = 10
    RADIUS_STAGE_SEQUENCE = {
        5: (7, 2),
        7: (10, 3),
    }

    URGENCY_LOW = 'low'
    URGENCY_MEDIUM = 'medium'
    URGENCY_HIGH = 'high'
    URGENCY_CHOICES = [
        (URGENCY_LOW, 'Low - Flexible'),
        (URGENCY_MEDIUM, 'Medium - Today'),
        (URGENCY_HIGH, 'High - Soon (Non-Emergency)'),
    ]

    ARRIVAL_ACCEPTED = 'accepted'
    ARRIVAL_ON_THE_WAY = 'on_the_way'
    ARRIVAL_ARRIVING_SOON = 'arriving_soon'
    ARRIVAL_ARRIVED = 'arrived'
    ARRIVAL_STAGE_CHOICES = [
        (ARRIVAL_ACCEPTED, 'Helper Accepted'),
        (ARRIVAL_ON_THE_WAY, 'On the Way'),
        (ARRIVAL_ARRIVING_SOON, 'Arriving Soon'),
        (ARRIVAL_ARRIVED, 'Arrived'),
    ]

    SERVICE_FREE = 'free'
    SERVICE_PAID = 'paid'
    SERVICE_EITHER = 'either'
    SERVICE_TYPE_CHOICES = [
        (SERVICE_FREE, 'Free Help'),
        (SERVICE_PAID, 'Paid Help'),
        (SERVICE_EITHER, 'Free or Paid (Either)'),
    ]

    HELP_MODE_CHOICES = [
        ('online', 'Online / Remote'),
        ('in_person', 'In-Person / Local'),
        ('either', 'Online or In-Person'),
    ]

    seeker = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='help_requests'
    )
    category = models.ForeignKey(
        HelpCategory, on_delete=models.PROTECT, related_name='requests'
    )
    title = models.CharField(max_length=180)
    description = models.TextField()
    country = models.CharField(max_length=100, blank=True)
    location = models.CharField(max_length=150, blank=True)
    preferred_language = models.CharField(max_length=100, blank=True)
    status = models.CharField(
        max_length=25, choices=STATUS_CHOICES, default=STATUS_OPEN
    )
    is_active = models.BooleanField(default=True)
    service_type = models.CharField(
        max_length=10, choices=SERVICE_TYPE_CHOICES, default=SERVICE_FREE
    )
    help_mode = models.CharField(
        max_length=15, choices=HELP_MODE_CHOICES, default='online', blank=True
    )
    attachment = models.FileField(
        upload_to='request_attachments/', blank=True, null=True
    )
    requester_confirmed_completion = models.BooleanField(default=False)
    helper_confirmed_completion = models.BooleanField(default=False)

    # Nearby Help & GPS Navigation fields
    is_nearby_request = models.BooleanField(default=False)
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    search_radius_km = models.PositiveSmallIntegerField(
        choices=RADIUS_CHOICES, default=5
    )
    search_stage = models.PositiveSmallIntegerField(default=1)
    initial_search_at = models.DateTimeField(null=True, blank=True)
    last_expansion_at = models.DateTimeField(null=True, blank=True)
    expansion_history = models.JSONField(default=list, blank=True)
    notified_helpers = models.ManyToManyField(
        User,
        blank=True,
        related_name='notified_nearby_requests',
    )
    helpers_notified_count = models.PositiveIntegerField(default=0)
    responses_count = models.PositiveIntegerField(default=0)
    max_radius_reached = models.BooleanField(default=False)
    urgency_level = models.CharField(
        max_length=15, choices=URGENCY_CHOICES, default=URGENCY_MEDIUM, blank=True
    )
    location_consent_given = models.BooleanField(default=False)
    location_sharing_active = models.BooleanField(default=False)
    accepted_helper = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='accepted_nearby_requests',
    )
    helper_tracking_active = models.BooleanField(default=False)
    helper_current_lat = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    helper_current_lng = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    helper_location_updated_at = models.DateTimeField(null=True, blank=True)
    arrival_stage = models.CharField(
        max_length=20,
        choices=ARRIVAL_STAGE_CHOICES,
        default=ARRIVAL_ACCEPTED,
        blank=True,
    )
    expires_at = models.DateTimeField(null=True, blank=True)
    location_cleared_at = models.DateTimeField(null=True, blank=True)
    landmark_note = models.CharField(
        max_length=160,
        blank=True,
        help_text='Optional visible landmark near you (shown only to authorized accepted helpers).',
    )
    arrival_pin = models.CharField(max_length=6, blank=True)
    arrival_pin_verified = models.BooleanField(default=False)
    allow_online_fallback = models.BooleanField(default=False)
    community_chapter = models.CharField(
        max_length=120,
        blank=True,
        help_text='Optional neighborhood, college, or local chapter.',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.title} ({self.get_status_display()})'

    @property
    def status_badge_class(self):
        return self.STATUS_BADGES.get(self.status, 'bg-secondary')

    @property
    def is_accepting_offers(self):
        if not self.is_active:
            return False
        if self.is_nearby_request:
            return (
                self.allow_online_fallback
                and self.accepted_helper_id is None
                and self.status
                in (
                    self.STATUS_OPEN,
                    self.STATUS_HELPERS_NOTIFIED,
                    self.STATUS_OFFERS_RECEIVED,
                )
            )
        return self.status in (self.STATUS_OPEN, self.STATUS_OFFERS_RECEIVED)

    @property
    def is_accepting_nearby_helper(self):
        if not self.is_active or not self.is_nearby_request:
            return False
        if self.accepted_helper_id is not None:
            return False
        if self.is_expired_by_time():
            return False
        return self.status in (self.STATUS_OPEN, self.STATUS_HELPERS_NOTIFIED)

    @property
    def has_connection(self):
        return hasattr(self, 'connection')

    def is_expired_by_time(self):
        return bool(self.expires_at and timezone.now() >= self.expires_at)

    def clean(self):
        super().clean()
        if self.is_nearby_request and self.search_radius_km > self.MAX_NEARBY_RADIUS_KM:
            raise ValidationError(
                {'search_radius_km': 'Nearby Help search radius cannot exceed 10 KM.'}
            )

    @property
    def next_expansion_radius(self):
        if (
            not self.is_nearby_request
            or self.max_radius_reached
            or self.search_radius_km >= self.MAX_NEARBY_RADIUS_KM
        ):
            return None
        nxt = self.RADIUS_STAGE_SEQUENCE.get(self.search_radius_km)
        return nxt[0] if nxt else None

    @property
    def next_expansion_stage(self):
        nxt = self.RADIUS_STAGE_SEQUENCE.get(self.search_radius_km)
        return nxt[1] if nxt else None

    def seconds_until_next_expansion(self):
        if not self.is_nearby_request or self.next_expansion_radius is None:
            return 0
        wait_minutes = NearbyHelpConfig.get_wait_minutes()
        anchor = self.last_expansion_at or self.initial_search_at or self.created_at
        if not anchor:
            return 0
        unlock_at = anchor + timedelta(minutes=wait_minutes)
        remaining = int((unlock_at - timezone.now()).total_seconds())
        return max(0, remaining)

    @property
    def can_expand_radius(self):
        if not self.is_accepting_nearby_helper:
            return False
        if self.responses_count > 0:
            return False
        if self.next_expansion_radius is None:
            return False
        return self.seconds_until_next_expansion() == 0

    @property
    def can_retry_search(self):
        if not self.is_nearby_request or not self.is_active:
            return False
        if self.accepted_helper_id is not None:
            return False
        if self.status in (self.STATUS_CANCELLED, self.STATUS_COMPLETED):
            return False
        return self.max_radius_reached and self.responses_count == 0

    def can_user_view_exact_location(self, user):
        """Only requester or authorized accepted helper may view exact coordinates while active."""
        if not user or not user.is_authenticated:
            return False
        if not self.is_nearby_request or not self.location_sharing_active:
            return False
        if self.latitude is None or self.longitude is None:
            return False
        if self.status in (
            self.STATUS_CANCELLED,
            self.STATUS_EXPIRED,
            self.STATUS_COMPLETED,
        ):
            return False
        if self.is_expired_by_time():
            return False
        return user.pk in (self.seeker_id, self.accepted_helper_id)

    @property
    def google_maps_navigation_url(self):
        if self.latitude is None or self.longitude is None:
            return ''
        return (
            'https://www.google.com/maps/dir/?api=1'
            f'&destination={self.latitude},{self.longitude}&travelmode=driving'
        )

    def clear_location_data(self, commit=True):
        """Anonymize/delete stored coordinates per retention and stop-sharing policy."""
        self.latitude = None
        self.longitude = None
        self.location_sharing_active = False
        self.location_cleared_at = timezone.now()
        self.helper_tracking_active = False
        self.helper_current_lat = None
        self.helper_current_lng = None
        self.helper_location_updated_at = None
        self.landmark_note = ''
        self.arrival_pin = ''
        if commit:
            self.save(
                update_fields=[
                    'latitude',
                    'longitude',
                    'location_sharing_active',
                    'location_cleared_at',
                    'helper_tracking_active',
                    'helper_current_lat',
                    'helper_current_lng',
                    'helper_location_updated_at',
                    'landmark_note',
                    'arrival_pin',
                    'updated_at',
                ]
            )


class NearbyHelperAlert(models.Model):
    """Notification/invitation record for an eligible nearby helper on a nearby HelpRequest."""

    STATUS_NOTIFIED = 'notified'
    STATUS_RESPONDED = 'responded'
    STATUS_ACCEPTED = 'accepted'
    STATUS_DECLINED = 'declined'
    STATUS_TAKEN = 'taken'
    STATUS_EXPIRED = 'expired'

    STATUS_CHOICES = [
        (STATUS_NOTIFIED, 'Notified'),
        (STATUS_RESPONDED, 'Responded / Offered Help'),
        (STATUS_ACCEPTED, 'Accepted'),
        (STATUS_DECLINED, 'Declined'),
        (STATUS_TAKEN, 'Accepted by Another Helper'),
        (STATUS_EXPIRED, 'Expired'),
    ]

    help_request = models.ForeignKey(
        HelpRequest, on_delete=models.CASCADE, related_name='nearby_alerts'
    )
    helper = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='nearby_alerts'
    )
    distance_km = models.DecimalField(max_digits=6, decimal_places=2)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_NOTIFIED
    )
    response_message = models.TextField(blank=True)
    can_view_exact_location = models.BooleanField(default=False)
    responded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['help_request', 'helper'],
                name='unique_nearby_alert_per_helper',
            )
        ]

    def __str__(self):
        return (
            f'Nearby Alert for {self.helper.username} on "{self.help_request.title}" '
            f'({self.distance_km} km)'
        )


class NearbyHelpConfig(models.Model):
    """Platform configuration for Nearby Help waiting period and strict 10 KM maximum radius."""

    MAX_ALLOWED_RADIUS_KM = 10

    expansion_wait_minutes = models.PositiveSmallIntegerField(
        default=5,
        help_text='Minutes requester waits before expanding radius (5 KM -> 7 KM -> 10 KM).',
    )
    max_radius_km = models.PositiveSmallIntegerField(
        default=10,
        help_text='Permanently capped at 10 KM.',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Nearby Help Configuration'
        verbose_name_plural = 'Nearby Help Configuration'

    def clean(self):
        super().clean()
        if self.expansion_wait_minutes is None or self.expansion_wait_minutes < 1 or self.expansion_wait_minutes > 60:
            raise ValidationError(
                {'expansion_wait_minutes': 'Waiting period must be between 1 and 60 minutes.'}
            )
        if self.max_radius_km is None or self.max_radius_km > self.MAX_ALLOWED_RADIUS_KM:
            raise ValidationError(
                {'max_radius_km': 'Maximum allowed search radius is permanently capped at 10 KM.'}
            )
        if self.max_radius_km < 5:
            raise ValidationError(
                {'max_radius_km': 'Maximum radius cannot be below the initial 5 KM search.'}
            )

    def save(self, *args, **kwargs):
        if self.max_radius_km > self.MAX_ALLOWED_RADIUS_KM:
            self.max_radius_km = self.MAX_ALLOWED_RADIUS_KM
        super().save(*args, **kwargs)

    @classmethod
    def get_config(cls):
        import os

        try:
            default_wait = max(1, min(60, int(os.environ.get('THUNAIVAN_NEARBY_WAIT_MINUTES', '5'))))
        except (ValueError, TypeError):
            default_wait = 5
        config, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                'expansion_wait_minutes': default_wait,
                'max_radius_km': cls.MAX_ALLOWED_RADIUS_KM,
            },
        )
        return config

    @classmethod
    def get_wait_minutes(cls):
        return cls.get_config().expansion_wait_minutes
