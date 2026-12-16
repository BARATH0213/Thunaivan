import os

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from requests.models import HelpCategory, HelpRequest


class Command(BaseCommand):
    help = (
        'Create isolated UAT test admin and test user accounts (only permitted when '
        'ENVIRONMENT=uat or with --force-local in local development).'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--force-local',
            action='store_true',
            help='Allow seeding UAT sample accounts when ENVIRONMENT=local.',
        )

    def handle(self, *args, **options):
        env = getattr(settings, 'ENVIRONMENT', 'local')
        if env == 'production':
            raise CommandError(
                'SECURITY BLOCK: seed_uat_data must NEVER run in the PRODUCTION environment.'
            )
        if env != 'uat' and not options.get('force_local'):
            raise CommandError(
                f'Refusing to seed UAT data in ENVIRONMENT="{env}". Set ENVIRONMENT=uat or pass --force-local.'
            )

        admin_pw = os.environ.get('UAT_TEST_ADMIN_PASSWORD', 'UatAdminTest!2026')
        user_pw = os.environ.get('UAT_TEST_USER_PASSWORD', 'UatTesterPass!2026')

        admin_user, created_a = User.objects.get_or_create(
            username='uat_admin',
            defaults={
                'email': 'uat_admin@uat.thunaivan.test',
                'first_name': 'UAT',
                'last_name': 'Administrator',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created_a:
            admin_user.set_password(admin_pw)
            admin_user.save()
        admin_user.profile.email_verified = True
        admin_user.profile.country = 'India'
        admin_user.profile.city = 'Chennai'
        admin_user.profile.save()

        seeker, created_s = User.objects.get_or_create(
            username='uat_seeker',
            defaults={
                'email': 'uat_seeker@uat.thunaivan.test',
                'first_name': 'UAT',
                'last_name': 'Seeker',
            },
        )
        if created_s:
            seeker.set_password(user_pw)
            seeker.save()
        seeker.profile.email_verified = True
        seeker.profile.country = 'India'
        seeker.profile.city = 'Velachery'
        seeker.profile.skills = 'Python, Testing'
        seeker.profile.save()

        helper, created_h = User.objects.get_or_create(
            username='uat_helper',
            defaults={
                'email': 'uat_helper@uat.thunaivan.test',
                'first_name': 'UAT',
                'last_name': 'Helper',
            },
        )
        if created_h:
            helper.set_password(user_pw)
            helper.save()
        helper.profile.email_verified = True
        helper.profile.country = 'India'
        helper.profile.city = 'Adyar'
        helper.profile.skills = 'Python, Django, Mentoring'
        helper.profile.save()

        category = HelpCategory.objects.first()
        if category and not HelpRequest.objects.filter(seeker=seeker).exists():
            HelpRequest.objects.create(
                seeker=seeker,
                category=category,
                title='[UAT Sample] Need Python Django staging test review',
                description='Sample UAT staging request created exclusively for testing THUNAIVAN workflows.',
                country='India',
                location='Velachery',
                preferred_language='English',
            )

        self.stdout.write(
            self.style.SUCCESS(
                'UAT accounts verified: uat_admin (Admin), uat_seeker, uat_helper.'
            )
        )
