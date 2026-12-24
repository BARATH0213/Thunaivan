from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from notifications.models import Notification
from offers.models import HelpConnection

from .models import HelpCategory, HelpRequest, NearbyHelpConfig, NearbyHelperAlert
from .nearby_utils import (
    expand_nearby_search,
    find_nearby_helpers,
    haversine_km,
    validate_coordinates,
)


class NearbyHelpAndGpsTests(TestCase):
    def setUp(self):
        self.category = HelpCategory.objects.first()
        self.other_category = HelpCategory.objects.last()

        # Requester in Chennai (~13.0827, 80.2707)
        self.seeker = User.objects.create_user(
            username='nearby_seeker',
            email='seeker_gps@example.com',
            password='StrongPassword123!',
            first_name='Priya',
        )

        # Nearby online helper ~1.4 km away (13.0920, 80.2800)
        self.helper_near = User.objects.create_user(
            username='helper_near',
            email='helper_near@example.com',
            password='StrongPassword123!',
            first_name='Arun',
        )
        p_near = self.helper_near.profile
        p_near.is_available_for_nearby_help = True
        p_near.nearby_status = Profile.NEARBY_STATUS_ONLINE
        p_near.service_radius_km = 5
        p_near.preferred_service_area = 'Parrys Corner'
        p_near.latitude = Decimal('13.092000')
        p_near.longitude = Decimal('80.280000')
        p_near.share_approx_location_on_map = True
        p_near.save()

        # Second nearby online helper ~2.1 km away (13.0650, 80.2620)
        self.helper_second = User.objects.create_user(
            username='helper_second',
            email='helper_second@example.com',
            password='StrongPassword123!',
            first_name='Divya',
        )
        p_sec = self.helper_second.profile
        p_sec.is_available_for_nearby_help = True
        p_sec.nearby_status = Profile.NEARBY_STATUS_ONLINE
        p_sec.service_radius_km = 10
        p_sec.latitude = Decimal('13.065000')
        p_sec.longitude = Decimal('80.262000')
        p_sec.save()

        # Far helper (~15 km away)
        self.helper_far = User.objects.create_user(
            username='helper_far',
            email='helper_far@example.com',
            password='StrongPassword123!',
            first_name='Vikram',
        )
        p_far = self.helper_far.profile
        p_far.is_available_for_nearby_help = True
        p_far.nearby_status = Profile.NEARBY_STATUS_ONLINE
        p_far.service_radius_km = 20
        p_far.latitude = Decimal('13.200000')
        p_far.longitude = Decimal('80.270700')
        p_far.save()

        # Offline helper right next door
        self.helper_offline = User.objects.create_user(
            username='helper_offline',
            email='helper_offline@example.com',
            password='StrongPassword123!',
        )
        p_off = self.helper_offline.profile
        p_off.is_available_for_nearby_help = True
        p_off.nearby_status = Profile.NEARBY_STATUS_OFFLINE
        p_off.latitude = Decimal('13.083000')
        p_off.longitude = Decimal('80.271000')
        p_off.save()

    def test_coordinate_validation_and_haversine(self):
        lat, lon = validate_coordinates('13.0827', '80.2707')
        self.assertEqual(lat, Decimal('13.082700'))
        self.assertEqual(lon, Decimal('80.270700'))

        bad_lat, bad_lon = validate_coordinates('95.0', '200.0')
        self.assertIsNone(bad_lat)
        self.assertIsNone(bad_lon)

        dist = haversine_km(13.0827, 80.2707, 13.0920, 80.2800)
        self.assertGreater(dist, 1.0)
        self.assertLess(dist, 2.0)

    def test_nearby_helper_discovery_respects_radius_status_and_privacy(self):
        matches_5km = find_nearby_helpers(
            13.0827, 80.2707, radius_km=5, category=self.category, exclude_user=self.seeker
        )
        matched_usernames = [p.user.username for p, _ in matches_5km]
        self.assertIn('helper_near', matched_usernames)
        self.assertIn('helper_second', matched_usernames)
        self.assertNotIn('helper_far', matched_usernames)
        self.assertNotIn('helper_offline', matched_usernames)

        # Discovery JSON returns count and anonymized (2-decimal) approx coordinates only when opted in
        self.client.force_login(self.seeker)
        resp = self.client.get(
            reverse('requests:nearby_discover'),
            {'lat': '13.0827', 'lng': '80.2707', 'radius': '5'},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['helpers_count'], 2)
        self.assertEqual(len(data['approx_helpers']), 1)
        self.assertEqual(data['approx_helpers'][0]['lat'], 13.09)
        self.assertEqual(data['approx_helpers'][0]['lng'], 80.28)

    def test_helper_nearby_settings_and_clear_location(self):
        no_loc_user = User.objects.create_user(
            username='no_loc_helper',
            email='noloc@example.com',
            password='StrongPassword123!',
        )
        self.client.force_login(no_loc_user)
        # Enabling without coordinates should fail validation
        resp = self.client.post(
            reverse('accounts:nearby_settings'),
            {
                'is_available_for_nearby_help': True,
                'nearby_status': Profile.NEARBY_STATUS_ONLINE,
                'service_radius_km': 5,
                'preferred_service_area': 'Central',
                'latitude': '',
                'longitude': '',
            },
        )
        self.assertEqual(resp.status_code, 200)
        no_loc_user.profile.refresh_from_db()
        self.assertFalse(no_loc_user.profile.is_available_for_nearby_help)

        # Clear saved location deletes coordinates and disables availability
        self.client.force_login(self.helper_near)
        resp = self.client.post(reverse('accounts:nearby_clear_location'))
        self.assertRedirects(resp, reverse('accounts:nearby_settings'))
        self.helper_near.profile.refresh_from_db()
        self.assertIsNone(self.helper_near.profile.latitude)
        self.assertIsNone(self.helper_near.profile.longitude)
        self.assertFalse(self.helper_near.profile.is_available_for_nearby_help)
        self.assertEqual(self.helper_near.profile.nearby_status, Profile.NEARBY_STATUS_OFFLINE)

    def test_nearby_request_creation_privacy_acceptance_and_google_maps(self):
        self.client.force_login(self.seeker)

        # Missing consent or invalid coords rejected
        resp = self.client.post(
            reverse('requests:request_nearby'),
            {
                'category': self.category.pk,
                'title': 'Need laptop Wi-Fi troubleshooting nearby',
                'description': 'Laptop refuses to connect to Wi-Fi after update.',
                'search_radius_km': 5,
                'urgency_level': 'medium',
                'latitude': '13.082700',
                'longitude': '80.270700',
                'location_consent_given': False,
            },
        )
        self.assertEqual(HelpRequest.objects.filter(is_nearby_request=True).count(), 0)

        # Valid submission with consent notifies nearby helpers
        resp = self.client.post(
            reverse('requests:request_nearby'),
            {
                'category': self.category.pk,
                'title': 'Need laptop Wi-Fi troubleshooting nearby',
                'description': 'Laptop refuses to connect to Wi-Fi after update.',
                'search_radius_km': 5,
                'urgency_level': 'medium',
                'latitude': '13.082700',
                'longitude': '80.270700',
                'location_consent_given': True,
            },
        )
        req = HelpRequest.objects.get(title='Need laptop Wi-Fi troubleshooting nearby')
        self.assertRedirects(resp, reverse('requests:detail', kwargs={'pk': req.pk}))
        self.assertEqual(req.status, HelpRequest.STATUS_HELPERS_NOTIFIED)
        self.assertTrue(req.location_sharing_active)

        # Notifications do NOT expose exact coordinates
        notif = Notification.objects.get(
            recipient=self.helper_near, notification_type='nearby_help_alert'
        )
        self.assertNotIn('13.082700', notif.message)
        self.assertNotIn('80.270700', notif.message)

        # Before acceptance, notified helper CANNOT see exact coordinates or Google Maps URL
        self.client.force_login(self.helper_near)
        resp = self.client.get(reverse('requests:detail', kwargs={'pk': req.pk}))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, '13.082700')
        self.assertNotContains(resp, 'Navigate to Help Location')

        # Unrelated user CANNOT see exact coordinates
        self.client.force_login(self.helper_far)
        resp = self.client.get(reverse('requests:detail', kwargs={'pk': req.pk}))
        self.assertNotContains(resp, '13.082700')

        # First helper accepts -> gets exact coordinates + Google Maps URL + HelpConnection
        self.client.force_login(self.helper_near)
        resp = self.client.post(reverse('requests:nearby_accept', kwargs={'pk': req.pk}))
        self.assertRedirects(resp, reverse('requests:detail', kwargs={'pk': req.pk}))

        req.refresh_from_db()
        self.assertEqual(req.status, HelpRequest.STATUS_HELPER_ACCEPTED)
        self.assertEqual(req.accepted_helper, self.helper_near)
        self.assertTrue(HelpConnection.objects.filter(help_request=req).exists())

        resp = self.client.get(reverse('requests:detail', kwargs={'pk': req.pk}))
        self.assertContains(resp, 'Navigate to Help Location')
        self.assertContains(
            resp,
            'https://www.google.com/maps/dir/?api=1&amp;destination=13.082700,80.270700&amp;travelmode=driving',
        )

        # Second helper cannot simultaneously accept
        self.client.force_login(self.helper_second)
        self.client.post(reverse('requests:nearby_accept', kwargs={'pk': req.pk}))
        req.refresh_from_db()
        self.assertEqual(req.accepted_helper, self.helper_near)
        resp = self.client.get(reverse('requests:detail', kwargs={'pk': req.pk}))
        self.assertNotContains(resp, '13.082700')
        self.assertNotContains(resp, 'Navigate to Help Location')

    def test_decline_stop_sharing_cancellation_and_expiration(self):
        self.client.force_login(self.seeker)
        self.client.post(
            reverse('requests:request_nearby'),
            {
                'category': self.category.pk,
                'title': 'Need help carrying printer box',
                'description': 'Looking for quick local assistance moving equipment.',
                'search_radius_km': 5,
                'urgency_level': 'low',
                'latitude': '13.082700',
                'longitude': '80.270700',
                'location_consent_given': True,
            },
        )
        req = HelpRequest.objects.get(title='Need help carrying printer box')

        # Helper 2 declines
        self.client.force_login(self.helper_second)
        self.client.post(reverse('requests:nearby_decline', kwargs={'pk': req.pk}))
        alert2 = NearbyHelperAlert.objects.get(help_request=req, helper=self.helper_second)
        self.assertEqual(alert2.status, NearbyHelperAlert.STATUS_DECLINED)

        # Helper 1 accepts
        self.client.force_login(self.helper_near)
        self.client.post(reverse('requests:nearby_accept', kwargs={'pk': req.pk}))

        # Seeker stops sharing location -> coordinates deleted immediately
        self.client.force_login(self.seeker)
        self.client.post(reverse('requests:nearby_stop_sharing', kwargs={'pk': req.pk}))
        req.refresh_from_db()
        self.assertFalse(req.location_sharing_active)
        self.assertIsNone(req.latitude)
        self.assertIsNone(req.longitude)

        self.client.force_login(self.helper_near)
        resp = self.client.get(reverse('requests:detail', kwargs={'pk': req.pk}))
        self.assertNotContains(resp, 'Navigate to Help Location')

        # Cancellation also marks status Cancelled and ensures no location exposed
        self.client.force_login(self.seeker)
        self.client.post(
            reverse('requests:update_status', kwargs={'pk': req.pk}),
            {'status': HelpRequest.STATUS_CANCELLED},
        )
        req.refresh_from_db()
        self.assertEqual(req.status, HelpRequest.STATUS_CANCELLED)

        # Expiration retention policy clears coordinates
        expired_req = HelpRequest.objects.create(
            seeker=self.seeker,
            category=self.category,
            title='Expired nearby test request',
            description='This request has passed its expiration timestamp.',
            is_nearby_request=True,
            latitude=Decimal('13.082700'),
            longitude=Decimal('80.270700'),
            search_radius_km=5,
            location_consent_given=True,
            location_sharing_active=True,
            status=HelpRequest.STATUS_HELPERS_NOTIFIED,
            expires_at=timezone.now() - timedelta(minutes=10),
        )
        out = StringIO()
        call_command('cleanup_expired_locations', stdout=out)
        expired_req.refresh_from_db()
        self.assertEqual(expired_req.status, HelpRequest.STATUS_EXPIRED)
        self.assertFalse(expired_req.location_sharing_active)
        self.assertIsNone(expired_req.latitude)
        self.assertIsNone(expired_req.longitude)


class NearbyRadiusExpansionTests(TestCase):
    def setUp(self):
        self.category = HelpCategory.objects.first()
        self.general_category = (
            HelpCategory.objects.filter(slug='other-help').first()
            or self.category
        )
        NearbyHelpConfig.objects.update_or_create(
            pk=1, defaults={'expansion_wait_minutes': 5, 'max_radius_km': 10}
        )

        # Seeker at (13.082700, 80.270700)
        self.seeker = User.objects.create_user(
            username='exp_seeker',
            email='exp_seeker@example.com',
            password='StrongPassword123!',
            first_name='Karthik',
        )
        self.seeker.profile.city = 'Velachery'
        self.seeker.profile.country = 'India'
        self.seeker.profile.save()

        # Helper A: ~2.0 KM away (inside initial 5 KM)
        self.helper_3km = self._make_helper(
            'helper_3km', 'h3@example.com', '13.100000', '80.270700', radius=10
        )
        # Helper B: ~6.1 KM away (matched at 7 KM)
        self.helper_6km = self._make_helper(
            'helper_6km', 'h6@example.com', '13.137500', '80.270700', radius=10
        )
        # Helper C: ~8.8 KM away (matched at 10 KM)
        self.helper_9km = self._make_helper(
            'helper_9km', 'h9@example.com', '13.162000', '80.270700', radius=10
        )
        # Helper D: ~12.5 KM away (beyond 10 KM maximum)
        self.helper_12km = self._make_helper(
            'helper_12km', 'h12@example.com', '13.195000', '80.270700', radius=10
        )
        # Helper E: ~2.0 KM away but notifications disabled
        self.helper_muted = self._make_helper(
            'helper_muted',
            'hm@example.com',
            '13.099000',
            '80.270700',
            radius=10,
            notif_enabled=False,
        )

    def _make_helper(
        self, username, email, lat, lon, radius=10, notif_enabled=True
    ):
        user = User.objects.create_user(
            username=username, email=email, password='StrongPassword123!'
        )
        p = user.profile
        p.is_available_for_nearby_help = True
        p.nearby_notifications_enabled = notif_enabled
        p.nearby_status = Profile.NEARBY_STATUS_ONLINE
        p.service_radius_km = radius
        p.latitude = Decimal(lat)
        p.longitude = Decimal(lon)
        p.save()
        return user

    def _create_initial_nearby_request(self, radius_override=None):
        self.client.force_login(self.seeker)
        payload = {
            'category': self.category.pk,
            'service_type': HelpRequest.SERVICE_FREE,
            'title': 'Bike breakdown near Velachery check',
            'description': 'My bicycle chain broke and need a hand fixing it nearby.',
            'urgency_level': 'medium',
            'latitude': '13.082700',
            'longitude': '80.270700',
            'location_consent_given': True,
        }
        if radius_override is not None:
            payload['search_radius_km'] = radius_override
        self.client.post(reverse('requests:request_nearby'), payload)
        return HelpRequest.objects.get(title='Bike breakdown near Velachery check')

    def test_01_02_initial_search_starts_at_5km_and_notifies_eligible(self):
        # Even if tampered POST passes 20 or 10, initial search MUST start at 5 KM
        req = self._create_initial_nearby_request(radius_override=20)
        self.assertEqual(req.search_radius_km, 5)
        self.assertEqual(req.search_stage, 1)
        self.assertFalse(req.max_radius_reached)
        self.assertEqual(req.helpers_notified_count, 1)
        self.assertTrue(
            NearbyHelperAlert.objects.filter(
                help_request=req, helper=self.helper_3km
            ).exists()
        )
        self.assertFalse(
            NearbyHelperAlert.objects.filter(
                help_request=req, helper=self.helper_6km
            ).exists()
        )
        self.assertFalse(
            NearbyHelperAlert.objects.filter(
                help_request=req, helper=self.helper_muted
            ).exists()
        )

        notif = Notification.objects.get(
            recipient=self.helper_3km, notification_type='nearby_help_alert'
        )
        self.assertIn('THUNAIVAN', notif.title)
        self.assertIn('Velachery', notif.message)
        self.assertIn('Approximate distance:', notif.message)
        self.assertNotIn('13.082700', notif.message)

    def test_03_04_05_06_07_controlled_expansion_dedup_and_10km_cap(self):
        req = self._create_initial_nearby_request()

        # Before waiting period expires, expansion is blocked on server
        resp = self.client.post(reverse('requests:nearby_expand', args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(req.search_radius_km, 5)

        # Simulate wait elapsed -> Expand 5 KM -> 7 KM
        HelpRequest.objects.filter(pk=req.pk).update(
            initial_search_at=timezone.now() - timedelta(minutes=6)
        )
        resp = self.client.get(reverse('requests:detail', args=[req.pk]))
        self.assertContains(resp, 'Expand Search to 7 KM')

        self.client.post(reverse('requests:nearby_expand', args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(req.search_radius_km, 7)
        self.assertEqual(req.search_stage, 2)
        self.assertFalse(req.max_radius_reached)
        self.assertEqual(req.helpers_notified_count, 2)
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.helper_3km, notification_type='nearby_help_alert'
            ).count(),
            1,
        )
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.helper_6km, notification_type='nearby_help_alert'
            ).count(),
            1,
        )

        # Wait elapsed -> Expand 7 KM -> 10 KM (Maximum)
        HelpRequest.objects.filter(pk=req.pk).update(
            last_expansion_at=timezone.now() - timedelta(minutes=6)
        )
        resp = self.client.get(reverse('requests:detail', args=[req.pk]))
        self.assertContains(resp, 'Expand Search to 10 KM')

        self.client.post(reverse('requests:nearby_expand', args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(req.search_radius_km, 10)
        self.assertEqual(req.search_stage, 3)
        self.assertTrue(req.max_radius_reached)
        self.assertEqual(req.helpers_notified_count, 3)
        self.assertTrue(
            NearbyHelperAlert.objects.filter(
                help_request=req, helper=self.helper_9km
            ).exists()
        )
        self.assertFalse(
            NearbyHelperAlert.objects.filter(
                help_request=req, helper=self.helper_12km
            ).exists()
        )
        self.assertEqual(len(req.expansion_history), 3)

        # No expand button appears at 10 KM and Stage 4 message + Retry appear
        resp = self.client.get(reverse('requests:detail', args=[req.pk]))
        self.assertNotContains(resp, 'Expand Search to')
        self.assertContains(
            resp,
            'No nearby helpers are currently available within 10 KM. You can try again later or contact local assistance.',
        )
        self.assertContains(resp, 'Retry Search')

        # Further expansion blocked at 10 KM
        self.client.post(reverse('requests:nearby_expand', args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(req.search_radius_km, 10)

        # Retry keeps cap <= 10 KM and never duplicates existing notifications
        self.client.post(reverse('requests:nearby_retry', args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(req.search_radius_km, 10)
        self.assertEqual(
            NearbyHelperAlert.objects.filter(help_request=req).count(), 3
        )

    def test_08_helper_responds_and_requester_selects_helper(self):
        req = self._create_initial_nearby_request()

        self.client.force_login(self.helper_3km)
        self.client.post(
            reverse('requests:nearby_respond', args=[req.pk]),
            {'response_message': 'I have a wrench set and can arrive in 10 mins.'},
        )
        req.refresh_from_db()
        self.assertEqual(req.responses_count, 1)
        alert = NearbyHelperAlert.objects.get(help_request=req, helper=self.helper_3km)
        self.assertEqual(alert.status, NearbyHelperAlert.STATUS_RESPONDED)

        # Requester reviews response and selects helper
        self.client.force_login(self.seeker)
        resp = self.client.get(reverse('requests:detail', args=[req.pk]))
        self.assertContains(resp, 'I have a wrench set and can arrive in 10 mins.')
        self.assertContains(resp, 'Select Helper')

        self.client.post(
            reverse('requests:nearby_select_helper', args=[req.pk, alert.pk])
        )
        req.refresh_from_db()
        self.assertEqual(req.accepted_helper, self.helper_3km)
        self.assertEqual(req.status, HelpRequest.STATUS_HELPER_ACCEPTED)
        self.assertTrue(HelpConnection.objects.filter(help_request=req).exists())

        # Selected helper now gets exact navigation access
        self.client.force_login(self.helper_3km)
        resp = self.client.get(reverse('requests:detail', args=[req.pk]))
        self.assertContains(resp, 'Navigate to Help Location')

    def test_09_10_cancelled_and_unauthorized_requests_cannot_expand(self):
        req = self._create_initial_nearby_request()
        HelpRequest.objects.filter(pk=req.pk).update(
            initial_search_at=timezone.now() - timedelta(minutes=10)
        )

        # Unauthorized user cannot expand (403 Forbidden)
        self.client.force_login(self.helper_3km)
        resp = self.client.post(reverse('requests:nearby_expand', args=[req.pk]))
        self.assertEqual(resp.status_code, 403)
        req.refresh_from_db()
        self.assertEqual(req.search_radius_km, 5)

        # Cancelled request cannot be expanded by owner
        self.client.force_login(self.seeker)
        self.client.post(
            reverse('requests:update_status', args=[req.pk]),
            {'status': HelpRequest.STATUS_CANCELLED},
        )
        self.client.post(reverse('requests:nearby_expand', args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(req.status, HelpRequest.STATUS_CANCELLED)
        self.assertEqual(req.search_radius_km, 5)

    def test_11_concurrent_and_repeated_expansion_prevented(self):
        req = self._create_initial_nearby_request()
        HelpRequest.objects.filter(pk=req.pk).update(
            initial_search_at=timezone.now() - timedelta(minutes=10)
        )

        ok1, _m1, n1 = expand_nearby_search(req.pk, self.seeker)
        # Immediate second expansion call at 7 KM -> fails wait guard / does not jump to 10 or duplicate
        ok2, _m2, n2 = expand_nearby_search(req.pk, self.seeker)
        self.assertTrue(ok1)
        self.assertFalse(ok2)
        self.assertEqual(n1, 1)
        self.assertEqual(n2, 0)
        req.refresh_from_db()
        self.assertEqual(req.search_radius_km, 7)
        self.assertEqual(
            NearbyHelperAlert.objects.filter(help_request=req).count(), 2
        )

    def test_admin_config_cannot_set_radius_above_10km(self):
        staff = User.objects.create_user(
            username='staff_nearby',
            email='staff_nearby@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        self.client.force_login(staff)
        # Attempt to set max_radius_km = 20 -> rejected
        resp = self.client.post(
            reverse('core:admin_nearby_requests'),
            {'expansion_wait_minutes': 3, 'max_radius_km': 20},
        )
        self.assertEqual(resp.status_code, 200)
        cfg = NearbyHelpConfig.get_config()
        self.assertEqual(cfg.max_radius_km, 10)
        self.assertEqual(cfg.expansion_wait_minutes, 5)

        # Valid wait update with max_radius_km=10 succeeds
        resp = self.client.post(
            reverse('core:admin_nearby_requests'),
            {'expansion_wait_minutes': 3, 'max_radius_km': 10},
        )
        self.assertRedirects(resp, reverse('core:admin_nearby_requests'))
        cfg.refresh_from_db()
        self.assertEqual(cfg.expansion_wait_minutes, 3)
        self.assertEqual(cfg.max_radius_km, 10)

        # Model validation also enforces <= 10
        cfg.max_radius_km = 15
        with self.assertRaises(ValidationError):
            cfg.full_clean()


class LiveArrivalTrackingTests(TestCase):
    """Tests for food-delivery style live helper arrival tracking and strict privacy permissions."""

    def setUp(self):
        self.category, _ = HelpCategory.objects.get_or_create(name='Daily Life Assistance')
        self.seeker = User.objects.create_user(
            username='track_seeker',
            email='track_seeker@example.com',
            password='StrongPassword123!',
            first_name='Meena',
        )
        self.helper = User.objects.create_user(
            username='track_helper',
            email='track_helper@example.com',
            password='StrongPassword123!',
            first_name='Arjun',
        )
        self.outsider = User.objects.create_user(
            username='track_outsider',
            email='track_outsider@example.com',
            password='StrongPassword123!',
        )
        self.req = HelpRequest.objects.create(
            seeker=self.seeker,
            category=self.category,
            title='Need immediate charger assistance',
            description='At office lobby',
            is_nearby_request=True,
            latitude=13.082700,
            longitude=80.270700,
            search_radius_km=5,
            location_consent_given=True,
            location_sharing_active=True,
            status=HelpRequest.STATUS_HELPER_ACCEPTED,
            accepted_helper=self.helper,
        )

    def test_tracking_access_restricted_to_seeker_and_accepted_helper(self):
        self.client.force_login(self.outsider)
        resp_status = self.client.get(reverse('requests:nearby_tracking_status', args=[self.req.pk]))
        self.assertEqual(resp_status.status_code, 403)

        resp_update = self.client.post(
            reverse('requests:nearby_tracking_update', args=[self.req.pk]),
            {'lat': '13.090000', 'lng': '80.270700'},
        )
        self.assertEqual(resp_update.status_code, 403)

        # Seeker can view status but cannot spoof helper live updates
        self.client.force_login(self.seeker)
        self.assertEqual(
            self.client.get(reverse('requests:nearby_tracking_status', args=[self.req.pk])).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                reverse('requests:nearby_tracking_update', args=[self.req.pk]),
                {'lat': '13.090000', 'lng': '80.270700'},
            ).status_code,
            403,
        )

    def test_helper_live_updates_progress_stages_eta_and_cleanup(self):
        import json

        # 1. Helper shares live coordinates ~1.1 km away -> on_the_way + in_progress
        self.client.force_login(self.helper)
        resp = self.client.post(
            reverse('requests:nearby_tracking_update', args=[self.req.pk]),
            data=json.dumps({'lat': '13.092700', 'lng': '80.270700'}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['tracking_active'])
        self.assertEqual(data['arrival_stage'], HelpRequest.ARRIVAL_ON_THE_WAY)
        self.assertGreater(data['distance_km'], 0.8)
        self.assertGreaterEqual(data['eta_minutes'], 1)
        self.assertEqual(data['request_status'], HelpRequest.STATUS_IN_PROGRESS)

        # 2. Requester polls live tracking endpoint and renders tracker UI
        self.client.force_login(self.seeker)
        poll = self.client.get(reverse('requests:nearby_tracking_status', args=[self.req.pk]))
        self.assertEqual(poll.status_code, 200)
        self.assertAlmostEqual(poll.json()['helper_lat'], 13.092700, places=4)
        detail = self.client.get(reverse('requests:detail', args=[self.req.pk]))
        self.assertContains(detail, 'Live Arrival Tracker')

        # 3. Helper gets within 200m -> auto arriving_soon
        self.client.force_login(self.helper)
        resp_near = self.client.post(
            reverse('requests:nearby_tracking_update', args=[self.req.pk]),
            data=json.dumps({'lat': '13.084200', 'lng': '80.270700'}),
            content_type='application/json',
        )
        self.assertEqual(resp_near.json()['arrival_stage'], HelpRequest.ARRIVAL_ARRIVING_SOON)
        self.assertEqual(resp_near.json()['eta_minutes'], 1)

        # 4. Helper reaches destination -> arrived
        resp_arrived = self.client.post(
            reverse('requests:nearby_tracking_update', args=[self.req.pk]),
            data=json.dumps({'lat': '13.082700', 'lng': '80.270700'}),
            content_type='application/json',
        )
        self.assertEqual(resp_arrived.json()['arrival_stage'], HelpRequest.ARRIVAL_ARRIVED)
        self.assertEqual(resp_arrived.json()['eta_minutes'], 0)

        # 5. Stopping tracking clears helper live coordinates
        resp_stop = self.client.post(
            reverse('requests:nearby_tracking_update', args=[self.req.pk]),
            data=json.dumps({'action': 'stop'}),
            content_type='application/json',
        )
        self.assertFalse(resp_stop.json()['tracking_active'])
        self.assertIsNone(resp_stop.json()['helper_lat'])


class ProductEnhancementsFlowTests(TestCase):
    def setUp(self):
        self.category = HelpCategory.objects.first()
        self.seeker = User.objects.create_user(
            username='pin_seeker', email='ps@example.com', password='StrongPassword123!'
        )
        self.helper = User.objects.create_user(
            username='pin_helper', email='ph@example.com', password='StrongPassword123!'
        )
        self.online_helper = User.objects.create_user(
            username='online_helper', email='oh@example.com', password='StrongPassword123!'
        )
        hp = self.helper.profile
        hp.is_available_for_nearby_help = True
        hp.nearby_status = Profile.NEARBY_STATUS_ONLINE
        hp.service_radius_km = 10
        hp.latitude = Decimal('13.090000')
        hp.longitude = Decimal('80.270700')
        hp.save()

    def test_landmark_arrival_pin_whatsapp_and_online_fallback(self):
        # 1. Create nearby request with landmark_note & community_chapter
        self.client.force_login(self.seeker)
        resp = self.client.post(
            reverse('requests:request_nearby'),
            {
                'category': self.category.pk,
                'service_type': HelpRequest.SERVICE_FREE,
                'title': 'Quick scooter check near Velachery metro',
                'description': 'Scooter battery dropped near the metro exit and need jump start guidance.',
                'landmark_note': 'Opposite Metro Gate B in blue shirt',
                'community_chapter': 'Velachery Chapter',
                'urgency_level': HelpRequest.URGENCY_HIGH,
                'latitude': '13.082700',
                'longitude': '80.270700',
                'location_consent_given': True,
            },
        )
        req = HelpRequest.objects.get(title='Quick scooter check near Velachery metro')
        self.assertRedirects(resp, reverse('requests:detail', args=[req.pk]))
        self.assertEqual(req.landmark_note, 'Opposite Metro Gate B in blue shirt')
        self.assertEqual(req.community_chapter, 'Velachery Chapter')

        # 2. Detail page has coordinate-free WhatsApp share URL
        detail = self.client.get(reverse('requests:detail', args=[req.pk]))
        self.assertContains(detail, 'https://wa.me/?text=')
        self.assertNotContains(detail, 'https://wa.me/?text=13.082700')

        # 3. Enable online fallback -> visible on Explore Help without exposing GPS
        online_resp = self.client.post(reverse('requests:nearby_enable_online', args=[req.pk]))
        self.assertRedirects(online_resp, reverse('requests:detail', args=[req.pk]))
        req.refresh_from_db()
        self.assertTrue(req.allow_online_fallback)

        self.client.force_login(self.online_helper)
        browse_resp = self.client.get(reverse('requests:browse'))
        self.assertContains(browse_resp, req.title)

        # Online helper cannot see exact GPS or landmark before selection
        online_detail = self.client.get(reverse('requests:detail', args=[req.pk]))
        self.assertNotContains(online_detail, 'Opposite Metro Gate B in blue shirt')
        self.assertNotContains(online_detail, '13.082700')

        # 4. Accepted nearby helper generates 4-digit PIN; only helper can verify it
        self.client.force_login(self.helper)
        self.client.post(reverse('requests:nearby_accept', args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(len(req.arrival_pin), 4)
        self.assertFalse(req.arrival_pin_verified)

        # Wrong PIN rejected
        self.client.post(reverse('requests:nearby_verify_pin', args=[req.pk]), {'pin': '9999' if req.arrival_pin != '9999' else '0000'})
        req.refresh_from_db()
        self.assertFalse(req.arrival_pin_verified)

        # Non-authorized user gets 403
        self.client.force_login(self.online_helper)
        forb = self.client.post(reverse('requests:nearby_verify_pin', args=[req.pk]), {'pin': req.arrival_pin})
        self.assertEqual(forb.status_code, 403)

        # Correct PIN by accepted helper verifies arrival & transitions to in_progress
        self.client.force_login(self.helper)
        self.client.post(reverse('requests:nearby_verify_pin', args=[req.pk]), {'pin': req.arrival_pin})
        req.refresh_from_db()
        self.assertTrue(req.arrival_pin_verified)
        self.assertEqual(req.arrival_stage, HelpRequest.ARRIVAL_ARRIVED)
        self.assertEqual(req.status, HelpRequest.STATUS_IN_PROGRESS)
