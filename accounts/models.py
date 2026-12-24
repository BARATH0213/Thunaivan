from django.contrib.auth.models import User
from django.db import models
from django.db.models import Avg
from django.utils import timezone


class Profile(models.Model):
    """Extended profile for THUNAIVAN community members (both Seekers and Helpers)."""

    NEARBY_STATUS_ONLINE = 'online'
    NEARBY_STATUS_OFFLINE = 'offline'
    NEARBY_STATUS_BUSY = 'busy'
    NEARBY_STATUS_CHOICES = [
        (NEARBY_STATUS_ONLINE, 'Online'),
        (NEARBY_STATUS_OFFLINE, 'Offline'),
        (NEARBY_STATUS_BUSY, 'Busy'),
    ]

    SERVICE_RADIUS_CHOICES = [
        (5, '5 KM'),
        (7, '7 KM'),
        (10, '10 KM'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    mobile_number = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        help_text='Verified international mobile number in E.164 format (never shown publicly).',
    )
    mobile_verified = models.BooleanField(default=False)
    email_verified = models.BooleanField(default=False)
    profile_photo = models.ImageField(upload_to='profiles/', blank=True, null=True)
    country = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100, blank=True)
    location = models.CharField(
        max_length=150,
        blank=True,
        help_text='City or region (do not share private street addresses publicly).',
    )
    languages = models.CharField(
        max_length=200,
        blank=True,
        help_text='Languages you speak, e.g., English, Tamil, Spanish',
    )
    skills = models.CharField(
        max_length=300,
        blank=True,
        help_text='Comma-separated skills you can help with, e.g., Python, Resume Review, Math',
    )
    interests = models.CharField(
        max_length=300,
        blank=True,
        help_text='Topics you are interested in learning or supporting',
    )
    bio = models.TextField(max_length=1000, blank=True)
    is_available_to_help = models.BooleanField(default=True)

    # Nearby Help & GPS preferences (opt-in only)
    is_available_for_nearby_help = models.BooleanField(default=False)
    nearby_notifications_enabled = models.BooleanField(
        default=True,
        help_text='Receive notifications when someone nearby needs assistance.',
    )
    nearby_status = models.CharField(
        max_length=15,
        choices=NEARBY_STATUS_CHOICES,
        default=NEARBY_STATUS_OFFLINE,
    )
    preferred_service_categories = models.ManyToManyField(
        'requests.HelpCategory',
        blank=True,
        related_name='nearby_helpers',
    )
    service_radius_km = models.PositiveSmallIntegerField(
        choices=SERVICE_RADIUS_CHOICES,
        default=5,
    )
    preferred_service_area = models.CharField(
        max_length=150,
        blank=True,
        help_text='General neighborhood or city area for nearby help.',
    )
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    location_updated_at = models.DateTimeField(null=True, blank=True)
    share_approx_location_on_map = models.BooleanField(
        default=False,
        help_text='Allow showing an approximate (anonymized) pin on nearby helper discovery maps.',
    )
    is_impact_public = models.BooleanField(
        default=True,
        help_text='Show your Community Impact achievements, badges, and contribution counts on your public profile.',
    )
    nearby_live_until = models.DateTimeField(null=True, blank=True)
    external_photo_url = models.URLField(max_length=500, blank=True)
    community_chapter = models.CharField(
        max_length=120,
        blank=True,
        help_text='Optional neighborhood, campus, or local chapter (e.g. Velachery, Anna University).',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if self.mobile_number == '':
            self.mobile_number = None
        if self.service_radius_km and self.service_radius_km > 10:
            self.service_radius_km = 10
        elif self.service_radius_km and self.service_radius_km < 5:
            self.service_radius_km = 5
        super().save(*args, **kwargs)

    def __str__(self):
        return f'Profile of {self.user.username}'

    @property
    def display_name(self):
        full_name = self.user.get_full_name().strip()
        return full_name if full_name else self.user.username

    @property
    def initials(self):
        name = self.display_name
        parts = [p[0].upper() for p in name.split() if p]
        return ''.join(parts[:2]) or self.user.username[:2].upper()

    @property
    def has_photo(self):
        if self.external_photo_url:
            return True
        if not self.profile_photo:
            return False
        try:
            return self.profile_photo.storage.exists(self.profile_photo.name)
        except Exception:
            return False

    @property
    def avatar_url(self):
        if self.external_photo_url:
            return self.external_photo_url
        if self.profile_photo:
            try:
                if self.profile_photo.storage.exists(self.profile_photo.name):
                    return self.profile_photo.url
            except Exception:
                return ''
        return ''

    @property
    def is_live_temporarily(self):
        return bool(
            self.is_available_for_nearby_help
            and self.nearby_live_until
            and self.nearby_live_until > timezone.now()
        )

    def skills_list(self):
        if not self.skills:
            return []
        return [s.strip() for s in self.skills.split(',') if s.strip()]

    def languages_list(self):
        if not self.languages:
            return []
        return [lang.strip() for lang in self.languages.split(',') if lang.strip()]

    def average_rating(self):
        avg = self.user.reviews_received.aggregate(avg=Avg('rating'))['avg']
        return round(avg, 1) if avg is not None else None

    def reviews_count(self):
        return self.user.reviews_received.count()

    def completed_helps_count(self):
        return self.user.helper_connections.filter(
            help_request__status='completed'
        ).count()

    def has_valid_coordinates(self):
        return self.latitude is not None and self.longitude is not None

    def approx_coordinates(self):
        """Return rounded (~1 km anonymized) coordinates only if permitted."""
        if (
            not self.is_available_for_nearby_help
            or self.nearby_status != self.NEARBY_STATUS_ONLINE
            or not self.share_approx_location_on_map
            or not self.has_valid_coordinates()
        ):
            return None
        return (
            round(float(self.latitude), 2),
            round(float(self.longitude), 2),
        )


class OTPVerification(models.Model):
    """Stores hashed 6-digit OTPs with expiry, attempt limits, and replay protection."""

    mobile_number = models.CharField(max_length=20, db_index=True)
    otp_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempt_count = models.PositiveSmallIntegerField(default=0)
    is_verified = models.BooleanField(default=False)
    is_invalidated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'OTP for {self.mobile_number} (verified={self.is_verified})'

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at


class RegistrationAuthorization(models.Model):
    """Short-lived, single-use authorization issued only after successful OTP verification."""

    email = models.EmailField(blank=True, db_index=True)
    mobile_number = models.CharField(max_length=20, blank=True, db_index=True)
    token = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        target = self.email or self.mobile_number
        return f'RegAuth for {target} (used={self.is_used})'

    @property
    def is_valid_now(self):
        return (not self.is_used) and (timezone.now() < self.expires_at)


class EmailOTPVerification(models.Model):
    """Stores PBKDF2-hashed 6-digit email OTPs with 5-minute expiry and attempt limits."""

    email = models.EmailField(db_index=True)
    otp_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempt_count = models.PositiveSmallIntegerField(default=0)
    is_verified = models.BooleanField(default=False)
    is_invalidated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'EmailOTP for {self.email} (verified={self.is_verified})'

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at
