from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import Notification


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
