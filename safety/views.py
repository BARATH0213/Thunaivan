from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from messaging.models import Message
from notifications.models import AdminNotification
from notifications.utils import create_notification
from offers.models import HelpOffer
from requests.models import HelpRequest

from .forms import (
    SafetyCheckInForm,
    TrustedContactForm,
    UserAppealForm,
    UserReportForm,
    UserRestrictionForm,
)
from .models import (
    AccountBan,
    EmergencyContactConfig,
    ModerationAction,
    ModerationAuditLog,
    ModeratorRole,
    ReportAssignment,
    ReportEvidence,
    SafetyCheckIn,
    TrustedContact,
    UserAppeal,
    UserBlock,
    UserReport,
    UserRestriction,
)
from .permissions import (
    can_approve_permanent_ban,
    can_view_evidence,
    investigator_required,
    moderator_required,
    senior_moderator_required,
    super_admin_required,
)
from .services import (
    activate_permanent_ban,
    apply_temporary_restriction,
    check_and_process_missed_checkins,
    expire_user_restrictions,
    log_audit_event,
    pick_appeal_moderator,
    revoke_shared_location_between,
    submit_user_report,
)


# ==============================================================================
# USER PORTAL: SAFETY CENTRE, REPORTING, BLOCKING, APPEALS
# ==============================================================================


@login_required
def safety_centre_view(request):
    expire_user_restrictions(request.user)
    check_and_process_missed_checkins(request.user)

    user_country = request.user.profile.country.strip() or 'India'
    emergency_contacts = EmergencyContactConfig.objects.filter(
        is_active=True, country__iexact=user_country
    )
    if not emergency_contacts.exists():
        emergency_contacts = EmergencyContactConfig.objects.filter(
            is_active=True, country='India'
        )

    trusted_contacts = request.user.trusted_contacts.all()
    active_checkin = SafetyCheckIn.objects.filter(
        user=request.user, status=SafetyCheckIn.STATUS_ACTIVE
    ).first()
    blocked_users = UserBlock.objects.filter(blocker=request.user).select_related(
        'blocked', 'blocked__profile'
    )
    active_restrictions = UserRestriction.objects.filter(
        user=request.user, is_active=True
    )

    return render(
        request,
        'safety/safety_centre.html',
        {
            'user_country': user_country,
            'emergency_contacts': emergency_contacts,
            'trusted_contacts': trusted_contacts,
            'active_checkin': active_checkin,
            'blocked_users': blocked_users,
            'active_restrictions': active_restrictions,
            'checkin_form': SafetyCheckInForm(),
            'contact_form': TrustedContactForm(),
        },
    )


def emergency_assistance_view(request):
    selected_country = request.GET.get('country', '').strip()
    if not selected_country and request.user.is_authenticated:
        selected_country = request.user.profile.country.strip() or 'India'
    if not selected_country:
        selected_country = 'India'

    countries = list(
        EmergencyContactConfig.objects.filter(is_active=True)
        .values_list('country', flat=True)
        .distinct()
        .order_by('country')
    )
    contacts = EmergencyContactConfig.objects.filter(
        is_active=True, country__iexact=selected_country
    )
    if not contacts.exists():
        contacts = EmergencyContactConfig.objects.filter(
            is_active=True, country='India'
        )

    return render(
        request,
        'safety/emergency_assistance.html',
        {
            'selected_country': selected_country,
            'countries': countries,
            'contacts': contacts,
        },
    )


@login_required
@require_POST
def add_trusted_contact_view(request):
    if request.user.trusted_contacts.count() >= 3:
        messages.warning(request, 'You can add up to 3 trusted contacts.')
        return redirect('safety:centre')

    form = TrustedContactForm(request.POST)
    if form.is_valid():
        contact = form.save(commit=False)
        contact.user = request.user
        contact.save()
        messages.success(request, f'Trusted contact "{contact.name}" added.')
    else:
        messages.error(request, 'Please check the trusted contact details.')
    return redirect('safety:centre')


@login_required
@require_POST
def delete_trusted_contact_view(request, pk):
    contact = get_object_or_404(TrustedContact, pk=pk, user=request.user)
    contact.delete()
    messages.info(request, 'Trusted contact removed.')
    return redirect('safety:centre')


@login_required
@require_POST
def start_checkin_view(request):
    if SafetyCheckIn.objects.filter(
        user=request.user, status=SafetyCheckIn.STATUS_ACTIVE
    ).exists():
        messages.info(request, 'You already have an active Safety Check-In.')
        return redirect('safety:centre')

    form = SafetyCheckInForm(request.POST)
    if form.is_valid():
        checkin = form.save(commit=False)
        checkin.user = request.user
        checkin.due_at = timezone.now() + timedelta(
            minutes=checkin.duration_minutes
        )
        checkin.save()
        messages.success(
            request,
            f'Safety Check-In started for {checkin.duration_minutes} minutes.',
        )
    else:
        messages.error(request, 'Please select a valid check-in duration.')
    return redirect('safety:centre')


@login_required
@require_POST
def checkin_action_view(request, pk, action):
    checkin = get_object_or_404(SafetyCheckIn, pk=pk, user=request.user)
    if checkin.status == SafetyCheckIn.STATUS_ACTIVE:
        if action == 'confirm':
            checkin.status = SafetyCheckIn.STATUS_CHECKED_IN
            checkin.checked_in_at = timezone.now()
            checkin.save(update_fields=['status', 'checked_in_at'])
            messages.success(request, 'Glad you are safe! Check-in confirmed.')
        elif action == 'cancel':
            checkin.status = SafetyCheckIn.STATUS_CANCELLED
            checkin.save(update_fields=['status'])
            messages.info(request, 'Safety Check-In cancelled.')
    return redirect('safety:centre')


@login_required
def blocked_users_view(request):
    blocks = UserBlock.objects.filter(blocker=request.user).select_related(
        'blocked', 'blocked__profile'
    )
    return render(request, 'safety/blocked_users.html', {'blocks': blocks})


@login_required
@require_POST
def block_user_view(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    if target_user == request.user:
        messages.warning(request, 'You cannot block your own account.')
        return redirect('accounts:profile')

    reason = request.POST.get('reason', '').strip()[:255]
    UserBlock.objects.get_or_create(
        blocker=request.user,
        blocked=target_user,
        defaults={'reason': reason},
    )
    revoke_shared_location_between(request.user, target_user)
    messages.success(
        request,
        f'You blocked {target_user.profile.display_name}. They can no longer message you, send offers to your requests, or view your precise location.',
    )
    next_url = request.POST.get('next', '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('safety:blocked_users')


@login_required
@require_POST
def unblock_user_view(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    UserBlock.objects.filter(blocker=request.user, blocked=target_user).delete()
    messages.info(request, f'Unblocked {target_user.profile.display_name}.')
    next_url = request.POST.get('next', '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('safety:blocked_users')


@login_required
def report_user_view(request):
    user_id = request.GET.get('user_id') or request.POST.get('user_id')
    request_id = request.GET.get('request_id') or request.POST.get('request_id')
    offer_id = request.GET.get('offer_id') or request.POST.get('offer_id')

    related_request = (
        get_object_or_404(HelpRequest, pk=request_id) if request_id else None
    )
    related_offer = (
        get_object_or_404(HelpOffer, pk=offer_id) if offer_id else None
    )

    if user_id:
        reported_user = get_object_or_404(User, pk=user_id)
    elif related_request:
        reported_user = related_request.seeker
    elif related_offer:
        reported_user = related_offer.helper
    else:
        messages.error(request, 'Please select a user or interaction to report.')
        return redirect('safety:centre')

    if reported_user == request.user:
        messages.warning(request, 'You cannot report yourself.')
        return redirect('core:dashboard')

    if request.method == 'POST':
        form = UserReportForm(request.POST, request.FILES)
        if form.is_valid():
            report, msg = submit_user_report(
                reporter=request.user,
                reported_user=reported_user,
                category=form.cleaned_data['category'],
                incident_description=form.cleaned_data['incident_description'],
                related_request=related_request,
                related_offer=related_offer,
                incident_datetime=form.cleaned_data.get('incident_datetime'),
                location_text=form.cleaned_data.get('location_text', ''),
                additional_info=form.cleaned_data.get('additional_info', ''),
                immediate_safety_concern=form.cleaned_data.get(
                    'immediate_safety_concern', False
                ),
                evidence_file=form.cleaned_data.get('evidence_file'),
            )
            if report:
                messages.success(
                    request,
                    f'Report submitted safely with Incident ID {report.incident_id}. Your identity is kept confidential.',
                )
                return redirect('safety:my_reports')
            messages.warning(request, msg)
    else:
        form = UserReportForm()

    return render(
        request,
        'safety/report_user.html',
        {
            'form': form,
            'reported_user': reported_user,
            'related_request': related_request,
            'related_offer': related_offer,
        },
    )


@login_required
def my_reports_view(request):
    reports = UserReport.objects.filter(reporter=request.user).select_related(
        'reported_user', 'reported_user__profile', 'related_request'
    )
    return render(request, 'safety/my_reports.html', {'reports': reports})


@login_required
def appeals_view(request):
    expire_user_restrictions(request.user)
    restrictions = UserRestriction.objects.filter(user=request.user).order_by('-created_at')
    bans = AccountBan.objects.filter(user=request.user).order_by('-created_at')
    appeals = UserAppeal.objects.filter(appellant=request.user).order_by('-created_at')

    if request.method == 'POST':
        form = UserAppealForm(request.POST, request.FILES)
        if form.is_valid():
            appeal = form.save(commit=False)
            appeal.appellant = request.user
            inc_id = form.cleaned_data.get('incident_id_input', '').strip()
            if inc_id:
                appeal.report = UserReport.objects.filter(incident_id__iexact=inc_id).first()
            latest_rest = restrictions.filter(is_active=True).first()
            latest_ban = bans.filter(status=AccountBan.STATUS_ACTIVE).first()
            appeal.restriction = latest_rest
            appeal.ban = latest_ban
            appeal.assigned_moderator = pick_appeal_moderator(
                request.user, restriction=latest_rest, ban=latest_ban, report=appeal.report
            )
            appeal.save()

            if appeal.report:
                appeal.report.status = UserReport.STATUS_APPEALED
                appeal.report.save(update_fields=['status', 'updated_at'])

            AdminNotification.objects.create(
                title=f'Appeal Submitted by @{request.user.username}',
                message=f'Reason: {appeal.appeal_reason} (Incident: {inc_id or "N/A"})',
                notification_type=AdminNotification.TYPE_APPEAL,
                priority='high',
                link='/safety/admin/appeals/',
                related_user=request.user,
            )
            log_audit_event(
                action='Appeal Submitted',
                actor=request.user,
                related_user=request.user,
                incident_id=inc_id,
                reason=appeal.appeal_reason,
            )
            messages.success(
                request,
                'Your appeal has been submitted for independent review.',
            )
            return redirect('safety:appeals')
    else:
        form = UserAppealForm()

    return render(
        request,
        'safety/appeals.html',
        {
            'form': form,
            'restrictions': restrictions,
            'bans': bans,
            'appeals': appeals,
        },
    )


def appeal_access_view(request):
    """Allow suspended or permanently banned users to submit an appeal after verifying email & password."""
    if request.user.is_authenticated:
        return redirect('safety:appeals')

    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip().lower()
        password = request.POST.get('password') or ''
        form = UserAppealForm(request.POST, request.FILES)
        user = User.objects.filter(email__iexact=email).first()
        if not user or not user.check_password(password):
            messages.error(request, 'Invalid email address or password.')
        elif user.is_active:
            messages.info(request, 'Your account is active. Please log in to access appeals.')
            return redirect('accounts:login')
        elif form.is_valid():
            appeal = form.save(commit=False)
            appeal.appellant = user
            inc_id = form.cleaned_data.get('incident_id_input', '').strip()
            if inc_id:
                appeal.report = UserReport.objects.filter(incident_id__iexact=inc_id).first()
            latest_rest = UserRestriction.objects.filter(
                user=user, restriction_type=UserRestriction.TYPE_FULL_SUSPENSION, is_active=True
            ).first()
            latest_ban = AccountBan.objects.filter(
                user=user, status=AccountBan.STATUS_ACTIVE
            ).first()
            appeal.restriction = latest_rest
            appeal.ban = latest_ban
            appeal.assigned_moderator = pick_appeal_moderator(
                user, restriction=latest_rest, ban=latest_ban, report=appeal.report
            )
            appeal.save()

            AdminNotification.objects.create(
                title=f'Appeal Submitted by @{user.username}',
                message=f'Suspended/banned account appeal: {appeal.appeal_reason}',
                notification_type=AdminNotification.TYPE_APPEAL,
                priority='high',
                link='/safety/admin/appeals/',
                related_user=user,
            )
            log_audit_event(
                action='Appeal Submitted',
                actor=user,
                related_user=user,
                incident_id=inc_id,
                reason=appeal.appeal_reason,
            )
            messages.success(
                request,
                'Your appeal has been submitted. Moderators will review it and notify you via email.',
            )
            return redirect('accounts:login')
    else:
        form = UserAppealForm()

    return render(request, 'safety/appeal_access.html', {'form': form})


# ==============================================================================
# ADMIN TRUST & SAFETY PORTAL
# ==============================================================================


@moderator_required
def admin_trust_dashboard_view(request):
    expire_user_restrictions()

    stats = {
        'total_reports': UserReport.objects.count(),
        'new_reports': UserReport.objects.filter(status=UserReport.STATUS_SUBMITTED).count(),
        'pending_investigations': UserReport.objects.filter(
            status__in=[
                UserReport.STATUS_SUBMITTED,
                UserReport.STATUS_UNDER_REVIEW,
                UserReport.STATUS_AWAITING_INFO,
                UserReport.STATUS_ESCALATED,
            ]
        ).count(),
        'high_priority': UserReport.objects.filter(
            priority=UserReport.PRIORITY_HIGH
        ).count(),
        'critical_reports': UserReport.objects.filter(
            priority=UserReport.PRIORITY_CRITICAL
        ).count(),
        'temp_restricted': UserRestriction.objects.filter(is_active=True)
        .exclude(restriction_type=UserRestriction.TYPE_FULL_SUSPENSION)
        .values('user_id')
        .distinct()
        .count(),
        'suspended_accounts': UserRestriction.objects.filter(
            is_active=True, restriction_type=UserRestriction.TYPE_FULL_SUSPENSION
        )
        .values('user_id')
        .distinct()
        .count(),
        'banned_accounts': AccountBan.objects.filter(
            status=AccountBan.STATUS_ACTIVE
        ).count(),
        'appeals_pending': UserAppeal.objects.filter(
            status__in=[
                UserAppeal.STATUS_SUBMITTED,
                UserAppeal.STATUS_UNDER_REVIEW,
                UserAppeal.STATUS_ADDITIONAL_INFO,
            ]
        ).count(),
    }

    q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()
    priority_filter = request.GET.get('priority', '').strip()
    suspicious_only = request.GET.get('suspicious', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    sort_by = request.GET.get('sort', 'newest').strip()

    qs = UserReport.objects.select_related(
        'reporter', 'reported_user', 'assigned_moderator'
    )
    if q:
        qs = qs.filter(
            Q(incident_id__icontains=q)
            | Q(reporter__username__icontains=q)
            | Q(reported_user__username__icontains=q)
            | Q(incident_description__icontains=q)
        )
    if status_filter:
        qs = qs.filter(status=status_filter)
    if priority_filter:
        qs = qs.filter(priority=priority_filter)
    if suspicious_only == '1':
        qs = qs.filter(suspicious_pattern_flag=True)
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)

    sort_map = {
        'newest': '-created_at',
        'oldest': 'created_at',
        'priority': '-priority',
        'status': 'status',
    }
    qs = qs.order_by(sort_map.get(sort_by, '-created_at'))

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'safety/admin_trust_dashboard.html',
        {
            'stats': stats,
            'page_obj': page_obj,
            'q': q,
            'status_filter': status_filter,
            'priority_filter': priority_filter,
            'suspicious_only': suspicious_only,
            'date_from': date_from,
            'date_to': date_to,
            'sort_by': sort_by,
            'status_choices': UserReport.STATUS_CHOICES,
            'priority_choices': UserReport.PRIORITY_CHOICES,
        },
    )


@investigator_required
def admin_report_detail_view(request, pk):
    report = get_object_or_404(
        UserReport.objects.select_related(
            'reporter',
            'reporter__profile',
            'reported_user',
            'reported_user__profile',
            'related_request',
            'related_offer',
            'assigned_moderator',
        ),
        pk=pk,
    )
    expire_user_restrictions(report.reported_user)

    log_audit_event(
        action='Moderator Viewed Investigation',
        actor=request.user,
        related_user=report.reported_user,
        incident_id=report.incident_id,
    )

    evidences = report.evidences.all() if can_view_evidence(request.user) else []
    relevant_messages = Message.objects.filter(
        Q(sender=report.reporter, receiver=report.reported_user)
        | Q(sender=report.reported_user, receiver=report.reporter)
    ).select_related('sender').order_by('-created_at')[:25]

    prior_reports = (
        UserReport.objects.filter(reported_user=report.reported_user)
        .exclude(pk=report.pk)
        .order_by('-created_at')[:10]
    )
    active_restrictions = UserRestriction.objects.filter(
        user=report.reported_user, is_active=True
    )
    bans = AccountBan.objects.filter(user=report.reported_user).order_by('-created_at')
    moderators = User.objects.filter(is_active=True, is_staff=True).order_by('username')

    if request.method == 'POST':
        action = request.POST.get('action', '').strip()
        notes = (request.POST.get('notes') or '').strip()

        if action == 'assign':
            mod_id = request.POST.get('moderator_id')
            mod_user = get_object_or_404(User, pk=mod_id, is_staff=True)
            report.assigned_moderator = mod_user
            if report.status == UserReport.STATUS_SUBMITTED:
                report.status = UserReport.STATUS_UNDER_REVIEW
            report.save(update_fields=['assigned_moderator', 'status', 'updated_at'])
            ReportAssignment.objects.create(
                report=report, assigned_to=mod_user, assigned_by=request.user, notes=notes
            )
            log_audit_event(
                action='Report Assigned',
                actor=request.user,
                related_user=report.reported_user,
                incident_id=report.incident_id,
                reason=f'Assigned to @{mod_user.username}',
            )
            messages.success(request, f'Report assigned to @{mod_user.username}.')
            return redirect('safety:admin_report_detail', pk=report.pk)

        elif action == 'update_status':
            new_status = request.POST.get('status', '').strip()
            public_note = (request.POST.get('public_status_note') or '').strip()
            if new_status in dict(UserReport.STATUS_CHOICES):
                report.status = new_status
                if public_note:
                    report.public_status_note = public_note
                if notes:
                    report.outcome_summary = notes
                report.save()
                ModerationAction.objects.create(
                    report=report,
                    moderator=request.user,
                    moderation_level=report.moderation_level,
                    action_type=f'Status -> {report.get_status_display()}',
                    notes=notes or 'Status updated.',
                )
                create_notification(
                    recipient=report.reporter,
                    notification_type='report_update',
                    title=f'Report {report.incident_id} Update',
                    message=f'Status updated to: {report.get_status_display()}.',
                    link='/safety/my-reports/',
                )
                log_audit_event(
                    action='Report Status Updated',
                    actor=request.user,
                    related_user=report.reported_user,
                    incident_id=report.incident_id,
                    reason=f'New status: {report.get_status_display()}',
                    details=notes,
                )
                messages.success(request, 'Report status updated.')
            return redirect('safety:admin_report_detail', pk=report.pk)

        elif action == 'mark_fabricated':
            report.is_fabricated_malicious = True
            report.status = UserReport.STATUS_NOT_SUBSTANTIATED
            report.outcome_summary = notes or 'Investigated separately and found fabricated.'
            report.save()
            ModerationAction.objects.create(
                report=report,
                moderator=request.user,
                moderation_level=1,
                action_type='Investigated Fabricated Report',
                notes=report.outcome_summary,
            )
            log_audit_event(
                action='Fabricated Report Flagged After Investigation',
                actor=request.user,
                related_user=report.reporter,
                incident_id=report.incident_id,
                reason=report.outcome_summary,
            )
            messages.warning(request, 'Report marked as investigated fabricated report.')
            return redirect('safety:admin_report_detail', pk=report.pk)

    return render(
        request,
        'safety/admin_report_detail.html',
        {
            'report': report,
            'evidences': evidences,
            'relevant_messages': relevant_messages,
            'prior_reports': prior_reports,
            'active_restrictions': active_restrictions,
            'bans': bans,
            'moderators': moderators,
            'restriction_form': UserRestrictionForm(),
            'status_choices': UserReport.STATUS_CHOICES,
        },
    )


@moderator_required
def download_report_evidence_view(request, evidence_id):
    if not can_view_evidence(request.user):
        raise PermissionDenied('You are not authorized to access confidential evidence.')

    evidence = get_object_or_404(ReportEvidence, pk=evidence_id)
    log_audit_event(
        action='Evidence Accessed',
        actor=request.user,
        related_user=evidence.report.reported_user,
        incident_id=evidence.report.incident_id,
        reason=f'Downloaded evidence file: {evidence.original_filename}',
    )
    return FileResponse(
        evidence.file.open('rb'),
        as_attachment=True,
        filename=evidence.original_filename,
    )


@investigator_required
@require_POST
def admin_apply_restriction_view(request, report_id):
    report = get_object_or_404(UserReport, pk=report_id)
    form = UserRestrictionForm(request.POST)
    if form.is_valid():
        days = form.cleaned_data.get('duration_days')
        expires_at = timezone.now() + timedelta(days=days) if days else None
        apply_temporary_restriction(
            target_user=report.reported_user,
            applied_by=request.user,
            restriction_type=form.cleaned_data['restriction_type'],
            reason=form.cleaned_data['reason'],
            moderator_notes=form.cleaned_data.get('moderator_notes', ''),
            expires_at=expires_at,
            report=report,
        )
        messages.success(request, 'Temporary restriction applied and logged.')
    else:
        messages.error(request, 'Please provide valid restriction details.')
    return redirect('safety:admin_report_detail', pk=report.pk)


@investigator_required
@require_POST
def admin_lift_restriction_view(request, pk):
    rest = get_object_or_404(UserRestriction, pk=pk)
    rest.is_active = False
    rest.lifted_by = request.user
    rest.lifted_at = timezone.now()
    rest.save(update_fields=['is_active', 'lifted_by', 'lifted_at'])

    if rest.restriction_type == UserRestriction.TYPE_FULL_SUSPENSION:
        has_ban = AccountBan.objects.filter(
            user=rest.user, status=AccountBan.STATUS_ACTIVE
        ).exists()
        if not has_ban and not rest.user.is_active:
            rest.user.is_active = True
            rest.user.save(update_fields=['is_active'])

    log_audit_event(
        action='Restriction Lifted',
        actor=request.user,
        related_user=rest.user,
        incident_id=rest.report.incident_id if rest.report else '',
        reason='Lifted by moderator.',
    )
    messages.success(request, f'Restriction lifted for @{rest.user.username}.')
    if rest.report:
        return redirect('safety:admin_report_detail', pk=rest.report.pk)
    return redirect('safety:admin_trust_dashboard')


@investigator_required
@require_POST
def admin_request_ban_view(request, report_id):
    report = get_object_or_404(UserReport, pk=report_id)
    outcome = (request.POST.get('investigation_outcome') or '').strip()
    reason = (request.POST.get('reason') or '').strip()
    evidence_refs = (request.POST.get('evidence_references') or '').strip()
    is_emergency = request.POST.get('is_emergency_exception') == 'on'
    emergency_just = (request.POST.get('emergency_justification') or '').strip()

    if not outcome or not reason:
        messages.error(
            request,
            'Investigation outcome and documented reason are required before initiating a permanent ban.',
        )
        return redirect('safety:admin_report_detail', pk=report.pk)

    if is_emergency:
        if not can_approve_permanent_ban(request.user) or not emergency_just:
            messages.error(
                request,
                'Emergency ban exceptions require a Senior Safety Moderator/Super Admin and written justification.',
            )
            return redirect('safety:admin_report_detail', pk=report.pk)

        ban = AccountBan.objects.create(
            user=report.reported_user,
            report=report,
            investigation_outcome=outcome,
            reason=reason,
            evidence_references=evidence_refs,
            requested_by=request.user,
            is_emergency_exception=True,
            emergency_justification=emergency_just,
            pending_independent_review=True,
        )
        activate_permanent_ban(ban, request.user)
        messages.warning(
            request,
            'Emergency permanent ban activated and queued for independent review.',
        )
    else:
        ban = AccountBan.objects.create(
            user=report.reported_user,
            report=report,
            investigation_outcome=outcome,
            reason=reason,
            evidence_references=evidence_refs,
            requested_by=request.user,
            status=AccountBan.STATUS_PENDING_APPROVAL,
        )
        AdminNotification.objects.create(
            title=f'Permanent Ban Approval Needed: @{report.reported_user.username}',
            message=f'Incident {report.incident_id} requires second moderator approval.',
            notification_type=AdminNotification.TYPE_ACCOUNT_BAN,
            priority='critical',
            link=f'/safety/admin/reports/{report.pk}/',
            related_user=report.reported_user,
        )
        log_audit_event(
            action='Permanent Ban Requested',
            actor=request.user,
            related_user=report.reported_user,
            incident_id=report.incident_id,
            reason=reason,
        )
        messages.info(
            request,
            'Permanent ban request recorded. A second Senior Moderator or Super Admin must approve it before activation.',
        )

    return redirect('safety:admin_report_detail', pk=report.pk)


@senior_moderator_required
@require_POST
def admin_approve_ban_view(request, ban_id):
    ban = get_object_or_404(AccountBan, pk=ban_id)
    if ban.status != AccountBan.STATUS_PENDING_APPROVAL:
        messages.warning(request, 'This ban request is not awaiting second approval.')
        return redirect('safety:admin_report_detail', pk=ban.report.pk)

    if ban.requested_by == request.user:
        messages.error(
            request,
            'Two-moderator policy: a different Senior Safety Moderator or Super Admin must approve this permanent ban.',
        )
        return redirect('safety:admin_report_detail', pk=ban.report.pk)

    activate_permanent_ban(ban, request.user)
    messages.success(
        request,
        f'Permanent ban approved and activated for @{ban.user.username}.',
    )
    return redirect('safety:admin_report_detail', pk=ban.report.pk)


@senior_moderator_required
def admin_appeals_view(request):
    status_filter = request.GET.get('status', '').strip()
    qs = UserAppeal.objects.select_related(
        'appellant', 'report', 'restriction', 'ban', 'assigned_moderator'
    ).order_by('-created_at')
    if status_filter:
        qs = qs.filter(status=status_filter)
    return render(
        request,
        'safety/admin_appeals.html',
        {
            'appeals': qs,
            'status_filter': status_filter,
            'status_choices': UserAppeal.STATUS_CHOICES,
        },
    )


@senior_moderator_required
@require_POST
def admin_decide_appeal_view(request, appeal_id):
    appeal = get_object_or_404(UserAppeal, pk=appeal_id)
    new_status = request.POST.get('status', '').strip()
    decision_notes = (request.POST.get('decision_notes') or '').strip()

    if new_status not in dict(UserAppeal.STATUS_CHOICES):
        messages.error(request, 'Invalid appeal status.')
        return redirect('safety:admin_appeals')

    appeal.status = new_status
    appeal.decision_notes = decision_notes
    appeal.decided_by = request.user
    appeal.decided_at = timezone.now()
    appeal.save()

    if new_status == UserAppeal.STATUS_ACCEPTED:
        if appeal.restriction and appeal.restriction.is_active:
            appeal.restriction.is_active = False
            appeal.restriction.lifted_by = request.user
            appeal.restriction.lifted_at = timezone.now()
            appeal.restriction.save(update_fields=['is_active', 'lifted_by', 'lifted_at'])
        if appeal.ban and appeal.ban.status == AccountBan.STATUS_ACTIVE:
            appeal.ban.status = AccountBan.STATUS_OVERTURNED
            appeal.ban.overturned_at = timezone.now()
            appeal.ban.save(update_fields=['status', 'overturned_at'])
        if not appeal.appellant.is_active:
            appeal.appellant.is_active = True
            appeal.appellant.save(update_fields=['is_active'])

    create_notification(
        recipient=appeal.appellant,
        notification_type='appeal_update',
        title=f'Appeal Decision: {appeal.get_status_display()}',
        message=decision_notes or f'Your appeal status is now {appeal.get_status_display()}.',
        link='/safety/appeals/',
    )
    log_audit_event(
        action=f'Appeal Decision ({appeal.get_status_display()})',
        actor=request.user,
        related_user=appeal.appellant,
        incident_id=appeal.report.incident_id if appeal.report else appeal.incident_id_input,
        reason=decision_notes or appeal.get_status_display(),
    )
    messages.success(request, f'Appeal #{appeal.pk} updated to {appeal.get_status_display()}.')
    return redirect('safety:admin_appeals')


@moderator_required
def admin_audit_logs_view(request):
    q = request.GET.get('q', '').strip()
    qs = ModerationAuditLog.objects.select_related('actor', 'related_user')
    if q:
        qs = qs.filter(
            Q(action__icontains=q)
            | Q(incident_id__icontains=q)
            | Q(reason__icontains=q)
            | Q(actor__username__icontains=q)
            | Q(related_user__username__icontains=q)
        )
    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request, 'safety/admin_audit_logs.html', {'page_obj': page_obj, 'q': q}
    )


@super_admin_required
def admin_roles_view(request):
    if request.method == 'POST':
        user_id = request.POST.get('user_id')
        role = request.POST.get('role')
        can_ev = request.POST.get('can_view_confidential_evidence') == 'on'
        target = get_object_or_404(User, pk=user_id)
        if role in dict(ModeratorRole.ROLE_CHOICES):
            target.is_staff = True
            target.save(update_fields=['is_staff'])
            ModeratorRole.objects.update_or_create(
                user=target,
                defaults={
                    'role': role,
                    'can_view_confidential_evidence': can_ev,
                    'is_active': True,
                    'assigned_by': request.user,
                },
            )
            log_audit_event(
                action='Moderator Role Assigned',
                actor=request.user,
                related_user=target,
                reason=f'Assigned role {role}',
            )
            messages.success(request, f'Role updated for @{target.username}.')
        return redirect('safety:admin_roles')

    roles = ModeratorRole.objects.select_related('user', 'assigned_by').order_by('role')
    users = User.objects.filter(is_active=True).order_by('username')[:100]
    return render(
        request,
        'safety/admin_roles.html',
        {
            'roles': roles,
            'users': users,
            'role_choices': ModeratorRole.ROLE_CHOICES,
        },
    )
