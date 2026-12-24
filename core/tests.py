from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import ContactMessage, Report
from messaging.models import Message
from notifications.models import Notification
from offers.models import HelpConnection, HelpOffer
from requests.models import HelpCategory, HelpRequest
from reviews.models import Review


class ThunaivanPlatformTests(TestCase):
    def setUp(self):
        self.category = HelpCategory.objects.first()
        self.seeker = User.objects.create_user(
            username='seeker1',
            email='seeker1@example.com',
            password='StrongPassword123!',
            first_name='Ananya',
            last_name='Rao',
        )
        self.seeker.profile.country = 'India'
        self.seeker.profile.skills = 'Writing, Math'
        self.seeker.profile.save()

        self.helper = User.objects.create_user(
            username='helper1',
            email='helper1@example.com',
            password='StrongPassword123!',
            first_name='Karthik',
            last_name='Vel',
        )
        self.helper.profile.country = 'Canada'
        self.helper.profile.skills = 'Python, Django, Resume Review'
        self.helper.profile.save()

        self.other_user = User.objects.create_user(
            username='outsider1',
            email='outsider@example.com',
            password='StrongPassword123!',
            first_name='Sam',
        )

        self.admin_user = User.objects.create_user(
            username='admin1',
            email='admin@example.com',
            password='StrongPassword123!',
            is_staff=True,
            is_superuser=True,
        )

    def test_public_pages_render_and_categories_seeded(self):
        self.assertGreaterEqual(HelpCategory.objects.count(), 9)
        for url_name in [
            'healthz',
            'core:home',
            'core:about',
            'core:how_it_works',
            'core:contact',
            'requests:browse',
            'requests:offer_help',
            'accounts:helpers_directory',
            'accounts:register',
            'accounts:login',
            'accounts:password_reset',
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200, f'Failed on {url_name}')

    def test_private_pages_require_authentication(self):
        for url_name in [
            'core:dashboard',
            'accounts:profile',
            'requests:create',
            'requests:my_requests',
            'offers:my_offers',
            'messaging:inbox',
            'notifications:list',
            'reviews:hub',
            'core:admin_dashboard',
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 302, f'{url_name} should redirect anon users')

    @patch('accounts.email_otp_utils.generate_email_otp_code', return_value='482910')
    def test_registration_creates_profile_and_logs_in(self, mock_otp):
        self.client.post(
            reverse('accounts:register'),
            {'email': 'meera@example.com'},
        )
        self.client.post(
            reverse('accounts:register_verify_otp'),
            {'otp_code': '482910'},
        )
        resp = self.client.post(
            reverse('accounts:register_complete'),
            {
                'full_name': 'Meera Devi',
                'country': 'Singapore',
                'state': 'Central',
                'city': 'Singapore',
                'skills': 'Tamil, Python',
                'interests': 'Teaching',
                'password': 'ComplexPass123!',
                'confirm_password': 'ComplexPass123!',
                'accept_terms': True,
            },
        )
        self.assertRedirects(resp, reverse('core:dashboard'))
        user = User.objects.get(email='meera@example.com')
        self.assertEqual(user.profile.country, 'Singapore')
        self.assertTrue(user.profile.email_verified)
        self.assertIn('Python', user.profile.skills)

    def test_public_profile_hides_private_email(self):
        resp = self.client.get(
            reverse('accounts:public_profile', kwargs={'username': self.seeker.username})
        )
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, self.seeker.email)
        self.assertContains(resp, 'Ananya Rao')

    def test_request_lifecycle_offers_messaging_notifications_and_reviews(self):
        # 1. Seeker creates request
        self.client.force_login(self.seeker)
        resp = self.client.post(
            reverse('requests:create'),
            {
                'category': self.category.pk,
                'title': 'Need Django deployment mentoring',
                'description': 'Looking for guidance configuring PostgreSQL and Render.',
                'country': 'India',
                'location': 'Chennai',
                'preferred_language': 'English, Tamil',
            },
        )
        help_req = HelpRequest.objects.get(title='Need Django deployment mentoring')
        self.assertRedirects(resp, reverse('requests:detail', kwargs={'pk': help_req.pk}))
        self.assertEqual(help_req.status, HelpRequest.STATUS_OPEN)

        # 2. Seeker cannot submit offer on own request
        resp = self.client.post(
            reverse('offers:submit', kwargs={'request_id': help_req.pk}),
            {'message': 'Trying to offer on my own request.'},
        )
        self.assertEqual(HelpOffer.objects.filter(help_request=help_req).count(), 0)

        # 3. Outsider cannot edit or delete seeker's request
        self.client.force_login(self.other_user)
        resp = self.client.get(reverse('requests:edit', kwargs={'pk': help_req.pk}))
        self.assertEqual(resp.status_code, 404)

        # 4. Helper submits offer & outsider submits competing offer
        self.client.force_login(self.helper)
        resp = self.client.post(
            reverse('offers:submit', kwargs={'request_id': help_req.pk}),
            {'message': 'I have deployed 10 Django apps on Render and Neon and can help!'},
        )
        help_req.refresh_from_db()
        self.assertEqual(help_req.status, HelpRequest.STATUS_OFFERS_RECEIVED)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.seeker, notification_type='offer_received'
            ).exists()
        )

        self.client.force_login(self.other_user)
        self.client.post(
            reverse('offers:submit', kwargs={'request_id': help_req.pk}),
            {'message': 'I can also assist with deployment and troubleshooting.'},
        )

        helper_offer = HelpOffer.objects.get(help_request=help_req, helper=self.helper)
        outsider_offer = HelpOffer.objects.get(help_request=help_req, helper=self.other_user)

        # 5. Non-owner cannot accept offer
        resp = self.client.post(reverse('offers:accept', kwargs={'offer_id': helper_offer.pk}))
        self.assertEqual(HelpConnection.objects.count(), 0)

        # 6. Seeker accepts helper's offer -> creates connection, rejects competing offer
        self.client.force_login(self.seeker)
        resp = self.client.post(reverse('offers:accept', kwargs={'offer_id': helper_offer.pk}))
        connection = HelpConnection.objects.get(help_request=help_req)
        self.assertRedirects(
            resp, reverse('messaging:conversation', kwargs={'connection_id': connection.pk})
        )
        helper_offer.refresh_from_db()
        outsider_offer.refresh_from_db()
        help_req.refresh_from_db()
        self.assertEqual(helper_offer.status, HelpOffer.STATUS_ACCEPTED)
        self.assertEqual(outsider_offer.status, HelpOffer.STATUS_REJECTED)
        self.assertEqual(help_req.status, HelpRequest.STATUS_HELPER_SELECTED)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.helper, notification_type='offer_accepted'
            ).exists()
        )

        # 7. Outsider cannot access private chat (403 Forbidden)
        self.client.force_login(self.other_user)
        resp = self.client.get(
            reverse('messaging:conversation', kwargs={'connection_id': connection.pk})
        )
        self.assertEqual(resp.status_code, 403)

        # 8. Seeker & Helper exchange private messages
        self.client.force_login(self.seeker)
        self.client.post(
            reverse('messaging:conversation', kwargs={'connection_id': connection.pk}),
            {'content': 'Hi Karthik! Thanks for offering to help.'},
        )
        self.assertEqual(Message.objects.filter(connection=connection).count(), 1)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.helper, notification_type='new_message'
            ).exists()
        )

        self.client.force_login(self.helper)
        resp = self.client.get(
            reverse('messaging:conversation', kwargs={'connection_id': connection.pk})
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Hi Karthik!')

        # 9. Review blocked before completion
        resp = self.client.get(reverse('reviews:leave', kwargs={'connection_id': connection.pk}))
        self.assertRedirects(resp, reverse('requests:detail', kwargs={'pk': help_req.pk}))

        # 10. Seeker marks request completed, then both exchange reviews (no duplicates)
        self.client.force_login(self.seeker)
        self.client.post(
            reverse('requests:update_status', kwargs={'pk': help_req.pk}),
            {'status': HelpRequest.STATUS_COMPLETED},
        )
        help_req.refresh_from_db()
        self.assertEqual(help_req.status, HelpRequest.STATUS_COMPLETED)

        self.client.post(
            reverse('reviews:leave', kwargs={'connection_id': connection.pk}),
            {'rating': '5', 'comment': 'Karthik explained everything clearly and patiently.'},
        )
        self.assertEqual(Review.objects.filter(connection=connection).count(), 1)
        self.assertEqual(self.helper.profile.average_rating(), 5.0)

        # Duplicate review prevented
        resp = self.client.post(
            reverse('reviews:leave', kwargs={'connection_id': connection.pk}),
            {'rating': '4', 'comment': 'Duplicate attempt should be ignored.'},
        )
        self.assertEqual(Review.objects.filter(connection=connection).count(), 1)

        # Helper rates seeker
        self.client.force_login(self.helper)
        self.client.post(
            reverse('reviews:leave', kwargs={'connection_id': connection.pk}),
            {'rating': '5', 'comment': 'Great communication and clear goals.'},
        )
        self.assertEqual(Review.objects.filter(connection=connection).count(), 2)

    def test_search_filters_and_contact_form(self):
        HelpRequest.objects.create(
            seeker=self.seeker,
            category=self.category,
            title='Python recursion tutoring',
            description='Need help understanding recursion trees in Python.',
            country='India',
        )
        resp = self.client.get(reverse('requests:browse'), {'q': 'recursion', 'country': 'India'})
        self.assertContains(resp, 'Python recursion tutoring')

        resp = self.client.get(reverse('accounts:helpers_directory'), {'skill': 'Django'})
        self.assertContains(resp, 'Karthik Vel')

        from django.core import mail
        from django.test import override_settings

        with override_settings(
            MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}},
            SUPPORT_EMAIL='thunaivansupport@gmail.com',
        ):
            mail.outbox.clear()
            self.client.post(
                reverse('core:contact'),
                {
                    'name': 'Visitor',
                    'email': 'visitor@example.com',
                    'subject': 'Appreciation',
                    'message': 'Love this global helping platform!',
                },
            )
            self.assertEqual(ContactMessage.objects.count(), 1)
            self.assertEqual(len(mail.outbox), 1)
            self.assertEqual(mail.outbox[0].to, ['thunaivansupport@gmail.com'])
            self.assertIn('Appreciation', mail.outbox[0].subject)
            self.assertEqual(mail.outbox[0].reply_to, ['Visitor <visitor@example.com>'])

    def test_admin_dashboard_permissions_and_moderation(self):
        help_req = HelpRequest.objects.create(
            seeker=self.seeker,
            category=self.category,
            title='Suspicious spam post',
            description='Spam content for moderation test verification.',
        )

        # Regular user gets 403 on admin dashboard
        self.client.force_login(self.seeker)
        resp = self.client.get(reverse('core:admin_dashboard'))
        self.assertEqual(resp.status_code, 403)

        # Helper files report
        self.client.force_login(self.helper)
        self.client.post(
            f"{reverse('core:report')}?request_id={help_req.pk}",
            {'reason': 'spam', 'details': 'This looks like promotional spam.'},
        )
        report = Report.objects.get(reported_request=help_req)

        # Admin reviews dashboard, hides reported request, adds category
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse('core:admin_dashboard'))
        self.assertEqual(resp.status_code, 200)

        self.client.post(
            reverse('core:admin_update_report', kwargs={'pk': report.pk}),
            {'action': 'hide_request', 'admin_notes': 'Confirmed spam.'},
        )
        help_req.refresh_from_db()
        report.refresh_from_db()
        self.assertFalse(help_req.is_active)
        self.assertEqual(report.status, Report.STATUS_RESOLVED)

        self.client.post(
            reverse('core:admin_categories'),
            {'name': 'Accessibility Support', 'description': 'Assistive tech tips', 'icon': 'bi-universal-access'},
        )
        self.assertTrue(HelpCategory.objects.filter(name='Accessibility Support').exists())


class ThreePortalArchitectureTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username='portal_superadmin',
            email='portal_superadmin@example.com',
            password='StrongPassword123!',
            is_staff=True,
            is_superuser=True,
        )
        self.normal_user = User.objects.create_user(
            username='portal_member',
            email='portal_member@example.com',
            password='StrongPassword123!',
        )

    def test_admin_portal_canonical_url_and_modules_protected(self):
        self.assertEqual(reverse('core:admin_dashboard'), '/admin-portal/')

        # Anonymous redirected to login
        for url_name in [
            'core:admin_dashboard',
            'core:admin_offers',
            'core:admin_activity_logs',
            'core:admin_settings',
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 302)

        # Normal user receives 403 Forbidden
        self.client.force_login(self.normal_user)
        for url_name in [
            'core:admin_dashboard',
            'core:admin_offers',
            'core:admin_activity_logs',
            'core:admin_settings',
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 403)

        # Staff admin can access Admin Portal and logs activity
        self.client.force_login(self.admin_user)
        resp = self.client.get('/admin-portal/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'THUNAIVAN Admin Portal')

        self.client.post(
            reverse('core:admin_toggle_user', args=[self.normal_user.pk])
        )
        from core.models import AdminActivityLog

        self.assertTrue(
            AdminActivityLog.objects.filter(
                actor=self.admin_user, target_id=self.normal_user.pk
            ).exists()
        )

    def test_uat_gate_protection_and_staging_banner(self):
        from django.test import override_settings

        with override_settings(
            ENVIRONMENT='uat',
            IS_UAT=True,
            UAT_ACCESS_GATE_ENABLED=True,
            UAT_ACCESS_CODE='UAT-SECRET-99',
        ):
            # Unauthenticated visitor is redirected to UAT gate
            resp = self.client.get(reverse('core:home'))
            self.assertEqual(resp.status_code, 302)
            self.assertIn('/uat-gate/', resp['Location'])

            # Invalid code rejected
            bad = self.client.post(
                reverse('core:uat_gate'), {'access_code': 'WRONG'}
            )
            self.assertEqual(bad.status_code, 200)
            self.assertContains(bad, 'Invalid UAT tester access code')

            # Valid code grants tester access and displays visible UAT Staging banner
            good = self.client.post(
                reverse('core:uat_gate'), {'access_code': 'UAT-SECRET-99'}
            )
            self.assertRedirects(good, reverse('core:home'))
            home = self.client.get(reverse('core:home'))
            self.assertContains(home, 'TESTING / STAGING')

    def test_seed_uat_data_blocks_production_and_works_in_uat(self):
        from django.core.management import CommandError, call_command
        from django.test import override_settings

        with override_settings(ENVIRONMENT='production', IS_PRODUCTION=True, IS_UAT=False):
            with self.assertRaises(CommandError):
                call_command('seed_uat_data')

        with override_settings(ENVIRONMENT='uat', IS_UAT=True, IS_PRODUCTION=False):
            call_command('seed_uat_data')
            self.assertTrue(User.objects.filter(username='uat_admin', is_staff=True).exists())
            self.assertTrue(User.objects.filter(username='uat_seeker').exists())
            self.assertTrue(User.objects.filter(username='uat_helper').exists())

    def test_brevo_ready_email_service_and_uat_prefix(self):
        from django.core import mail
        from django.test import override_settings

        from core.email_service import send_welcome_email

        with override_settings(
            MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}},
            IS_UAT=False,
        ):
            mail.outbox.clear()
            send_welcome_email(self.normal_user)
            self.assertEqual(len(mail.outbox), 1)
            self.assertEqual(mail.outbox[0].subject, 'Welcome to THUNAIVAN (துணைவன்)!')

        with override_settings(
            MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}},
            IS_UAT=True,
        ):
            mail.outbox.clear()
            send_welcome_email(self.normal_user)
            self.assertEqual(len(mail.outbox), 1)
            self.assertTrue(mail.outbox[0].subject.startswith('[UAT TEST] '))

    def test_bilingual_tamil_switcher_and_service_worker_route(self):
        sw_resp = self.client.get('/sw.js')
        self.assertEqual(sw_resp.status_code, 200)
        self.assertIn('Service-Worker-Allowed', sw_resp.headers)
        self.assertContains(sw_resp, 'thunaivan-shell-v1')

        lang_resp = self.client.post(
            reverse('core:set_language'),
            {'lang': 'ta', 'next': '/'},
            follow=True,
        )
        self.assertEqual(lang_resp.status_code, 200)
        self.assertContains(lang_resp, 'நேரடி உதவி')

        # Switch back to English cleanly
        en_resp = self.client.post(
            reverse('core:set_language'),
            {'lang': 'en', 'next': '/'},
            follow=True,
        )
        self.assertContains(en_resp, 'Live Help')
