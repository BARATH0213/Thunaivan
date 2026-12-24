from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse


class UATProtectionMiddleware:
    """
    Restrict public access on the UAT Staging Portal when UAT_ACCESS_GATE_ENABLED=True.
    Allows static files, login/logout, and the UAT access code gate cleanly.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, 'UAT_ACCESS_GATE_ENABLED', False):
            path = request.path
            exempt_prefixes = (
                '/healthz/',
                '/sw.js',
                '/set-language/',
                '/static/',
                '/media/',
                '/uat-gate/',
                '/accounts/login/',
                '/accounts/logout/',
            )
            is_authorized = (
                request.session.get('uat_authorized')
                or request.user.is_authenticated
            )
            if not is_authorized and not any(path.startswith(p) for p in exempt_prefixes):
                gate_url = f"{reverse('core:uat_gate')}?next={path}"
                return redirect(gate_url)
        return self.get_response(request)
