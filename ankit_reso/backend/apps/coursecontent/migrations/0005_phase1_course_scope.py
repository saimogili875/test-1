# Generated for Phase 1 course-scoped content

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0015_phase1_hierarchy_prep'),
        ('coursecontent', '0004_contentitem_share_mode_coursesection_share_mode_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='contentitem',
            name='course',
            field=models.ForeignKey(
                blank=True,
                help_text='Course this item is scoped to',
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='content_items',
                to='academics.course',
            ),
        ),
        migrations.AlterField(
            model_name='contentitem',
            name='section',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='items',
                to='coursecontent.coursesection',
            ),
        ),
        migrations.AddIndex(
            model_name='contentitem',
            index=models.Index(fields=['course', 'chapter', 'is_published'], name='courseconte_course__320131_idx'),
        ),
    ]
