import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import Notification, PushSubscription


@login_required
def notifications_list_view(request):
    filter_mode = request.GET.get('filter', 'all').strip()
    qs = request.user.notifications.select_related('actor', 'actor__profile').order_by(
        '-created_at'
    )
    if filter_mode == 'unread':
        qs = qs.filter(is_read=False)

    paginator = Paginator(qs, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'notifications/notifications_list.html',
        {
            'page_obj': page_obj,
            'filter_mode': filter_mode,
        },
    )


@login_required
def mark_notification_read_view(request, pk):
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=['is_read'])
    if notification.link:
        return redirect(notification.link)
    return redirect('notifications:list')


@login_required
@require_POST
def mark_all_read_view(request):
    updated = request.user.notifications.filter(is_read=False).update(is_read=True)
    if updated:
        messages.success(request, f'Marked {updated} notification(s) as read.')
    else:
        messages.info(request, 'All notifications are already read.')
    return redirect('notifications:list')


@login_required
@require_POST
def push_subscribe_view(request):
    """Save or deactivate browser Web Push / PWA alert registration for current user."""
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        payload = {}

    action = (payload.get('action') or 'subscribe').strip().lower()
    endpoint = (payload.get('endpoint') or '').strip()[:500]
    if not endpoint:
        endpoint = f'browser://thunaivan/{request.user.pk}'

    if action == 'unsubscribe':
        PushSubscription.objects.filter(user=request.user, endpoint=endpoint).update(
            is_active=False
        )
        return JsonResponse({'ok': True, 'subscribed': False})

    keys = payload.get('keys') or {}
    sub, _ = PushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={
            'user': request.user,
            'p256dh': (keys.get('p256dh') or '')[:255],
            'auth': (keys.get('auth') or '')[:255],
            'user_agent': (request.META.get('HTTP_USER_AGENT') or '')[:255],
            'is_active': True,
        },
    )
    return JsonResponse({'ok': True, 'subscribed': sub.is_active})


@login_required
def unread_notifications_json_view(request):
    """Lightweight unread notification feed for instant PWA/browser alerts."""
    qs = request.user.notifications.filter(is_read=False).order_by('-created_at')
    items = [
        {
            'id': n.pk,
            'title': n.title,
            'message': n.message[:140],
            'link': n.link or '/notifications/',
            'type': n.notification_type,
        }
        for n in qs[:5]
    ]
    return JsonResponse(
        {
            'ok': True,
            'unread_count': qs.count(),
            'items': items,
        }
    )
