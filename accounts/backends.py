from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import User
from django.db.models import Q

from safety.models import AccountBan
from safety.services import expire_user_restrictions


class EmailOrMobileOrUsernameBackend(ModelBackend):
    """Allow logging in with username, email address, or verified mobile number, respecting bans/suspensions."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None

        identifier = username.strip()
        user = (
            User.objects.filter(
                Q(username__iexact=identifier)
                | Q(email__iexact=identifier)
                | Q(profile__mobile_number=identifier, profile__mobile_verified=True)
            )
            .distinct()
            .first()
        )
        if not user or not user.check_password(password):
            return None

        # Expire any elapsed temporary full suspensions before denying login
        expire_user_restrictions(user)
        user.refresh_from_db(fields=['is_active'])

        if AccountBan.objects.filter(user=user, status=AccountBan.STATUS_ACTIVE).exists():
            return None
        if not self.user_can_authenticate(user):
            return None
        return user
