from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from notifications.utils import create_notification
from offers.models import HelpConnection
from requests.models import HelpRequest

from .forms import ReviewForm
from .models import Review


@login_required
def reviews_hub_view(request):
    """Reviews & Ratings page: pending reviews, received reviews, and given reviews."""
    completed_connections = (
        HelpConnection.objects.filter(
            Q(seeker=request.user) | Q(helper=request.user),
            help_request__status=HelpRequest.STATUS_COMPLETED,
        )
        .select_related(
            'help_request',
            'seeker',
            'seeker__profile',
            'helper',
            'helper__profile',
        )
        .order_by('-completed_at', '-created_at')
    )

    reviewed_connection_ids = set(
        Review.objects.filter(reviewer=request.user).values_list(
            'connection_id', flat=True
        )
    )
    pending_reviews = []
    for conn in completed_connections:
        if conn.pk not in reviewed_connection_ids:
            other_user = conn.helper if conn.seeker == request.user else conn.seeker
            pending_reviews.append({'connection': conn, 'other_user': other_user})

    reviews_received = request.user.reviews_received.select_related(
        'reviewer', 'reviewer__profile', 'connection__help_request'
    ).order_by('-created_at')

    reviews_given = request.user.reviews_given.select_related(
        'reviewee', 'reviewee__profile', 'connection__help_request'
    ).order_by('-created_at')

    return render(
        request,
        'reviews/reviews_hub.html',
        {
            'pending_reviews': pending_reviews,
            'reviews_received': reviews_received,
            'reviews_given': reviews_given,
            'average_rating': request.user.profile.average_rating(),
        },
    )


@login_required
def leave_review_view(request, connection_id):
    connection = get_object_or_404(
        HelpConnection.objects.select_related(
            'help_request', 'seeker', 'seeker__profile', 'helper', 'helper__profile'
        ),
        pk=connection_id,
    )

    if request.user not in (connection.seeker, connection.helper):
        raise PermissionDenied('You are not part of this help connection.')

    if connection.help_request.status != HelpRequest.STATUS_COMPLETED:
        messages.warning(
            request,
            'Reviews can only be submitted after the help request is marked as Completed.',
        )
        return redirect('requests:detail', pk=connection.help_request.pk)

    if Review.objects.filter(connection=connection, reviewer=request.user).exists():
        messages.info(request, 'You have already reviewed this completed connection.')
        return redirect('reviews:hub')

    reviewee = (
        connection.helper if request.user == connection.seeker else connection.seeker
    )

    if request.method == 'POST':
        form = ReviewForm(request.POST)
        if form.is_valid():
            review = form.save(commit=False)
            review.connection = connection
            review.reviewer = request.user
            review.reviewee = reviewee
            review.save()

            create_notification(
                recipient=reviewee,
                actor=request.user,
                notification_type='new_review',
                title=f'You received a {review.rating}-star review',
                message=(
                    f'{request.user.profile.display_name} left feedback on '
                    f'"{connection.help_request.title}".'
                ),
                link='/reviews/',
            )

            messages.success(
                request,
                f'Thank you! Your review for {reviewee.profile.display_name} has been saved.',
            )
            return redirect('reviews:hub')
    else:
        form = ReviewForm()

    return render(
        request,
        'reviews/leave_review.html',
        {
            'form': form,
            'connection': connection,
            'reviewee': reviewee,
        },
    )
