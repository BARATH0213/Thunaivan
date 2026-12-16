from django.conf import settings

from .permissions import (
    can_access_trust_dashboard,
    can_approve_permanent_ban,
    can_investigate_reports,
    can_manage_roles,
    get_moderator_role,
)


def safety_context(request):
    env = getattr(settings, 'ENVIRONMENT', 'local')
    user = getattr(request, 'user', None)
    path = getattr(request, 'path', '') or ''
    is_admin_portal = path.startswith(('/admin-portal/', '/safety/admin/', '/appreciation/admin/'))
    return {
        'thunaivan_environment': env,
        'is_uat_environment': env == 'uat',
        'is_admin_portal': is_admin_portal,
        'moderator_role': get_moderator_role(user),
        'can_access_trust_dashboard': can_access_trust_dashboard(user),
        'can_investigate_reports': can_investigate_reports(user),
        'can_approve_permanent_ban': can_approve_permanent_ban(user),
        'can_manage_roles': can_manage_roles(user),
    }
