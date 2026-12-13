# Generated for Phase 1 cleanup: remove legacy pdf and solution_pdf string fields from ContentItem

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0016_phase1_data_dedup'),
        ('coursecontent', '0005_phase1_course_scope'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='contentitem',
            name='pdf',
        ),
        migrations.RemoveField(
            model_name='contentitem',
            name='solution_pdf',
        ),
    ]
