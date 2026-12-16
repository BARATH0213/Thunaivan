import math
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Profile
from notifications.utils import create_notification

from .models import HelpRequest, NearbyHelperAlert

EARTH_RADIUS_KM = 6371.0
INITIAL_RADIUS_KM = 5
MAX_NEARBY_RADIUS_KM = 10
ALLOWED_RADII_KM = {5, 7, 10}
EXPANSION_SEQUENCE = {
    5: (7, 2),
    7: (10, 3),
}
DEFAULT_EXPIRY_HOURS = 4
GENERAL_CATEGORY_SLUGS = ('other-help', 'general-knowledge')


def validate_coordinates(lat_raw, lon_raw):
    """Validate and normalize latitude and longitude into 6-decimal Decimals."""
    try:
        lat = Decimal(str(lat_raw).strip())
        lon = Decimal(str(lon_raw).strip())
    except (InvalidOperation, ValueError, TypeError):
        return None, None

    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        return None, None

    return lat.quantize(Decimal('0.000001')), lon.quantize(Decimal('0.000001'))


def haversine_km(lat1, lon1, lat2, lon2):
    """Calculate great-circle distance in kilometers between two GPS points."""
    phi1 = math.radians(float(lat1))
    phi2 = math.radians(float(lat2))
    d_phi = math.radians(float(lat2) - float(lat1))
    d_lambda = math.radians(float(lon2) - float(lon1))

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_KM * c


def find_nearby_helpers(
    lat,
    lon,
    radius_km,
    category=None,
    exclude_user=None,
    exclude_user_ids=None,
):
    """
    Discover eligible online helpers within the search radius (hard-capped at 10 KM)
    and helper service radius, respecting notification opt-in and category preferences.
    """
    lat_f = float(lat)
    lon_f = float(lon)
    radius_km = min(max(int(radius_km), INITIAL_RADIUS_KM), MAX_NEARBY_RADIUS_KM)

    lat_delta = Decimal(str(round(radius_km / 111.0 + 0.02, 6)))
    cos_lat = max(abs(math.cos(math.radians(lat_f))), 0.1)
    lon_delta = Decimal(str(round(radius_km / (111.0 * cos_lat) + 0.02, 6)))

    qs = (
        Profile.objects.filter(
            user__is_active=True,
            is_available_for_nearby_help=True,
            nearby_notifications_enabled=True,
            nearby_status=Profile.NEARBY_STATUS_ONLINE,
            latitude__isnull=False,
            longitude__isnull=False,
            latitude__gte=Decimal(str(lat_f)) - lat_delta,
            latitude__lte=Decimal(str(lat_f)) + lat_delta,
            longitude__gte=Decimal(str(lon_f)) - lon_delta,
            longitude__lte=Decimal(str(lon_f)) + lon_delta,
        )
        .select_related('user')
        .prefetch_related('preferred_service_categories')
    )

    excluded_ids = set(exclude_user_ids or [])
    if exclude_user and exclude_user.is_authenticated:
        from safety.models import UserBlock

        excluded_ids.add(exclude_user.pk)
        blocked_ids = set(
            UserBlock.objects.filter(blocker=exclude_user).values_list('blocked_id', flat=True)
        ) | set(
            UserBlock.objects.filter(blocked=exclude_user).values_list('blocker_id', flat=True)
        )
        excluded_ids |= blocked_ids

    if excluded_ids:
        qs = qs.exclude(user_id__in=excluded_ids)

    if category is not None:
        qs = qs.filter(
            Q(preferred_service_categories=category)
            | Q(preferred_service_categories__isnull=True)
            | Q(preferred_service_categories__slug__in=GENERAL_CATEGORY_SLUGS)
        ).distinct()

    from safety.models import UserRestriction
    from safety.services import has_active_restriction

    matches = []
    for profile in qs:
        if has_active_restriction(profile.user, UserRestriction.TYPE_NEARBY_HELP):
            continue
        helper_cap = min(profile.service_radius_km or MAX_NEARBY_RADIUS_KM, MAX_NEARBY_RADIUS_KM)
        effective_radius = min(radius_km, helper_cap)
        dist_km = haversine_km(lat_f, lon_f, profile.latitude, profile.longitude)
        if dist_km <= effective_radius:
            matches.append((profile, round(dist_km, 2)))

    matches.sort(key=lambda item: item[1])
    return matches


def _build_nearby_notification_text(help_request, dist_km):
    area_name = (
        help_request.location
        or help_request.city if hasattr(help_request, 'city') else ''
    )
    if not area_name:
        seeker_profile = getattr(help_request.seeker, 'profile', None)
        area_name = (
            (seeker_profile.city or seeker_profile.location or help_request.country)
            if seeker_profile
            else help_request.country
        )
    area_label = (area_name or 'your area').strip()
    short_desc = ' '.join(help_request.description.split())[:110]
    title = f'THUNAIVAN – Nearby Help (~{dist_km} KM)'
    message = (
        f'THUNAIVAN – Nearby Help\n\n'
        f'Someone near {area_label} needs assistance with: {help_request.title} '
        f'({help_request.category.name}). {short_desc}\n\n'
        f'Approximate distance: {dist_km} KM.\n\n'
        f'Can you help?'
    )
    return title, message


def notify_nearby_helpers_for_request(
    help_request, radius_km, stage, trigger='initial'
):
    """
    Find newly eligible helpers within radius_km (capped at 10 KM), deduplicating
    strictly against existing NearbyHelperAlert and notified_helpers records.
    """
    radius_km = min(int(radius_km), MAX_NEARBY_RADIUS_KM)
    if help_request.latitude is None or help_request.longitude is None:
        return 0

    already_notified_ids = set(
        NearbyHelperAlert.objects.filter(help_request=help_request).values_list(
            'helper_id', flat=True
        )
    ) | set(help_request.notified_helpers.values_list('id', flat=True))

    matches = find_nearby_helpers(
        lat=help_request.latitude,
        lon=help_request.longitude,
        radius_km=radius_km,
        category=help_request.category,
        exclude_user=help_request.seeker,
        exclude_user_ids=already_notified_ids,
    )

    newly_notified = 0
    with transaction.atomic():
        for helper_profile, dist_km in matches:
            alert, created = NearbyHelperAlert.objects.get_or_create(
                help_request=help_request,
                helper=helper_profile.user,
                defaults={
                    'distance_km': Decimal(str(dist_km)),
                    'status': NearbyHelperAlert.STATUS_NOTIFIED,
                    'can_view_exact_location': False,
                },
            )
            if not created:
                continue

            help_request.notified_helpers.add(helper_profile.user)
            title, message = _build_nearby_notification_text(help_request, dist_km)
            create_notification(
                recipient=helper_profile.user,
                actor=help_request.seeker,
                notification_type='nearby_help_alert',
                title=title,
                message=message,
                link=f'/requests/{help_request.pk}/',
            )
            newly_notified += 1

        total_notified = NearbyHelperAlert.objects.filter(
            help_request=help_request
        ).count()
        history = list(help_request.expansion_history or [])
        history.append(
            {
                'stage': stage,
                'radius_km': radius_km,
                'newly_notified': newly_notified,
                'total_notified': total_notified,
                'trigger': trigger,
                'timestamp': timezone.now().isoformat(),
            }
        )
        help_request.helpers_notified_count = total_notified
        help_request.expansion_history = history
        update_fields = ['helpers_notified_count', 'expansion_history', 'updated_at']
        if total_notified > 0 and help_request.status == HelpRequest.STATUS_OPEN:
            help_request.status = HelpRequest.STATUS_HELPERS_NOTIFIED
            update_fields.append('status')
        help_request.save(update_fields=update_fields)

    return newly_notified


def expand_nearby_search(help_request_id, acting_user):
    """
    Transactionally expand a nearby request radius strictly along 5 -> 7 -> 10 KM.
    Returns (success: bool, message: str, newly_notified: int).
    """
    now = timezone.now()
    with transaction.atomic():
        help_request = HelpRequest.objects.select_for_update().get(pk=help_request_id)
        if help_request.seeker_id != acting_user.pk:
            raise PermissionError('Only the request creator can expand the search radius.')

        if not help_request.is_nearby_request or not help_request.is_active:
            return False, 'Only active nearby help requests can be expanded.', 0

        if help_request.status in (
            HelpRequest.STATUS_CANCELLED,
            HelpRequest.STATUS_COMPLETED,
            HelpRequest.STATUS_EXPIRED,
        ):
            return False, 'Cancelled, completed, or expired requests cannot be expanded.', 0

        if help_request.accepted_helper_id is not None:
            return False, 'A helper has already accepted this request.', 0

        if help_request.responses_count > 0:
            return False, 'Helpers have already responded to your request. Review their responses below.', 0

        if help_request.is_expired_by_time():
            return False, 'This nearby request has expired.', 0

        if (
            help_request.max_radius_reached
            or help_request.search_radius_km >= MAX_NEARBY_RADIUS_KM
            or help_request.search_radius_km not in EXPANSION_SEQUENCE
        ):
            return False, 'Maximum search radius of 10 KM has already been reached.', 0

        wait_remaining = help_request.seconds_until_next_expansion()
        if wait_remaining > 0:
            mins = wait_remaining // 60
            secs = wait_remaining % 60
            wait_label = f'{mins}m {secs}s' if mins else f'{secs}s'
            return False, f'Radius expansion unlocks in {wait_label}. Please allow notified helpers time to respond.', 0

        prev_radius = help_request.search_radius_km
        next_radius, next_stage = EXPANSION_SEQUENCE[prev_radius]
        if next_radius > MAX_NEARBY_RADIUS_KM:
            return False, 'Search radius cannot exceed 10 KM.', 0

        is_max = next_radius >= MAX_NEARBY_RADIUS_KM
        updated = HelpRequest.objects.filter(
            pk=help_request.pk,
            search_radius_km=prev_radius,
            max_radius_reached=False,
        ).update(
            search_radius_km=next_radius,
            search_stage=next_stage,
            last_expansion_at=now,
            max_radius_reached=is_max,
            updated_at=now,
        )
        if updated == 0:
            return False, 'This search radius was already updated.', 0

        help_request.refresh_from_db()

    newly_notified = notify_nearby_helpers_for_request(
        help_request,
        radius_km=next_radius,
        stage=next_stage,
        trigger=f'expand_{prev_radius}_to_{next_radius}',
    )

    if newly_notified > 0:
        msg = (
            f'Search expanded to {next_radius} KM! '
            f'{newly_notified} newly eligible helper(s) were notified.'
        )
    else:
        msg = (
            f'Search expanded to {next_radius} KM. '
            'No additional online helpers were found in the expanded area right now.'
        )
    return True, msg, newly_notified


def retry_nearby_search(help_request_id, acting_user):
    """
    Retry nearby helper discovery strictly capped at 10 KM without sending duplicate alerts.
    """
    now = timezone.now()
    with transaction.atomic():
        help_request = HelpRequest.objects.select_for_update().get(pk=help_request_id)
        if help_request.seeker_id != acting_user.pk:
            raise PermissionError('Only the request creator can retry this search.')

        if not help_request.is_nearby_request or not help_request.is_active:
            return False, 'Only active nearby requests can be retried.', 0

        if help_request.status in (HelpRequest.STATUS_CANCELLED, HelpRequest.STATUS_COMPLETED):
            return False, 'Cancelled or completed requests cannot be retried.', 0

        if help_request.accepted_helper_id is not None:
            return False, 'A helper has already been selected for this request.', 0

        if help_request.latitude is None or help_request.longitude is None:
            return False, 'Saved GPS coordinates were cleared. Please post a new Nearby Help request.', 0

        help_request.search_radius_km = MAX_NEARBY_RADIUS_KM
        help_request.max_radius_reached = True
        help_request.last_expansion_at = now
        help_request.expires_at = now + timedelta(hours=DEFAULT_EXPIRY_HOURS)
        if help_request.status == HelpRequest.STATUS_EXPIRED:
            help_request.status = (
                HelpRequest.STATUS_HELPERS_NOTIFIED
                if help_request.helpers_notified_count > 0
                else HelpRequest.STATUS_OPEN
            )
        help_request.save(
            update_fields=[
                'search_radius_km',
                'max_radius_reached',
                'last_expansion_at',
                'expires_at',
                'status',
                'updated_at',
            ]
        )

    newly_notified = notify_nearby_helpers_for_request(
        help_request,
        radius_km=MAX_NEARBY_RADIUS_KM,
        stage=help_request.search_stage,
        trigger='retry_10km',
    )
    if newly_notified > 0:
        return True, f'Retry complete within 10 KM! {newly_notified} newly available helper(s) were notified.', newly_notified
    return True, 'Retried search within 10 KM. No newly available helpers matched right now.', 0


def expire_stale_nearby_requests():
    """
    Mark expired nearby requests as Expired and anonymize/clear stored coordinates
    for expired, cancelled, or completed requests past retention.
    """
    now = timezone.now()
    stale_qs = HelpRequest.objects.filter(
        is_nearby_request=True,
        expires_at__isnull=False,
        expires_at__lte=now,
        status__in=[HelpRequest.STATUS_OPEN, HelpRequest.STATUS_HELPERS_NOTIFIED],
    )
    stale_ids = list(stale_qs.values_list('id', flat=True))
    if stale_ids:
        stale_qs.update(
            status=HelpRequest.STATUS_EXPIRED,
            latitude=None,
            longitude=None,
            location_sharing_active=False,
            location_cleared_at=now,
            updated_at=now,
        )
        NearbyHelperAlert.objects.filter(
            help_request_id__in=stale_ids,
            status__in=[
                NearbyHelperAlert.STATUS_NOTIFIED,
                NearbyHelperAlert.STATUS_RESPONDED,
            ],
        ).update(
            status=NearbyHelperAlert.STATUS_EXPIRED,
            can_view_exact_location=False,
        )

    retention_cutoff = now - timedelta(hours=1)
    finished_with_coords = HelpRequest.objects.filter(
        is_nearby_request=True,
        status__in=[
            HelpRequest.STATUS_COMPLETED,
            HelpRequest.STATUS_CANCELLED,
            HelpRequest.STATUS_EXPIRED,
        ],
        updated_at__lte=retention_cutoff,
    ).filter(Q(latitude__isnull=False) | Q(longitude__isnull=False))

    cleared_count = finished_with_coords.update(
        latitude=None,
        longitude=None,
        location_sharing_active=False,
        location_cleared_at=now,
    )
    return len(stale_ids), cleared_count
