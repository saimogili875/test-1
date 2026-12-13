# Generated for Phase 1 hierarchy simplification (Step 1: Prep)

import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0014_remove_course_status'),
    ]

    operations = [
        migrations.AlterField(
            model_name='academicclass',
            name='exam',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='classes',
                to='academics.exam',
            ),
        ),
        migrations.CreateModel(
            name='CourseChapter',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('order', models.IntegerField(default=0)),
                ('is_published', models.BooleanField(default=True)),
                ('chapter', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='course_links', to='academics.chapter')),
                ('course', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='course_chapters', to='academics.course')),
            ],
            options={
                'ordering': ['order', 'created_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='coursechapter',
            constraint=models.UniqueConstraint(fields=('course', 'chapter'), name='unique_course_chapter'),
        ),
        migrations.AddField(
            model_name='course',
            name='chapters',
            field=models.ManyToManyField(blank=True, related_name='courses', through='academics.CourseChapter', to='academics.chapter'),
        ),
        migrations.AddField(
            model_name='lecture',
            name='course',
            field=models.ForeignKey(
                blank=True,
                help_text='Course this lecture is attached to',
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='lectures',
                to='academics.course',
            ),
        ),
    ]
