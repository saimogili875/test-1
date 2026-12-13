# Generated for Phase 1 course-scoped DPPs

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0015_phase1_hierarchy_prep'),
        ('questions', '0005_question_question_image_question_question_image_url_and_more'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='dpp',
            name='unique_chapter_dpp_number',
        ),
        migrations.AddField(
            model_name='dpp',
            name='course',
            field=models.ForeignKey(
                blank=True,
                help_text='Course this DPP belongs to',
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='dpps',
                to='academics.course',
            ),
        ),
        migrations.AddField(
            model_name='dpp',
            name='share_mode',
            field=models.CharField(
                blank=True,
                choices=[('LINK', 'Link'), ('COPY', 'Copy')],
                default='LINK',
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name='dpp',
            name='source_dpp',
            field=models.ForeignKey(
                blank=True,
                help_text='Original DPP if linked or copied into another course',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='shared_copies',
                to='questions.dpp',
            ),
        ),
        migrations.AddConstraint(
            model_name='dpp',
            constraint=models.UniqueConstraint(
                condition=models.Q(('course__isnull', False)),
                fields=('course', 'chapter', 'dpp_number'),
                name='unique_course_chapter_dpp_number',
            ),
        ),
        migrations.AddConstraint(
            model_name='dpp',
            constraint=models.UniqueConstraint(
                condition=models.Q(('course__isnull', True)),
                fields=('chapter', 'dpp_number'),
                name='unique_unscoped_chapter_dpp_number',
            ),
        ),
    ]
