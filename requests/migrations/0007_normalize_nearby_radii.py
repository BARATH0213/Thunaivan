from django.db import migrations


def normalize_existing_nearby_data(apps, schema_editor):
    Profile = apps.get_model('accounts', 'Profile')
    HelpRequest = apps.get_model('requests', 'HelpRequest')
    NearbyHelpConfig = apps.get_model('requests', 'NearbyHelpConfig')

    for profile in Profile.objects.all():
        changed = False
        if profile.service_radius_km and profile.service_radius_km > 10:
            profile.service_radius_km = 10
            changed = True
        elif profile.service_radius_km and profile.service_radius_km < 5:
            profile.service_radius_km = 5
            changed = True
        if changed:
            profile.save(update_fields=['service_radius_km'])

    for req in HelpRequest.objects.filter(is_nearby_request=True):
        if req.search_radius_km > 10:
            req.search_radius_km = 10
        elif req.search_radius_km < 5:
            req.search_radius_km = 5
        req.max_radius_reached = req.search_radius_km >= 10
        req.search_stage = 3 if req.search_radius_km >= 10 else (2 if req.search_radius_km == 7 else 1)
        req.helpers_notified_count = req.nearby_alerts.count()
        req.initial_search_at = req.initial_search_at or req.created_at
        req.save(
            update_fields=[
                'search_radius_km',
                'max_radius_reached',
                'search_stage',
                'helpers_notified_count',
                'initial_search_at',
            ]
        )

    NearbyHelpConfig.objects.get_or_create(
        pk=1, defaults={'expansion_wait_minutes': 5, 'max_radius_km': 10}
    )


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0006_profile_nearby_notifications_enabled_and_more'),
        ('requests', '0006_nearbyhelpconfig_helprequest_expansion_history_and_more'),
    ]

    operations = [
        migrations.RunPython(normalize_existing_nearby_data, migrations.RunPython.noop),
    ]
