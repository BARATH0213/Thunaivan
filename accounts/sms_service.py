import base64
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings


class SMSDeliveryError(Exception):
    """Raised when an SMS provider fails or is misconfigured."""


def _send_via_dev_console(mobile_number, message, otp_code):
    """
    Development-only OTP output.
    Strictly blocked in production (DEBUG=False) and never written to HTTP responses.
    """
    if not settings.DEBUG:
        raise SMSDeliveryError(
            'Development OTP mode is disabled when DEBUG is False.'
        )
    # Write directly to local dev console only (not exposed in browser or prod logs)
    sys.stdout.write(
        f'\n[THUNAIVAN DEV SMS] To: {mobile_number} | OTP: {otp_code}\n'
    )
    sys.stdout.flush()
    return True


def _send_via_twilio(mobile_number, message):
    sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
    token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
    from_number = getattr(settings, 'TWILIO_FROM_NUMBER', '')
    if not (sid and token and from_number):
        raise SMSDeliveryError('SMS provider credentials are not configured.')

    url = f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json'
    payload = urllib.parse.urlencode(
        {
            'To': mobile_number,
            'From': from_number,
            'Body': message,
        }
    ).encode('utf-8')

    creds = base64.b64encode(f'{sid}:{token}'.encode('utf-8')).decode('ascii')
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            'Authorization': f'Basic {creds}',
            'Content-Type': 'application/x-www-form-urlencoded',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status not in (200, 201):
                raise SMSDeliveryError('SMS gateway rejected the request.')
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        raise SMSDeliveryError('Unable to reach SMS delivery gateway.') from exc
    return True


def _send_via_webhook(mobile_number, message):
    api_url = getattr(settings, 'SMS_API_URL', '')
    api_key = getattr(settings, 'SMS_API_KEY', '')
    sender_id = getattr(settings, 'SMS_SENDER_ID', 'THNAVN')
    if not (api_url and api_key):
        raise SMSDeliveryError('Webhook SMS provider URL or API key is missing.')

    body = json.dumps(
        {
            'to': mobile_number,
            'message': message,
            'sender_id': sender_id,
        }
    ).encode('utf-8')
    req = urllib.request.Request(
        api_url,
        data=body,
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status not in (200, 201, 202):
                raise SMSDeliveryError('SMS webhook returned an error response.')
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        raise SMSDeliveryError('Unable to deliver SMS via configured provider.') from exc
    return True


def send_otp_sms(mobile_number, otp_code):
    """
    Dispatch a 6-digit verification OTP through the configured SMS provider.
    Raises SMSDeliveryError on configuration or transport failure.
    """
    provider = getattr(settings, 'SMS_PROVIDER', 'dev').strip().lower()
    message = (
        f'Your THUNAIVAN verification code is {otp_code}. '
        'It expires in 5 minutes. Do not share this code with anyone.'
    )

    if provider == 'dev':
        return _send_via_dev_console(mobile_number, message, otp_code)
    if provider == 'twilio':
        return _send_via_twilio(mobile_number, message)
    if provider == 'webhook':
        return _send_via_webhook(mobile_number, message)

    raise SMSDeliveryError(f'Unsupported SMS provider "{provider}".')
