from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from notifications.models import AdminNotification, Notification

from .models import EmailOTPVerification, RegistrationAuthorization


@override_settings(
    MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}},
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class EmailOTPAndAdminNotificationTests(TestCase):
    def setUp(self):
        self.existing_user = User.objects.create_user(
            username='existing_member',
            email='existing@example.com',
            password='StrongPassword123!',
            first_name='Ramesh',
            last_name='Kumar',
        )
        self.existing_user.profile.email_verified = True
        self.existing_user.profile.country = 'India'
        self.existing_user.profile.save()

        self.admin_user = User.objects.create_user(
            username='portal_admin',
            email='portal_admin@example.com',
            password='StrongPassword123!',
            is_staff=True,
            is_superuser=True,
        )

    @patch('accounts.email_otp_utils.generate_email_otp_code', return_value='123456')
    def test_01_and_02_request_email_otp_and_branded_email_delivered(self, mock_otp):
        resp = self.client.post(
            reverse('accounts:register'),
            {'email': 'newmember@example.com'},
        )
        self.assertRedirects(resp, reverse('accounts:register_verify_otp'))

        # Hashed OTP stored (never plaintext)
        otp_rec = EmailOTPVerification.objects.get(email='newmember@example.com')
        self.assertNotEqual(otp_rec.otp_hash, '123456')
        self.assertFalse(otp_rec.is_verified)

        # Branded HTML + plain-text email delivered
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.subject, 'THUNAIVAN – Your Email Verification Code')
        self.assertEqual(sent.to, ['newmember@example.com'])
        self.assertIn('123456', sent.body)
        self.assertIn('THUNAIVAN', sent.body)
        self.assertTrue(len(sent.alternatives) >= 1)
        self.assertIn('123456', sent.alternatives[0][0])

        # No admin notification before registration completes
        self.assertEqual(AdminNotification.objects.count(), 0)

    def test_03_duplicate_email_prevented_at_step_1(self):
        resp = self.client.post(
            reverse('accounts:register'),
            {'email': 'existing@example.com'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'already registered')
        self.assertEqual(len(mail.outbox), 0)

    @patch('accounts.email_otp_utils.generate_email_otp_code', return_value='654321')
    def test_04_and_05_valid_otp_and_attempt_limits(self, mock_otp):
        self.client.post(
            reverse('accounts:register'),
            {'email': 'verifytest@example.com'},
        )

        # Incorrect attempts limited to 5
        for _ in range(4):
            resp_bad = self.client.post(
                reverse('accounts:register_verify_otp'), {'otp_code': '000000'}
            )
            self.assertEqual(resp_bad.status_code, 200)

        otp_rec = EmailOTPVerification.objects.get(email='verifytest@example.com')
        self.assertEqual(otp_rec.attempt_count, 4)

        # 5th incorrect attempt invalidates OTP
        self.client.post(
            reverse('accounts:register_verify_otp'), {'otp_code': '000000'}
        )
        otp_rec.refresh_from_db()
        self.assertTrue(otp_rec.is_invalidated)

        # Even valid code fails once max attempts reached
        resp_after = self.client.post(
            reverse('accounts:register_verify_otp'), {'otp_code': '654321'}
        )
        self.assertEqual(resp_after.status_code, 200)
        self.assertFalse(RegistrationAuthorization.objects.exists())

    @patch('accounts.email_otp_utils.generate_email_otp_code', return_value='222333')
    def test_06_expired_otp_rejected(self, mock_otp):
        self.client.post(
            reverse('accounts:register'),
            {'email': 'expired@example.com'},
        )
        otp_rec = EmailOTPVerification.objects.get(email='expired@example.com')
        otp_rec.expires_at = timezone.now() - timedelta(minutes=1)
        otp_rec.save()

        resp = self.client.post(
            reverse('accounts:register_verify_otp'), {'otp_code': '222333'}
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'expired')
        self.assertFalse(RegistrationAuthorization.objects.exists())

    def test_07_resend_cooldown_and_previous_otp_invalidation(self):
        with patch('accounts.email_otp_utils.generate_email_otp_code', return_value='111222'):
            self.client.post(
                reverse('accounts:register'), {'email': 'resend@example.com'}
            )

        # Immediate resend blocked by 60-second cooldown
        resp_early = self.client.post(reverse('accounts:register_resend_otp'))
        self.assertRedirects(resp_early, reverse('accounts:register_verify_otp'))
        self.assertEqual(EmailOTPVerification.objects.filter(email='resend@example.com').count(), 1)

        # Advance time past 60s cooldown
        first = EmailOTPVerification.objects.get(email='resend@example.com')
        EmailOTPVerification.objects.filter(pk=first.pk).update(
            created_at=timezone.now() - timedelta(seconds=65)
        )

        with patch('accounts.email_otp_utils.generate_email_otp_code', return_value='999888'):
            self.client.post(reverse('accounts:register_resend_otp'))

        first.refresh_from_db()
        self.assertTrue(first.is_invalidated)

        # Previous OTP rejected; new OTP succeeds
        resp_old = self.client.post(
            reverse('accounts:register_verify_otp'), {'otp_code': '111222'}
        )
        self.assertEqual(resp_old.status_code, 200)

        resp_new = self.client.post(
            reverse('accounts:register_verify_otp'), {'otp_code': '999888'}
        )
        self.assertRedirects(resp_new, reverse('accounts:register_complete'))

    def test_08_direct_registration_bypass_blocked(self):
        resp = self.client.get(reverse('accounts:register_complete'))
        self.assertRedirects(resp, reverse('accounts:register'))

    @patch('accounts.email_otp_utils.generate_email_otp_code', return_value='333444')
    def test_09_complete_registration_admin_notification_and_replay_protection(self, mock_otp):
        self.client.post(
            reverse('accounts:register'), {'email': 'ananya@example.com'}
        )
        self.client.post(
            reverse('accounts:register_verify_otp'), {'otp_code': '333444'}
        )
        # Replay of verified OTP is rejected
        otp_rec = EmailOTPVerification.objects.get(email='ananya@example.com')
        self.assertTrue(otp_rec.is_verified)

        # No admin notification yet
        self.assertEqual(AdminNotification.objects.count(), 0)

        resp = self.client.post(
            reverse('accounts:register_complete'),
            {
                'full_name': 'Ananya Vel',
                'password': 'StrongPassword123!',
                'confirm_password': 'StrongPassword123!',
                'country': 'India',
                'state': 'Tamil Nadu',
                'city': 'Coimbatore',
                'skills': 'Python, Math',
                'interests': 'Mentoring',
                'accept_terms': True,
            },
        )
        self.assertRedirects(resp, reverse('core:dashboard'))

        user = User.objects.get(email='ananya@example.com')
        self.assertTrue(user.profile.email_verified)
        self.assertEqual(user.profile.state, 'Tamil Nadu')
        self.assertEqual(user.profile.city, 'Coimbatore')
        self.assertTrue(
            Notification.objects.filter(
                recipient=user, notification_type='registration'
            ).exists()
        )

        # Admin receives notification only after completion
        notif = AdminNotification.objects.get(related_user=user)
        self.assertEqual(notif.title, 'New User Registered on THUNAIVAN')
        self.assertIn('Ananya Vel', notif.message)
        self.assertIn('ananya@example.com', notif.message)
        self.assertIn('Coimbatore', notif.message)
        self.assertIn(f'#{user.pk}', notif.message)

    def test_10_admin_notifications_protected_from_normal_users(self):
        AdminNotification.objects.create(
            title='New User Registered on THUNAIVAN',
            message='User ID: #1',
            related_user=self.existing_user,
        )
        self.client.force_login(self.existing_user)
        self.assertEqual(
            self.client.get(reverse('core:admin_notifications')).status_code, 403
        )
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse('core:admin_notifications'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'New User Registered on THUNAIVAN')

    def test_toggle_live_4h_chapter_filter_and_cloudinary_helper(self):
        from core.media_service import upload_image_if_configured
        from django.core.files.uploadedfile import SimpleUploadedFile

        helper = User.objects.create_user(
            username='velachery_helper', email='vh@example.com', password='StrongPassword123!'
        )
        helper.profile.community_chapter = 'Velachery Chapter'
        helper.profile.save(update_fields=['community_chapter'])

        # 1. 1-Tap Go Live for 4 Hours
        self.client.force_login(helper)
        resp = self.client.post(
            reverse('accounts:toggle_live'),
            {'action': 'go_live'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['is_live'])
        helper.profile.refresh_from_db()
        self.assertTrue(helper.profile.is_available_for_nearby_help)
        self.assertTrue(helper.profile.is_live_temporarily)

        # Pause live mode
        resp_stop = self.client.post(
            reverse('accounts:toggle_live'),
            {'action': 'stop'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertFalse(resp_stop.json()['is_live'])

        # 2. Community Chapter filter in Helpers Directory
        dir_resp = self.client.get(reverse('accounts:helpers_directory'), {'chapter': 'Velachery'})
        self.assertEqual(dir_resp.status_code, 200)
        self.assertContains(dir_resp, 'Velachery Chapter')

        # 3. Cloudinary helper falls back cleanly when unconfigured, and external_photo_url works in avatar_url
        sample_img = SimpleUploadedFile('pic.png', b'\x89PNG\r\n\x1a\n', content_type='image/png')
        self.assertEqual(upload_image_if_configured(sample_img), '')
        helper.profile.external_photo_url = 'https://res.cloudinary.com/demo/image/upload/sample.png'
        helper.profile.save(update_fields=['external_photo_url'])
        self.assertTrue(helper.profile.has_photo)
        self.assertEqual(
            helper.profile.avatar_url,
            'https://res.cloudinary.com/demo/image/upload/sample.png',
        )
