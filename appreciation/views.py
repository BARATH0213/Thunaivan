from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.views import staff_required
from notifications.utils import create_notification

from .certificates import generate_certificate_pdf
from .forms import (
    AchievementLevelConfigForm,
    ImpactStoryForm,
    MonthlyRecognitionForm,
)
from .models import (
    AchievementAuditLog,
    AchievementLevel,
    AchievementNotification,
    AppreciationCertificate,
    ImpactStory,
    MonthlyRecognition,
    UserAchievement,
    UserContribution,
)
from .services import (
    _issue_certificate_for_achievement,
    evaluate_user_achievements,
    get_user_impact_summary,
    pop_pending_celebration,
)


@login_required
def my_impact_profile_view(request):
    summary = get_user_impact_summary(request.user)
    pending_celebration = pop_pending_celebration(request.user)

    appreciation_awards = (
        AchievementNotification.objects.filter(user=request.user)
        .select_related('achievement', 'achievement__level', 'contribution', 'certificate')
        .order_by('-created_at')[:10]
    )

    pending_story_contributions = (
        UserContribution.objects.filter(
            seeker=request.user,
            is_verified=True,
            status=UserContribution.STATUS_VERIFIED,
            impact_story__isnull=True,
        )
        .select_related('help_request', 'helper', 'helper__profile')
        .order_by('-verified_at')[:5]
    )

    stories_awaiting_consent = ImpactStory.objects.filter(
        helper=request.user,
        seeker_permission_granted=True,
        helper_permission_granted=False,
    ).select_related('seeker', 'seeker__profile', 'category')

    all_levels = AchievementLevel.objects.filter(is_active=True).order_by(
        'level_number'
    )

    return render(
        request,
        'appreciation/my_impact.html',
        {
            'summary': summary,
            'pending_celebration': pending_celebration,
            'appreciation_awards': appreciation_awards,
            'pending_story_contributions': pending_story_contributions,
            'stories_awaiting_consent': stories_awaiting_consent,
            'all_levels': all_levels,
            'profile': request.user.profile,
        },
    )


@login_required
@require_POST
def toggle_impact_privacy_view(request):
    profile = request.user.profile
    profile.is_impact_public = not profile.is_impact_public
    profile.save(update_fields=['is_impact_public', 'updated_at'])
    state = 'public' if profile.is_impact_public else 'private'
    messages.success(request, f'Your Community Impact profile is now {state}.')
    return redirect('appreciation:my_impact')


@login_required
def download_certificate_view(request, certificate_id):
    cert = get_object_or_404(
        AppreciationCertificate.objects.select_related('user', 'level'),
        certificate_id=certificate_id,
    )
    if cert.user != request.user and not request.user.is_staff:
        raise PermissionDenied('You do not have permission to download this certificate.')

    verify_path = reverse('appreciation:verify_certificate')
    verification_url = request.build_absolute_uri(f'{verify_path}?cert={cert.certificate_id}')
    pdf_buffer = generate_certificate_pdf(cert, verification_url)

    response = HttpResponse(pdf_buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = (
        f'attachment; filename="THUNAIVAN-{cert.certificate_id}.pdf"'
    )
    return response


def verify_certificate_view(request):
    """Public certificate verification page via Certificate ID or scanned QR URL."""
    cert_query = request.GET.get('cert', '').strip().upper()
    certificate = None
    searched = bool(cert_query)

    if cert_query:
        certificate = (
            AppreciationCertificate.objects.select_related(
                'level', 'user', 'user__profile', 'user_achievement'
            )
            .filter(certificate_id__iexact=cert_query)
            .first()
        )

    return render(
        request,
        'appreciation/verify_certificate.html',
        {
            'cert_query': cert_query,
            'certificate': certificate,
            'searched': searched,
        },
    )


def impact_wall_view(request):
    """Public THUNAIVAN Impact Wall & Monthly Community Recognition."""
    stories = (
        ImpactStory.objects.filter(
            is_approved=True,
            seeker_permission_granted=True,
            helper_permission_granted=True,
        )
        .select_related('helper', 'helper__profile', 'seeker', 'seeker__profile', 'category')
        .order_by('-is_featured', '-completion_date', '-created_at')[:18]
    )

    recognitions = (
        MonthlyRecognition.objects.filter(is_published=True)
        .select_related('user', 'user__profile')
        .order_by('-month', '-created_at')[:8]
    )

    recent_milestones = (
        UserAchievement.objects.filter(
            is_revoked=False,
            user__is_active=True,
            user__profile__is_impact_public=True,
        )
        .select_related('user', 'user__profile', 'level')
        .order_by('-awarded_at')[:6]
    )

    community_totals = {
        'total_verified': UserContribution.objects.filter(
            is_verified=True, status=UserContribution.STATUS_VERIFIED
        ).count(),
        'free_count': UserContribution.objects.filter(
            is_verified=True,
            status=UserContribution.STATUS_VERIFIED,
            service_type=UserContribution.SERVICE_FREE,
        ).count(),
        'paid_count': UserContribution.objects.filter(
            is_verified=True,
            status=UserContribution.STATUS_VERIFIED,
            service_type=UserContribution.SERVICE_PAID,
        ).count(),
    }

    return render(
        request,
        'appreciation/impact_wall.html',
        {
            'stories': stories,
            'recognitions': recognitions,
            'recent_milestones': recent_milestones,
            'community_totals': community_totals,
        },
    )


@login_required
def submit_impact_story_view(request, contribution_id):
    contribution = get_object_or_404(
        UserContribution.objects.select_related(
            'help_request', 'help_request__category', 'helper', 'helper__profile', 'seeker'
        ),
        pk=contribution_id,
        seeker=request.user,
        is_verified=True,
        status=UserContribution.STATUS_VERIFIED,
    )
    if hasattr(contribution, 'impact_story'):
        messages.info(request, 'An appreciation story has already been submitted for this help.')
        return redirect('appreciation:my_impact')

    if request.method == 'POST':
        form = ImpactStoryForm(request.POST)
        if form.is_valid():
            story = form.save(commit=False)
            story.contribution = contribution
            story.helper = contribution.helper
            story.seeker = request.user
            story.category = contribution.help_request.category
            story.service_type = contribution.service_type
            story.completion_date = contribution.verified_at.date()
            story.save()

            create_notification(
                recipient=contribution.helper,
                actor=request.user,
                notification_type='system',
                title='You received a thank-you story!',
                message=(
                    f'{request.user.profile.display_name} wrote an appreciation story for '
                    f'"{contribution.help_request.title}". Confirm your permission on My Impact Profile.'
                ),
                link='/appreciation/impact/',
            )
            messages.success(
                request,
                'Thank you! Your appreciation story has been saved and will appear on the Impact Wall once the helper consents and a moderator approves it.',
            )
            return redirect('appreciation:my_impact')
    else:
        form = ImpactStoryForm()

    return render(
        request,
        'appreciation/submit_story.html',
        {'form': form, 'contribution': contribution},
    )


@login_required
@require_POST
def grant_story_permission_view(request, pk):
    story = get_object_or_404(ImpactStory, pk=pk)
    if request.user != story.helper and request.user != story.seeker:
        raise PermissionDenied('You cannot change consent for this story.')

    if request.user == story.helper:
        story.helper_permission_granted = not story.helper_permission_granted
        story.save(update_fields=['helper_permission_granted'])
        state = 'granted' if story.helper_permission_granted else 'withdrawn'
    else:
        story.seeker_permission_granted = not story.seeker_permission_granted
        story.save(update_fields=['seeker_permission_granted'])
        state = 'granted' if story.seeker_permission_granted else 'withdrawn'

    messages.success(request, f'Impact Wall publication consent {state}.')
    return redirect('appreciation:my_impact')


# --- Admin Appreciation Management ---

@staff_required
def admin_appreciation_view(request):
    verified_qs = UserContribution.objects.filter(
        is_verified=True, status=UserContribution.STATUS_VERIFIED
    )
    stats = {
        'total_contributions': verified_qs.count(),
        'free_contributions': verified_qs.filter(
            service_type=UserContribution.SERVICE_FREE
        ).count(),
        'paid_contributions': verified_qs.filter(
            service_type=UserContribution.SERVICE_PAID
        ).count(),
        'total_achievements': UserAchievement.objects.filter(is_revoked=False).count(),
        'total_certificates': AppreciationCertificate.objects.filter(
            is_active=True
        ).count(),
        'pending_stories': ImpactStory.objects.filter(is_approved=False).count(),
    }

    levels = AchievementLevel.objects.order_by('level_number')
    contributions = UserContribution.objects.select_related(
        'helper', 'seeker', 'help_request', 'help_request__category'
    ).order_by('-verified_at')[:30]
    achievements = UserAchievement.objects.select_related(
        'user', 'level'
    ).order_by('-awarded_at')[:30]
    certificates = AppreciationCertificate.objects.select_related(
        'user', 'level'
    ).order_by('-issued_at')[:25]
    stories = ImpactStory.objects.select_related(
        'helper', 'seeker', 'category'
    ).order_by('-created_at')[:25]
    recognitions = MonthlyRecognition.objects.select_related('user').order_by(
        '-month', '-created_at'
    )[:15]
    audit_logs = AchievementAuditLog.objects.select_related(
        'admin_user', 'target_user'
    ).order_by('-created_at')[:20]

    return render(
        request,
        'appreciation/admin_appreciation.html',
        {
            'stats': stats,
            'levels': levels,
            'contributions': contributions,
            'achievements': achievements,
            'certificates': certificates,
            'stories': stories,
            'recognitions': recognitions,
            'audit_logs': audit_logs,
            'monthly_form': MonthlyRecognitionForm(),
        },
    )


@staff_required
def admin_edit_level_view(request, pk):
    level = get_object_or_404(AchievementLevel, pk=pk)
    if request.method == 'POST':
        form = AchievementLevelConfigForm(request.POST, instance=level)
        if form.is_valid():
            old_threshold = level.min_contributions
            updated = form.save()
            AchievementAuditLog.objects.create(
                admin_user=request.user,
                action=f'Updated Level {updated.level_number} ({updated.title})',
                reason=f'Threshold changed from {old_threshold} to {updated.min_contributions}.',
            )
            messages.success(
                request, f'Achievement level "{updated.title}" updated.'
            )
            return redirect('appreciation:admin_dashboard')
    else:
        form = AchievementLevelConfigForm(instance=level)

    return render(
        request,
        'appreciation/admin_edit_level.html',
        {'form': form, 'level': level},
    )


@staff_required
@require_POST
def admin_moderate_contribution_view(request, pk):
    contribution = get_object_or_404(UserContribution, pk=pk)
    action = request.POST.get('action', '').strip()
    reason = request.POST.get('reason', '').strip() or 'Administrator moderation action.'

    if action == 'verify':
        contribution.status = UserContribution.STATUS_VERIFIED
        contribution.is_verified = True
        contribution.save(update_fields=['status', 'is_verified'])
        evaluate_user_achievements(contribution.helper)
        AchievementAuditLog.objects.create(
            admin_user=request.user,
            target_user=contribution.helper,
            action=f'Verified contribution #{contribution.pk}',
            reason=reason,
        )
        messages.success(request, 'Contribution verified.')
    elif action == 'dispute':
        contribution.status = UserContribution.STATUS_DISPUTED
        contribution.is_verified = False
        contribution.save(update_fields=['status', 'is_verified'])
        AchievementAuditLog.objects.create(
            admin_user=request.user,
            target_user=contribution.helper,
            action=f'Marked contribution #{contribution.pk} as disputed',
            reason=reason,
        )
        messages.warning(request, 'Contribution marked as disputed.')
    elif action == 'revoke':
        contribution.status = UserContribution.STATUS_REVOKED
        contribution.is_verified = False
        contribution.save(update_fields=['status', 'is_verified'])
        AchievementAuditLog.objects.create(
            admin_user=request.user,
            target_user=contribution.helper,
            action=f'Revoked contribution #{contribution.pk}',
            reason=reason,
        )
        messages.warning(request, 'Contribution revoked.')

    return redirect('appreciation:admin_dashboard')


@staff_required
@require_POST
def admin_revoke_achievement_view(request, pk):
    ua = get_object_or_404(UserAchievement, pk=pk)
    reason = request.POST.get('reason', '').strip() or 'Revoked by administrator.'
    if not ua.is_revoked:
        ua.is_revoked = True
        ua.revoked_reason = reason
        ua.save(update_fields=['is_revoked', 'revoked_reason'])
        AppreciationCertificate.objects.filter(user_achievement=ua, is_active=True).update(
            is_active=False
        )
        AchievementAuditLog.objects.create(
            admin_user=request.user,
            target_user=ua.user,
            action=f'Revoked achievement "{ua.level.title}"',
            reason=reason,
        )
        messages.warning(request, f'Achievement "{ua.level.title}" revoked for {ua.user.username}.')
    return redirect('appreciation:admin_dashboard')


@staff_required
@require_POST
def admin_replace_certificate_view(request, pk):
    cert = get_object_or_404(AppreciationCertificate, pk=pk)
    if cert.user_achievement.is_revoked:
        messages.error(request, 'Cannot issue replacement for a revoked achievement.')
        return redirect('appreciation:admin_dashboard')

    summary = get_user_impact_summary(cert.user)
    new_cert = _issue_certificate_for_achievement(
        cert.user_achievement,
        summary['total_contributions'],
        summary['free_contributions'],
        summary['paid_contributions'],
        is_replacement=True,
    )
    AchievementAuditLog.objects.create(
        admin_user=request.user,
        target_user=cert.user,
        action=f'Authorized replacement certificate {new_cert.certificate_id}',
        reason=f'Replaced certificate {cert.certificate_id}.',
    )
    messages.success(request, f'Replacement certificate {new_cert.certificate_id} issued.')
    return redirect('appreciation:admin_dashboard')


@staff_required
@require_POST
def admin_moderate_story_view(request, pk):
    story = get_object_or_404(ImpactStory, pk=pk)
    action = request.POST.get('action', '').strip()
    if action == 'approve':
        story.is_approved = True
        story.save(update_fields=['is_approved'])
        messages.success(request, 'Impact story approved.')
    elif action == 'unapprove':
        story.is_approved = False
        story.is_featured = False
        story.save(update_fields=['is_approved', 'is_featured'])
        messages.info(request, 'Impact story hidden.')
    elif action == 'feature':
        story.is_approved = True
        story.is_featured = not story.is_featured
        story.save(update_fields=['is_approved', 'is_featured'])
        messages.success(request, 'Impact story featured status toggled.')
    return redirect('appreciation:admin_dashboard')


@staff_required
@require_POST
def admin_monthly_recognition_view(request):
    form = MonthlyRecognitionForm(request.POST)
    if form.is_valid():
        rec = form.save(commit=False)
        verified_count = UserContribution.objects.filter(
            helper=rec.user,
            is_verified=True,
            status=UserContribution.STATUS_VERIFIED,
        ).count()
        rec.verified_contributions_count = verified_count
        rec.save()
        AchievementAuditLog.objects.create(
            admin_user=request.user,
            target_user=rec.user,
            action=f'Published monthly recognition ({rec.get_recognition_type_display()})',
            reason=rec.title,
        )
        messages.success(request, 'Monthly recognition added!')
    else:
        messages.error(request, 'Please check the monthly recognition form fields.')
    return redirect('appreciation:admin_dashboard')
