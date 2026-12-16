from django.db import migrations


DEFAULT_LEVELS = [
    {
        'level_number': 1,
        'title': 'First Helping Hand',
        'min_contributions': 1,
        'badge_style': 'beginner',
        'description': 'Awarded for completing your first verified help request (Free or Paid).',
        'congratulatory_message': (
            "Congratulations on your first contribution!\n\n"
            "Every great journey begins with a single step. Today, you made someone's life "
            "a little easier through your help. Thank you for becoming part of the THUNAIVAN community."
        ),
    },
    {
        'level_number': 2,
        'title': 'Community Supporter',
        'min_contributions': 5,
        'badge_style': 'bronze',
        'description': 'Awarded for reaching 5 verified help contributions.',
        'congratulatory_message': (
            "Your kindness deserves recognition!\n\n"
            "You have successfully helped several people. Your willingness to support others "
            "is helping build a stronger and more caring community. Thank you for being part of THUNAIVAN."
        ),
    },
    {
        'level_number': 3,
        'title': 'Community Champion',
        'min_contributions': 15,
        'badge_style': 'silver',
        'description': 'Awarded for reaching 15 verified help contributions.',
        'congratulatory_message': (
            "You are making a difference!\n\n"
            "Your continued support shows that helping others is more than a one-time action. "
            "Your contributions are creating stronger connections and a more supportive community. "
            "We appreciate everything you do."
        ),
    },
    {
        'level_number': 4,
        'title': 'Community Hero',
        'min_contributions': 30,
        'badge_style': 'gold',
        'description': 'Awarded for reaching 30 verified help contributions.',
        'congratulatory_message': (
            "Your contribution inspires others!\n\n"
            "Your dedication to helping people has made a meaningful difference. Your time, "
            "skills, knowledge, and effort are valuable to the community. Keep inspiring others "
            "through your actions."
        ),
    },
    {
        'level_number': 5,
        'title': 'Global Helping Star',
        'min_contributions': 50,
        'badge_style': 'platinum',
        'description': 'Awarded for reaching 50 or more verified help contributions.',
        'congratulatory_message': (
            "You are an inspiration!\n\n"
            "Your journey of helping others has touched many lives. Whether through your time, "
            "knowledge, skills, or professional service, you have made a meaningful contribution. "
            "THUNAIVAN proudly celebrates your dedication."
        ),
    },
]


def seed_levels(apps, schema_editor):
    AchievementLevel = apps.get_model('appreciation', 'AchievementLevel')
    for data in DEFAULT_LEVELS:
        AchievementLevel.objects.get_or_create(
            level_number=data['level_number'],
            defaults=data,
        )


def unseed_levels(apps, schema_editor):
    AchievementLevel = apps.get_model('appreciation', 'AchievementLevel')
    AchievementLevel.objects.filter(
        level_number__in=[d['level_number'] for d in DEFAULT_LEVELS]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('appreciation', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_levels, unseed_levels),
    ]
