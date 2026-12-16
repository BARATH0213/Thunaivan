from .models import Notification


def create_notification(
    recipient,
    title,
    message='',
    notification_type='system',
    actor=None,
    link='',
):
    """Create a notification record safely without failing main workflows."""
    if not recipient or (actor and recipient.pk == actor.pk):
        return None
    return Notification.objects.create(
        recipient=recipient,
        actor=actor,
        notification_type=notification_type,
        title=title[:160],
        message=message,
        link=link[:255],
    )
