import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Notification, PushSubscription


class PWAPushAndUnreadJsonTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='pwa_user', email='pwa@example.com', password='StrongPassword123!'
        )

    def test_push_subscription_and_unread_feed(self):
        self.client.force_login(self.user)
        Notification.objects.create(
            recipient=self.user,
            notification_type='nearby_help',
            title='Nearby Helper Needed',
            message='Someone 2.1 KM away needs help.',
            link='/requests/live/',
        )

        sub_resp = self.client.post(
            reverse('notifications:push_subscribe'),
            data=json.dumps({'endpoint': 'https://push.example/sub/123'}),
            content_type='application/json',
        )
        self.assertEqual(sub_resp.status_code, 200)
        self.assertTrue(
            PushSubscription.objects.filter(
                user=self.user, endpoint='https://push.example/sub/123', is_active=True
            ).exists()
        )

        feed_resp = self.client.get(reverse('notifications:unread_json'))
        self.assertEqual(feed_resp.status_code, 200)
        payload = feed_resp.json()
        self.assertEqual(payload['unread_count'], 1)
        self.assertEqual(payload['items'][0]['title'], 'Nearby Helper Needed')
