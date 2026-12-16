from django.core.management.base import BaseCommand

from requests.nearby_utils import expire_stale_nearby_requests


class Command(BaseCommand):
    help = 'Expire stale nearby help requests and clear/anonymize expired GPS coordinates.'

    def handle(self, *args, **options):
        expired_count, cleared_count = expire_stale_nearby_requests()
        self.stdout.write(
            self.style.SUCCESS(
                f'Expired {expired_count} nearby request(s); cleared coordinates on {cleared_count} finished request(s).'
            )
        )
