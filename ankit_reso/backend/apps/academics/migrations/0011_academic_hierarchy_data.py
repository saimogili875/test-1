from django.db import migrations


def forward_hierarchy_migration(apps, schema_editor):
    from apps.academics.management.commands.migrate_academic_hierarchy import run_hierarchy_migration
    run_hierarchy_migration(stdout=None, dry_run=False, get_model=apps.get_model)


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0010_academic_hierarchy_prep'),
        ('questions', '0002_dpp_question_chapter_dppquestion'),
        ('materials', '0001_initial'),
        ('content', '0004_liveclass_notification_scheduleevent_liveattendance'),
        ('coursecontent', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(forward_hierarchy_migration, reverse_code=migrations.RunPython.noop),
    ]
