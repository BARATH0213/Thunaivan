import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User
from django.utils import timezone
from django.utils.text import slugify

from core.email_service import (
    EmailDeliveryException,
    send_admin_registration_email,
    send_otp_verification_email,
    send_welcome_email,
)
from notifications.models import AdminNotification

from .models import EmailOTPVerification, RegistrationAuthorization


class EmailOTPRateLimitError(Exception):
    """Raised when email OTP request or resend cooldown/rate limit is exceeded."""


class EmailDeliveryError(Exception):
    """Raised when the configured email backend fails to deliver the OTP."""


def mask_email(email):
    """Mask email local part for safe display, e.g., m***a@example.com."""
    if not email or '@' not in email:
        return email or ''
    local, domain = email.split('@', 1)
    if len(local) <= 2:
        masked_local = local[0] + '***'
    else:
        masked_local = local[0] + '***' + local[-1]
    return f'{masked_local}@{domain}'


def generate_email_otp_code():
    """Generate a cryptographically secure 6-digit OTP."""
    return str(secrets.randbelow(900000) + 100000)


def get_email_resend_wait_seconds(email):
    """Return remaining cooldown seconds (default 60s) before resending an OTP."""
    cooldown = getattr(settings, 'OTP_RESEND_COOLDOWN_SECONDS', 60)
    latest = (
        EmailOTPVerification.objects.filter(email__iexact=email)
        .order_by('-created_at')
        .first()
    )
    if not latest:
        return 0
    elapsed = (timezone.now() - latest.created_at).total_seconds()
    return max(int(cooldown - elapsed), 0)


def send_email_otp(email, otp_code):
    """Send THUNAIVAN-branded HTML + plain-text OTP email using the reusable email service."""
    try:
        send_otp_verification_email(email, otp_code)
    except EmailDeliveryException as exc:
        raise EmailDeliveryError(str(exc) or 'Could not deliver verification email.') from exc


def issue_email_otp(email):
    """Enforce rate limits, invalidate old OTPs, hash new OTP, and email it."""
    clean_email = email.strip().lower()
    now = timezone.now()

    wait_seconds = get_email_resend_wait_seconds(clean_email)
    if wait_seconds > 0:
        raise EmailOTPRateLimitError(
            f'Please wait {wait_seconds} seconds before requesting another OTP.'
        )

    max_per_hour = getattr(settings, 'OTP_MAX_REQUESTS_PER_HOUR', 5)
    recent_count = EmailOTPVerification.objects.filter(
        email__iexact=clean_email,
        created_at__gte=now - timedelta(hours=1),
    ).count()
    if recent_count >= max_per_hour:
        raise EmailOTPRateLimitError(
            'Too many OTP requests for this email. Please try again later.'
        )

    # Invalidate any previously active unverified OTPs
    EmailOTPVerification.objects.filter(
        email__iexact=clean_email,
        is_verified=False,
        is_invalidated=False,
    ).update(is_invalidated=True)

    otp_code = generate_email_otp_code()
    expiry_minutes = getattr(settings, 'OTP_EXPIRY_MINUTES', 5)
    otp_record = EmailOTPVerification.objects.create(
        email=clean_email,
        otp_hash=make_password(otp_code),
        expires_at=now + timedelta(minutes=expiry_minutes),
    )

    try:
        send_email_otp(clean_email, otp_code)
    except EmailDeliveryError:
        otp_record.delete()
        raise

    return otp_record


def verify_email_otp(email, entered_otp):
    """Verify entered 6-digit email OTP with attempt limit, expiry, and replay prevention."""
    clean_email = email.strip().lower()
    otp_record = (
        EmailOTPVerification.objects.filter(
            email__iexact=clean_email,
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
            'No active verification code found. Please request a new OTP.',
        )

    if otp_record.is_expired:
        otp_record.is_invalidated = True
        otp_record.save(update_fields=['is_invalidated'])
        return (
            False,
            None,
            'This verification code has expired. Please request a new OTP.',
        )

    max_attempts = getattr(settings, 'OTP_MAX_ATTEMPTS', 5)
    if otp_record.attempt_count >= max_attempts:
        otp_record.is_invalidated = True
        otp_record.save(update_fields=['is_invalidated'])
        return (
            False,
            None,
            'Maximum incorrect verification attempts reached. Please request a new OTP.',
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
                'Incorrect OTP. Maximum attempts reached—please request a new code.',
            )
        otp_record.save(update_fields=['attempt_count'])
        remaining = max_attempts - otp_record.attempt_count
        return (
            False,
            None,
            f'Incorrect verification code. {remaining} attempt(s) remaining.',
        )

    # Mark verified so the same OTP can never be reused
    otp_record.is_verified = True
    otp_record.save(update_fields=['is_verified'])

    # Invalidate older unused authorizations for this email
    RegistrationAuthorization.objects.filter(
        email__iexact=clean_email, is_used=False
    ).update(is_used=True)

    auth_minutes = getattr(settings, 'REG_AUTH_EXPIRY_MINUTES', 15)
    reg_auth = RegistrationAuthorization.objects.create(
        email=clean_email,
        token=secrets.token_urlsafe(32),
        expires_at=timezone.now() + timedelta(minutes=auth_minutes),
    )
    return True, reg_auth, 'Email verified! Please complete your THUNAIVAN profile.'


def generate_unique_username(full_name, email):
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
    """Notify administrators strictly after successful account creation."""
    profile = user.profile
    local_joined = timezone.localtime(user.date_joined)
    reg_date = local_joined.strftime('%B %d, %Y')
    reg_time = local_joined.strftime('%I:%M %p')

    message = (
        f'User ID: #{user.pk}\n'
        f'Full Name: {profile.display_name}\n'
        f'Verified Email: {user.email}\n'
        f'Registration Date: {reg_date}\n'
        f'Registration Time: {reg_time}\n'
        f'Country: {profile.country or "Not specified"}\n'
        f'State: {profile.state or "Not specified"}\n'
        f'City: {profile.city or "Not specified"}'
    )

    send_welcome_email(user)
    send_admin_registration_email(user)

    return AdminNotification.objects.create(
        title='New User Registered on THUNAIVAN',
        message=message,
        notification_type=AdminNotification.TYPE_NEW_USER,
        priority='normal',
        link=f'/admin-portal/users/{user.pk}/',
        related_user=user,
    )
