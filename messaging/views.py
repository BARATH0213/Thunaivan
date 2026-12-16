from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from notifications.utils import create_notification
from offers.models import HelpConnection
from safety.models import UserRestriction
from safety.services import has_active_restriction, is_users_blocked

from .forms import MessageForm
from .models import Message


def _get_user_conversations(user, q=''):
    connections = (
        HelpConnection.objects.filter(Q(seeker=user) | Q(helper=user))
        .select_related(
            'help_request',
            'help_request__category',
            'seeker',
            'seeker__profile',
            'helper',
            'helper__profile',
        )
        .prefetch_related('messages')
        .annotate(
            unread_count=Count(
                'messages',
                filter=Q(messages__receiver=user, messages__is_read=False),
            )
        )
        .order_by('-created_at')
    )
    if q:
        connections = connections.filter(
            Q(help_request__title__icontains=q)
            | Q(seeker__username__icontains=q)
            | Q(seeker__first_name__icontains=q)
            | Q(helper__username__icontains=q)
            | Q(helper__first_name__icontains=q)
        )

    conversations = []
    for conn in connections:
        other_user = conn.helper if conn.seeker == user else conn.seeker
        last_msg = conn.messages.order_by('-created_at').first()
        conversations.append(
            {
                'connection': conn,
                'other_user': other_user,
                'last_message': last_msg,
                'unread_count': conn.unread_count,
            }
        )
    return conversations


@login_required
def inbox_view(request):
    q = request.GET.get('q', '').strip()
    conversations = _get_user_conversations(request.user, q=q)
    return render(
        request,
        'messaging/inbox.html',
        {'conversations': conversations, 'q': q},
    )


@login_required
def conversation_view(request, connection_id):
    connection = get_object_or_404(
        HelpConnection.objects.select_related(
            'help_request',
            'help_request__category',
            'seeker',
            'seeker__profile',
            'helper',
            'helper__profile',
        ),
        pk=connection_id,
    )

    if request.user not in (connection.seeker, connection.helper):
        raise PermissionDenied('You are not part of this conversation.')

    other_user = (
        connection.helper if request.user == connection.seeker else connection.seeker
    )

    if is_users_blocked(request.user, other_user):
        raise PermissionDenied(
            'Messaging is disabled because one account has blocked or separated from the other.'
        )

    connection.messages.filter(receiver=request.user, is_read=False).update(
        is_read=True
    )

    if request.method == 'POST':
        if has_active_restriction(request.user, UserRestriction.TYPE_MESSAGING):
            messages.error(
                request,
                'Your account currently has a Messaging restriction. Visit the Safety Centre to appeal.',
            )
            return redirect('messaging:conversation', connection_id=connection.pk)
        form = MessageForm(request.POST)
        if form.is_valid():
            msg = form.save(commit=False)
            msg.connection = connection
            msg.sender = request.user
            msg.receiver = other_user
            msg.save()

            create_notification(
                recipient=other_user,
                actor=request.user,
                notification_type='new_message',
                title=f'New message from {request.user.profile.display_name}',
                message=msg.content[:120],
                link=f'/messages/{connection.pk}/',
            )
            return redirect('messaging:conversation', connection_id=connection.pk)
        else:
            messages.error(request, 'Please enter a valid message.')
    else:
        form = MessageForm()

    q = request.GET.get('q', '').strip()
    conversations = _get_user_conversations(request.user, q=q)
    chat_messages = connection.messages.select_related(
        'sender', 'sender__profile'
    ).order_by('created_at')
    user_has_reviewed = connection.reviews.filter(reviewer=request.user).exists()

    return render(
        request,
        'messaging/conversation.html',
        {
            'connection': connection,
            'other_user': other_user,
            'chat_messages': chat_messages,
            'conversations': conversations,
            'q': q,
            'form': form,
            'user_has_reviewed': user_has_reviewed,
        },
    )
