from datetime import timedelta
import json
import secrets

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from notifications.utils import create_notification
from offers.models import HelpConnection, HelpOffer
from safety.models import UserRestriction
from safety.services import has_active_restriction, is_users_blocked

from .forms import NearbyHelpRequestForm
from .models import HelpCategory, HelpRequest, NearbyHelpConfig, NearbyHelperAlert
from .nearby_utils import (
    ALLOWED_RADII_KM,
    DEFAULT_EXPIRY_HOURS,
    INITIAL_RADIUS_KM,
    MAX_NEARBY_RADIUS_KM,
    expand_nearby_search,
    expire_stale_nearby_requests,
    find_nearby_helpers,
    haversine_km,
    notify_nearby_helpers_for_request,
    retry_nearby_search,
    validate_coordinates,
)


@login_required
def nearby_hub_view(request):
    """Central Nearby Help dashboard: alerts for helpers, accepted tasks, and user's nearby requests."""
    expire_stale_nearby_requests()

    incoming_alerts = (
        NearbyHelperAlert.objects.filter(
            helper=request.user,
            status__in=[
                NearbyHelperAlert.STATUS_NOTIFIED,
                NearbyHelperAlert.STATUS_RESPONDED,
            ],
            help_request__is_active=True,
            help_request__status__in=[
                HelpRequest.STATUS_OPEN,
                HelpRequest.STATUS_HELPERS_NOTIFIED,
            ],
        )
        .select_related(
            'help_request',
            'help_request__category',
            'help_request__seeker',
            'help_request__seeker__profile',
        )
        .order_by('-created_at')
    )

    accepted_nearby_requests = (
        HelpRequest.objects.filter(
            is_nearby_request=True,
            accepted_helper=request.user,
            is_active=True,
        )
        .select_related('category', 'seeker', 'seeker__profile')
        .order_by('-updated_at')[:10]
    )

    my_nearby_requests = (
        HelpRequest.objects.filter(
            is_nearby_request=True,
            seeker=request.user,
        )
        .select_related('category', 'accepted_helper', 'accepted_helper__profile')
        .order_by('-created_at')[:10]
    )

    return render(
        request,
        'requests/nearby_hub.html',
        {
            'incoming_alerts': incoming_alerts,
            'accepted_nearby_requests': accepted_nearby_requests,
            'my_nearby_requests': my_nearby_requests,
            'profile': request.user.profile,
            'nearby_config': NearbyHelpConfig.get_config(),
        },
    )


@login_required
def request_nearby_help_view(request):
    """Create a nearby GPS help request starting at strictly 5 KM (5 -> 7 -> 10 KM max)."""
    if has_active_restriction(request.user, UserRestriction.TYPE_NEARBY_HELP):
        messages.error(
            request,
            'Your account currently has a Nearby Help restriction. Visit the Safety Centre for details.',
        )
        return redirect('safety:centre')

    expire_stale_nearby_requests()
    nearby_config = NearbyHelpConfig.get_config()

    if request.method == 'POST':
        form = NearbyHelpRequestForm(request.POST)
        if form.is_valid():
            now = timezone.now()
            help_request = form.save(commit=False)
            help_request.seeker = request.user
            help_request.is_nearby_request = True
            # Enforce exact Stage 1 starting radius of 5 KM regardless of POST payload
            help_request.search_radius_km = INITIAL_RADIUS_KM
            help_request.search_stage = 1
            help_request.initial_search_at = now
            help_request.max_radius_reached = False
            help_request.location_sharing_active = True
            help_request.expires_at = now + timedelta(hours=DEFAULT_EXPIRY_HOURS)
            if request.user.profile.country:
                help_request.country = request.user.profile.country
            if request.user.profile.city or request.user.profile.location:
                help_request.location = request.user.profile.city or request.user.profile.location
            help_request.save()

            notified_count = notify_nearby_helpers_for_request(
                help_request,
                radius_km=INITIAL_RADIUS_KM,
                stage=1,
                trigger='initial',
            )

            if notified_count > 0:
                messages.success(
                    request,
                    f'Nearby search started at 5 KM! {notified_count} eligible nearby helper(s) were notified.',
                )
            else:
                messages.info(
                    request,
                    'Nearby search started at 5 KM. No online helpers matched inside 5 KM yet — you can expand to 7 KM after the waiting period.',
                )
            return redirect('requests:detail', pk=help_request.pk)
    else:
        form = NearbyHelpRequestForm()

    return render(
        request,
        'requests/request_nearby_help.html',
        {
            'form': form,
            'categories': HelpCategory.objects.all(),
            'nearby_config': nearby_config,
        },
    )


@login_required
def nearby_discover_json_view(request):
    """Return count and anonymized approximate markers of permitted online helpers within 5-10 KM."""
    lat, lon = validate_coordinates(request.GET.get('lat'), request.GET.get('lng'))
    if lat is None or lon is None:
        return JsonResponse({'error': 'Invalid coordinates.'}, status=400)

    try:
        radius_km = int(request.GET.get('radius', INITIAL_RADIUS_KM))
    except (ValueError, TypeError):
        radius_km = INITIAL_RADIUS_KM
    if radius_km > MAX_NEARBY_RADIUS_KM:
        radius_km = MAX_NEARBY_RADIUS_KM
    elif radius_km not in ALLOWED_RADII_KM:
        radius_km = INITIAL_RADIUS_KM

    category_id = request.GET.get('category')
    category = None
    if category_id:
        category = HelpCategory.objects.filter(pk=category_id).first()

    matches = find_nearby_helpers(
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        category=category,
        exclude_user=request.user,
    )

    approx_helpers = []
    for helper_profile, dist_km in matches:
        approx = helper_profile.approx_coordinates()
        if approx:
            approx_helpers.append(
                {
                    'lat': approx[0],
                    'lng': approx[1],
                    'distance_km': dist_km,
                    'area': helper_profile.preferred_service_area or 'Nearby Area',
                }
            )

    return JsonResponse(
        {
            'helpers_count': len(matches),
            'approx_helpers': approx_helpers,
            'radius_km': radius_km,
        }
    )


@login_required
@require_POST
def nearby_expand_radius_view(request, pk):
    """Requester-confirmed radius expansion (strictly 5 -> 7 -> 10 KM)."""
    help_request = get_object_or_404(HelpRequest, pk=pk, is_nearby_request=True)
    if help_request.seeker_id != request.user.pk:
        return HttpResponseForbidden('Only the request creator can expand the search radius.')

    expire_stale_nearby_requests()
    try:
        success, msg, _count = expand_nearby_search(pk, request.user)
    except PermissionError:
        return HttpResponseForbidden('Unauthorized radius modification attempt.')

    if success:
        messages.success(request, msg)
    else:
        messages.warning(request, msg)
    return redirect('requests:detail', pk=pk)


@login_required
@require_POST
def nearby_retry_search_view(request, pk):
    """Retry search capped at 10 KM if maximum radius was reached with no response."""
    help_request = get_object_or_404(HelpRequest, pk=pk, is_nearby_request=True)
    if help_request.seeker_id != request.user.pk:
        return HttpResponseForbidden('Only the request creator can retry this search.')

    try:
        success, msg, _count = retry_nearby_search(pk, request.user)
    except PermissionError:
        return HttpResponseForbidden('Unauthorized retry attempt.')

    if success:
        messages.success(request, msg)
    else:
        messages.warning(request, msg)
    return redirect('requests:detail', pk=pk)


@login_required
@require_POST
def nearby_respond_alert_view(request, pk):
    """Allow an eligible notified helper to offer help / respond for requester review."""
    expire_stale_nearby_requests()
    help_request = get_object_or_404(HelpRequest, pk=pk, is_nearby_request=True, is_active=True)

    if has_active_restriction(request.user, UserRestriction.TYPE_NEARBY_HELP):
        messages.error(request, 'Your account currently has a Nearby Help restriction.')
        return redirect('requests:nearby_hub')

    if is_users_blocked(request.user, help_request.seeker):
        messages.error(
            request,
            'You cannot respond to this request because communication is blocked between your accounts.',
        )
        return redirect('requests:nearby_hub')

    if help_request.seeker_id == request.user.pk:
        messages.error(request, 'You cannot respond to your own nearby request.')
        return redirect('requests:detail', pk=pk)

    if not help_request.is_accepting_nearby_helper:
        messages.warning(request, 'This nearby request is no longer accepting new responses.')
        return redirect('requests:detail', pk=pk)

    alert = NearbyHelperAlert.objects.filter(
        help_request=help_request, helper=request.user
    ).first()
    if not alert:
        messages.error(request, 'Only helpers notified for this nearby request can respond.')
        return redirect('requests:detail', pk=pk)

    if alert.status == NearbyHelperAlert.STATUS_DECLINED:
        messages.warning(request, 'You previously declined this nearby request.')
        return redirect('requests:nearby_hub')

    response_msg = (
        request.POST.get('response_message')
        or f'I am available to help (~{alert.distance_km} KM away).'
    ).strip()[:500]
    now = timezone.now()

    with transaction.atomic():
        alert = NearbyHelperAlert.objects.select_for_update().get(pk=alert.pk)
        alert.status = NearbyHelperAlert.STATUS_RESPONDED
        alert.response_message = response_msg
        alert.responded_at = now
        alert.save(update_fields=['status', 'response_message', 'responded_at'])

        HelpOffer.objects.update_or_create(
            help_request=help_request,
            helper=request.user,
            defaults={
                'message': response_msg,
                'service_type': help_request.service_type
                if help_request.service_type in (HelpRequest.SERVICE_FREE, HelpRequest.SERVICE_PAID)
                else HelpRequest.SERVICE_FREE,
            },
        )

        responses_count = NearbyHelperAlert.objects.filter(
            help_request=help_request,
            status__in=[
                NearbyHelperAlert.STATUS_RESPONDED,
                NearbyHelperAlert.STATUS_ACCEPTED,
            ],
        ).count()
        HelpRequest.objects.filter(pk=help_request.pk).update(
            responses_count=responses_count,
            updated_at=now,
        )

    create_notification(
        recipient=help_request.seeker,
        actor=request.user,
        notification_type='offer_received',
        title='Nearby Helper Responded!',
        message=(
            f'{request.user.profile.display_name} (~{alert.distance_km} KM away) offered to help with '
            f'"{help_request.title}". Review and select them on the request page.'
        ),
        link=f'/requests/{help_request.pk}/',
    )
    messages.success(
        request,
        'Your offer to help has been sent to the requester! You will receive navigation access once selected.',
    )
    return redirect('requests:detail', pk=pk)


def _finalize_helper_selection(help_request, alert, selected_helper):
    """Atomically bind selected helper, create connection, and unlock exact location for them only."""
    now = timezone.now()
    with transaction.atomic():
        pin_code = f'{secrets.randbelow(10000):04d}'
        claimed = HelpRequest.objects.filter(
            pk=help_request.pk,
            is_nearby_request=True,
            is_active=True,
            accepted_helper__isnull=True,
            status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_HELPERS_NOTIFIED],
        ).update(
            accepted_helper=selected_helper,
            status=HelpRequest.STATUS_HELPER_ACCEPTED,
            arrival_pin=pin_code,
            arrival_pin_verified=False,
            updated_at=now,
        )
        if claimed == 0:
            return False

        alert.status = NearbyHelperAlert.STATUS_ACCEPTED
        alert.can_view_exact_location = True
        if not alert.responded_at:
            alert.responded_at = now
        alert.save(update_fields=['status', 'can_view_exact_location', 'responded_at'])

        NearbyHelperAlert.objects.filter(help_request=help_request).exclude(
            pk=alert.pk
        ).filter(
            status__in=[
                NearbyHelperAlert.STATUS_NOTIFIED,
                NearbyHelperAlert.STATUS_RESPONDED,
            ]
        ).update(
            status=NearbyHelperAlert.STATUS_TAKEN,
            can_view_exact_location=False,
        )

        responses_count = NearbyHelperAlert.objects.filter(
            help_request=help_request,
            status__in=[
                NearbyHelperAlert.STATUS_RESPONDED,
                NearbyHelperAlert.STATUS_ACCEPTED,
            ],
        ).count()
        HelpRequest.objects.filter(pk=help_request.pk).update(
            responses_count=responses_count, updated_at=now
        )

        offer, _ = HelpOffer.objects.get_or_create(
            help_request=help_request,
            helper=selected_helper,
            defaults={
                'message': alert.response_message
                or f'Accepted nearby help request (~{alert.distance_km} km away).',
                'status': HelpOffer.STATUS_ACCEPTED,
            },
        )
        if offer.status != HelpOffer.STATUS_ACCEPTED:
            offer.status = HelpOffer.STATUS_ACCEPTED
            offer.save(update_fields=['status', 'updated_at'])

        HelpOffer.objects.filter(
            help_request=help_request, status=HelpOffer.STATUS_PENDING
        ).exclude(pk=offer.pk).update(status=HelpOffer.STATUS_REJECTED)

        HelpConnection.objects.get_or_create(
            help_request=help_request,
            defaults={
                'offer': offer,
                'seeker': help_request.seeker,
                'helper': selected_helper,
            },
        )
    return True


@login_required
@require_POST
def nearby_select_helper_view(request, pk, alert_id):
    """Requester reviews responded/notified helpers and selects one."""
    expire_stale_nearby_requests()
    help_request = get_object_or_404(HelpRequest, pk=pk, is_nearby_request=True, is_active=True)
    if help_request.seeker_id != request.user.pk:
        return HttpResponseForbidden('Only the requester can select a helper.')

    alert = get_object_or_404(NearbyHelperAlert, pk=alert_id, help_request=help_request)
    if alert.status not in (
        NearbyHelperAlert.STATUS_RESPONDED,
        NearbyHelperAlert.STATUS_NOTIFIED,
    ):
        messages.warning(request, 'This helper response is no longer available for selection.')
        return redirect('requests:detail', pk=pk)

    if is_users_blocked(request.user, alert.helper):
        messages.error(request, 'Cannot select this helper because communication is blocked.')
        return redirect('requests:detail', pk=pk)

    if not _finalize_helper_selection(help_request, alert, alert.helper):
        messages.warning(request, 'A helper has already been selected or this request is closed.')
        return redirect('requests:detail', pk=pk)

    create_notification(
        recipient=alert.helper,
        actor=request.user,
        notification_type='nearby_request_accepted',
        title='You were selected for Nearby Help!',
        message=(
            f'{request.user.profile.display_name} selected you for "{help_request.title}". '
            'You can now open navigation to the confirmed location.'
        ),
        link=f'/requests/{help_request.pk}/',
    )
    messages.success(
        request,
        f'{alert.helper.profile.display_name} has been selected! Exact location sharing and private chat are now active.',
    )
    return redirect('requests:detail', pk=pk)


@login_required
@require_POST
def nearby_accept_alert_view(request, pk):
    """Atomically accept a nearby help request, granting exact location & Google Maps access only to this helper."""
    expire_stale_nearby_requests()
    help_request = get_object_or_404(HelpRequest, pk=pk, is_nearby_request=True, is_active=True)

    if has_active_restriction(request.user, UserRestriction.TYPE_NEARBY_HELP):
        messages.error(
            request,
            'Your account currently has a Nearby Help restriction.',
        )
        return redirect('requests:nearby_hub')

    if is_users_blocked(request.user, help_request.seeker):
        messages.error(
            request,
            'You cannot accept this nearby request because communication is blocked between your accounts.',
        )
        return redirect('requests:nearby_hub')

    if help_request.seeker == request.user:
        messages.error(request, 'You cannot accept your own nearby help request.')
        return redirect('requests:detail', pk=help_request.pk)

    if help_request.is_expired_by_time():
        messages.warning(request, 'This nearby help request has expired.')
        return redirect('requests:nearby_hub')

    alert = NearbyHelperAlert.objects.filter(
        help_request=help_request, helper=request.user
    ).first()
    if not alert:
        messages.error(
            request,
            'Only helpers notified for this nearby request can accept it.',
        )
        return redirect('requests:detail', pk=help_request.pk)

    if alert.status == NearbyHelperAlert.STATUS_DECLINED:
        messages.warning(request, 'You previously declined this nearby alert.')
        return redirect('requests:nearby_hub')

    if not _finalize_helper_selection(help_request, alert, request.user):
        messages.warning(
            request,
            'This nearby request has already been accepted by another helper or is no longer open.',
        )
        return redirect('requests:detail', pk=help_request.pk)

    create_notification(
        recipient=help_request.seeker,
        actor=request.user,
        notification_type='nearby_request_accepted',
        title='A nearby helper accepted your request!',
        message=(
            f'{request.user.profile.display_name} accepted "{help_request.title}" '
            'and can now navigate to your confirmed location.'
        ),
        link=f'/requests/{help_request.pk}/',
    )

    messages.success(
        request,
        'You accepted this nearby help request! You can now navigate to the help location or send a message.',
    )
    return redirect('requests:detail', pk=help_request.pk)


@login_required
@require_POST
def nearby_decline_alert_view(request, pk):
    help_request = get_object_or_404(HelpRequest, pk=pk, is_nearby_request=True)
    alert = get_object_or_404(
        NearbyHelperAlert, help_request=help_request, helper=request.user
    )
    if alert.status in (
        NearbyHelperAlert.STATUS_NOTIFIED,
        NearbyHelperAlert.STATUS_RESPONDED,
    ):
        alert.status = NearbyHelperAlert.STATUS_DECLINED
        alert.can_view_exact_location = False
        alert.responded_at = timezone.now()
        alert.save(update_fields=['status', 'can_view_exact_location', 'responded_at'])
        responses_count = NearbyHelperAlert.objects.filter(
            help_request=help_request,
            status__in=[
                NearbyHelperAlert.STATUS_RESPONDED,
                NearbyHelperAlert.STATUS_ACCEPTED,
            ],
        ).count()
        HelpRequest.objects.filter(pk=help_request.pk).update(
            responses_count=responses_count
        )
        messages.info(request, 'Nearby help request declined.')
    return redirect('requests:nearby_hub')


@login_required
@require_POST
def nearby_stop_sharing_view(request, pk):
    """Allow requester to stop sharing their exact GPS coordinates at any time."""
    help_request = get_object_or_404(
        HelpRequest, pk=pk, is_nearby_request=True, seeker=request.user
    )
    help_request.clear_location_data()
    help_request.nearby_alerts.update(can_view_exact_location=False)

    if help_request.accepted_helper:
        create_notification(
            recipient=help_request.accepted_helper,
            actor=request.user,
            notification_type='status_changed',
            title='Location sharing stopped',
            message=f'{request.user.profile.display_name} stopped sharing exact GPS coordinates for "{help_request.title}".',
            link=f'/requests/{help_request.pk}/',
        )

    messages.success(
        request,
        'Location sharing stopped. Your exact GPS coordinates have been removed.',
    )
    return redirect('requests:detail', pk=help_request.pk)


def _build_tracking_payload(help_request):
    """Build safe JSON payload for authorized live helper arrival tracking."""
    distance_km = None
    eta_minutes = None
    if (
        help_request.helper_current_lat is not None
        and help_request.helper_current_lng is not None
        and help_request.latitude is not None
        and help_request.longitude is not None
    ):
        distance_km = round(
            haversine_km(
                help_request.helper_current_lat,
                help_request.helper_current_lng,
                help_request.latitude,
                help_request.longitude,
            ),
            2,
        )
        if help_request.arrival_stage == HelpRequest.ARRIVAL_ARRIVED or distance_km <= 0.06:
            eta_minutes = 0
        elif distance_km <= 0.35:
            eta_minutes = 1
        else:
            eta_minutes = max(1, round((distance_km / 22.0) * 60))

    updated_seconds_ago = None
    if help_request.helper_location_updated_at:
        updated_seconds_ago = max(
            0, int((timezone.now() - help_request.helper_location_updated_at).total_seconds())
        )

    helper = help_request.accepted_helper
    return {
        'ok': True,
        'tracking_active': bool(help_request.helper_tracking_active),
        'location_sharing_active': bool(help_request.location_sharing_active),
        'helper_name': helper.profile.display_name if helper else '',
        'helper_initials': helper.profile.initials if helper else 'H',
        'seeker_lat': float(help_request.latitude) if help_request.latitude is not None else None,
        'seeker_lng': float(help_request.longitude) if help_request.longitude is not None else None,
        'helper_lat': float(help_request.helper_current_lat) if help_request.helper_current_lat is not None else None,
        'helper_lng': float(help_request.helper_current_lng) if help_request.helper_current_lng is not None else None,
        'distance_km': distance_km,
        'eta_minutes': eta_minutes,
        'arrival_stage': help_request.arrival_stage or HelpRequest.ARRIVAL_ACCEPTED,
        'arrival_stage_label': help_request.get_arrival_stage_display(),
        'arrival_pin_verified': bool(help_request.arrival_pin_verified),
        'landmark_note': help_request.landmark_note or '',
        'request_status': help_request.status,
        'request_status_label': help_request.get_status_display(),
        'updated_seconds_ago': updated_seconds_ago,
    }


@login_required
def nearby_tracking_status_view(request, pk):
    """Return live arrival tracking coordinates & ETA only to the requester or accepted helper."""
    expire_stale_nearby_requests()
    help_request = get_object_or_404(
        HelpRequest.objects.select_related('accepted_helper', 'accepted_helper__profile'),
        pk=pk,
        is_nearby_request=True,
    )
    if request.user.pk not in (help_request.seeker_id, help_request.accepted_helper_id):
        return HttpResponseForbidden('Only the requester and selected helper can view live arrival tracking.')
    if is_users_blocked(request.user, help_request.seeker):
        return HttpResponseForbidden('Tracking unavailable due to account block.')

    return JsonResponse(_build_tracking_payload(help_request))


@login_required
@require_POST
def nearby_tracking_update_view(request, pk):
    """Allow only the accepted helper to stream live GPS updates and arrival stage milestones."""
    expire_stale_nearby_requests()
    help_request = get_object_or_404(
        HelpRequest.objects.select_related('accepted_helper', 'accepted_helper__profile', 'seeker'),
        pk=pk,
        is_nearby_request=True,
        is_active=True,
    )
    if help_request.accepted_helper_id != request.user.pk:
        return HttpResponseForbidden('Only the accepted helper can share live arrival updates.')
    if is_users_blocked(request.user, help_request.seeker):
        return HttpResponseForbidden('Tracking unavailable due to account block.')
    if help_request.status in (
        HelpRequest.STATUS_COMPLETED,
        HelpRequest.STATUS_CANCELLED,
        HelpRequest.STATUS_EXPIRED,
    ) or not help_request.location_sharing_active:
        return JsonResponse(
            {'ok': False, 'error': 'Tracking is unavailable for inactive or closed requests.'},
            status=400,
        )

    payload = {}
    if request.content_type and 'application/json' in request.content_type:
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            payload = {}
    else:
        payload = request.POST

    action = (payload.get('action') or '').strip()
    now = timezone.now()

    if action == 'stop':
        help_request.helper_tracking_active = False
        help_request.helper_current_lat = None
        help_request.helper_current_lng = None
        help_request.helper_location_updated_at = None
        help_request.save(
            update_fields=[
                'helper_tracking_active',
                'helper_current_lat',
                'helper_current_lng',
                'helper_location_updated_at',
                'updated_at',
            ]
        )
        return JsonResponse(_build_tracking_payload(help_request))

    prev_stage = help_request.arrival_stage
    lat_raw = payload.get('lat')
    lng_raw = payload.get('lng')
    requested_stage = (payload.get('stage') or '').strip()
    valid_stages = {
        HelpRequest.ARRIVAL_ACCEPTED,
        HelpRequest.ARRIVAL_ON_THE_WAY,
        HelpRequest.ARRIVAL_ARRIVING_SOON,
        HelpRequest.ARRIVAL_ARRIVED,
    }

    update_fields = ['updated_at']
    if lat_raw not in (None, '') and lng_raw not in (None, ''):
        try:
            lat, lng = validate_coordinates(lat_raw, lng_raw)
        except ValueError as exc:
            return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
        help_request.helper_current_lat = lat
        help_request.helper_current_lng = lng
        help_request.helper_tracking_active = True
        help_request.helper_location_updated_at = now
        update_fields.extend([
            'helper_current_lat',
            'helper_current_lng',
            'helper_tracking_active',
            'helper_location_updated_at',
        ])

        dist_km = haversine_km(lat, lng, help_request.latitude, help_request.longitude)
        if requested_stage in valid_stages:
            help_request.arrival_stage = requested_stage
        elif help_request.arrival_stage == HelpRequest.ARRIVAL_ARRIVED or dist_km <= 0.06:
            help_request.arrival_stage = HelpRequest.ARRIVAL_ARRIVED
        elif dist_km <= 0.35:
            help_request.arrival_stage = HelpRequest.ARRIVAL_ARRIVING_SOON
        else:
            help_request.arrival_stage = HelpRequest.ARRIVAL_ON_THE_WAY
        update_fields.append('arrival_stage')
    elif requested_stage in valid_stages:
        help_request.arrival_stage = requested_stage
        update_fields.append('arrival_stage')
    else:
        return JsonResponse(
            {'ok': False, 'error': 'Provide valid GPS coordinates or an arrival stage.'},
            status=400,
        )

    if (
        help_request.status == HelpRequest.STATUS_HELPER_ACCEPTED
        and help_request.arrival_stage != HelpRequest.ARRIVAL_ACCEPTED
    ):
        help_request.status = HelpRequest.STATUS_IN_PROGRESS
        update_fields.append('status')

    help_request.save(update_fields=list(dict.fromkeys(update_fields)))

    if prev_stage != help_request.arrival_stage:
        if help_request.arrival_stage == HelpRequest.ARRIVAL_ON_THE_WAY:
            create_notification(
                recipient=help_request.seeker,
                actor=request.user,
                notification_type='status_changed',
                title='Helper is on the way!',
                message=f'{request.user.profile.display_name} started moving toward your location for "{help_request.title}". Open Live Tracking on the request page.',
                link=f'/requests/{help_request.pk}/',
            )
        elif help_request.arrival_stage == HelpRequest.ARRIVAL_ARRIVED:
            create_notification(
                recipient=help_request.seeker,
                actor=request.user,
                notification_type='status_changed',
                title='Your helper has arrived!',
                message=f'{request.user.profile.display_name} marked that they have arrived for "{help_request.title}".',
                link=f'/requests/{help_request.pk}/',
            )

    return JsonResponse(_build_tracking_payload(help_request))


@login_required
@require_POST
def nearby_verify_pin_view(request, pk):
    """Allow the accepted helper to enter the requester's 4-digit Safe Arrival PIN."""
    help_request = get_object_or_404(
        HelpRequest.objects.select_related('seeker', 'accepted_helper'),
        pk=pk,
        is_nearby_request=True,
        is_active=True,
    )
    if help_request.accepted_helper_id != request.user.pk:
        return HttpResponseForbidden('Only the selected helper can verify the arrival PIN.')
    if not help_request.arrival_pin:
        messages.error(request, 'No arrival PIN is active for this request.')
        return redirect('requests:detail', pk=help_request.pk)

    submitted_pin = (request.POST.get('pin') or '').strip()
    if secrets.compare_digest(submitted_pin, help_request.arrival_pin):
        update_fields = ['arrival_pin_verified', 'arrival_stage', 'updated_at']
        help_request.arrival_pin_verified = True
        help_request.arrival_stage = HelpRequest.ARRIVAL_ARRIVED
        if help_request.status == HelpRequest.STATUS_HELPER_ACCEPTED:
            help_request.status = HelpRequest.STATUS_IN_PROGRESS
            update_fields.append('status')
        help_request.save(update_fields=update_fields)
        create_notification(
            recipient=help_request.seeker,
            actor=request.user,
            notification_type='status_changed',
            title='Safe Arrival PIN Verified!',
            message=f'{request.user.profile.display_name} verified your Safe Arrival PIN for "{help_request.title}".',
            link=f'/requests/{help_request.pk}/',
        )
        messages.success(request, 'Safe Arrival PIN verified! Help is now marked In Progress.')
    else:
        messages.error(request, 'Incorrect 4-digit arrival PIN. Please ask the requester to confirm their PIN.')

    return redirect('requests:detail', pk=help_request.pk)


@login_required
@require_POST
def nearby_switch_to_online_view(request, pk):
    """Allow a requester to open an unaccepted nearby request to global online helpers without exposing GPS."""
    help_request = get_object_or_404(
        HelpRequest,
        pk=pk,
        seeker=request.user,
        is_nearby_request=True,
        is_active=True,
    )
    if help_request.accepted_helper_id:
        messages.info(request, 'A helper has already been selected for this request.')
        return redirect('requests:detail', pk=help_request.pk)

    help_request.allow_online_fallback = True
    help_request.save(update_fields=['allow_online_fallback', 'updated_at'])
    messages.success(
        request,
        'Your request is now also open to Online Helpers worldwide (your GPS coordinates remain private).',
    )
    return redirect('requests:detail', pk=help_request.pk)
