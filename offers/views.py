from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from notifications.utils import create_notification
from requests.models import HelpRequest
from safety.models import UserRestriction
from safety.services import has_active_restriction, is_users_blocked

from .forms import HelpOfferForm
from .models import HelpConnection, HelpOffer


@login_required
def my_offers_view(request):
    status_filter = request.GET.get('status', '').strip()
    offers_qs = (
        HelpOffer.objects.filter(helper=request.user)
        .select_related(
            'help_request',
            'help_request__category',
            'help_request__seeker',
            'help_request__seeker__profile',
        )
        .order_by('-created_at')
    )
    if status_filter:
        offers_qs = offers_qs.filter(status=status_filter)

    paginator = Paginator(offers_qs, 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'offers/my_offers.html',
        {
            'page_obj': page_obj,
            'status_filter': status_filter,
            'status_choices': HelpOffer.STATUS_CHOICES,
        },
    )


@login_required
@require_POST
def submit_offer_view(request, request_id):
    help_request = get_object_or_404(HelpRequest, pk=request_id, is_active=True)

    if has_active_restriction(request.user, UserRestriction.TYPE_HELP_OFFER):
        messages.error(
            request,
            'Your account currently has a Help Offer restriction. Visit the Safety Centre to review or appeal.',
        )
        return redirect('requests:detail', pk=help_request.pk)

    if is_users_blocked(request.user, help_request.seeker):
        messages.error(
            request,
            'You cannot submit an offer for this user because communication is blocked between your accounts.',
        )
        return redirect('requests:browse')

    if help_request.seeker == request.user:
        messages.error(request, 'You cannot submit an offer on your own help request.')
        return redirect('requests:detail', pk=help_request.pk)

    if not help_request.is_accepting_offers:
        messages.warning(request, 'This help request is no longer accepting new offers.')
        return redirect('requests:detail', pk=help_request.pk)

    existing_offer = HelpOffer.objects.filter(
        help_request=help_request, helper=request.user
    ).first()
    if existing_offer:
        messages.info(request, 'You have already submitted an offer for this request.')
        return redirect('requests:detail', pk=help_request.pk)

    form = HelpOfferForm(request.POST)
    if form.is_valid():
        offer = form.save(commit=False)
        offer.help_request = help_request
        offer.helper = request.user
        offer.save()

        if help_request.status == HelpRequest.STATUS_OPEN:
            help_request.status = HelpRequest.STATUS_OFFERS_RECEIVED
            help_request.save(update_fields=['status', 'updated_at'])

        create_notification(
            recipient=help_request.seeker,
            actor=request.user,
            notification_type='offer_received',
            title='New offer to help received',
            message=(
                f'{request.user.profile.display_name} offered to help with '
                f'"{help_request.title}".'
            ),
            link=f'/requests/{help_request.pk}/',
        )

        messages.success(
            request,
            'Your offer to help has been sent! You will be notified if selected.',
        )
    else:
        for err in form.errors.get('message', ['Please provide a valid offer message.']):
            messages.error(request, err)

    return redirect('requests:detail', pk=help_request.pk)


@login_required
@require_POST
def accept_offer_view(request, offer_id):
    offer = get_object_or_404(
        HelpOffer.objects.select_related('help_request', 'helper', 'helper__profile'),
        pk=offer_id,
    )
    help_request = offer.help_request

    if help_request.seeker != request.user:
        messages.error(request, 'Only the request owner can accept an offer.')
        return redirect('requests:detail', pk=help_request.pk)

    if offer.helper == request.user:
        messages.error(request, 'You cannot accept your own offer.')
        return redirect('requests:detail', pk=help_request.pk)

    if not help_request.is_accepting_offers or hasattr(help_request, 'connection'):
        messages.warning(request, 'A helper has already been selected for this request.')
        return redirect('requests:detail', pk=help_request.pk)

    if offer.status != HelpOffer.STATUS_PENDING:
        messages.warning(request, 'Only pending offers can be accepted.')
        return redirect('requests:detail', pk=help_request.pk)

    with transaction.atomic():
        offer.status = HelpOffer.STATUS_ACCEPTED
        offer.save(update_fields=['status', 'updated_at'])

        other_pending = help_request.offers.filter(
            status=HelpOffer.STATUS_PENDING
        ).exclude(pk=offer.pk)
        other_helpers = list(other_pending.select_related('helper'))
        other_pending.update(status=HelpOffer.STATUS_REJECTED)

        help_request.status = HelpRequest.STATUS_HELPER_SELECTED
        update_req_fields = ['status', 'updated_at']
        if help_request.is_nearby_request and help_request.location_sharing_active:
            help_request.clear_location_data(commit=False)
            update_req_fields.extend([
                'latitude',
                'longitude',
                'location_sharing_active',
                'location_cleared_at',
                'helper_tracking_active',
                'helper_current_lat',
                'helper_current_lng',
                'helper_location_updated_at',
                'landmark_note',
                'arrival_pin',
            ])
        help_request.save(update_fields=update_req_fields)

        connection = HelpConnection.objects.create(
            help_request=help_request,
            offer=offer,
            seeker=request.user,
            helper=offer.helper,
        )

    create_notification(
        recipient=offer.helper,
        actor=request.user,
        notification_type='offer_accepted',
        title='Your offer to help was accepted!',
        message=(
            f'{request.user.profile.display_name} selected you to help with '
            f'"{help_request.title}". You can now message each other.'
        ),
        link=f'/messages/{connection.pk}/',
    )

    for other in other_helpers:
        create_notification(
            recipient=other.helper,
            actor=request.user,
            notification_type='offer_rejected',
            title='Another helper was selected',
            message=(
                f'"{help_request.title}" has moved forward with another helper. '
                'Thank you for offering!'
            ),
            link=f'/requests/{help_request.pk}/',
        )

    messages.success(
        request,
        f'You selected {offer.helper.profile.display_name}! A private chat is now open.',
    )
    return redirect('messaging:conversation', connection_id=connection.pk)


@login_required
@require_POST
def reject_offer_view(request, offer_id):
    offer = get_object_or_404(
        HelpOffer.objects.select_related('help_request', 'helper'),
        pk=offer_id,
    )
    help_request = offer.help_request

    if help_request.seeker != request.user:
        messages.error(request, 'Only the request owner can reject an offer.')
        return redirect('requests:detail', pk=help_request.pk)

    if offer.status != HelpOffer.STATUS_PENDING:
        messages.warning(request, 'Only pending offers can be rejected.')
        return redirect('requests:detail', pk=help_request.pk)

    offer.status = HelpOffer.STATUS_REJECTED
    offer.save(update_fields=['status', 'updated_at'])

    if not help_request.offers.filter(status=HelpOffer.STATUS_PENDING).exists():
        if help_request.status == HelpRequest.STATUS_OFFERS_RECEIVED:
            help_request.status = HelpRequest.STATUS_OPEN
            help_request.save(update_fields=['status', 'updated_at'])

    create_notification(
        recipient=offer.helper,
        actor=request.user,
        notification_type='offer_rejected',
        title='Offer status updated',
        message=f'Your offer for "{help_request.title}" was declined.',
        link=f'/requests/{help_request.pk}/',
    )

    messages.info(request, 'Offer declined.')
    return redirect('requests:detail', pk=help_request.pk)


@login_required
@require_POST
def withdraw_offer_view(request, offer_id):
    offer = get_object_or_404(HelpOffer, pk=offer_id, helper=request.user)
    if offer.status != HelpOffer.STATUS_PENDING:
        messages.warning(request, 'Only pending offers can be withdrawn.')
        return redirect('offers:my_offers')

    help_request = offer.help_request
    offer.status = HelpOffer.STATUS_WITHDRAWN
    offer.save(update_fields=['status', 'updated_at'])

    if not help_request.offers.filter(status=HelpOffer.STATUS_PENDING).exists():
        if help_request.status == HelpRequest.STATUS_OFFERS_RECEIVED:
            help_request.status = HelpRequest.STATUS_OPEN
            help_request.save(update_fields=['status', 'updated_at'])

    messages.info(request, 'Your offer has been withdrawn.')
    return redirect('requests:detail', pk=help_request.pk)
