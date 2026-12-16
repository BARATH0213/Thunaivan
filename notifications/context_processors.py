from .models import AdminNotification


def user_unread_counts(request):
    """Expose unread notification/message counts and staff-only admin notifications."""
    if not request.user.is_authenticated:
        return {
            'unread_notifications_count': 0,
            'unread_messages_count': 0,
            'admin_unread_notifications_count': 0,
            'admin_recent_notifications': [],
        }

    unread_notifications = request.user.notifications.filter(is_read=False).count()
    unread_messages = request.user.received_messages.filter(is_read=False).count()

    admin_unread = 0
    admin_recent = []
    if request.user.is_staff:
        admin_unread = AdminNotification.objects.filter(is_read=False).count()
        admin_recent = list(
            AdminNotification.objects.select_related('related_user', 'related_user__profile')
            .order_by('-created_at')[:8]
        )

    return {
        'unread_notifications_count': unread_notifications,
        'unread_messages_count': unread_messages,
        'admin_unread_notifications_count': admin_unread,
        'admin_recent_notifications': admin_recent,
    }
