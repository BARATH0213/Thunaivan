from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from appreciation.services import get_user_impact_summary
from core.media_service import upload_image_if_configured
from notifications.utils import create_notification
from .email_otp_utils import (
    EmailDeliveryError,
    EmailOTPRateLimitError,
    create_new_user_admin_notification,
    generate_unique_username,
    get_email_resend_wait_seconds,
    issue_email_otp,
    mask_email,
    verify_email_otp,
)
from .forms import (
    CompleteRegistrationForm,
    EmailVerificationForm,
    NearbyHelperSettingsForm,
    OTPCodeForm,
    ProfileUpdateForm,
    UserUpdateForm,
)
from .models import Profile, RegistrationAuthorization


def register_phone_view(request):
    """Step 1 of registration: enter & validate email address and send 6-digit Email OTP."""
    if request.user.is_authenticated:
        return redirect('core:dashboard')

    if request.method == 'POST':
        form = EmailVerificationForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email']
            try:
                issue_email_otp(email)
            except EmailOTPRateLimitError as exc:
                messages.warning(request, str(exc))
            except EmailDeliveryError as exc:
                reason = str(exc)
                messages.error(
                    request,
                    f'We could not send the verification email right now. Reason: {reason}',
                )
            else:
                request.session['pending_otp_email'] = email
                request.session.pop('reg_auth_token', None)
                messages.success(
                    request,
                    f'A 6-digit verification code has been sent to {mask_email(email)}.',
                )
                return redirect('accounts:register_verify_otp')
    else:
        form = EmailVerificationForm()

    return render(request, 'accounts/register_email.html', {'form': form})


def register_verify_otp_view(request):
    """Step 2 of registration: verify 6-digit Email OTP with 60s resend cooldown."""
    if request.user.is_authenticated:
        return redirect('core:dashboard')

    email = request.session.get('pending_otp_email')
    if not email:
        messages.info(request, 'Please enter your email address to receive an OTP.')
        return redirect('accounts:register')

    if request.method == 'POST':
        form = OTPCodeForm(request.POST)
        if form.is_valid():
            ok, reg_auth, msg = verify_email_otp(
                email, form.cleaned_data['otp_code']
            )
            if ok and reg_auth:
                request.session['reg_auth_token'] = reg_auth.token
                request.session.pop('pending_otp_email', None)
                messages.success(request, msg)
                return redirect('accounts:register_complete')
            messages.error(request, msg)
    else:
        form = OTPCodeForm()

    wait_seconds = get_email_resend_wait_seconds(email)
    return render(
        request,
        'accounts/register_verify_otp.html',
        {
            'form': form,
            'masked_target': mask_email(email),
            'resend_wait_seconds': wait_seconds,
        },
    )


@require_POST
def register_resend_otp_view(request):
    """Resend a fresh Email OTP after cooldown and invalidate the previous OTP."""
    if request.user.is_authenticated:
        return redirect('core:dashboard')

    email = request.session.get('pending_otp_email')
    if not email:
        messages.error(request, 'Session expired. Please enter your email address again.')
        return redirect('accounts:register')

    try:
        issue_email_otp(email)
    except EmailOTPRateLimitError as exc:
        messages.warning(request, str(exc))
    except EmailDeliveryError as exc:
        messages.error(
            request,
            f'Failed to resend verification email. Reason: {exc}',
        )
    else:
        messages.success(
            request,
            f'A new verification code was sent to {mask_email(email)}.',
        )
    return redirect('accounts:register_verify_otp')


def _get_valid_registration_auth(request):
    token = request.session.get('reg_auth_token')
    if not token:
        return None
    auth = RegistrationAuthorization.objects.filter(token=token).first()
    if not auth or not auth.is_valid_now or not auth.email:
        return None
    return auth


def register_complete_view(request):
    """Step 3 of registration: complete profile strictly after Email OTP verification."""
    if request.user.is_authenticated:
        return redirect('core:dashboard')

    reg_auth = _get_valid_registration_auth(request)
    if not reg_auth:
        request.session.pop('reg_auth_token', None)
        messages.error(
            request,
            'Email verification is required (or your verification session expired). Please verify your email first.',
        )
        return redirect('accounts:register')

    if request.method == 'POST':
        form = CompleteRegistrationForm(
            request.POST,
            request.FILES,
            verified_email_display=reg_auth.email,
        )
        if form.is_valid():
            full_name = form.cleaned_data['full_name']
            parts = full_name.split(' ', 1)
            first_name = parts[0]
            last_name = parts[1] if len(parts) > 1 else ''
            verified_email = reg_auth.email.strip().lower()

            with transaction.atomic():
                claimed = RegistrationAuthorization.objects.filter(
                    pk=reg_auth.pk,
                    is_used=False,
                    expires_at__gt=timezone.now(),
                ).update(is_used=True)
                if claimed == 0:
                    request.session.pop('reg_auth_token', None)
                    messages.error(
                        request,
                        'Your verification authorization has expired or was already used.',
                    )
                    return redirect('accounts:register')

                if User.objects.filter(email__iexact=verified_email).exists():
                    request.session.pop('reg_auth_token', None)
                    messages.error(
                        request,
                        'This email address is already registered. Please log in.',
                    )
                    return redirect('accounts:login')

                username = generate_unique_username(full_name, verified_email)
                user = User.objects.create_user(
                    username=username,
                    email=verified_email,
                    password=form.cleaned_data['password'],
                    first_name=first_name,
                    last_name=last_name,
                )

                profile = user.profile
                profile.email_verified = True
                profile.country = form.cleaned_data['country'].strip()
                profile.state = form.cleaned_data['state'].strip()
                profile.city = form.cleaned_data['city'].strip()
                profile.location = f"{profile.city}, {profile.state}".strip(', ')
                profile.skills = form.cleaned_data.get('skills', '').strip()
                profile.interests = form.cleaned_data.get('interests', '').strip()
                if form.cleaned_data.get('profile_photo'):
                    photo_file = form.cleaned_data['profile_photo']
                    profile.profile_photo = photo_file
                    cloud_url = upload_image_if_configured(photo_file)
                    if cloud_url:
                        profile.external_photo_url = cloud_url
                profile.save()

                create_notification(
                    recipient=user,
                    notification_type='registration',
                    title='Welcome to THUNAIVAN!',
                    message=(
                        'Your email is verified and your account is ready. '
                        'Explore open requests, offer help, or visit the Safety Centre.'
                    ),
                    link='/dashboard/',
                )
                create_new_user_admin_notification(user)

            request.session.pop('reg_auth_token', None)
            login(
                request,
                user,
                backend='accounts.backends.EmailOrMobileOrUsernameBackend',
            )
            messages.success(
                request,
                f'Welcome to THUNAIVAN, {profile.display_name}! Your email is verified and your account is ready.',
            )
            return redirect('core:dashboard')
    else:
        form = CompleteRegistrationForm(
            verified_email_display=reg_auth.email
        )

    return render(
        request,
        'accounts/register.html',
        {
            'form': form,
            'verified_email': reg_auth.email,
        },
    )


@login_required
def profile_view(request):
    profile = request.user.profile
    reviews_received = request.user.reviews_received.select_related(
        'reviewer', 'reviewer__profile', 'connection__help_request'
    ).order_by('-created_at')
    my_open_requests = request.user.help_requests.filter(
        is_active=True
    ).select_related('category').order_by('-created_at')[:5]

    return render(
        request,
        'accounts/profile.html',
        {
            'profile_user': request.user,
            'profile': profile,
            'reviews_received': reviews_received,
            'open_requests': my_open_requests,
            'is_own_profile': True,
            'impact_summary': get_user_impact_summary(request.user),
        },
    )


@login_required
def profile_edit_view(request):
    profile = request.user.profile
    if request.method == 'POST':
        user_form = UserUpdateForm(request.POST, instance=request.user)
        profile_form = ProfileUpdateForm(
            request.POST, request.FILES, instance=profile
        )
        if user_form.is_valid() and profile_form.is_valid():
            user_form.save()
            updated_profile = profile_form.save(commit=False)
            if 'profile_photo' in request.FILES:
                cloud_url = upload_image_if_configured(request.FILES['profile_photo'])
                if cloud_url:
                    updated_profile.external_photo_url = cloud_url
            updated_profile.save()
            messages.success(request, 'Your profile has been updated.')
            return redirect('accounts:profile')
    else:
        user_form = UserUpdateForm(instance=request.user)
        profile_form = ProfileUpdateForm(instance=profile)

    return render(
        request,
        'accounts/profile_edit.html',
        {
            'user_form': user_form,
            'profile_form': profile_form,
        },
    )


def public_profile_view(request, username):
    profile_user = get_object_or_404(User, username=username, is_active=True)
    profile = profile_user.profile
    reviews_received = profile_user.reviews_received.select_related(
        'reviewer', 'reviewer__profile', 'connection__help_request'
    ).order_by('-created_at')
    open_requests = profile_user.help_requests.filter(
        is_active=True, status__in=['open', 'offers_received']
    ).select_related('category').order_by('-created_at')[:6]

    is_own = request.user == profile_user
    impact_summary = (
        get_user_impact_summary(profile_user)
        if (is_own or profile.is_impact_public)
        else None
    )

    is_blocked_by_viewer = False
    if request.user.is_authenticated and not is_own:
        from safety.models import UserBlock

        is_blocked_by_viewer = UserBlock.objects.filter(
            blocker=request.user, blocked=profile_user
        ).exists()

    return render(
        request,
        'accounts/profile.html',
        {
            'profile_user': profile_user,
            'profile': profile,
            'reviews_received': reviews_received,
            'open_requests': open_requests,
            'is_own_profile': is_own,
            'impact_summary': impact_summary,
            'is_blocked_by_viewer': is_blocked_by_viewer,
        },
    )


def helpers_directory_view(request):
    skill_query = request.GET.get('skill', '').strip()
    country_query = request.GET.get('country', '').strip()
    chapter_query = request.GET.get('chapter', '').strip()
    search_query = request.GET.get('q', '').strip()

    profiles = (
        Profile.objects.filter(user__is_active=True, is_available_to_help=True)
        .select_related('user')
        .annotate(
            avg_rating=Avg('user__reviews_received__rating'),
            review_total=Count('user__reviews_received', distinct=True),
        )
        .order_by('-is_available_for_nearby_help', '-avg_rating', '-review_total', '-created_at')
    )

    if skill_query:
        profiles = profiles.filter(skills__icontains=skill_query)
    if country_query:
        profiles = profiles.filter(country__icontains=country_query)
    if chapter_query:
        profiles = profiles.filter(community_chapter__icontains=chapter_query)
    if search_query:
        profiles = profiles.filter(
            Q(user__username__icontains=search_query)
            | Q(user__first_name__icontains=search_query)
            | Q(user__last_name__icontains=search_query)
            | Q(skills__icontains=search_query)
            | Q(interests__icontains=search_query)
            | Q(bio__icontains=search_query)
            | Q(languages__icontains=search_query)
            | Q(community_chapter__icontains=search_query)
        )

    countries = (
        Profile.objects.filter(user__is_active=True)
        .exclude(country='')
        .values_list('country', flat=True)
        .distinct()
        .order_by('country')
    )
    chapters = (
        Profile.objects.filter(user__is_active=True)
        .exclude(community_chapter='')
        .values_list('community_chapter', flat=True)
        .distinct()
        .order_by('community_chapter')
    )

    paginator = Paginator(profiles, 12)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'accounts/helpers_directory.html',
        {
            'page_obj': page_obj,
            'skill_query': skill_query,
            'country_query': country_query,
            'chapter_query': chapter_query,
            'search_query': search_query,
            'countries': countries,
            'chapters': chapters,
        },
    )


@login_required
def nearby_settings_view(request):
    """Manage opt-in Nearby Helper availability, status, service radius, and location."""
    profile = request.user.profile
    old_coords = (profile.latitude, profile.longitude)

    if request.method == 'POST':
        form = NearbyHelperSettingsForm(request.POST, instance=profile)
        if form.is_valid():
            updated = form.save(commit=False)
            new_coords = (updated.latitude, updated.longitude)
            if new_coords != old_coords and updated.has_valid_coordinates():
                updated.location_updated_at = timezone.now()
            if not updated.is_available_for_nearby_help:
                updated.nearby_status = Profile.NEARBY_STATUS_OFFLINE
            updated.save()
            form.save_m2m()
            messages.success(
                request, 'Your Nearby Help availability settings have been updated.'
            )
            return redirect('accounts:nearby_settings')
    else:
        form = NearbyHelperSettingsForm(instance=profile)

    return render(
        request,
        'accounts/nearby_settings.html',
        {
            'form': form,
            'profile': profile,
        },
    )


@login_required
@require_POST
def nearby_clear_location_view(request):
    """Allow a helper to disable nearby help and delete their stored coordinates."""
    profile = request.user.profile
    profile.latitude = None
    profile.longitude = None
    profile.location_updated_at = None
    profile.is_available_for_nearby_help = False
    profile.nearby_status = Profile.NEARBY_STATUS_OFFLINE
    profile.share_approx_location_on_map = False
    profile.save(
        update_fields=[
            'latitude',
            'longitude',
            'location_updated_at',
            'is_available_for_nearby_help',
            'nearby_status',
            'share_approx_location_on_map',
            'updated_at',
        ]
    )
    messages.success(
        request,
        'Your saved helper location has been deleted and Nearby Help availability is now disabled.',
    )
    return redirect('accounts:nearby_settings')


@login_required
@require_POST
def toggle_live_availability_view(request):
    """1-tap 'Go Live for 4 Hours' / 'Stop Live Mode' availability toggle for helpers."""
    profile = request.user.profile
    action = (request.POST.get('action') or 'go_live').strip().lower()
    if action == 'stop':
        profile.nearby_status = Profile.NEARBY_STATUS_OFFLINE
        profile.nearby_live_until = None
        profile.save(update_fields=['nearby_status', 'nearby_live_until', 'updated_at'])
        messages.info(request, 'Live Nearby Helper mode paused.')
    else:
        profile.is_available_to_help = True
        profile.is_available_for_nearby_help = True
        profile.nearby_status = Profile.NEARBY_STATUS_ONLINE
        profile.nearby_live_until = timezone.now() + timedelta(hours=4)
        profile.save(
            update_fields=[
                'is_available_to_help',
                'is_available_for_nearby_help',
                'nearby_status',
                'nearby_live_until',
                'updated_at',
            ]
        )
        messages.success(
            request,
            'You are now LIVE for Nearby Help for the next 4 hours!',
        )

    if (
        request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or 'application/json' in (request.headers.get('Accept') or '')
    ):
        return JsonResponse(
            {
                'ok': True,
                'is_live': profile.is_live_temporarily,
                'nearby_status': profile.nearby_status,
                'live_until': profile.nearby_live_until.isoformat()
                if profile.nearby_live_until
                else None,
            }
        )

    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or '/dashboard/'
    if not str(next_url).startswith('/'):
        next_url = '/dashboard/'
    return redirect(next_url)
