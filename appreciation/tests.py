from datetime import date

from django.contrib.auth.models import User
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from offers.models import HelpConnection, HelpOffer
from requests.models import HelpCategory, HelpRequest

from .models import (
    AchievementAuditLog,
    AchievementLevel,
    AchievementNotification,
    AppreciationCertificate,
    ImpactStory,
    MonthlyRecognition,
    UserAchievement,
    UserContribution,
)
from .services import get_user_impact_summary, verify_and_record_contribution


class CommunityImpactAndAppreciationTests(TestCase):
    def setUp(self):
        self.category = HelpCategory.objects.first()
        self.seeker = User.objects.create_user(
            username='imp_seeker',
            email='imp_seeker@example.com',
            password='StrongPassword123!',
            first_name='Lakshmi',
        )
        self.helper = User.objects.create_user(
            username='imp_helper',
            email='imp_helper@example.com',
            password='StrongPassword123!',
            first_name='Surya',
        )
        self.outsider = User.objects.create_user(
            username='imp_outsider',
            email='imp_outsider@example.com',
            password='StrongPassword123!',
            first_name='Nisha',
        )
        self.admin_user = User.objects.create_user(
            username='imp_admin',
            email='imp_admin@example.com',
            password='StrongPassword123!',
            is_staff=True,
            is_superuser=True,
        )

    def _create_connected_request(self, title='Help Request', service_type='free'):
        req = HelpRequest.objects.create(
            seeker=self.seeker,
            category=self.category,
            service_type=service_type,
            title=title,
            description='Detailed request description with sufficient length.',
            status=HelpRequest.STATUS_IN_PROGRESS,
        )
        offer = HelpOffer.objects.create(
            help_request=req,
            helper=self.helper,
            message='I can help with this request!',
            status=HelpOffer.STATUS_ACCEPTED,
        )
        HelpConnection.objects.create(
            help_request=req,
            offer=offer,
            seeker=self.seeker,
            helper=self.helper,
        )
        return req

    def _complete_and_verify_via_views(self, req):
        self.client.force_login(self.seeker)
        self.client.post(
            reverse('requests:update_status', kwargs={'pk': req.pk}),
            {'status': HelpRequest.STATUS_COMPLETED},
        )
        self.client.force_login(self.helper)
        self.client.post(reverse('requests:confirm_completion', kwargs={'pk': req.pk}))

    def test_01_first_free_help_earns_level_1_and_star_award(self):
        req = self._create_connected_request('First free study session', service_type='free')
        self._complete_and_verify_via_views(req)

        self.assertEqual(UserContribution.objects.filter(helper=self.helper).count(), 1)
        contrib = UserContribution.objects.get(help_request=req)
        self.assertEqual(contrib.service_type, 'free')
        self.assertTrue(
            UserAchievement.objects.filter(
                user=self.helper, level__level_number=1, is_revoked=False
            ).exists()
        )
        self.assertTrue(
            AchievementNotification.objects.filter(
                user=self.helper,
                title='THUNAIVAN STAR – Community Appreciation Award',
            ).exists()
        )

    def test_02_first_paid_help_counts_equally(self):
        req = self._create_connected_request('First paid mentoring session', service_type='paid')
        self._complete_and_verify_via_views(req)

        contrib = UserContribution.objects.get(help_request=req)
        self.assertEqual(contrib.service_type, 'paid')
        self.assertTrue(
            UserAchievement.objects.filter(
                user=self.helper, level__level_number=1, is_revoked=False
            ).exists()
        )

    def test_03_mixed_free_and_paid_reach_level_2(self):
        for i in range(3):
            self._complete_and_verify_via_views(
                self._create_connected_request(f'Free help {i}', service_type='free')
            )
        for i in range(2):
            self._complete_and_verify_via_views(
                self._create_connected_request(f'Paid help {i}', service_type='paid')
            )

        summary = get_user_impact_summary(self.helper)
        self.assertEqual(summary['total_contributions'], 5)
        self.assertEqual(summary['free_contributions'], 3)
        self.assertEqual(summary['paid_contributions'], 2)
        self.assertEqual(summary['current_achievement'].level.level_number, 2)
        self.assertEqual(summary['current_achievement'].level.title, 'Community Supporter')

    def test_04_reaching_all_five_achievement_levels(self):
        for i in range(50):
            stype = 'free' if i % 2 == 0 else 'paid'
            req = self._create_connected_request(f'Verified help #{i + 1}', service_type=stype)
            req.status = HelpRequest.STATUS_COMPLETED
            req.requester_confirmed_completion = True
            req.helper_confirmed_completion = True
            req.save()
            verify_and_record_contribution(req)

        earned_levels = list(
            UserAchievement.objects.filter(user=self.helper, is_revoked=False)
            .values_list('level__level_number', flat=True)
            .order_by('level__level_number')
        )
        self.assertEqual(earned_levels, [1, 2, 3, 4, 5])
        summary = get_user_impact_summary(self.helper)
        self.assertEqual(summary['current_achievement'].level.title, 'Global Helping Star')

    def test_05_and_06_cancelled_and_unverified_requests_do_not_count(self):
        # Cancelled request
        cancelled_req = self._create_connected_request('Cancelled task')
        self.client.force_login(self.seeker)
        self.client.post(
            reverse('requests:update_status', kwargs={'pk': cancelled_req.pk}),
            {'status': HelpRequest.STATUS_CANCELLED},
        )
        self.client.force_login(self.helper)
        self.client.post(
            reverse('requests:confirm_completion', kwargs={'pk': cancelled_req.pk})
        )
        self.assertEqual(UserContribution.objects.count(), 0)

        # Completed by seeker only, without helper confirmation (unverified)
        unverified_req = self._create_connected_request('Only seeker confirmed')
        self.client.force_login(self.seeker)
        self.client.post(
            reverse('requests:update_status', kwargs={'pk': unverified_req.pk}),
            {'status': HelpRequest.STATUS_COMPLETED},
        )
        self.assertEqual(UserContribution.objects.count(), 0)

    def test_07_duplicate_contribution_and_certificate_prevention(self):
        req = self._create_connected_request('Single credit check')
        self._complete_and_verify_via_views(req)
        self.assertEqual(UserContribution.objects.filter(help_request=req).count(), 1)

        # Attempting to verify again returns None and does not duplicate
        self.assertIsNone(verify_and_record_contribution(req))
        self.assertEqual(UserContribution.objects.filter(help_request=req).count(), 1)

        # Active certificate uniqueness enforced at DB level
        ua = UserAchievement.objects.get(user=self.helper, level__level_number=1)
        with self.assertRaises(IntegrityError):
            AppreciationCertificate.objects.create(
                user=self.helper,
                user_achievement=ua,
                level=ua.level,
                recipient_name='Surya',
                total_contributions=1,
                free_contributions=1,
                paid_contributions=0,
                is_active=True,
            )

    def test_08_and_09_certificate_pdf_download_and_verification(self):
        req = self._create_connected_request('Certificate generation check')
        self._complete_and_verify_via_views(req)

        cert = AppreciationCertificate.objects.get(user=self.helper, is_active=True)

        # Outsider cannot download another user's certificate
        self.client.force_login(self.outsider)
        resp_forbidden = self.client.get(
            reverse('appreciation:download_certificate', kwargs={'certificate_id': cert.certificate_id})
        )
        self.assertEqual(resp_forbidden.status_code, 403)

        # Helper can download PDF certificate
        self.client.force_login(self.helper)
        resp_pdf = self.client.get(
            reverse('appreciation:download_certificate', kwargs={'certificate_id': cert.certificate_id})
        )
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertEqual(resp_pdf['Content-Type'], 'application/pdf')
        self.assertTrue(resp_pdf.content.startswith(b'%PDF-'))

        # Public verification works
        self.client.logout()
        resp_verify = self.client.get(
            reverse('appreciation:verify_certificate'), {'cert': cert.certificate_id}
        )
        self.assertEqual(resp_verify.status_code, 200)
        self.assertContains(resp_verify, 'Authentic THUNAIVAN Certificate')
        self.assertContains(resp_verify, cert.certificate_id)

        # Invalid certificate shows not found
        resp_missing = self.client.get(
            reverse('appreciation:verify_certificate'), {'cert': 'THN-INVALID999'}
        )
        self.assertContains(resp_missing, 'Not Found')

    def test_10_celebration_appears_once_on_new_level(self):
        req = self._create_connected_request('Celebration check')
        self._complete_and_verify_via_views(req)

        self.client.force_login(self.helper)
        first_visit = self.client.get(reverse('core:dashboard'))
        self.assertContains(first_visit, 'achievement-celebration-overlay')
        self.assertContains(first_visit, 'First Helping Hand')

        # Revisit should NOT display celebration again
        second_visit = self.client.get(reverse('core:dashboard'))
        self.assertNotContains(second_visit, 'achievement-celebration-overlay')

    def test_11_private_impact_profile_hides_details(self):
        req = self._create_connected_request('Privacy check')
        self._complete_and_verify_via_views(req)

        self.helper.profile.is_impact_public = False
        self.helper.profile.save()

        self.client.force_login(self.outsider)
        resp = self.client.get(
            reverse('accounts:public_profile', kwargs={'username': self.helper.username})
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'This member keeps their Community Impact details private.')
        self.assertNotContains(resp, 'First Helping Hand')

    def test_12_and_13_unauthorized_blocking_and_admin_management(self):
        req = self._create_connected_request('Admin moderation check')
        self._complete_and_verify_via_views(req)
        contrib = UserContribution.objects.get(help_request=req)
        ua = UserAchievement.objects.get(user=self.helper, level__level_number=1)

        # Unauthorized user blocked from admin appreciation tools
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('appreciation:admin_dashboard')).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('appreciation:admin_revoke_achievement', kwargs={'pk': ua.pk})
            ).status_code,
            403,
        )

        # Admin configures threshold, revokes achievement with audit log, moderates story & monthly recognition
        self.client.force_login(self.admin_user)
        lvl2 = AchievementLevel.objects.get(level_number=2)
        self.client.post(
            reverse('appreciation:admin_edit_level', kwargs={'pk': lvl2.pk}),
            {
                'title': lvl2.title,
                'min_contributions': 6,
                'badge_style': lvl2.badge_style,
                'description': lvl2.description,
                'congratulatory_message': lvl2.congratulatory_message,
                'is_active': True,
            },
        )
        lvl2.refresh_from_db()
        self.assertEqual(lvl2.min_contributions, 6)

        # Story workflow: requires seeker permission + helper permission + admin approval
        self.client.force_login(self.seeker)
        self.client.post(
            reverse('appreciation:submit_story', kwargs={'contribution_id': contrib.pk}),
            {
                'thank_you_message': 'Surya was extraordinarily patient and helpful!',
                'seeker_permission_granted': True,
            },
        )
        story = ImpactStory.objects.get(contribution=contrib)

        # Not visible on Impact Wall before helper consent + admin approval
        wall_before = self.client.get(reverse('appreciation:impact_wall'))
        self.assertNotContains(wall_before, 'extraordinarily patient')

        self.client.force_login(self.helper)
        self.client.post(reverse('appreciation:story_consent', kwargs={'pk': story.pk}))

        self.client.force_login(self.admin_user)
        self.client.post(
            reverse('appreciation:admin_moderate_story', kwargs={'pk': story.pk}),
            {'action': 'approve'},
        )
        wall_after = self.client.get(reverse('appreciation:impact_wall'))
        self.assertContains(wall_after, 'extraordinarily patient')

        # Monthly recognition
        self.client.post(
            reverse('appreciation:admin_add_monthly'),
            {
                'month': date.today().replace(day=1).isoformat(),
                'recognition_type': MonthlyRecognition.TYPE_HELPER_OF_MONTH,
                'user': self.helper.pk,
                'title': 'December Community Star',
                'summary': 'Recognized for consistent peer support.',
                'is_published': True,
            },
        )
        self.assertTrue(MonthlyRecognition.objects.filter(user=self.helper).exists())

        # Revoke achievement -> audit log created & certificate deactivated
        self.client.post(
            reverse('appreciation:admin_revoke_achievement', kwargs={'pk': ua.pk}),
            {'reason': 'Test audit revocation'},
        )
        ua.refresh_from_db()
        self.assertTrue(ua.is_revoked)
        self.assertTrue(
            AchievementAuditLog.objects.filter(
                target_user=self.helper, reason='Test audit revocation'
            ).exists()
        )
        cert = AppreciationCertificate.objects.get(user_achievement=ua)
        self.assertFalse(cert.is_active)
