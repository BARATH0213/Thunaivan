from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from messaging.models import Message
from notifications.models import AdminNotification
from notifications.utils import create_notification
from offers.models import HelpConnection, HelpOffer
from requests.models import HelpRequest, NearbyHelperAlert

from .models import (
    AccountBan,
    ModerationAction,
    ModerationAuditLog,
    ModeratorRole,
    ReportEvidence,
    SafetyCheckIn,
    SafetyNotification,
    UserAppeal,
    UserBlock,
    UserReport,
    UserRestriction,
)

LEVEL_2_CATEGORIES = {
    'harassment',
    'threatening_behaviour',
    'stalking',
    'physical_misconduct',
    'repeated_unwanted_contact',
    'unsafe_behaviour_during_help',
}

HIGH_RISK_CATEGORIES = {
    'fraud_or_scam',
    'impersonation',
    'misuse_of_personal_info',
    'discrimination_or_abuse',
}


def log_audit_event(action, actor=None, related_user=None, incident_id='', reason='', details=''):
    return ModerationAuditLog.objects.create(
        action=action,
        actor=actor,
        related_user=related_user,
        incident_id=incident_id,
        reason=reason,
        details=details,
    )


def generate_incident_id():
    """Generate unique human-readable incident IDs like THU-2026-00001."""
    year = timezone.now().year
    prefix = f'THU-{year}-'
    latest = (
        UserReport.objects.filter(incident_id__startswith=prefix)
        .order_by('-id')
        .first()
    )
    seq = 1
    if latest:
        try:
            seq = int(latest.incident_id.split('-')[-1]) + 1
        except (ValueError, IndexError):
            seq = UserReport.objects.count() + 1
    while UserReport.objects.filter(incident_id=f'{prefix}{seq:05d}').exists():
        seq += 1
    return f'{prefix}{seq:05d}'


def classify_report(category, immediate_safety_concern=False):
    if category in LEVEL_2_CATEGORIES or immediate_safety_concern:
        level = 2
        if immediate_safety_concern or category in ('physical_misconduct', 'threatening_behaviour'):
            priority = UserReport.PRIORITY_CRITICAL
        else:
            priority = UserReport.PRIORITY_HIGH
    elif category in HIGH_RISK_CATEGORIES:
        level = 1
        priority = UserReport.PRIORITY_HIGH
    else:
        level = 1
        priority = UserReport.PRIORITY_NORMAL
    return level, priority


def users_have_prior_interaction(user_a, user_b):
    """Check whether two users interacted via requests, offers, connections, messages, or nearby alerts."""
    if HelpConnection.objects.filter(
        Q(seeker=user_a, helper=user_b) | Q(seeker=user_b, helper=user_a)
    ).exists():
        return True
    if HelpOffer.objects.filter(
        Q(helper=user_a, help_request__seeker=user_b)
        | Q(helper=user_b, help_request__seeker=user_a)
    ).exists():
        return True
    if NearbyHelperAlert.objects.filter(
        Q(helper=user_a, help_request__seeker=user_b)
        | Q(helper=user_b, help_request__seeker=user_a)
    ).exists():
        return True
    if Message.objects.filter(
        Q(sender=user_a, receiver=user_b) | Q(sender=user_b, receiver=user_a)
    ).exists():
        return True
    return False


def detect_suspicious_reporting_patterns(reporter, reported_user, related_request=None):
    """
    Identify potential fake/coordinated reporting patterns for moderator review ONLY.
    Never auto-bans or auto-punishes based on these signals.
    """
    now = timezone.now()
    notes = []

    recent_by_reporter = UserReport.objects.filter(
        reporter=reporter, created_at__gte=now - timedelta(hours=24)
    ).count()
    if recent_by_reporter >= 3:
        notes.append(
            f'Reporter submitted {recent_by_reporter + 1} reports within 24 hours.'
        )

    coordinated_count = (
        UserReport.objects.filter(
            reported_user=reported_user,
            created_at__gte=now - timedelta(hours=2),
        )
        .exclude(reporter=reporter)
        .values('reporter_id')
        .distinct()
        .count()
    )
    if coordinated_count >= 2:
        notes.append(
            f'Possible coordinated reporting: {coordinated_count + 1} distinct users reported this account within 2 hours.'
        )

    if related_request is None and not users_have_prior_interaction(reporter, reported_user):
        notes.append(
            'No prior help request, offer, connection, or message history detected between reporter and reported user.'
        )

    return bool(notes), ' | '.join(notes)


def is_users_blocked(user_a, user_b):
    if not user_a or not user_b or not user_a.is_authenticated or not user_b.is_authenticated:
        return False
    return UserBlock.objects.filter(
        Q(blocker=user_a, blocked=user_b) | Q(blocker=user_b, blocked=user_a)
    ).exists()


def revoke_shared_location_between(user_a, user_b):
    """Revoke any shared precise GPS coordinates on active nearby requests between two users."""
    qs = HelpRequest.objects.filter(
        is_nearby_request=True,
        location_sharing_active=True,
    ).filter(
        Q(seeker=user_a, accepted_helper=user_b)
        | Q(seeker=user_b, accepted_helper=user_a)
    )
    for req in qs:
        req.clear_location_data()
        req.nearby_alerts.update(can_view_exact_location=False)


def apply_protective_separation(user_a, user_b):
    """Level 2 protective separation stops contact & revokes shared GPS without assuming guilt."""
    UserBlock.objects.get_or_create(
        blocker=user_a,
        blocked=user_b,
        defaults={
            'reason': 'Temporary safety separation during investigation.',
            'is_protective_separation': True,
        },
    )
    revoke_shared_location_between(user_a, user_b)


def submit_user_report(
    *,
    reporter,
    reported_user,
    category,
    incident_description,
    related_request=None,
    related_offer=None,
    incident_datetime=None,
    location_text='',
    additional_info='',
    immediate_safety_concern=False,
    evidence_file=None,
):
    """
    Create an internal UserReport with duplicate protection, fake-report pattern flagging,
    Level 2 protective separation, protected evidence storage, and audit logging.
    """
    if reporter == reported_user:
        return None, 'You cannot report your own account.'

    # Prevent duplicate reports by same reporter for the same incident/request
    dup_qs = UserReport.objects.filter(
        reporter=reporter,
        reported_user=reported_user,
        status__in=[
            UserReport.STATUS_SUBMITTED,
            UserReport.STATUS_UNDER_REVIEW,
            UserReport.STATUS_AWAITING_INFO,
            UserReport.STATUS_TEMP_RESTRICTED,
            UserReport.STATUS_ESCALATED,
        ],
    )
    if related_request:
        if dup_qs.filter(related_request=related_request).exists():
            return (
                None,
                'You have already submitted an active report for this interaction. Moderators are reviewing it.',
            )
    else:
        if dup_qs.filter(
            category=category, created_at__gte=timezone.now() - timedelta(hours=24)
        ).exists():
            return (
                None,
                'A report from you for this user and category is already under review.',
            )

    level, priority = classify_report(category, immediate_safety_concern)
    is_suspicious, susp_notes = detect_suspicious_reporting_patterns(
        reporter, reported_user, related_request
    )

    with transaction.atomic():
        incident_id = generate_incident_id()
        initial_status = (
            UserReport.STATUS_ESCALATED if level >= 2 else UserReport.STATUS_SUBMITTED
        )
        report = UserReport.objects.create(
            incident_id=incident_id,
            reporter=reporter,
            reported_user=reported_user,
            category=category,
            incident_description=incident_description,
            related_request=related_request,
            related_offer=related_offer,
            incident_datetime=incident_datetime,
            location_text=location_text,
            additional_info=additional_info,
            immediate_safety_concern=immediate_safety_concern,
            priority=priority,
            moderation_level=level,
            status=initial_status,
            suspicious_pattern_flag=is_suspicious,
            suspicious_pattern_notes=susp_notes,
            public_status_note='Your report has been received and queued for review by our Trust & Safety team.',
        )

        if evidence_file:
            ReportEvidence.objects.create(
                report=report,
                uploaded_by=reporter,
                file=evidence_file,
                original_filename=evidence_file.name,
                file_size=getattr(evidence_file, 'size', 0),
            )

        if level >= 2:
            apply_protective_separation(reporter, reported_user)
            ModerationAction.objects.create(
                report=report,
                moderation_level=2,
                action_type='Protective Separation',
                notes=(
                    'Automatic Level 2 protective separation applied: contact paused and '
                    'precise location sharing revoked pending investigation (not a finding of guilt).'
                ),
            )

        # Admin notifications (never reveal reporter identity to reported user!)
        if priority == UserReport.PRIORITY_CRITICAL:
            notif_type = AdminNotification.TYPE_CRITICAL_REPORT
            notif_title = f'Critical Safety Report: {incident_id}'
        elif priority == UserReport.PRIORITY_HIGH:
            notif_type = AdminNotification.TYPE_HIGH_PRIORITY_REPORT
            notif_title = f'High-Priority Safety Report: {incident_id}'
        else:
            notif_type = AdminNotification.TYPE_NEW_REPORT
            notif_title = f'New Safety Report: {incident_id}'

        AdminNotification.objects.create(
            title=notif_title,
            message=(
                f'Incident ID: {incident_id}\n'
                f'Category: {report.get_category_display()}\n'
                f'Priority: {report.get_priority_display()}\n'
                f'Moderation Level: {level}\n'
                f'Reported Account: @{reported_user.username}'
            ),
            notification_type=notif_type,
            priority=priority,
            link=f'/safety/admin/reports/{report.pk}/',
            related_user=reported_user,
        )

        if is_suspicious:
            AdminNotification.objects.create(
                title=f'Suspicious Reporting Pattern Flagged: {incident_id}',
                message=f'Internal review recommended for {incident_id}: {susp_notes}',
                notification_type=AdminNotification.TYPE_SUSPICIOUS_REPORTING,
                priority='high',
                link=f'/safety/admin/reports/{report.pk}/',
                related_user=reported_user,
            )

        SafetyNotification.objects.create(
            recipient=reporter,
            title=f'Report Submitted ({incident_id})',
            message='Thank you for letting us know. Our Trust & Safety team will review this report fairly.',
            incident_id=incident_id,
        )

        log_audit_event(
            action='Report Created',
            actor=reporter,
            related_user=reported_user,
            incident_id=incident_id,
            reason=report.get_category_display(),
            details=f'Level {level}, Priority {priority}, SuspiciousFlag={is_suspicious}',
        )

    return report, 'Report submitted safely.'


def expire_user_restrictions(user=None):
    """Expire temporary restrictions past expires_at and restore access if eligible."""
    now = timezone.now()
    qs = UserRestriction.objects.filter(
        is_active=True, expires_at__isnull=False, expires_at__lte=now
    )
    if user is not None:
        qs = qs.filter(user=user)

    affected_user_ids = list(qs.values_list('user_id', flat=True).distinct())
    expired_list = list(qs.select_related('user', 'report'))
    if not expired_list:
        return 0

    for rest in expired_list:
        rest.is_active = False
        rest.lifted_at = now
        rest.save(update_fields=['is_active', 'lifted_at'])
        log_audit_event(
            action='Temporary Restriction Expired',
            related_user=rest.user,
            incident_id=rest.report.incident_id if rest.report else '',
            reason=f'Expired automatically: {rest.get_restriction_type_display()}',
        )

    for uid in affected_user_ids:
        target = User.objects.filter(pk=uid).first()
        if not target:
            continue
        has_active_ban = AccountBan.objects.filter(
            user=target, status=AccountBan.STATUS_ACTIVE
        ).exists()
        has_full_susp = UserRestriction.objects.filter(
            user=target,
            restriction_type=UserRestriction.TYPE_FULL_SUSPENSION,
            is_active=True,
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now)).exists()
        if not has_active_ban and not has_full_susp and not target.is_active:
            target.is_active = True
            target.save(update_fields=['is_active'])
            create_notification(
                recipient=target,
                notification_type='safety_restriction',
                title='Account Restriction Lifted',
                message='Your temporary account suspension has expired and access has been restored.',
                link='/safety/',
            )
    return len(expired_list)


def has_active_restriction(user, restriction_type):
    if not user or not user.is_authenticated:
        return False
    expire_user_restrictions(user)
    if AccountBan.objects.filter(user=user, status=AccountBan.STATUS_ACTIVE).exists():
        return True
    now = timezone.now()
    return (
        UserRestriction.objects.filter(
            user=user,
            is_active=True,
            starts_at__lte=now,
            restriction_type__in=[restriction_type, UserRestriction.TYPE_FULL_SUSPENSION],
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .exists()
    )


def revoke_user_sessions(user):
    """Terminate all active Django sessions for a suspended or banned user."""
    user_id_str = str(user.pk)
    revoked = 0
    for session in Session.objects.filter(expire_date__gte=timezone.now()):
        try:
            data = session.get_decoded()
        except Exception:
            continue
        if str(data.get('_auth_user_id')) == user_id_str:
            session.delete()
            revoked += 1
    return revoked


def revoke_user_location_sharing(user):
    """Disable helper nearby availability and clear active request GPS coordinates."""
    profile = getattr(user, 'profile', None)
    if profile:
        profile.is_available_for_nearby_help = False
        profile.nearby_status = 'offline'
        profile.latitude = None
        profile.longitude = None
        profile.share_approx_location_on_map = False
        profile.save(
            update_fields=[
                'is_available_for_nearby_help',
                'nearby_status',
                'latitude',
                'longitude',
                'share_approx_location_on_map',
                'updated_at',
            ]
        )

    for req in HelpRequest.objects.filter(
        is_nearby_request=True, location_sharing_active=True
    ).filter(Q(seeker=user) | Q(accepted_helper=user)):
        req.clear_location_data()
        req.nearby_alerts.update(can_view_exact_location=False)


def apply_temporary_restriction(
    *,
    target_user,
    applied_by,
    restriction_type,
    reason,
    moderator_notes='',
    expires_at=None,
    report=None,
):
    with transaction.atomic():
        rest = UserRestriction.objects.create(
            user=target_user,
            report=report,
            restriction_type=restriction_type,
            reason=reason,
            moderator_notes=moderator_notes,
            expires_at=expires_at,
            applied_by=applied_by,
            is_active=True,
        )
        if restriction_type == UserRestriction.TYPE_FULL_SUSPENSION:
            target_user.is_active = False
            target_user.save(update_fields=['is_active'])
            revoke_user_sessions(target_user)
            revoke_user_location_sharing(target_user)
        elif restriction_type == UserRestriction.TYPE_NEARBY_HELP:
            revoke_user_location_sharing(target_user)

        if report:
            report.status = UserReport.STATUS_TEMP_RESTRICTED
            report.save(update_fields=['status', 'updated_at'])
            ModerationAction.objects.create(
                report=report,
                moderator=applied_by,
                moderation_level=report.moderation_level,
                action_type=f'Applied {rest.get_restriction_type_display()}',
                notes=reason,
            )

        create_notification(
            recipient=target_user,
            notification_type='safety_restriction',
            title=f'Account Restriction Applied: {rest.get_restriction_type_display()}',
            message=f'Reason: {reason}. You may submit an appeal via the Safety Centre.',
            link='/safety/appeals/',
        )
        AdminNotification.objects.create(
            title=f'Account Restricted: @{target_user.username}',
            message=f'{rest.get_restriction_type_display()} applied by @{applied_by.username}. Reason: {reason}',
            notification_type=AdminNotification.TYPE_ACCOUNT_RESTRICTION,
            priority='high',
            link=f'/admin-dashboard/users/{target_user.pk}/',
            related_user=target_user,
        )
        log_audit_event(
            action='Restriction Created',
            actor=applied_by,
            related_user=target_user,
            incident_id=report.incident_id if report else '',
            reason=reason,
            details=rest.get_restriction_type_display(),
        )
    return rest


def activate_permanent_ban(ban, approver):
    """Execute permanent ban: disable login, revoke sessions & GPS, cancel open interactions."""
    with transaction.atomic():
        now = timezone.now()
        ban.approved_by = approver
        ban.status = AccountBan.STATUS_ACTIVE
        ban.activated_at = now
        ban.save(update_fields=['approved_by', 'status', 'activated_at'])

        target = ban.user
        target.is_active = False
        target.save(update_fields=['is_active'])

        revoke_user_sessions(target)
        revoke_user_location_sharing(target)

        # Safely terminate active open/in-progress requests for the banned user
        HelpRequest.objects.filter(
            seeker=target,
            status__in=[
                HelpRequest.STATUS_OPEN,
                HelpRequest.STATUS_HELPERS_NOTIFIED,
                HelpRequest.STATUS_OFFERS_RECEIVED,
                HelpRequest.STATUS_HELPER_SELECTED,
                HelpRequest.STATUS_HELPER_ACCEPTED,
                HelpRequest.STATUS_IN_PROGRESS,
            ],
        ).update(status=HelpRequest.STATUS_CANCELLED, location_sharing_active=False)

        ban.report.status = UserReport.STATUS_VIOLATION_ESTABLISHED
        ban.report.outcome_summary = ban.investigation_outcome
        ban.report.save(update_fields=['status', 'outcome_summary', 'updated_at'])

        AdminNotification.objects.create(
            title=f'Permanent Ban Activated: @{target.username}',
            message=(
                f'Incident ID: {ban.report.incident_id}\n'
                f'Reason: {ban.reason}\n'
                f'Emergency Exception: {ban.is_emergency_exception}'
            ),
            notification_type=AdminNotification.TYPE_ACCOUNT_BAN,
            priority='critical',
            link=f'/safety/admin/reports/{ban.report.pk}/',
            related_user=target,
        )
        log_audit_event(
            action='Permanent Ban Activated',
            actor=approver,
            related_user=target,
            incident_id=ban.report.incident_id,
            reason=ban.reason,
            details=f'Emergency={ban.is_emergency_exception}',
        )


def pick_appeal_moderator(appellant, restriction=None, ban=None, report=None):
    """Prefer assigning a different authorized moderator to review an appeal."""
    excluded_ids = {appellant.pk}
    if restriction and restriction.applied_by_id:
        excluded_ids.add(restriction.applied_by_id)
    if ban:
        excluded_ids.add(ban.requested_by_id)
        if ban.approved_by_id:
            excluded_ids.add(ban.approved_by_id)
    if report and report.assigned_moderator_id:
        excluded_ids.add(report.assigned_moderator_id)

    candidate = (
        User.objects.filter(
            is_active=True,
            moderator_role__is_active=True,
            moderator_role__role__in=[
                ModeratorRole.ROLE_SENIOR_MODERATOR,
                ModeratorRole.ROLE_SUPER_ADMIN,
            ],
        )
        .exclude(pk__in=excluded_ids)
        .first()
    )
    if not candidate:
        candidate = (
            User.objects.filter(is_active=True, is_superuser=True)
            .exclude(pk__in=excluded_ids)
            .first()
        )
    return candidate


def check_and_process_missed_checkins(user):
    """Mark overdue active safety check-ins and notify configured trusted contacts."""
    overdue_qs = SafetyCheckIn.objects.filter(
        user=user,
        status=SafetyCheckIn.STATUS_ACTIVE,
        due_at__lte=timezone.now(),
    )
    processed = 0
    for checkin in overdue_qs:
        checkin.status = SafetyCheckIn.STATUS_MISSED_NOTIFIED
        checkin.save(update_fields=['status'])

        contacts = user.trusted_contacts.filter(notify_on_checkin_miss=True)
        notified_names = []
        for contact in contacts:
            notified_names.append(contact.name)
            if contact.email:
                try:
                    send_mail(
                        subject=f'THUNAIVAN Safety Check-In Reminder for {user.profile.display_name}',
                        message=(
                            f'Hello {contact.name},\n\n'
                            f'{user.profile.display_name} started a THUNAIVAN Safety Check-In '
                            f'({checkin.duration_minutes} minutes) and did not check in before the reminder time.\n'
                            f'Note: {checkin.note or "None provided"}\n\n'
                            'Please reach out to them directly to check that they are safe. '
                            'Note: THUNAIVAN is a community notification tool, not an emergency rescue service.'
                        ),
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        recipient_list=[contact.email],
                        fail_silently=True,
                    )
                except Exception:
                    pass

        SafetyNotification.objects.create(
            recipient=user,
            title='Safety Check-In Missed',
            message=(
                f'Your {checkin.duration_minutes}-minute safety check-in expired without confirmation. '
                + (
                    f'Trusted contacts notified: {", ".join(notified_names)}.'
                    if notified_names
                    else 'No trusted contacts configured for alerts.'
                )
            ),
        )
        processed += 1
    return processed
