# Generated for Phase 1 ScheduleEvent student target

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0015_phase1_hierarchy_prep'),
        ('content', '0010_scheduleevent_live_platform_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name='scheduleevent',
            name='course',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='schedule_events',
                to='academics.course',
            ),
        ),
        migrations.AddField(
            model_name='scheduleevent',
            name='student',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='personal_schedule_events',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
