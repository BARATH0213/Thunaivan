"""
Reusable Django email service for THUNAIVAN (துணைவன்).
Uses console backend in local development, [UAT TEST] prefixes in UAT staging,
and is pre-configured for Brevo SMTP via environment variables in production.
"""

from email.mime.image import MIMEImage
from email.utils import parseaddr
import json
import logging
from pathlib import Path
import urllib.error
import urllib.request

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


def _clean_from_email(raw_from):
    """Parse DEFAULT_FROM_EMAIL safely even if wrapped in accidental quotes."""
    cleaned = (raw_from or '').strip().strip('"').strip("'")
    sender_name, sender_email = parseaddr(cleaned)
    if not sender_email or '@' not in sender_email:
        sender_email = 'noreply@thunaivan.org'
    return (sender_name or 'THUNAIVAN').strip(), sender_email.strip()


def _send_via_brevo_https_api(subject, recipients, text_body, html_body=None, reply_to=None):
    """Send transactional email via Brevo HTTPS v3 API (port 443, works on Render Free tier)."""
    api_key = (getattr(settings, 'BREVO_API_KEY', '') or '').strip().strip('"').strip("'")
    if not api_key:
        raise EmailDeliveryException('BREVO_API_KEY is not configured.')
    if api_key.startswith('xsmtpsib-'):
        raise EmailDeliveryException(
            'BREVO_API_KEY is an SMTP key (xsmtpsib-...). Please use a Brevo v3 REST API key (xkeysib-...) from Brevo -> SMTP & API -> API Keys.'
        )

    sender_name, sender_email = _clean_from_email(settings.DEFAULT_FROM_EMAIL)
    payload = {
        'sender': {
            'name': sender_name,
            'email': sender_email,
        },
        'to': [{'email': addr} for addr in recipients],
        'subject': subject,
        'textContent': text_body,
    }
    if reply_to:
        reply_addr = reply_to[0] if isinstance(reply_to, (list, tuple)) else reply_to
        r_name, r_email = parseaddr(str(reply_addr or '').strip())
        if r_email and '@' in r_email:
            payload['replyTo'] = {'email': r_email}
            if r_name:
                payload['replyTo']['name'] = r_name
    if html_body:
        public_host = (
            getattr(settings, 'RENDER_EXTERNAL_HOSTNAME', '')
            or getattr(settings, 'PRODUCTION_DOMAIN', '')
        ).strip()
        public_host = public_host.removeprefix('https://').removeprefix('http://').rstrip('/')
        if public_host:
            logo_url = f'https://{public_host}{settings.STATIC_URL}images/thunaivan-email-logo.png'
            html_body = html_body.replace('cid:thunaivan-logo@thunaivan.org', logo_url)
        else:
            html_body = html_body.replace('<img src="cid:thunaivan-logo@thunaivan.org"', '<img style="display:none;" src=""')
        payload['htmlContent'] = html_body

    req = urllib.request.Request(
        'https://api.brevo.com/v3/smtp/email',
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'accept': 'application/json',
            'content-type': 'application/json',
            'api-key': api_key,
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            if resp.status not in (200, 201, 202):
                raise EmailDeliveryException(f'Brevo API returned HTTP {resp.status}.')
    except urllib.error.HTTPError as exc:
        err_body = ''
        brevo_msg = ''
        try:
            err_body = exc.read().decode('utf-8', errors='ignore')[:400]
            brevo_msg = (json.loads(err_body).get('message') or '').strip()
        except Exception:
            pass
        detail = brevo_msg or err_body or f'HTTP {exc.code}'
        logger.warning('Brevo HTTPS API HTTP %s for "%s" (sender=%s): %s', exc.code, subject, sender_email, detail)
        raise EmailDeliveryException(
            f'Brevo HTTP {exc.code} (sender {sender_email}): {detail}'
        ) from exc
    except Exception as exc:
        logger.warning('Brevo HTTPS API error (%s) for "%s".', type(exc).__name__, subject)
        raise EmailDeliveryException(f'Brevo connection error ({type(exc).__name__}).') from exc


def send_thunaivan_email(
    subject,
    to_emails,
    text_template,
    html_template=None,
    context=None,
    fail_silently=True,
    reply_to=None,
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

    formatted_subject = _format_subject(subject)
    text_body = render_to_string(text_template, ctx)
    html_body = render_to_string(html_template, ctx) if html_template else None

    default_mailer_backend = (
        getattr(settings, 'MAILERS', {}).get('default', {}).get('BACKEND', '')
    )
    use_brevo_api = (
        getattr(settings, 'EMAIL_ACTIVE_MODE', '') == 'brevo_api'
        and bool(getattr(settings, 'BREVO_API_KEY', ''))
        and 'locmem' not in default_mailer_backend
    )

    if use_brevo_api:
        try:
            _send_via_brevo_https_api(
                formatted_subject,
                recipients,
                text_body,
                html_body,
                reply_to=reply_to,
            )
            return True
        except EmailDeliveryException:
            if not fail_silently:
                raise
            return False

    msg = EmailMultiAlternatives(
        subject=formatted_subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=recipients,
        reply_to=reply_to or None,
    )
    if html_body:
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
        err_name = type(exc).__name__
        logger.warning('THUNAIVAN email delivery failed (%s) for subject "%s".', err_name, subject)
        if not fail_silently:
            if 'timeout' in err_name.lower() or 'oserror' in err_name.lower():
                raise EmailDeliveryException(
                    f'SMTP connection failed ({err_name}). Render Free tier blocks outbound port 587; use EMAIL_PROVIDER=brevo_api and BREVO_API_KEY (xkeysib-...).'
                ) from exc
            raise EmailDeliveryException(f'Email delivery failed ({err_name}).') from exc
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


def send_contact_support_email(contact_msg):
    """Forward Contact Us submissions directly to THUNAIVAN support email."""
    support_email = getattr(settings, 'SUPPORT_EMAIL', 'thunaivansupport@gmail.com')
    if not support_email or not contact_msg:
        return False
    reply_addr = f'{contact_msg.name} <{contact_msg.email}>' if contact_msg.name else contact_msg.email
    return send_thunaivan_email(
        subject=f'THUNAIVAN Support: {contact_msg.subject}',
        to_emails=[support_email],
        text_template='emails/contact_support.txt',
        html_template='emails/contact_support.html',
        context={'contact_msg': contact_msg},
        fail_silently=True,
        reply_to=[reply_addr],
    )
