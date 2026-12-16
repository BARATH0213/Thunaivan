"""
Reusable Django email service for THUNAIVAN (துணைவன்).
Uses console backend in local development, [UAT TEST] prefixes in UAT staging,
and is pre-configured for Brevo SMTP via environment variables in production.
"""

from email.mime.image import MIMEImage
import logging
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


class EmailDeliveryException(Exception):
    """Raised when strict email delivery fails (e.g., OTP verification)."""


def _format_subject(subject):
    if getattr(settings, 'IS_UAT', False) and not subject.startswith('[UAT'):
        return f'[UAT TEST] {subject}'
    return subject


def send_thunaivan_email(
    subject,
    to_emails,
    text_template,
    html_template=None,
    context=None,
    fail_silently=True,
):
    """Send a branded plain-text + HTML email without exposing sensitive environment credentials."""
    recipients = [addr for addr in (to_emails or []) if addr]
    if not recipients:
        return False

    ctx = {
        'environment': getattr(settings, 'ENVIRONMENT', 'local'),
        'is_uat': getattr(settings, 'IS_UAT', False),
    }
    if context:
        ctx.update(context)

    text_body = render_to_string(text_template, ctx)
    msg = EmailMultiAlternatives(
        subject=_format_subject(subject),
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=recipients,
    )
    if html_template:
        html_body = render_to_string(html_template, ctx)
        msg.attach_alternative(html_body, 'text/html')

        email_logo_path = Path(settings.BASE_DIR) / 'static' / 'images' / 'thunaivan-email-logo.png'
        if email_logo_path.exists():
            try:
                mime_img = MIMEImage(email_logo_path.read_bytes())
                mime_img.add_header('Content-ID', '<thunaivan-logo@thunaivan.org>')
                mime_img.add_header('Content-Disposition', 'inline', filename='thunaivan-email-logo.png')
                msg.attach(mime_img)
            except Exception:
                pass

    try:
        msg.send(fail_silently=fail_silently)
        return True
    except Exception as exc:
        logger.warning('THUNAIVAN email delivery failed for subject "%s".', subject)
        if not fail_silently:
            raise EmailDeliveryException('Could not deliver email.') from exc
        return False


def send_otp_verification_email(email, otp_code):
    """Send THUNAIVAN Email OTP verification code (raises EmailDeliveryException on failure)."""
    return send_thunaivan_email(
        subject='THUNAIVAN – Your Email Verification Code',
        to_emails=[email],
        text_template='accounts/emails/otp_verification.txt',
        html_template='accounts/emails/otp_verification.html',
        context={'otp_code': otp_code},
        fail_silently=False,
    )


def send_welcome_email(user):
    """Send welcome & registration confirmation email to a newly registered member."""
    if not user or not user.email:
        return False
    display_name = user.get_full_name().strip() or user.username
    return send_thunaivan_email(
        subject='Welcome to THUNAIVAN (துணைவன்)!',
        to_emails=[user.email],
        text_template='emails/welcome.txt',
        html_template='emails/welcome.html',
        context={'display_name': display_name},
        fail_silently=True,
    )


def send_security_alert_email(user, alert_title, alert_details):
    """Send account security or moderation notification email."""
    if not user or not user.email:
        return False
    return send_thunaivan_email(
        subject=f'THUNAIVAN Security Notice – {alert_title}',
        to_emails=[user.email],
        text_template='emails/security_alert.txt',
        html_template='emails/security_alert.html',
        context={
            'display_name': user.get_full_name().strip() or user.username,
            'alert_title': alert_title,
            'alert_details': alert_details,
        },
        fail_silently=True,
    )


def send_admin_registration_email(new_user):
    """Notify configured admin email addresses upon successful registration."""
    admin_emails = getattr(settings, 'ADMIN_NOTIFICATION_EMAILS', [])
    if not admin_emails or not new_user:
        return False
    return send_thunaivan_email(
        subject='New User Registered on THUNAIVAN',
        to_emails=admin_emails,
        text_template='emails/admin_registration.txt',
        html_template='emails/admin_registration.html',
        context={'new_user': new_user},
        fail_silently=True,
    )


def send_help_update_email(recipient, subject, summary_text, action_label='Open on THUNAIVAN'):
    """Secondary email update for relevant help requests or offer status changes."""
    if not recipient or not recipient.email:
        return False
    return send_thunaivan_email(
        subject=subject,
        to_emails=[recipient.email],
        text_template='emails/help_update.txt',
        html_template='emails/help_update.html',
        context={
            'display_name': recipient.get_full_name().strip() or recipient.username,
            'summary_text': summary_text,
            'action_label': action_label,
        },
        fail_silently=True,
    )
