from django.db import migrations
from django.utils.text import slugify


DEFAULT_CATEGORIES = [
    (
        'Education',
        'Study support, homework guidance, exam prep, and academic mentoring.',
        'bi-book',
    ),
    (
        'Programming and Technology',
        'Python, Java, Django, web development, debugging, and tech troubleshooting.',
        'bi-code-slash',
    ),
    (
        'Career and Jobs',
        'Career direction, job search strategies, and workplace advice.',
        'bi-briefcase',
    ),
    (
        'Resume and Interview Preparation',
        'CV reviews, portfolio feedback, and mock interview practice.',
        'bi-file-earmark-person',
    ),
    (
        'Business Guidance',
        'Small business planning, marketing tips, and entrepreneurship mentoring.',
        'bi-graph-up-arrow',
    ),
    (
        'Language Learning',
        'Conversation practice, grammar help, and multilingual learning support.',
        'bi-translate',
    ),
    (
        'Daily Life Assistance',
        'Practical everyday advice, productivity, and non-emergency life guidance.',
        'bi-house-heart',
    ),
    (
        'General Knowledge',
        'Useful information, research pointers, and curiosity-driven questions.',
        'bi-lightbulb',
    ),
    (
        'Other Help',
        'Community support that does not fit into the other categories.',
        'bi-life-preserver',
    ),
]


def seed_categories(apps, schema_editor):
    HelpCategory = apps.get_model('requests', 'HelpCategory')
    for name, description, icon in DEFAULT_CATEGORIES:
        slug = slugify(name)
        HelpCategory.objects.get_or_create(
            slug=slug,
            defaults={
                'name': name,
                'description': description,
                'icon': icon,
            },
        )


def unseed_categories(apps, schema_editor):
    HelpCategory = apps.get_model('requests', 'HelpCategory')
    slugs = [slugify(item[0]) for item in DEFAULT_CATEGORIES]
    HelpCategory.objects.filter(slug__in=slugs).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('requests', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_categories, unseed_categories),
    ]
