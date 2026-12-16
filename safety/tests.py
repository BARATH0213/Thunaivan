from datetime import timedelta
from decimal import Decimal
import shutil

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from messaging.models import Message
from notifications.models import AdminNotification, Notification
from offers.models import HelpConnection, HelpOffer
from requests.models import HelpCategory, HelpRequest

from .models import (
    AccountBan,
    EmergencyContactConfig,
    ModerationAuditLog,
    ModeratorRole,
    ReportEvidence,
    SafetyCheckIn,
    TrustedContact,
    UserAppeal,
    UserBlock,
    UserReport,
    UserRestriction,
)
from .services import expire_user_restrictions


class TrustSafetyAndModerationTests(TestCase):
    def setUp(self):
        self.category = HelpCategory.objects.first()

        self.user_a = User.objects.create_user(
            username='safety_alice',
            email='alice@example.com',
            password='StrongPassword123!',
            first_name='Alice',
        )
        self.user_a.profile.country = 'India'
        self.user_a.profile.save()

        self.user_b = User.objects.create_user(
            username='safety_bob',
            email='bob@example.com',
            password='StrongPassword123!',
            first_name='Bob',
        )

        self.user_c = User.objects.create_user(
            username='safety_carol',
            email='carol@example.com',
            password='StrongPassword123!',
            first_name='Carol',
        )

        self.mod_1 = User.objects.create_user(
            username='mod_one',
            email='mod1@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        ModeratorRole.objects.create(
            user=self.mod_1, role=ModeratorRole.ROLE_SAFETY_MODERATOR
        )

        self.senior_mod = User.objects.create_user(
            username='senior_mod',
            email='senior@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        ModeratorRole.objects.create(
            user=self.senior_mod, role=ModeratorRole.ROLE_SENIOR_MODERATOR
        )

        self.support_admin = User.objects.create_user(
            username='support_admin',
            email='support@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        ModeratorRole.objects.create(
            user=self.support_admin,
            role=ModeratorRole.ROLE_SUPPORT_ADMIN,
            can_view_confidential_evidence=False,
        )

        self.help_req = HelpRequest.objects.create(
            seeker=self.user_a,
            category=self.category,
            title='Python mentoring session',
            description='Need guidance debugging a Django form.',
            status=HelpRequest.STATUS_IN_PROGRESS,
        )
        self.offer = HelpOffer.objects.create(
            help_request=self.help_req,
            helper=self.user_b,
            message='Happy to help with Django forms.',
            status=HelpOffer.STATUS_ACCEPTED,
        )
        self.connection = HelpConnection.objects.create(
            help_request=self.help_req,
            offer=self.offer,
            seeker=self.user_a,
            helper=self.user_b,
        )

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        ev_dir = getattr(settings, 'PRIVATE_EVIDENCE_ROOT', None)
        if ev_dir and ev_dir.exists():
            shutil.rmtree(ev_dir, ignore_errors=True)

    # --- Reporting Tests ---

    def test_report_submission_self_block_duplicate_evidence_and_privacy(self):
        self.client.force_login(self.user_a)

        # Cannot report self
        resp_self = self.client.get(
            f"{reverse('safety:report_user')}?user_id={self.user_a.pk}"
        )
        self.assertRedirects(resp_self, reverse('core:dashboard'))

        # Submit Level 1 report with confidential evidence
        evidence = SimpleUploadedFile(
            'note.txt', b'Chat transcript excerpt', content_type='text/plain'
        )
        resp = self.client.post(
            reverse('safety:report_user'),
            {
                'user_id': self.user_b.pk,
                'request_id': self.help_req.pk,
                'category': 'inappropriate_behaviour',
                'incident_description': 'User used rude language during our mentoring call.',
                'immediate_safety_concern': False,
                'evidence_file': evidence,
            },
        )
        self.assertRedirects(resp, reverse('safety:my_reports'))

        report = UserReport.objects.get(reporter=self.user_a, reported_user=self.user_b)
        self.assertTrue(report.incident_id.startswith('THU-'))
        self.assertEqual(report.moderation_level, 1)
        self.assertTrue(
            AdminNotification.objects.filter(
                title__contains=report.incident_id
            ).exists()
        )
        # Level 1 normal report does NOT auto-suspend or ban
        self.user_b.refresh_from_db()
        self.assertTrue(self.user_b.is_active)
        self.assertEqual(AccountBan.objects.count(), 0)

        # Duplicate report for same interaction prevented
        resp_dup = self.client.post(
            reverse('safety:report_user'),
            {
                'user_id': self.user_b.pk,
                'request_id': self.help_req.pk,
                'category': 'inappropriate_behaviour',
                'incident_description': 'Duplicate submission for the same call.',
                'immediate_safety_concern': False,
            },
        )
        self.assertEqual(resp_dup.status_code, 200)
        self.assertEqual(UserReport.objects.count(), 1)

        # Evidence stored outside MEDIA_ROOT and protected from normal users & unauthorized Support Admin
        ev = ReportEvidence.objects.get(report=report)
        self.assertNotIn(str(settings.MEDIA_ROOT), ev.file.path)

        self.client.force_login(self.user_b)
        self.assertEqual(
            self.client.get(reverse('safety:admin_trust_dashboard')).status_code, 403
        )
        self.assertEqual(
            self.client.get(
                reverse('safety:download_evidence', kwargs={'evidence_id': ev.pk})
            ).status_code,
            403,
        )

        self.client.force_login(self.support_admin)
        self.assertEqual(
            self.client.get(
                reverse('safety:download_evidence', kwargs={'evidence_id': ev.pk})
            ).status_code,
            403,
        )

        # Authorized Safety Moderator can investigate & access evidence (audit logged)
        self.client.force_login(self.mod_1)
        inv = self.client.get(
            reverse('safety:admin_report_detail', kwargs={'pk': report.pk})
        )
        self.assertEqual(inv.status_code, 200)
        dl = self.client.get(
            reverse('safety:download_evidence', kwargs={'evidence_id': ev.pk})
        )
        self.assertEqual(dl.status_code, 200)
        dl.close()
        self.assertTrue(
            ModerationAuditLog.objects.filter(
                action='Evidence Accessed', incident_id=report.incident_id
            ).exists()
        )

        # Status update notifies reporter
        self.client.post(
            reverse('safety:admin_report_detail', kwargs={'pk': report.pk}),
            {
                'action': 'update_status',
                'status': UserReport.STATUS_UNDER_REVIEW,
                'notes': 'Investigating incident.',
                'public_status_note': 'Under active review by Safety Moderator.',
            },
        )
        report.refresh_from_db()
        self.assertEqual(report.status, UserReport.STATUS_UNDER_REVIEW)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.user_a, notification_type='report_update'
            ).exists()
        )

    # --- Level 2 Protective Separation, Blocking & Nearby Revocation ---

    def test_level_2_protective_separation_blocking_and_location_revocation(self):
        nearby_req = HelpRequest.objects.create(
            seeker=self.user_a,
            category=self.category,
            title='Nearby laptop setup',
            description='Need quick local help.',
            is_nearby_request=True,
            latitude=Decimal('13.082700'),
            longitude=Decimal('80.270700'),
            location_consent_given=True,
            location_sharing_active=True,
            accepted_helper=self.user_b,
            status=HelpRequest.STATUS_HELPER_ACCEPTED,
        )

        self.client.force_login(self.user_a)
        self.client.post(
            reverse('safety:report_user'),
            {
                'user_id': self.user_b.pk,
                'request_id': nearby_req.pk,
                'category': 'harassment',
                'incident_description': 'Repeated threatening messages during nearby help.',
                'immediate_safety_concern': True,
            },
        )

        # Protective separation applied & GPS cleared immediately
        nearby_req.refresh_from_db()
        self.assertFalse(nearby_req.location_sharing_active)
        self.assertIsNone(nearby_req.latitude)
        self.assertTrue(
            UserBlock.objects.filter(
                blocker=self.user_a, blocked=self.user_b, is_protective_separation=True
            ).exists()
        )

        # Blocked helper cannot access private chat or submit new offers
        self.client.force_login(self.user_b)
        chat_resp = self.client.get(
            reverse('messaging:conversation', kwargs={'connection_id': self.connection.pk})
        )
        self.assertEqual(chat_resp.status_code, 403)

        open_req = HelpRequest.objects.create(
            seeker=self.user_a,
            category=self.category,
            title='Another open request',
            description='Need guidance with resume formatting.',
            status=HelpRequest.STATUS_OPEN,
        )
        self.client.post(
            reverse('offers:submit', kwargs={'request_id': open_req.pk}),
            {'message': 'Trying to offer while blocked.'},
        )
        self.assertEqual(HelpOffer.objects.filter(help_request=open_req).count(), 0)

    # --- Temporary Restriction Expiry, Session Revocation & Two-Moderator Permanent Ban ---

    def test_restrictions_expire_and_permanent_ban_requires_two_approvals(self):
        report = UserReport.objects.create(
            incident_id='THU-2026-00050',
            reporter=self.user_a,
            reported_user=self.user_b,
            category='threatening_behaviour',
            incident_description='Serious threat documented.',
            moderation_level=2,
            priority=UserReport.PRIORITY_HIGH,
        )

        # Log user_b in to create an active session
        self.client.force_login(self.user_b)
        self.assertTrue(self.client.session.session_key)

        # Apply temporary full suspension -> disables login & revokes active sessions
        self.client.force_login(self.mod_1)
        self.client.post(
            reverse('safety:admin_apply_restriction', kwargs={'report_id': report.pk}),
            {
                'restriction_type': UserRestriction.TYPE_FULL_SUSPENSION,
                'reason': 'Temporary safety pause during investigation.',
                'duration_days': 3,
            },
        )
        self.user_b.refresh_from_db()
        self.assertFalse(self.user_b.is_active)

        # Simulate expiry -> restores account access automatically
        rest = UserRestriction.objects.get(user=self.user_b)
        rest.expires_at = timezone.now() - timedelta(minutes=5)
        rest.save()
        expire_user_restrictions(self.user_b)
        self.user_b.refresh_from_db()
        self.assertTrue(self.user_b.is_active)

        # Permanent ban requested by mod_1 -> stays pending until 2nd moderator approves
        self.client.post(
            reverse('safety:admin_request_ban', kwargs={'report_id': report.pk}),
            {
                'investigation_outcome': 'Violation Established',
                'reason': 'Substantiated repeated severe threats.',
                'evidence_references': 'Chat logs and report THU-2026-00050',
            },
        )
        ban = AccountBan.objects.get(user=self.user_b)
        self.assertEqual(ban.status, AccountBan.STATUS_PENDING_APPROVAL)
        self.user_b.refresh_from_db()
        self.assertTrue(self.user_b.is_active)

        # Same moderator cannot self-approve
        self.client.post(
            reverse('safety:admin_approve_ban', kwargs={'ban_id': ban.pk})
        )
        ban.refresh_from_db()
        self.assertEqual(ban.status, AccountBan.STATUS_PENDING_APPROVAL)

        # Senior Moderator approves -> permanent ban activates, user_b cannot log in
        self.client.force_login(self.senior_mod)
        self.client.post(
            reverse('safety:admin_approve_ban', kwargs={'ban_id': ban.pk})
        )
        ban.refresh_from_db()
        self.assertEqual(ban.status, AccountBan.STATUS_ACTIVE)
        self.user_b.refresh_from_db()
        self.assertFalse(self.user_b.is_active)

        self.client.logout()
        login_resp = self.client.post(
            reverse('accounts:login'),
            {'username': 'safety_bob', 'password': 'StrongPassword123!'},
        )
        self.assertEqual(login_resp.status_code, 200)
        self.assertContains(login_resp, 'permanently banned')

        # Banned user can submit an appeal via /safety/appeal-access/ & Senior Mod can accept -> restores access
        self.client.post(
            reverse('safety:appeal_access'),
            {
                'email': 'bob@example.com',
                'password': 'StrongPassword123!',
                'incident_id_input': report.incident_id,
                'appeal_reason': 'Clarification and new context',
                'additional_explanation': 'Requesting independent review of the decision.',
            },
        )
        appeal = UserAppeal.objects.get(appellant=self.user_b)

        self.client.force_login(self.senior_mod)
        self.client.post(
            reverse('safety:admin_decide_appeal', kwargs={'appeal_id': appeal.pk}),
            {
                'status': UserAppeal.STATUS_ACCEPTED,
                'decision_notes': 'Overturned after independent review.',
            },
        )
        self.user_b.refresh_from_db()
        ban.refresh_from_db()
        self.assertTrue(self.user_b.is_active)
        self.assertEqual(ban.status, AccountBan.STATUS_OVERTURNED)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.user_b, notification_type='appeal_update'
            ).exists()
        )

    # --- Fake & Malicious Reporting Prevention ---

    def test_fake_and_coordinated_reporting_flagged_without_auto_ban(self):
        # Multiple unrelated users with zero prior interaction report user_c within 2 hours
        for idx, reporter in enumerate([self.user_a, self.user_b, self.mod_1], start=1):
            self.client.force_login(reporter)
            self.client.post(
                reverse('safety:report_user'),
                {
                    'user_id': self.user_c.pk,
                    'category': 'fraud_or_scam',
                    'incident_description': f'Suspicious coordinated claim #{idx} without prior interaction.',
                },
            )

        # User C is NOT automatically banned despite 3 reports!
        self.user_c.refresh_from_db()
        self.assertTrue(self.user_c.is_active)
        self.assertEqual(AccountBan.objects.filter(user=self.user_c).count(), 0)

        # Suspicious reporting pattern flagged privately for moderators
        flagged = UserReport.objects.filter(
            reported_user=self.user_c, suspicious_pattern_flag=True
        )
        self.assertTrue(flagged.exists())
        self.assertTrue(
            AdminNotification.objects.filter(
                notification_type=AdminNotification.TYPE_SUSPICIOUS_REPORTING
            ).exists()
        )

        # Unsubstantiated report without evidence is NOT automatically marked fabricated
        first_rep = UserReport.objects.filter(reported_user=self.user_c).first()
        self.assertFalse(first_rep.is_fabricated_malicious)

        # Moderator can investigate & separately flag a deliberately fabricated report
        self.client.force_login(self.senior_mod)
        self.client.post(
            reverse('safety:admin_report_detail', kwargs={'pk': first_rep.pk}),
            {
                'action': 'mark_fabricated',
                'notes': 'Confirmed fabricated after investigating interaction logs.',
            },
        )
        first_rep.refresh_from_db()
        self.assertTrue(first_rep.is_fabricated_malicious)
        self.assertEqual(first_rep.status, UserReport.STATUS_NOT_SUBSTANTIATED)

    # --- Safety Centre: Emergency Helplines, Trusted Contacts & Check-Ins ---

    def test_safety_centre_emergency_trusted_contacts_and_checkin(self):
        self.assertTrue(
            EmergencyContactConfig.objects.filter(country='India', phone_number='112').exists()
        )
        self.client.force_login(self.user_a)

        centre = self.client.get(reverse('safety:centre'))
        self.assertEqual(centre.status_code, 200)
        self.assertContains(centre, 'tel:112')
        self.assertContains(centre, 'tel:1930')

        # Add trusted contact & start check-in
        self.client.post(
            reverse('safety:add_trusted_contact'),
            {
                'name': 'Mom',
                'relationship': 'Parent',
                'email': 'mom@example.com',
                'phone_number': '+919876543210',
                'notify_on_checkin_miss': True,
            },
        )
        self.assertEqual(TrustedContact.objects.filter(user=self.user_a).count(), 1)

        self.client.post(
            reverse('safety:start_checkin'),
            {'duration_minutes': 30, 'note': 'Helping nearby'},
        )
        ci = SafetyCheckIn.objects.get(user=self.user_a)
        ci.due_at = timezone.now() - timedelta(minutes=2)
        ci.save()

        # Visiting Safety Centre triggers overdue missed check-in processing
        self.client.get(reverse('safety:centre'))
        ci.refresh_from_db()
        self.assertEqual(ci.status, SafetyCheckIn.STATUS_MISSED_NOTIFIED)
