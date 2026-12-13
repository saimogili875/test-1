# Generated for Phase 1 Test audience scoping

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0015_phase1_hierarchy_prep'),
        ('tests', '0005_testseries_and_gating_fields'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='test',
            name='audience',
            field=models.CharField(
                choices=[
                    ('ALL_LOGGED_IN', 'All Logged-In Students'),
                    ('SELECTED_COURSES', 'Selected Courses'),
                    ('SELECTED_STUDENTS', 'Selected Students'),
                ],
                db_index=True,
                default='ALL_LOGGED_IN',
                max_length=30,
            ),
        ),
        migrations.AddField(
            model_name='test',
            name='audience_courses',
            field=models.ManyToManyField(
                blank=True,
                help_text='Courses whose active students can see and write this exam when audience=SELECTED_COURSES',
                related_name='targeted_tests',
                to='academics.course',
            ),
        ),
        migrations.AddField(
            model_name='test',
            name='audience_students',
            field=models.ManyToManyField(
                blank=True,
                help_text='Specific students who can see and write this exam when audience=SELECTED_STUDENTS',
                related_name='targeted_tests',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
