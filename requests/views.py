from datetime import timedelta
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from appreciation.services import verify_and_record_contribution
from notifications.utils import create_notification
from offers.forms import HelpOfferForm
from offers.models import HelpOffer
from safety.models import UserRestriction
from safety.services import has_active_restriction, is_users_blocked

from .forms import HelpRequestForm
from .models import HelpCategory, HelpRequest, NearbyHelpConfig, NearbyHelperAlert
from .nearby_utils import expire_stale_nearby_requests


def _filter_requests(request, queryset):
    q = request.GET.get('q', '').strip()
    category_slug = request.GET.get('category', '').strip()
    country = request.GET.get('country', '').strip()
    status = request.GET.get('status', '').strip()
    service_type = request.GET.get('service_type', '').strip()
    date_range = request.GET.get('date_range', '').strip()
    sort_by = request.GET.get('sort', 'newest').strip()
    view_mode = request.GET.get('view', 'grid').strip()
    if view_mode not in ('grid', 'list'):
        view_mode = 'grid'

    if q:
        queryset = queryset.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(location__icontains=q)
        )
    if category_slug:
        queryset = queryset.filter(category__slug=category_slug)
    if country:
        queryset = queryset.filter(
            Q(country__icontains=country) | Q(location__icontains=country)
        )
    if status:
        queryset = queryset.filter(status=status)
    if service_type:
        queryset = queryset.filter(service_type=service_type)
    if date_range == 'today':
        queryset = queryset.filter(created_at__date=timezone.localdate())
    elif date_range == 'week':
        queryset = queryset.filter(created_at__gte=timezone.now() - timedelta(days=7))
    elif date_range == 'month':
        queryset = queryset.filter(created_at__gte=timezone.now() - timedelta(days=30))

    sort_map = {
        'newest': '-created_at',
        'oldest': 'created_at',
        'most_offers': '-offer_count',
    }
    queryset = queryset.order_by(sort_map.get(sort_by, '-created_at'))

    return queryset, {
        'q': q,
        'category_slug': category_slug,
        'country': country,
        'status': status,
        'service_type': service_type,
        'date_range': date_range,
        'sort_by': sort_by,
        'view_mode': view_mode,
    }


def live_help_view(request):
    """Primary Live Help hub for real-time nearby coordination, helper status, and live arrival tracking."""
    from accounts.models import Profile
    from .models import NearbyHelperAlert

    expire_stale_nearby_requests()
    live_online_count = Profile.objects.filter(
        user__is_active=True,
        is_available_for_nearby_help=True,
        nearby_status=Profile.NEARBY_STATUS_ONLINE,
    ).count()
    active_nearby_qs = HelpRequest.objects.filter(
        is_active=True,
        is_nearby_request=True,
        status__in=[
            HelpRequest.STATUS_OPEN,
            HelpRequest.STATUS_HELPERS_NOTIFIED,
            HelpRequest.STATUS_HELPER_ACCEPTED,
            HelpRequest.STATUS_IN_PROGRESS,
        ],
    )
    active_nearby_count = active_nearby_qs.count()
    in_transit_count = active_nearby_qs.filter(
        accepted_helper__isnull=False,
        status__in=[HelpRequest.STATUS_HELPER_ACCEPTED, HelpRequest.STATUS_IN_PROGRESS],
    ).count()

    my_live_requests = []
    my_live_tasks = []
    my_pending_alerts = []
    if request.user.is_authenticated:
        my_live_requests = list(
            active_nearby_qs.filter(seeker=request.user)
            .select_related('category', 'accepted_helper', 'accepted_helper__profile')
            .order_by('-created_at')[:5]
        )
        my_live_tasks = list(
            active_nearby_qs.filter(accepted_helper=request.user)
            .select_related('category', 'seeker', 'seeker__profile')
            .order_by('-updated_at')[:5]
        )
        my_pending_alerts = list(
            NearbyHelperAlert.objects.filter(
                helper=request.user,
                status__in=[NearbyHelperAlert.STATUS_NOTIFIED, NearbyHelperAlert.STATUS_RESPONDED],
                help_request__is_active=True,
                help_request__status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_HELPERS_NOTIFIED],
            )
            .select_related('help_request', 'help_request__category')
            .order_by('-created_at')[:5]
        )

    return render(
        request,
        'requests/live_help.html',
        {
            'live_online_count': live_online_count,
            'active_nearby_count': active_nearby_count,
            'in_transit_count': in_transit_count,
            'my_live_requests': my_live_requests,
            'my_live_tasks': my_live_tasks,
            'my_pending_alerts': my_pending_alerts,
        },
    )


def community_board_view(request):
    """Dedicated board showing open community requests alongside available helpers."""
    from accounts.models import Profile

    expire_stale_nearby_requests()
    available_helpers = (
        Profile.objects.filter(
            user__is_active=True,
            is_available_to_help=True,
        )
        .filter(Q(nearby_status=Profile.NEARBY_STATUS_ONLINE) | Q(is_available_to_help=True))
        .select_related('user')
        .order_by('-nearby_status', '-updated_at')[:8]
    )
    open_requests = (
        HelpRequest.objects.filter(
            Q(is_nearby_request=False)
            | Q(allow_online_fallback=True, accepted_helper__isnull=True),
            is_active=True,
            seeker__is_active=True,
            status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_OFFERS_RECEIVED],
        )
        .select_related('category', 'seeker', 'seeker__profile')
        .annotate(offer_count=Count('offers'))
        .order_by('-created_at')[:6]
    )
    return render(
        request,
        'requests/community_board.html',
        {
            'available_helpers': available_helpers,
            'open_requests': open_requests,
        },
    )


def browse_requests_view(request):
    expire_stale_nearby_requests()
    base_qs = (
        HelpRequest.objects.filter(
            Q(is_nearby_request=False)
            | Q(allow_online_fallback=True, accepted_helper__isnull=True),
            is_active=True,
            seeker__is_active=True,
        )
        .select_related('category', 'seeker', 'seeker__profile')
        .annotate(offer_count=Count('offers'))
        .order_by('-created_at')
    )
    filtered_qs, filters = _filter_requests(request, base_qs)

    paginator = Paginator(filtered_qs, 9)
    page_obj = paginator.get_page(request.GET.get('page'))

    categories = HelpCategory.objects.all()
    countries = (
        HelpRequest.objects.filter(is_active=True)
        .exclude(country='')
        .values_list('country', flat=True)
        .distinct()
        .order_by('country')
    )

    return render(
        request,
        'requests/browse_requests.html',
        {
            'page_obj': page_obj,
            'categories': categories,
            'countries': countries,
            'status_choices': HelpRequest.STATUS_CHOICES,
            'service_type_choices': HelpRequest.SERVICE_TYPE_CHOICES,
            **filters,
        },
    )


def offer_help_view(request):
    """Dedicated page for helpers to discover open requests needing support."""
    expire_stale_nearby_requests()
    base_qs = (
        HelpRequest.objects.filter(
            Q(is_nearby_request=False)
            | Q(allow_online_fallback=True, accepted_helper__isnull=True),
            is_active=True,
            seeker__is_active=True,
            status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_OFFERS_RECEIVED],
        )
        .select_related('category', 'seeker', 'seeker__profile')
        .annotate(offer_count=Count('offers'))
        .order_by('-created_at')
    )
    if request.user.is_authenticated:
        base_qs = base_qs.exclude(seeker=request.user)

    filtered_qs, filters = _filter_requests(request, base_qs)
    paginator = Paginator(filtered_qs, 9)
    page_obj = paginator.get_page(request.GET.get('page'))

    categories = HelpCategory.objects.all()
    countries = (
        HelpRequest.objects.filter(
            is_active=True,
            status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_OFFERS_RECEIVED],
        )
        .exclude(country='')
        .values_list('country', flat=True)
        .distinct()
        .order_by('country')
    )

    return render(
        request,
        'requests/offer_help.html',
        {
            'page_obj': page_obj,
            'categories': categories,
            'countries': countries,
            **filters,
        },
    )


@login_required
def request_create_view(request):
    if has_active_restriction(request.user, UserRestriction.TYPE_HELP_REQUEST):
        messages.error(
            request,
            'Your account currently has a Help Request restriction. Visit the Safety Centre to appeal.',
        )
        return redirect('safety:centre')

    initial = {}
    if request.user.profile.country:
        initial['country'] = request.user.profile.country
    if request.user.profile.location:
        initial['location'] = request.user.profile.location

    if request.method == 'POST':
        form = HelpRequestForm(request.POST, request.FILES)
        if form.is_valid():
            help_request = form.save(commit=False)
            help_request.seeker = request.user
            help_request.save()
            messages.success(
                request,
                'Your help request has been published! Helpers around the world can now offer support.',
            )
            return redirect('requests:detail', pk=help_request.pk)
    else:
        form = HelpRequestForm(initial=initial)

    return render(request, 'requests/request_form.html', {'form': form, 'is_edit': False})


@login_required
def my_requests_view(request):
    status_filter = request.GET.get('status', '').strip()
    qs = (
        HelpRequest.objects.filter(seeker=request.user)
        .select_related('category')
        .annotate(offer_count=Count('offers'))
        .order_by('-created_at')
    )
    if status_filter:
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'requests/my_requests.html',
        {
            'page_obj': page_obj,
            'status_filter': status_filter,
            'status_choices': HelpRequest.STATUS_CHOICES,
        },
    )


def request_detail_view(request, pk):
    expire_stale_nearby_requests()
    help_request = get_object_or_404(
        HelpRequest.objects.select_related(
            'category', 'seeker', 'seeker__profile', 'accepted_helper', 'accepted_helper__profile'
        ),
        pk=pk,
    )
    if not help_request.is_active and not (
        request.user.is_authenticated
        and (request.user == help_request.seeker or request.user.is_staff)
    ):
        raise Http404('Help request not found.')

    is_owner = request.user.is_authenticated and request.user == help_request.seeker
    connection = getattr(help_request, 'connection', None)

    offers = None
    user_offer = None
    offer_form = None
    nearby_alerts = None
    user_nearby_alert = None

    if help_request.is_nearby_request:
        if is_owner:
            nearby_alerts = help_request.nearby_alerts.select_related(
                'helper', 'helper__profile'
            ).order_by('distance_km')
            if help_request.allow_online_fallback:
                offers = (
                    help_request.offers.select_related('helper', 'helper__profile')
                    .order_by('-created_at')
                )
        elif request.user.is_authenticated:
            user_nearby_alert = NearbyHelperAlert.objects.filter(
                help_request=help_request, helper=request.user
            ).first()
            if help_request.allow_online_fallback and not help_request.accepted_helper:
                user_offer = HelpOffer.objects.filter(
                    help_request=help_request, helper=request.user
                ).first()
                if not user_offer and help_request.is_accepting_offers:
                    offer_form = HelpOfferForm()
    elif is_owner:
        offers = (
            help_request.offers.select_related('helper', 'helper__profile')
            .order_by('-created_at')
        )
    elif request.user.is_authenticated:
        user_offer = HelpOffer.objects.filter(
            help_request=help_request, helper=request.user
        ).first()
        if not user_offer and help_request.is_accepting_offers:
            offer_form = HelpOfferForm()

    can_access_chat = bool(
        connection
        and request.user.is_authenticated
        and request.user in (connection.seeker, connection.helper)
        and not is_users_blocked(connection.seeker, connection.helper)
    )
    can_view_exact_location = help_request.can_user_view_exact_location(request.user) and not (
        request.user.is_authenticated and is_users_blocked(request.user, help_request.seeker)
    )
    is_authorized_helper = bool(
        request.user.is_authenticated and request.user == help_request.accepted_helper
    )
    req_url = request.build_absolute_uri()
    share_area = (
        help_request.community_chapter
        or help_request.location
        or help_request.country
        or 'your area'
    )
    wa_text = (
        f'THUNAIVAN Help Request: "{help_request.title}" ({help_request.category.name}) '
        f'near {share_area}. Can you help? View details: {req_url}'
    )
    whatsapp_share_url = f'https://wa.me/?text={quote(wa_text)}'

    return render(
        request,
        'requests/request_detail.html',
        {
            'help_request': help_request,
            'is_owner': is_owner,
            'offers': offers,
            'user_offer': user_offer,
            'offer_form': offer_form,
            'nearby_alerts': nearby_alerts,
            'user_nearby_alert': user_nearby_alert,
            'nearby_config': NearbyHelpConfig.get_config() if help_request.is_nearby_request else None,
            'wait_seconds_remaining': help_request.seconds_until_next_expansion() if help_request.is_nearby_request else 0,
            'can_expand_radius': help_request.can_expand_radius if help_request.is_nearby_request else False,
            'next_expansion_radius': help_request.next_expansion_radius if help_request.is_nearby_request else None,
            'connection': connection,
            'can_access_chat': can_access_chat,
            'can_view_exact_location': can_view_exact_location,
            'is_authorized_helper': is_authorized_helper,
            'whatsapp_share_url': whatsapp_share_url,
        },
    )


@login_required
def request_edit_view(request, pk):
    help_request = get_object_or_404(HelpRequest, pk=pk, seeker=request.user)
    if help_request.status in (
        HelpRequest.STATUS_COMPLETED,
        HelpRequest.STATUS_CANCELLED,
        HelpRequest.STATUS_EXPIRED,
    ):
        messages.warning(
            request, 'Completed or cancelled requests cannot be edited.'
        )
        return redirect('requests:detail', pk=help_request.pk)

    if request.method == 'POST':
        form = HelpRequestForm(request.POST, request.FILES, instance=help_request)
        if form.is_valid():
            form.save()
            messages.success(request, 'Your help request has been updated.')
            return redirect('requests:detail', pk=help_request.pk)
    else:
        form = HelpRequestForm(instance=help_request)

    return render(
        request,
        'requests/request_form.html',
        {'form': form, 'is_edit': True, 'help_request': help_request},
    )


@login_required
def request_delete_view(request, pk):
    help_request = get_object_or_404(HelpRequest, pk=pk, seeker=request.user)
    if request.method == 'POST':
        title = help_request.title
        help_request.delete()
        messages.success(request, f'Help request "{title}" has been deleted.')
        return redirect('requests:my_requests')

    return render(
        request,
        'requests/request_confirm_delete.html',
        {'help_request': help_request},
    )


@login_required
@require_POST
def request_status_update_view(request, pk):
    help_request = get_object_or_404(HelpRequest, pk=pk)
    new_status = request.POST.get('status', '').strip()
    connection = getattr(help_request, 'connection', None)

    is_owner = request.user == help_request.seeker
    is_connected_helper = bool(connection and request.user == connection.helper)

    if not (is_owner or is_connected_helper):
        messages.error(request, 'You do not have permission to update this request.')
        return redirect('requests:detail', pk=help_request.pk)

    allowed_transitions = {
        HelpRequest.STATUS_OPEN: [HelpRequest.STATUS_CANCELLED],
        HelpRequest.STATUS_HELPERS_NOTIFIED: [HelpRequest.STATUS_CANCELLED],
        HelpRequest.STATUS_OFFERS_RECEIVED: [HelpRequest.STATUS_CANCELLED],
        HelpRequest.STATUS_HELPER_SELECTED: [
            HelpRequest.STATUS_IN_PROGRESS,
            HelpRequest.STATUS_COMPLETED,
            HelpRequest.STATUS_CANCELLED,
        ],
        HelpRequest.STATUS_HELPER_ACCEPTED: [
            HelpRequest.STATUS_IN_PROGRESS,
            HelpRequest.STATUS_COMPLETED,
            HelpRequest.STATUS_CANCELLED,
        ],
        HelpRequest.STATUS_IN_PROGRESS: [
            HelpRequest.STATUS_COMPLETED,
            HelpRequest.STATUS_CANCELLED,
        ],
    }

    if not is_owner and new_status != HelpRequest.STATUS_IN_PROGRESS:
        messages.error(
            request,
            'Only the request owner can mark a request as completed or cancelled.',
        )
        return redirect('requests:detail', pk=help_request.pk)

    if new_status not in allowed_transitions.get(help_request.status, []):
        messages.error(request, 'Invalid status transition.')
        return redirect('requests:detail', pk=help_request.pk)

    help_request.status = new_status
    help_request.save(update_fields=['status', 'updated_at'])

    if help_request.is_nearby_request and new_status in (
        HelpRequest.STATUS_COMPLETED,
        HelpRequest.STATUS_CANCELLED,
    ):
        help_request.clear_location_data()
        help_request.nearby_alerts.update(can_view_exact_location=False)
        if new_status == HelpRequest.STATUS_CANCELLED:
            help_request.nearby_alerts.filter(
                status__in=[
                    NearbyHelperAlert.STATUS_NOTIFIED,
                    NearbyHelperAlert.STATUS_RESPONDED,
                ]
            ).update(status=NearbyHelperAlert.STATUS_EXPIRED)

    if new_status == HelpRequest.STATUS_COMPLETED and connection:
        connection.completed_at = timezone.now()
        connection.save(update_fields=['completed_at'])
        if is_owner:
            help_request.requester_confirmed_completion = True
            help_request.save(update_fields=['requester_confirmed_completion', 'updated_at'])
        verify_and_record_contribution(help_request)

    if connection:
        other_user = connection.helper if request.user == connection.seeker else connection.seeker
        notif_type = (
            'request_completed'
            if new_status == HelpRequest.STATUS_COMPLETED
            else 'status_changed'
        )
        create_notification(
            recipient=other_user,
            actor=request.user,
            notification_type=notif_type,
            title=f'Request marked as {help_request.get_status_display()}',
            message=f'"{help_request.title}" status was updated to {help_request.get_status_display()}.',
            link=f'/requests/{help_request.pk}/',
        )

    messages.success(
        request,
        f'Request status updated to "{help_request.get_status_display()}".',
    )
    return redirect('requests:detail', pk=help_request.pk)


@login_required
@require_POST
def confirm_completion_view(request, pk):
    """
    Allow seeker to confirm assistance received and connected helper to confirm
    assistance provided. Once completed and both confirm, record verified contribution.
    """
    help_request = get_object_or_404(HelpRequest, pk=pk, is_active=True)
    connection = getattr(help_request, 'connection', None)
    if not connection:
        messages.error(request, 'This request does not have an active helper connection.')
        return redirect('requests:detail', pk=help_request.pk)

    is_seeker = request.user == connection.seeker
    is_helper = request.user == connection.helper
    if not (is_seeker or is_helper):
        messages.error(request, 'You are not authorized to confirm this request.')
        return redirect('requests:detail', pk=help_request.pk)

    if help_request.status in (HelpRequest.STATUS_CANCELLED, HelpRequest.STATUS_EXPIRED):
        messages.warning(request, 'Cancelled or expired requests cannot be verified.')
        return redirect('requests:detail', pk=help_request.pk)

    if is_seeker:
        help_request.requester_confirmed_completion = True
        if help_request.status in (
            HelpRequest.STATUS_HELPER_SELECTED,
            HelpRequest.STATUS_HELPER_ACCEPTED,
            HelpRequest.STATUS_IN_PROGRESS,
        ):
            help_request.status = HelpRequest.STATUS_COMPLETED
            if not connection.completed_at:
                connection.completed_at = timezone.now()
                connection.save(update_fields=['completed_at'])
            if help_request.is_nearby_request:
                help_request.clear_location_data(commit=False)
                help_request.nearby_alerts.update(can_view_exact_location=False)
        help_request.save()
        messages.success(request, 'You confirmed that assistance was received.')

    if is_helper:
        help_request.helper_confirmed_completion = True
        help_request.save(update_fields=['helper_confirmed_completion', 'updated_at'])
        messages.success(request, 'You confirmed that assistance was provided.')

    contrib = verify_and_record_contribution(help_request)
    if contrib:
        messages.success(
            request,
            'Contribution verified! THUNAIVAN STAR appreciation has been awarded.',
        )

    return redirect('requests:detail', pk=help_request.pk)
