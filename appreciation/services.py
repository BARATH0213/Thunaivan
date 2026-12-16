from django.db import transaction
from django.utils import timezone

from notifications.utils import create_notification
from requests.models import HelpRequest

from .models import (
    AchievementLevel,
    AchievementNotification,
    AppreciationCertificate,
    UserAchievement,
    UserContribution,
)


def get_user_impact_summary(user):
    """Compute live verified contribution, achievement, and certificate metrics for a user."""
    verified_qs = UserContribution.objects.filter(
        helper=user,
        is_verified=True,
        status=UserContribution.STATUS_VERIFIED,
    )
    total_contributions = verified_qs.count()
    free_contributions = verified_qs.filter(
        service_type=UserContribution.SERVICE_FREE
    ).count()
    paid_contributions = verified_qs.filter(
        service_type=UserContribution.SERVICE_PAID
    ).count()
    people_helped = verified_qs.values('seeker_id').distinct().count()

    earned_achievements = list(
        UserAchievement.objects.filter(user=user, is_revoked=False)
        .select_related('level')
        .order_by('level__level_number')
    )
    current_achievement = earned_achievements[-1] if earned_achievements else None

    earned_level_ids = {ua.level_id for ua in earned_achievements}
    next_level = (
        AchievementLevel.objects.filter(is_active=True)
        .exclude(pk__in=earned_level_ids)
        .order_by('min_contributions', 'level_number')
        .first()
    )

    if next_level:
        remaining_to_next = max(next_level.min_contributions - total_contributions, 0)
        prev_threshold = (
            current_achievement.level.min_contributions if current_achievement else 0
        )
        span = max(next_level.min_contributions - prev_threshold, 1)
        gained = max(total_contributions - prev_threshold, 0)
        progress_percent = min(int((gained / span) * 100), 100)
    else:
        remaining_to_next = 0
        progress_percent = 100 if current_achievement else 0

    certificates = list(
        AppreciationCertificate.objects.filter(user=user, is_active=True)
        .select_related('level')
        .order_by('level__level_number')
    )

    recent_contributions = list(
        verified_qs.select_related(
            'help_request', 'help_request__category', 'seeker', 'seeker__profile'
        ).order_by('-verified_at')[:10]
    )

    return {
        'total_contributions': total_contributions,
        'free_contributions': free_contributions,
        'paid_contributions': paid_contributions,
        'people_helped': people_helped,
        'earned_achievements': earned_achievements,
        'current_achievement': current_achievement,
        'next_level': next_level,
        'remaining_to_next': remaining_to_next,
        'progress_percent': progress_percent,
        'certificates': certificates,
        'recent_contributions': recent_contributions,
        'average_rating': user.profile.average_rating(),
    }


def _issue_certificate_for_achievement(user_achievement, total_count, free_count, paid_count, is_replacement=False):
    """Issue an active certificate if one does not already exist (unless replacing)."""
    existing = AppreciationCertificate.objects.filter(
        user=user_achievement.user,
        level=user_achievement.level,
        is_active=True,
    ).first()
    if existing and not is_replacement:
        return existing

    if existing and is_replacement:
        existing.is_active = False
        existing.save(update_fields=['is_active'])

    return AppreciationCertificate.objects.create(
        user=user_achievement.user,
        user_achievement=user_achievement,
        level=user_achievement.level,
        recipient_name=user_achievement.user.profile.display_name,
        total_contributions=total_count,
        free_contributions=free_count,
        paid_contributions=paid_count,
        is_active=True,
        is_replacement=is_replacement,
    )


def evaluate_user_achievements(user, latest_contribution=None):
    """Evaluate verified contribution totals, issue award notice and any newly reached levels."""
    verified_qs = UserContribution.objects.filter(
        helper=user,
        is_verified=True,
        status=UserContribution.STATUS_VERIFIED,
    )
    total_count = verified_qs.count()
    free_count = verified_qs.filter(service_type=UserContribution.SERVICE_FREE).count()
    paid_count = verified_qs.filter(service_type=UserContribution.SERVICE_PAID).count()

    active_levels = AchievementLevel.objects.filter(is_active=True).order_by(
        'level_number'
    )

    newly_unlocked = []
    for level in active_levels:
        if total_count >= level.min_contributions:
            existing_ua = UserAchievement.objects.filter(
                user=user, level=level
            ).first()
            if existing_ua:
                continue

            ua = UserAchievement.objects.create(
                user=user,
                level=level,
                contribution_count_at_award=total_count,
            )
            cert = _issue_certificate_for_achievement(
                ua, total_count, free_count, paid_count
            )
            AchievementNotification.objects.create(
                user=user,
                achievement=ua,
                contribution=latest_contribution,
                certificate=cert,
                title=f'New Achievement: Level {level.level_number} – {level.title}',
                message=level.congratulatory_message,
                is_level_up=True,
                is_celebration_shown=False,
            )
            create_notification(
                recipient=user,
                title=f'Achievement Unlocked: {level.title}!',
                message=(
                    f'Congratulations! You reached {total_count} verified contributions '
                    f'and earned {level.title}.'
                ),
                notification_type='system',
                link='/appreciation/impact/',
            )
            newly_unlocked.append(ua)

    if latest_contribution is not None:
        current_ua = (
            UserAchievement.objects.filter(user=user, is_revoked=False)
            .select_related('level')
            .order_by('-level__level_number')
            .first()
        )
        level_label = (
            f'Level {current_ua.level.level_number} – {current_ua.level.title}'
            if current_ua
            else 'Community Helper'
        )
        completed_date = timezone.localtime(latest_contribution.verified_at).strftime(
            '%B %d, %Y'
        )
        award_message = (
            'THUNAIVAN STAR – Community Appreciation Award\n\n'
            'Presented in recognition of your kindness, dedication, and valuable '
            'contribution to the THUNAIVAN community.\n\n'
            f'Helper: {user.profile.display_name}\n'
            f'Completed Request: {latest_contribution.help_request.title}\n'
            f'Category: {latest_contribution.help_request.category.name}\n'
            f'Service Type: {latest_contribution.get_service_type_display()}\n'
            f'Completion Date: {completed_date}\n'
            f'Total Verified Contributions: {total_count}\n'
            f'Current Achievement Level: {level_label}'
        )
        AchievementNotification.objects.create(
            user=user,
            contribution=latest_contribution,
            achievement=current_ua,
            title='THUNAIVAN STAR – Community Appreciation Award',
            message=award_message,
            is_level_up=False,
            is_celebration_shown=True,
        )

    return newly_unlocked


def verify_and_record_contribution(help_request):
    """
    Enforce all 5 verification rules before crediting a helper contribution:
    1. Help request is Completed (and active).
    2. Requester confirmed assistance was received.
    3. Helper confirmed assistance was provided.
    4. Active HelpConnection exists between distinct seeker & helper.
    5. No existing contribution credit has been recorded for this request.
    """
    if not help_request.is_active:
        return None
    if help_request.status != HelpRequest.STATUS_COMPLETED:
        return None
    if not (
        help_request.requester_confirmed_completion
        and help_request.helper_confirmed_completion
    ):
        return None

    connection = getattr(help_request, 'connection', None)
    if not connection or connection.helper_id == connection.seeker_id:
        return None

    with transaction.atomic():
        if UserContribution.objects.filter(help_request=help_request).exists():
            return None

        contribution = UserContribution.objects.create(
            help_request=help_request,
            helper=connection.helper,
            seeker=connection.seeker,
            service_type=help_request.service_type,
            status=UserContribution.STATUS_VERIFIED,
            is_verified=True,
        )
        evaluate_user_achievements(connection.helper, latest_contribution=contribution)
        return contribution


def pop_pending_celebration(user):
    """Fetch one unshown level-up celebration and mark it shown so it never repeats."""
    if not user or not user.is_authenticated:
        return None
    celebration = (
        AchievementNotification.objects.filter(
            user=user,
            is_level_up=True,
            is_celebration_shown=False,
        )
        .select_related('achievement', 'achievement__level', 'certificate')
        .order_by('-created_at')
        .first()
    )
    if celebration:
        celebration.is_celebration_shown = True
        celebration.is_read = True
        celebration.save(update_fields=['is_celebration_shown', 'is_read'])
    return celebration
