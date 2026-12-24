"""
Zero-dependency HTTPS Cloudinary image upload helper for THUNAIVAN.
Keeps profile photos persistent across Render Free ephemeral container restarts
when CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET are set.
Falls back cleanly to Django's FileSystemStorage when unconfigured.
"""

import hashlib
import json
import logging
import mimetypes
import time
import urllib.error
import urllib.request
import uuid

from django.conf import settings

logger = logging.getLogger(__name__)


def is_cloudinary_configured():
    return all([
        getattr(settings, 'CLOUDINARY_CLOUD_NAME', ''),
        getattr(settings, 'CLOUDINARY_API_KEY', ''),
        getattr(settings, 'CLOUDINARY_API_SECRET', ''),
    ])


def _build_multipart_body(fields, file_field_name, filename, content_type, file_bytes):
    boundary = f'----ThunaivanBoundary{uuid.uuid4().hex}'
    lines = []
    for key, val in fields.items():
        lines.append(f'--{boundary}\r\n'.encode('utf-8'))
        lines.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode('utf-8'))
        lines.append(f'{val}\r\n'.encode('utf-8'))

    lines.append(f'--{boundary}\r\n'.encode('utf-8'))
    lines.append(
        f'Content-Disposition: form-data; name="{file_field_name}"; filename="{filename}"\r\n'.encode('utf-8')
    )
    lines.append(f'Content-Type: {content_type}\r\n\r\n'.encode('utf-8'))
    lines.append(file_bytes)
    lines.append(b'\r\n')
    lines.append(f'--{boundary}--\r\n'.encode('utf-8'))
    body = b''.join(lines)
    return body, f'multipart/form-data; boundary={boundary}'


def upload_image_if_configured(uploaded_file, folder='thunaivan/avatars'):
    """
    Upload an image file to Cloudinary via HTTPS REST API if configured.
    Returns the secure_url string on success, or '' if not configured / failed.
    """
    if not uploaded_file or not is_cloudinary_configured():
        return ''

    cloud_name = settings.CLOUDINARY_CLOUD_NAME
    api_key = settings.CLOUDINARY_API_KEY
    api_secret = settings.CLOUDINARY_API_SECRET

    try:
        pos = uploaded_file.tell()
    except Exception:
        pos = None
    try:
        uploaded_file.seek(0)
        file_bytes = uploaded_file.read()
    finally:
        if pos is not None:
            try:
                uploaded_file.seek(pos)
            except Exception:
                pass

    if not file_bytes:
        return ''

    timestamp = str(int(time.time()))
    params_to_sign = f'folder={folder}&timestamp={timestamp}{api_secret}'
    signature = hashlib.sha1(params_to_sign.encode('utf-8')).hexdigest()

    filename = getattr(uploaded_file, 'name', 'avatar.png') or 'avatar.png'
    content_type = getattr(uploaded_file, 'content_type', '') or mimetypes.guess_type(filename)[0] or 'image/png'

    fields = {
        'api_key': api_key,
        'folder': folder,
        'timestamp': timestamp,
        'signature': signature,
    }
    body, content_header = _build_multipart_body(fields, 'file', filename, content_type, file_bytes)
    endpoint = f'https://api.cloudinary.com/v1_1/{cloud_name}/image/upload'

    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={'Content-Type': content_header},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
            return payload.get('secure_url', '') or payload.get('url', '')
    except Exception as exc:
        logger.warning('Cloudinary upload skipped/failed (%s); keeping local FileSystemStorage.', exc)
        return ''
