# Generated for Phase 1 cleanup: remove duplicate Video.lecture FK (Lecture -> Video is single direction)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0016_phase1_data_dedup'),
        ('content', '0011_phase1_schedule_student'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='video',
            name='lecture',
        ),
    ]
