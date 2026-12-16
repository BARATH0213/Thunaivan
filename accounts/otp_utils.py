import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User
from django.utils import timezone
from django.utils.text import slugify

from notifications.models import AdminNotification

from .models import OTPVerification, RegistrationAuthorization
from .sms_service import SMSDeliveryError, send_otp_sms


class OTPRateLimitError(Exception):
    """Raised when OTP request or resend rate limit is exceeded."""


def normalize_mobile_number(country_code, raw_number):
    """Normalize country code + mobile digits into international E.164 format (+XXXXXXXXXXX)."""
    cc = re.sub(r'[^\d+]', '', (country_code or '').strip())
    if not cc.startswith('+'):
        cc = '+' + cc.lstrip('+')
    if not re.fullmatch(r'\+\d{1,4}', cc):
        raise ValueError('Please select a valid country code.')

    digits = re.sub(r'\D', '', (raw_number or '').strip())
    # Strip leading 0 if entered locally (e.g. 09876543210 -> 9876543210)
    digits = digits.lstrip('0')

    if cc == '+91':
        if not re.fullmatch(r'[6-9]\d{9}', digits):
            raise ValueError('Please enter a valid 10-digit Indian mobile number.')
    else:
        if not (6 <= len(digits) <= 14):
            raise ValueError('Please enter a valid mobile number (6 to 14 digits).')

    full_number = f'{cc}{digits}'
    if not (8 <= len(full_number) <= 16):
        raise ValueError('Mobile number length is invalid.')
    return full_number


def mask_mobile_number(mobile_number):
    """Mask all but the prefix and last 4 digits for safe UI display."""
    if not mobile_number or len(mobile_number) <= 6:
        return mobile_number or ''
    return f'{mobile_number[:3]} {"*" * (len(mobile_number) - 7)}{mobile_number[-4:]}'


def generate_otp_code():
    """Generate a cryptographically secure 6-digit OTP."""
    return str(secrets.randbelow(900000) + 100000)


def get_resend_wait_seconds(mobile_number):
    """Return remaining cooldown seconds before another OTP can be sent."""
    cooldown = getattr(settings, 'OTP_RESEND_COOLDOWN_SECONDS', 45)
    latest = OTPVerification.objects.filter(mobile_number=mobile_number).order_by(
        '-created_at'
    ).first()
    if not latest:
        return 0
    elapsed = (timezone.now() - latest.created_at).total_seconds()
    remaining = int(cooldown - elapsed)
    return max(remaining, 0)


def issue_otp_for_mobile(mobile_number):
    """
    Validate rate limits, invalidate prior OTPs, hash and store a new OTP,
    and dispatch it via the configured SMS provider.
    """
    now = timezone.now()
    wait_seconds = get_resend_wait_seconds(mobile_number)
    if wait_seconds > 0:
        raise OTPRateLimitError(
            f'Please wait {wait_seconds} seconds before requesting another OTP.'
        )

    max_per_hour = getattr(settings, 'OTP_MAX_REQUESTS_PER_HOUR', 5)
    recent_count = OTPVerification.objects.filter(
        mobile_number=mobile_number,
        created_at__gte=now - timedelta(hours=1),
    ).count()
    if recent_count >= max_per_hour:
        raise OTPRateLimitError(
            'Too many OTP requests for this number. Please try again later.'
        )

    # Invalidate previous unverified OTPs so only the latest OTP is valid
    OTPVerification.objects.filter(
        mobile_number=mobile_number,
        is_verified=False,
        is_invalidated=False,
    ).update(is_invalidated=True)

    otp_code = generate_otp_code()
    expiry_minutes = getattr(settings, 'OTP_EXPIRY_MINUTES', 5)
    otp_record = OTPVerification.objects.create(
        mobile_number=mobile_number,
        otp_hash=make_password(otp_code),
        expires_at=now + timedelta(minutes=expiry_minutes),
    )

    try:
        send_otp_sms(mobile_number, otp_code)
    except SMSDeliveryError:
        otp_record.delete()
        raise

    return otp_record


def verify_otp_for_mobile(mobile_number, entered_otp):
    """
    Verify entered 6-digit OTP against the latest active hashed OTP.
    Returns (success: bool, reg_auth: RegistrationAuthorization|None, message: str).
    """
    otp_record = (
        OTPVerification.objects.filter(
            mobile_number=mobile_number,
            is_verified=False,
            is_invalidated=False,
        )
        .order_by('-created_at')
        .first()
    )
    if not otp_record:
        return (
            False,
            None,
            'No active OTP found. Please request a new verification code.',
        )

    if otp_record.is_expired:
        otp_record.is_invalidated = True
        otp_record.save(update_fields=['is_invalidated'])
        return (
            False,
            None,
            'This OTP has expired. Please request a new verification code.',
        )

    max_attempts = getattr(settings, 'OTP_MAX_ATTEMPTS', 5)
    if otp_record.attempt_count >= max_attempts:
        otp_record.is_invalidated = True
        otp_record.save(update_fields=['is_invalidated'])
        return (
            False,
            None,
            'Maximum incorrect attempts reached. Please request a new OTP.',
        )

    clean_otp = (entered_otp or '').strip()
    if not re.fullmatch(r'\d{6}', clean_otp) or not check_password(
        clean_otp, otp_record.otp_hash
    ):
        otp_record.attempt_count += 1
        if otp_record.attempt_count >= max_attempts:
            otp_record.is_invalidated = True
            otp_record.save(update_fields=['attempt_count', 'is_invalidated'])
            return (
                False,
                None,
                'Incorrect OTP. Maximum verification attempts reached—please request a new OTP.',
            )
        otp_record.save(update_fields=['attempt_count'])
        remaining = max_attempts - otp_record.attempt_count
        return (
            False,
            None,
            f'Incorrect OTP. {remaining} attempt(s) remaining.',
        )

    # Mark OTP verified so it cannot be replayed
    otp_record.is_verified = True
    otp_record.save(update_fields=['is_verified'])

    # Invalidate any prior unused registration authorizations for this number
    RegistrationAuthorization.objects.filter(
        mobile_number=mobile_number, is_used=False
    ).update(is_used=True)

    auth_minutes = getattr(settings, 'REG_AUTH_EXPIRY_MINUTES', 15)
    reg_auth = RegistrationAuthorization.objects.create(
        mobile_number=mobile_number,
        token=secrets.token_urlsafe(32),
        expires_at=timezone.now() + timedelta(minutes=auth_minutes),
    )
    return True, reg_auth, 'Mobile number verified! Please complete your registration.'


def generate_unique_username(full_name, email):
    """Build a unique, URL-safe username from full name or email local-part."""
    base = slugify(full_name).replace('-', '_') or slugify(email.split('@')[0]).replace('-', '_')
    base = (base or 'member')[:24]
    candidate = base
    counter = 1
    while User.objects.filter(username__iexact=candidate).exists():
        suffix = f'_{counter}'
        candidate = f'{base[: 28 - len(suffix)]}{suffix}'
        counter += 1
    return candidate


def create_new_user_admin_notification(user):
    """Create an AdminNotification strictly after completed user registration."""
    profile = user.profile
    reg_time = timezone.localtime(user.date_joined).strftime('%b %d, %Y at %I:%M %p')
    account_status = 'Active' if user.is_active else 'Blocked'
    location_parts = [p for p in [profile.city, profile.state] if p]
    state_city = ', '.join(location_parts) if location_parts else 'Not specified'

    message = (
        f'Full Name: {profile.display_name}\n'
        f'Email: {user.email}\n'
        f'Verified Mobile: {profile.mobile_number or "N/A"}\n'
        f'Country: {profile.country or "Not specified"}\n'
        f'State & City: {state_city}\n'
        f'Registered: {reg_time}\n'
        f'Account Status: {account_status}'
    )

    return AdminNotification.objects.create(
        title='New User Registered!',
        message=message,
        notification_type=AdminNotification.TYPE_NEW_USER,
        related_user=user,
    )
