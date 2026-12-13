from django.db import migrations


def create_student_code_immutable_trigger(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
        CREATE OR REPLACE FUNCTION prevent_student_code_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF OLD.student_code IS NOT NULL AND OLD.student_code <> '' AND NEW.student_code IS DISTINCT FROM OLD.student_code THEN
                RAISE EXCEPTION 'student_code cannot be changed once assigned';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        DROP TRIGGER IF EXISTS trg_prevent_student_code_mutation ON student_profiles;
        CREATE TRIGGER trg_prevent_student_code_mutation
        BEFORE UPDATE ON student_profiles
        FOR EACH ROW
        EXECUTE FUNCTION prevent_student_code_mutation();
    """)


def drop_student_code_immutable_trigger(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
        DROP TRIGGER IF EXISTS trg_prevent_student_code_mutation ON student_profiles;
        DROP FUNCTION IF EXISTS prevent_student_code_mutation();
    """)


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0009_backfill_student_codes'),
    ]

    operations = [
        migrations.RunPython(
            create_student_code_immutable_trigger,
            reverse_code=drop_student_code_immutable_trigger,
        ),
    ]
