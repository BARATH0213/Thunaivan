from django.db import migrations


DEFAULT_EMERGENCY_CONTACTS = [
    ('India', 'Integrated Emergency Response', '112', 'All-in-one national emergency helpline (Police, Fire, Medical).', 1),
    ('India', 'Women Helpline', '181', '24x7 women support and distress helpline.', 2),
    ('India', 'Women Police Helpline', '1091', 'Police helpline for women safety.', 3),
    ('India', 'Ambulance', '108', 'Emergency medical ambulance response.', 4),
    ('India', 'Fire and Rescue', '101', 'Fire emergency and rescue services.', 5),
    ('India', 'Child Helpline', '1098', 'Childline emergency protection service.', 6),
    ('India', 'Cybercrime Financial Fraud Helpline', '1930', 'Report online financial scams and cyber fraud immediately.', 7),
    ('United States', 'Emergency Services (Police / Fire / Ambulance)', '911', 'National emergency response number.', 1),
    ('Canada', 'Emergency Services (Police / Fire / Ambulance)', '911', 'National emergency response number.', 1),
    ('United Kingdom', 'Emergency Services (Police / Fire / Ambulance)', '999', 'National emergency response number.', 1),
    ('Singapore', 'Police Emergency', '999', 'Singapore Police Force emergency line.', 1),
    ('Singapore', 'Ambulance and Fire', '995', 'SCDF emergency medical and fire service.', 2),
    ('Global / Other', 'International Standard Emergency (GSM)', '112', 'Works on mobile networks in most countries worldwide.', 1),
]


def seed_contacts(apps, schema_editor):
    EmergencyContactConfig = apps.get_model('safety', 'EmergencyContactConfig')
    for country, name, phone, desc, order in DEFAULT_EMERGENCY_CONTACTS:
        EmergencyContactConfig.objects.get_or_create(
            country=country,
            phone_number=phone,
            defaults={
                'service_name': name,
                'description': desc,
                'display_order': order,
                'is_active': True,
            },
        )


def unseed_contacts(apps, schema_editor):
    EmergencyContactConfig = apps.get_model('safety', 'EmergencyContactConfig')
    EmergencyContactConfig.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ('safety', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_contacts, unseed_contacts),
    ]
