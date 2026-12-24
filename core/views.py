from functools import wraps
import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, ProtectedError, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import Profile
from appreciation.services import get_user_impact_summary, pop_pending_celebration
from notifications.models import AdminNotification
from offers.models import HelpConnection, HelpOffer
from requests.forms import HelpCategoryForm
from requests.models import HelpCategory, HelpRequest
from reviews.models import Review

from .forms import ContactForm, ReportForm
from .models import AdminActivityLog, ContactMessage, Report


def _record_admin_activity(actor, action, target_type='', target_id=None, details=''):
    AdminActivityLog.objects.create(
        actor=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
        environment=getattr(settings, 'ENVIRONMENT', 'local'),
    )


def staff_required(view_func):
    """Require an authenticated staff/admin user, returning 403 otherwise."""

    @wraps(view_func)
    @login_required
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied('Administrator privileges are required.')
        return view_func(request, *args, **kwargs)

    return _wrapped_view


def home_view(request):
    categories = HelpCategory.objects.annotate(
        open_count=Count(
            'requests',
            filter=Q(
                requests__is_active=True,
                requests__status__in=[
                    HelpRequest.STATUS_OPEN,
                    HelpRequest.STATUS_OFFERS_RECEIVED,
                ],
            ),
        )
    ).order_by('name')

    recent_requests = (
        HelpRequest.objects.filter(
            is_active=True,
            seeker__is_active=True,
            status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_OFFERS_RECEIVED],
        )
        .select_related('category', 'seeker', 'seeker__profile')
        .annotate(offer_count=Count('offers'))
        .order_by('-created_at')[:6]
    )

    from appreciation.models import UserContribution

    skills_shared = (
        Profile.objects.filter(user__is_active=True)
        .exclude(skills='')
        .count()
    )
    verified_qs = UserContribution.objects.filter(
        is_verified=True, status=UserContribution.STATUS_VERIFIED
    )
    stats = {
        'total_users': User.objects.filter(is_active=True).count(),
        'open_requests': HelpRequest.objects.filter(
            is_active=True,
            status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_OFFERS_RECEIVED],
        ).count(),
        'completed_helps': HelpRequest.objects.filter(
            status=HelpRequest.STATUS_COMPLETED
        ).count(),
        'countries_count': (
            Profile.objects.filter(user__is_active=True)
            .exclude(country='')
            .values('country')
            .distinct()
            .count()
        ),
        'skills_shared': skills_shared,
        'verified_total': verified_qs.count(),
        'verified_free': verified_qs.filter(service_type='free').count(),
        'verified_paid': verified_qs.filter(service_type='paid').count(),
    }

    recent_reviews = (
        Review.objects.filter(rating__gte=4)
        .select_related('reviewer', 'reviewer__profile', 'reviewee', 'reviewee__profile')
        .order_by('-created_at')[:3]
    )

    return render(
        request,
        'core/home.html',
        {
            'categories': categories,
            'recent_requests': recent_requests,
            'stats': stats,
            'recent_reviews': recent_reviews,
        },
    )


def about_view(request):
    return render(request, 'core/about.html')


def how_it_works_view(request):
    return render(request, 'core/how_it_works.html')


def privacy_policy_view(request):
    return render(request, 'core/privacy_policy.html')


def terms_view(request):
    return render(request, 'core/terms.html')


def community_guidelines_view(request):
    return render(request, 'core/community_guidelines.html')


def help_centre_view(request):
    return render(request, 'core/help_centre.html')


def contact_view(request):
    from core.email_service import send_contact_support_email

    if request.method == 'POST':
        form = ContactForm(request.POST)
        if form.is_valid():
            contact_msg = form.save()
            send_contact_support_email(contact_msg)
            messages.success(
                request,
                'Thank you for contacting THUNAIVAN! Your message has been sent to our support team.',
            )
            return redirect('core:contact')
    else:
        initial = {}
        if request.user.is_authenticated:
            initial = {
                'name': request.user.profile.display_name,
                'email': request.user.email,
            }
        form = ContactForm(initial=initial)

    return render(request, 'core/contact.html', {'form': form})


@login_required
def dashboard_view(request):
    my_requests = (
        HelpRequest.objects.filter(seeker=request.user)
        .select_related('category')
        .annotate(offer_count=Count('offers'))
        .order_by('-created_at')[:5]
    )

    my_offers = (
        HelpOffer.objects.filter(helper=request.user)
        .select_related('help_request', 'help_request__category')
        .order_by('-created_at')[:5]
    )

    active_connections = (
        HelpConnection.objects.filter(
            Q(seeker=request.user) | Q(helper=request.user)
        )
        .select_related(
            'help_request', 'seeker', 'seeker__profile', 'helper', 'helper__profile'
        )
        .order_by('-created_at')[:5]
    )

    recent_notifications = request.user.notifications.order_by('-created_at')[:5]

    completed_connections = HelpConnection.objects.filter(
        Q(seeker=request.user) | Q(helper=request.user),
        help_request__status=HelpRequest.STATUS_COMPLETED,
    )
    reviewed_ids = set(
        Review.objects.filter(reviewer=request.user).values_list(
            'connection_id', flat=True
        )
    )
    pending_reviews_count = completed_connections.exclude(pk__in=reviewed_ids).count()

    summary = {
        'requests_count': HelpRequest.objects.filter(seeker=request.user).count(),
        'offers_count': HelpOffer.objects.filter(helper=request.user).count(),
        'connections_count': HelpConnection.objects.filter(
            Q(seeker=request.user) | Q(helper=request.user)
        ).count(),
        'pending_reviews_count': pending_reviews_count,
    }

    impact_summary = get_user_impact_summary(request.user)
    pending_celebration = pop_pending_celebration(request.user)

    hour = timezone.localtime(timezone.now()).hour
    if hour < 12:
        greeting = 'Good morning'
    elif hour < 17:
        greeting = 'Good afternoon'
    else:
        greeting = 'Good evening'

    offers_received_count = HelpOffer.objects.filter(
        help_request__seeker=request.user
    ).count()

    # Recommended open requests matching user's skills/interests
    recommended_qs = (
        HelpRequest.objects.filter(
            is_active=True,
            seeker__is_active=True,
            is_nearby_request=False,
            status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_OFFERS_RECEIVED],
        )
        .exclude(seeker=request.user)
        .select_related('category', 'seeker', 'seeker__profile')
        .annotate(offer_count=Count('offers'))
    )
    skill_tokens = [
        t.strip()
        for t in (request.user.profile.skills + ',' + request.user.profile.interests).split(',')
        if len(t.strip()) >= 2
    ][:6]
    if skill_tokens:
        q_obj = Q()
        for tok in skill_tokens:
            q_obj |= (
                Q(title__icontains=tok)
                | Q(description__icontains=tok)
                | Q(category__name__icontains=tok)
            )
        recommended_requests = list(recommended_qs.filter(q_obj).order_by('-created_at')[:4])
    else:
        recommended_requests = list(recommended_qs.order_by('-created_at')[:4])

    summary['offers_received_count'] = offers_received_count
    summary['help_given_count'] = impact_summary['total_contributions']
    summary['completed_interactions'] = completed_connections.count()
    summary['appreciation_points'] = impact_summary['total_contributions']

    from requests.models import NearbyHelperAlert

    active_live_requests = list(
        HelpRequest.objects.filter(
            seeker=request.user,
            is_nearby_request=True,
            is_active=True,
            status__in=[
                HelpRequest.STATUS_OPEN,
                HelpRequest.STATUS_HELPERS_NOTIFIED,
                HelpRequest.STATUS_HELPER_ACCEPTED,
                HelpRequest.STATUS_IN_PROGRESS,
            ],
        )
        .select_related('category', 'accepted_helper', 'accepted_helper__profile')
        .order_by('-created_at')[:3]
    )
    active_live_tasks = list(
        HelpRequest.objects.filter(
            accepted_helper=request.user,
            is_nearby_request=True,
            is_active=True,
            status__in=[HelpRequest.STATUS_HELPER_ACCEPTED, HelpRequest.STATUS_IN_PROGRESS],
        )
        .select_related('category', 'seeker', 'seeker__profile')
        .order_by('-updated_at')[:3]
    )
    incoming_live_alerts_count = NearbyHelperAlert.objects.filter(
        helper=request.user,
        status__in=[NearbyHelperAlert.STATUS_NOTIFIED, NearbyHelperAlert.STATUS_RESPONDED],
        help_request__is_active=True,
        help_request__status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_HELPERS_NOTIFIED],
    ).count()

    return render(
        request,
        'core/dashboard.html',
        {
            'greeting': greeting,
            'my_requests': my_requests,
            'my_offers': my_offers,
            'active_connections': active_connections,
            'recent_notifications': recent_notifications,
            'recommended_requests': recommended_requests,
            'summary': summary,
            'impact_summary': impact_summary,
            'pending_celebration': pending_celebration,
            'active_live_requests': active_live_requests,
            'active_live_tasks': active_live_tasks,
            'incoming_live_alerts_count': incoming_live_alerts_count,
        },
    )


@login_required
def report_content_view(request):
    request_id = request.GET.get('request_id') or request.POST.get('request_id')
    user_id = request.GET.get('user_id') or request.POST.get('user_id')

    reported_request = None
    reported_user = None
    report_type = None

    if request_id:
        reported_request = get_object_or_404(HelpRequest, pk=request_id)
        report_type = Report.TYPE_REQUEST
        if reported_request.seeker == request.user:
            messages.warning(request, 'You cannot report your own help request.')
            return redirect('requests:detail', pk=reported_request.pk)
    elif user_id:
        reported_user = get_object_or_404(User, pk=user_id)
        report_type = Report.TYPE_USER
        if reported_user == request.user:
            messages.warning(request, 'You cannot report your own account.')
            return redirect('accounts:profile')
    else:
        messages.error(request, 'Please select a request or user to report.')
        return redirect('core:home')

    if request.method == 'POST':
        form = ReportForm(request.POST)
        if form.is_valid():
            report = form.save(commit=False)
            report.reporter = request.user
            report.report_type = report_type
            report.reported_request = reported_request
            report.reported_user = reported_user
            report.save()
            messages.success(
                request,
                'Thank you for helping keep THUNAIVAN safe. Administrators will review your report.',
            )
            if reported_request:
                return redirect('requests:detail', pk=reported_request.pk)
            return redirect('accounts:public_profile', username=reported_user.username)
    else:
        form = ReportForm()

    return render(
        request,
        'core/report_form.html',
        {
            'form': form,
            'reported_request': reported_request,
            'reported_user': reported_user,
        },
    )


@staff_required
def admin_dashboard_view(request):
    from appreciation.models import UserContribution
    from safety.models import AccountBan, UserAppeal, UserReport, UserRestriction
    from safety.services import expire_user_restrictions

    expire_user_restrictions()
    today = timezone.localdate()
    banned_ids = set(
        AccountBan.objects.filter(status=AccountBan.STATUS_ACTIVE).values_list(
            'user_id', flat=True
        )
    )
    suspended_count = (
        User.objects.filter(is_active=False).exclude(pk__in=banned_ids).count()
    )

    stats = {
        'total_users': User.objects.count(),
        'new_registrations': User.objects.filter(date_joined__date=today).count(),
        'active_users': User.objects.filter(is_active=True).count(),
        'suspended_users': suspended_count,
        'banned_users': len(banned_ids),
        'total_requests': HelpRequest.objects.count(),
        'open_requests': HelpRequest.objects.filter(
            is_active=True,
            status__in=[
                HelpRequest.STATUS_OPEN,
                HelpRequest.STATUS_HELPERS_NOTIFIED,
                HelpRequest.STATUS_OFFERS_RECEIVED,
            ],
        ).count(),
        'pending_requests': HelpRequest.objects.filter(
            is_active=True,
            status__in=[
                HelpRequest.STATUS_OPEN,
                HelpRequest.STATUS_HELPERS_NOTIFIED,
                HelpRequest.STATUS_OFFERS_RECEIVED,
                HelpRequest.STATUS_HELPER_SELECTED,
                HelpRequest.STATUS_HELPER_ACCEPTED,
                HelpRequest.STATUS_IN_PROGRESS,
            ],
        ).count(),
        'total_offers': HelpOffer.objects.count(),
        'total_connections': HelpConnection.objects.count(),
        'completed_requests': HelpRequest.objects.filter(
            status=HelpRequest.STATUS_COMPLETED
        ).count(),
        'open_reports': Report.objects.filter(status=Report.STATUS_OPEN).count(),
        'safety_total_reports': UserReport.objects.count(),
        'safety_pending_investigations': UserReport.objects.filter(
            status__in=[
                UserReport.STATUS_SUBMITTED,
                UserReport.STATUS_UNDER_REVIEW,
                UserReport.STATUS_AWAITING_INFO,
                UserReport.STATUS_ESCALATED,
            ]
        ).count(),
        'appeals_pending': UserAppeal.objects.filter(
            status__in=[
                UserAppeal.STATUS_SUBMITTED,
                UserAppeal.STATUS_UNDER_REVIEW,
                UserAppeal.STATUS_ADDITIONAL_INFO,
            ]
        ).count(),
        'unread_contacts': ContactMessage.objects.filter(is_resolved=False).count(),
        'categories_count': HelpCategory.objects.count(),
        'nearby_requests_count': HelpRequest.objects.filter(is_nearby_request=True).count(),
        'nearby_active_count': HelpRequest.objects.filter(
            is_nearby_request=True,
            is_active=True,
            status__in=[
                HelpRequest.STATUS_OPEN,
                HelpRequest.STATUS_HELPERS_NOTIFIED,
                HelpRequest.STATUS_HELPER_ACCEPTED,
                HelpRequest.STATUS_IN_PROGRESS,
            ],
        ).count(),
        'impact_verified_total': UserContribution.objects.filter(is_verified=True).count(),
        'impact_free_total': UserContribution.objects.filter(
            is_verified=True, service_type='free'
        ).count(),
        'impact_paid_total': UserContribution.objects.filter(
            is_verified=True, service_type='paid'
        ).count(),
    }

    chart_data = {
        'requests_open': stats['open_requests'],
        'requests_in_progress': HelpRequest.objects.filter(
            status__in=[
                HelpRequest.STATUS_HELPER_SELECTED,
                HelpRequest.STATUS_HELPER_ACCEPTED,
                HelpRequest.STATUS_IN_PROGRESS,
            ]
        ).count(),
        'requests_completed': stats['completed_requests'],
        'requests_other': HelpRequest.objects.filter(
            status__in=[HelpRequest.STATUS_CANCELLED, HelpRequest.STATUS_EXPIRED]
        ).count(),
        'free_contributions': UserContribution.objects.filter(
            is_verified=True, service_type='free'
        ).count(),
        'paid_contributions': UserContribution.objects.filter(
            is_verified=True, service_type='paid'
        ).count(),
    }

    recent_requests = HelpRequest.objects.select_related(
        'category', 'seeker'
    ).order_by('-created_at')[:6]
    recent_reports = UserReport.objects.select_related(
        'reporter', 'reported_user'
    ).order_by('-created_at')[:6]
    recent_users = User.objects.select_related('profile').order_by('-date_joined')[:6]

    return render(
        request,
        'core/admin_dashboard.html',
        {
            'stats': stats,
            'chart_data': chart_data,
            'recent_requests': recent_requests,
            'recent_reports': recent_reports,
            'recent_users': recent_users,
        },
    )


@staff_required
def admin_users_view(request):
    q = request.GET.get('q', '').strip()
    filter_by = request.GET.get('filter', '').strip()
    sort_by = request.GET.get('sort', 'newest').strip()

    now = timezone.localtime(timezone.now())
    today = now.date()
    from safety.models import AccountBan, UserRestriction
    from safety.services import expire_user_restrictions

    expire_user_restrictions()
    banned_user_ids = set(
        AccountBan.objects.filter(status=AccountBan.STATUS_ACTIVE).values_list(
            'user_id', flat=True
        )
    )
    suspended_user_ids = set(
        UserRestriction.objects.filter(
            restriction_type=UserRestriction.TYPE_FULL_SUSPENSION, is_active=True
        ).values_list('user_id', flat=True)
    )
    user_stats = {
        'total_users': User.objects.count(),
        'today_registrations': User.objects.filter(date_joined__date=today).count(),
        'month_registrations': User.objects.filter(
            date_joined__year=now.year, date_joined__month=now.month
        ).count(),
        'mobile_verified_users': Profile.objects.filter(
            Q(email_verified=True) | Q(mobile_verified=True)
        ).count(),
        'active_users': User.objects.filter(is_active=True).count(),
        'suspended_users': User.objects.filter(is_active=False)
        .exclude(pk__in=banned_user_ids)
        .count()
        + len(suspended_user_ids - banned_user_ids - set(User.objects.filter(is_active=False).values_list('id', flat=True))),
        'banned_users': len(banned_user_ids),
        'blocked_users': User.objects.filter(is_active=False).count(),
    }

    users_qs = User.objects.select_related('profile')
    if q:
        users_qs = users_qs.filter(
            Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(profile__mobile_number__icontains=q)
            | Q(profile__country__icontains=q)
        )

    if filter_by == 'active':
        users_qs = users_qs.filter(is_active=True)
    elif filter_by == 'blocked':
        users_qs = users_qs.filter(is_active=False)
    elif filter_by == 'verified':
        users_qs = users_qs.filter(profile__mobile_verified=True)
    elif filter_by == 'unverified':
        users_qs = users_qs.filter(profile__mobile_verified=False)

    sort_map = {
        'newest': '-date_joined',
        'oldest': 'date_joined',
        'name': 'first_name',
        'country': 'profile__country',
    }
    users_qs = users_qs.order_by(sort_map.get(sort_by, '-date_joined'))

    paginator = Paginator(users_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'core/admin_users.html',
        {
            'page_obj': page_obj,
            'q': q,
            'filter_by': filter_by,
            'sort_by': sort_by,
            'user_stats': user_stats,
        },
    )


@staff_required
def admin_user_detail_view(request, user_id):
    target_user = get_object_or_404(
        User.objects.select_related('profile'), pk=user_id
    )
    return render(
        request,
        'core/admin_user_detail.html',
        {'target_user': target_user},
    )


@staff_required
@require_POST
def admin_toggle_user_active_view(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    if target_user == request.user:
        messages.error(request, 'You cannot block your own admin account.')
        return redirect('core:admin_users')
    if target_user.is_superuser and not request.user.is_superuser:
        messages.error(request, 'Only a superuser can modify a superuser account.')
        return redirect('core:admin_users')

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=['is_active'])
    state = 'activated' if target_user.is_active else 'blocked'
    _record_admin_activity(
        request.user,
        action=f'user_{state}',
        target_type='User',
        target_id=target_user.pk,
        details=f'{target_user.username} ({state})',
    )
    messages.success(request, f'User {target_user.username} has been {state}.')
    next_url = request.POST.get('next', '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('core:admin_users')


@staff_required
def admin_notifications_view(request):
    filter_mode = request.GET.get('filter', 'all').strip()
    qs = AdminNotification.objects.select_related(
        'related_user', 'related_user__profile'
    ).order_by('-created_at')
    if filter_mode == 'unread':
        qs = qs.filter(is_read=False)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'core/admin_notifications.html',
        {'page_obj': page_obj, 'filter_mode': filter_mode},
    )


@staff_required
def admin_notification_read_view(request, pk):
    notif = get_object_or_404(AdminNotification, pk=pk)
    if not notif.is_read:
        notif.is_read = True
        notif.save(update_fields=['is_read'])

    go_to = request.GET.get('next', '')
    if go_to == 'user' and notif.related_user:
        return redirect('core:admin_user_detail', user_id=notif.related_user.pk)
    if go_to == 'profile' and notif.related_user:
        return redirect('accounts:public_profile', username=notif.related_user.username)
    return redirect('core:admin_notifications')


@staff_required
@require_POST
def admin_notifications_mark_all_read_view(request):
    updated = AdminNotification.objects.filter(is_read=False).update(is_read=True)
    if updated:
        messages.success(request, f'Marked {updated} admin notification(s) as read.')
    else:
        messages.info(request, 'All admin notifications are already read.')
    next_url = request.POST.get('next', '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('core:admin_notifications')


@staff_required
def admin_requests_view(request):
    q = request.GET.get('q', '').strip()
    status = request.GET.get('status', '').strip()
    qs = HelpRequest.objects.select_related('category', 'seeker').order_by('-created_at')
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(seeker__username__icontains=q))
    if status:
        qs = qs.filter(status=status)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'core/admin_requests.html',
        {
            'page_obj': page_obj,
            'q': q,
            'status': status,
            'status_choices': HelpRequest.STATUS_CHOICES,
        },
    )


@staff_required
@require_POST
def admin_toggle_request_active_view(request, pk):
    help_request = get_object_or_404(HelpRequest, pk=pk)
    help_request.is_active = not help_request.is_active
    help_request.save(update_fields=['is_active', 'updated_at'])
    state = 'restored' if help_request.is_active else 'removed from public view'
    _record_admin_activity(
        request.user,
        action='request_visibility_toggled',
        target_type='HelpRequest',
        target_id=help_request.pk,
        details=f'Request "{help_request.title}" {state}',
    )
    messages.success(request, f'Help request "{help_request.title}" {state}.')
    return redirect('core:admin_requests')


@staff_required
def admin_categories_view(request):
    edit_id = request.GET.get('edit')
    edit_category = None
    if edit_id:
        edit_category = get_object_or_404(HelpCategory, pk=edit_id)

    if request.method == 'POST':
        cat_id = request.POST.get('category_id')
        instance = get_object_or_404(HelpCategory, pk=cat_id) if cat_id else None
        form = HelpCategoryForm(request.POST, instance=instance)
        if form.is_valid():
            saved = form.save()
            action = 'updated' if instance else 'added'
            _record_admin_activity(
                request.user,
                action=f'category_{action}',
                target_type='HelpCategory',
                target_id=saved.pk,
                details=saved.name,
            )
            messages.success(request, f'Category "{saved.name}" {action}.')
            return redirect('core:admin_categories')
    else:
        form = HelpCategoryForm(instance=edit_category)

    categories = HelpCategory.objects.annotate(
        request_count=Count('requests')
    ).order_by('name')

    return render(
        request,
        'core/admin_categories.html',
        {
            'categories': categories,
            'form': form,
            'edit_category': edit_category,
        },
    )


@staff_required
@require_POST
def admin_delete_category_view(request, pk):
    category = get_object_or_404(HelpCategory, pk=pk)
    try:
        name = category.name
        category.delete()
        messages.success(request, f'Category "{name}" deleted.')
    except ProtectedError:
        messages.error(
            request,
            f'Cannot delete "{category.name}" because help requests are assigned to it.',
        )
    return redirect('core:admin_categories')


@staff_required
def admin_reports_view(request):
    status_filter = request.GET.get('status', '').strip()
    qs = Report.objects.select_related(
        'reporter', 'reported_request', 'reported_user'
    ).order_by('-created_at')
    if status_filter:
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'core/admin_reports.html',
        {
            'page_obj': page_obj,
            'status_filter': status_filter,
            'status_choices': Report.STATUS_CHOICES,
        },
    )


@staff_required
@require_POST
def admin_update_report_view(request, pk):
    report = get_object_or_404(Report, pk=pk)
    action = request.POST.get('action', '').strip()
    notes = request.POST.get('admin_notes', '').strip()

    if notes:
        report.admin_notes = notes

    if action == 'resolve':
        report.status = Report.STATUS_RESOLVED
    elif action == 'dismiss':
        report.status = Report.STATUS_DISMISSED
    elif action == 'hide_request' and report.reported_request:
        report.reported_request.is_active = False
        report.reported_request.save(update_fields=['is_active', 'updated_at'])
        report.status = Report.STATUS_RESOLVED
    elif action == 'suspend_user':
        target = report.reported_user or (
            report.reported_request.seeker if report.reported_request else None
        )
        if target and target != request.user and not target.is_superuser:
            target.is_active = False
            target.save(update_fields=['is_active'])
            report.status = Report.STATUS_RESOLVED
        else:
            messages.error(request, 'Cannot suspend this user account.')
            return redirect('core:admin_reports')
    else:
        report.status = Report.STATUS_REVIEWED

    report.save()
    messages.success(request, f'Report #{report.pk} updated.')
    return redirect('core:admin_reports')


@staff_required
def admin_contacts_view(request):
    contacts = ContactMessage.objects.order_by('-created_at')
    paginator = Paginator(contacts, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'core/admin_contacts.html', {'page_obj': page_obj})


@staff_required
@require_POST
def admin_toggle_contact_resolved_view(request, pk):
    msg = get_object_or_404(ContactMessage, pk=pk)
    msg.is_resolved = not msg.is_resolved
    msg.save(update_fields=['is_resolved'])
    messages.success(request, 'Contact message status updated.')
    return redirect('core:admin_contacts')


@staff_required
def admin_nearby_requests_view(request):
    from requests.forms import NearbyHelpConfigForm
    from requests.models import NearbyHelpConfig

    config = NearbyHelpConfig.get_config()
    if request.method == 'POST':
        form = NearbyHelpConfigForm(request.POST, instance=config)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                f'Nearby Help waiting period updated to {config.expansion_wait_minutes} minute(s). Maximum radius remains strictly capped at 10 KM.',
            )
            return redirect('core:admin_nearby_requests')
    else:
        form = NearbyHelpConfigForm(instance=config)

    status_filter = request.GET.get('status', '').strip()
    qs = (
        HelpRequest.objects.filter(is_nearby_request=True)
        .select_related('category', 'seeker', 'seeker__profile', 'accepted_helper', 'accepted_helper__profile')
        .order_by('-created_at')
    )
    if status_filter:
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'core/admin_nearby_requests.html',
        {
            'page_obj': page_obj,
            'config': config,
            'config_form': form,
            'status_filter': status_filter,
            'status_choices': HelpRequest.STATUS_CHOICES,
        },
    )


@staff_required
def admin_offers_view(request):
    q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()
    qs = HelpOffer.objects.select_related(
        'help_request',
        'help_request__category',
        'help_request__seeker',
        'helper',
        'helper__profile',
    ).order_by('-created_at')
    if q:
        qs = qs.filter(
            Q(help_request__title__icontains=q)
            | Q(helper__username__icontains=q)
            | Q(message__icontains=q)
        )
    if status_filter:
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'core/admin_offers.html',
        {
            'page_obj': page_obj,
            'q': q,
            'status_filter': status_filter,
            'status_choices': HelpOffer.STATUS_CHOICES,
        },
    )


@staff_required
def admin_activity_logs_view(request):
    q = request.GET.get('q', '').strip()
    qs = AdminActivityLog.objects.select_related('actor').order_by('-created_at')
    if q:
        qs = qs.filter(
            Q(action__icontains=q)
            | Q(details__icontains=q)
            | Q(actor__username__icontains=q)
        )
    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'core/admin_activity_logs.html',
        {'page_obj': page_obj, 'q': q},
    )


@staff_required
def admin_system_settings_view(request):
    from core.email_service import EmailDeliveryException, send_otp_verification_email
    from requests.forms import NearbyHelpConfigForm
    from requests.models import NearbyHelpConfig

    config = NearbyHelpConfig.get_config()
    if request.method == 'POST' and request.POST.get('action') == 'test_email':
        target_email = (request.POST.get('test_email_to') or request.user.email or '').strip()
        if not target_email:
            messages.error(request, 'Please enter a valid recipient email address for the test.')
        else:
            try:
                send_otp_verification_email(target_email, '123456')
                messages.success(
                    request,
                    f'Test verification email succeeded via mode "{getattr(settings, "EMAIL_ACTIVE_MODE", "console")}" to {target_email}.',
                )
            except EmailDeliveryException as exc:
                messages.error(request, f'Test email failed: {exc}')
        return redirect('core:admin_settings')

    if request.method == 'POST':
        form = NearbyHelpConfigForm(request.POST, instance=config)
        if form.is_valid():
            saved = form.save()
            _record_admin_activity(
                request.user,
                action='nearby_config_updated',
                target_type='NearbyHelpConfig',
                target_id=saved.pk,
                details=f'Wait {saved.expansion_wait_minutes} min, max {saved.max_radius_km} KM',
            )
            messages.success(request, 'System & Nearby Help settings updated.')
            return redirect('core:admin_settings')
    else:
        form = NearbyHelpConfigForm(instance=config)

    db_cfg = settings.DATABASES.get('default', {})
    db_engine = db_cfg.get('ENGINE', '').split('.')[-1]
    db_name = str(db_cfg.get('NAME', ''))
    if 'sqlite' not in db_engine and db_cfg.get('HOST'):
        db_location = f"{db_cfg.get('HOST')} (database configured)"
    elif 'sqlite' in db_engine:
        db_location = 'Local SQLite (db.sqlite3)'
    else:
        db_location = db_name or 'Configured'

    brevo_api_key = (getattr(settings, 'BREVO_API_KEY', '') or '').strip().strip('"').strip("'")
    if not brevo_api_key:
        brevo_key_status = 'Not set'
    elif brevo_api_key.startswith('xsmtpsib-'):
        brevo_key_status = 'Wrong key type (xsmtpsib- SMTP key; needs xkeysib- API key)'
    elif brevo_api_key.startswith('xkeysib-'):
        brevo_key_status = 'Configured (xkeysib-... REST API key)'
    else:
        brevo_key_status = 'Configured (custom prefix)'

    return render(
        request,
        'core/admin_system_settings.html',
        {
            'config_form': form,
            'nearby_config': config,
            'env_info': {
                'environment': settings.ENVIRONMENT,
                'debug': settings.DEBUG,
                'db_engine': db_engine,
                'db_location': db_location,
                'email_mode': getattr(settings, 'EMAIL_ACTIVE_MODE', 'console'),
                'email_provider': getattr(settings, 'EMAIL_PROVIDER', 'console'),
                'default_from_email': getattr(settings, 'DEFAULT_FROM_EMAIL', ''),
                'brevo_key_status': brevo_key_status,
                'uat_gate_enabled': getattr(settings, 'UAT_ACCESS_GATE_ENABLED', False),
                'production_domain': getattr(settings, 'PRODUCTION_DOMAIN', ''),
                'uat_domain': getattr(settings, 'UAT_DOMAIN', ''),
            },
        },
    )


def uat_gate_view(request):
    """Restrict staging UAT access to authorized testers when UAT_ACCESS_GATE_ENABLED=True."""
    if not getattr(settings, 'UAT_ACCESS_GATE_ENABLED', False):
        return redirect('core:home')

    if request.session.get('uat_authorized') or (
        request.user.is_authenticated and request.user.is_staff
    ):
        return redirect('core:home')

    error = ''
    if request.method == 'POST':
        entered = (request.POST.get('access_code') or '').strip()
        expected = getattr(settings, 'UAT_ACCESS_CODE', '')
        if expected and secrets.compare_digest(entered, expected):
            request.session['uat_authorized'] = True
            messages.success(request, 'UAT Staging access unlocked.')
            next_url = request.GET.get('next', '/')
            if next_url.startswith('/'):
                return redirect(next_url)
            return redirect('core:home')
        error = 'Invalid UAT tester access code.'

    return render(request, 'core/uat_gate.html', {'error': error})


@require_POST
def set_language_view(request):
    """Switch active UI language between English ('en') and Tamil ('ta')."""
    lang = (request.POST.get('lang') or 'en').strip().lower()
    request.session['th_lang'] = 'ta' if lang == 'ta' else 'en'
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or '/'
    if not str(next_url).startswith('/'):
        next_url = '/'
    return redirect(next_url)


def service_worker_view(request):
    """Serve PWA service worker from root scope /sw.js."""
    sw_path = settings.BASE_DIR / 'static' / 'sw.js'
    content = sw_path.read_text(encoding='utf-8') if sw_path.exists() else ''
    response = HttpResponse(content, content_type='application/javascript; charset=utf-8')
    response['Service-Worker-Allowed'] = '/'
    response['Cache-Control'] = 'no-cache, max-age=0'
    return response
