# Generated for Phase 1 cleanup: standalone AcademicClass, remove Course.academic_class, case-insensitive Chapter name constraint

from django.db import migrations, models
import django.db.models.functions.text


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0016_phase1_data_dedup'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='academicclass',
            name='unique_exam_class_slug',
        ),
        migrations.RemoveConstraint(
            model_name='academicclass',
            name='unique_exam_class_code',
        ),
        migrations.RemoveConstraint(
            model_name='academicclass',
            name='unique_exam_class_name',
        ),
        migrations.RemoveField(
            model_name='academicclass',
            name='exam',
        ),
        migrations.RemoveField(
            model_name='course',
            name='academic_class',
        ),
        migrations.AddConstraint(
            model_name='academicclass',
            constraint=models.UniqueConstraint(fields=('slug',), name='unique_academic_class_slug'),
        ),
        migrations.AddConstraint(
            model_name='academicclass',
            constraint=models.UniqueConstraint(fields=('code',), name='unique_academic_class_code'),
        ),
        migrations.AddConstraint(
            model_name='academicclass',
            constraint=models.UniqueConstraint(django.db.models.functions.text.Lower('name'), name='unique_academic_class_name'),
        ),
        migrations.RemoveConstraint(
            model_name='chapter',
            name='unique_subject_chapter_name',
        ),
        migrations.AddConstraint(
            model_name='chapter',
            constraint=models.UniqueConstraint(django.db.models.functions.text.Lower('name'), models.F('subject'), name='unique_subject_chapter_name'),
        ),
    ]
