from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import ModeratorRole


def get_moderator_role(user):
    """Return active Trust & Safety role string for a user, or None."""
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser:
        return ModeratorRole.ROLE_SUPER_ADMIN
    role_obj = getattr(user, 'moderator_role', None)
    if role_obj and role_obj.is_active:
        return role_obj.role
    if user.is_staff:
        return ModeratorRole.ROLE_SAFETY_MODERATOR
    return None


def can_access_trust_dashboard(user):
    return get_moderator_role(user) in {
        ModeratorRole.ROLE_SUPER_ADMIN,
        ModeratorRole.ROLE_SENIOR_MODERATOR,
        ModeratorRole.ROLE_SAFETY_MODERATOR,
        ModeratorRole.ROLE_SUPPORT_ADMIN,
    }


def can_investigate_reports(user):
    return get_moderator_role(user) in {
        ModeratorRole.ROLE_SUPER_ADMIN,
        ModeratorRole.ROLE_SENIOR_MODERATOR,
        ModeratorRole.ROLE_SAFETY_MODERATOR,
    }


def can_view_evidence(user):
    role = get_moderator_role(user)
    if role in {
        ModeratorRole.ROLE_SUPER_ADMIN,
        ModeratorRole.ROLE_SENIOR_MODERATOR,
        ModeratorRole.ROLE_SAFETY_MODERATOR,
    }:
        return True
    if role == ModeratorRole.ROLE_SUPPORT_ADMIN:
        role_obj = getattr(user, 'moderator_role', None)
        return bool(role_obj and role_obj.can_view_confidential_evidence)
    return False


def can_apply_temporary_restriction(user):
    return get_moderator_role(user) in {
        ModeratorRole.ROLE_SUPER_ADMIN,
        ModeratorRole.ROLE_SENIOR_MODERATOR,
        ModeratorRole.ROLE_SAFETY_MODERATOR,
    }


def can_approve_permanent_ban(user):
    return get_moderator_role(user) in {
        ModeratorRole.ROLE_SUPER_ADMIN,
        ModeratorRole.ROLE_SENIOR_MODERATOR,
    }


def can_review_appeals(user):
    return get_moderator_role(user) in {
        ModeratorRole.ROLE_SUPER_ADMIN,
        ModeratorRole.ROLE_SENIOR_MODERATOR,
    }


def can_manage_roles(user):
    return get_moderator_role(user) == ModeratorRole.ROLE_SUPER_ADMIN


def moderator_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not can_access_trust_dashboard(request.user):
            raise PermissionDenied('Trust & Safety moderator access required.')
        return view_func(request, *args, **kwargs)

    return _wrapped


def investigator_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not can_investigate_reports(request.user):
            raise PermissionDenied('Safety Moderator privileges required.')
        return view_func(request, *args, **kwargs)

    return _wrapped


def senior_moderator_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not can_approve_permanent_ban(request.user):
            raise PermissionDenied('Senior Safety Moderator privileges required.')
        return view_func(request, *args, **kwargs)

    return _wrapped


def super_admin_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not can_manage_roles(request.user):
            raise PermissionDenied('Super Admin privileges required.')
        return view_func(request, *args, **kwargs)

    return _wrapped
