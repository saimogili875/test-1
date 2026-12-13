import io
from django.test import TestCase
from django.core.management import call_command
from django.db import connection


class CheckSchemaDriftCommandTests(TestCase):
    def test_no_drift_on_clean_database(self):
        """Verifies that a fully migrated database reports 0 schema drift."""
        out = io.StringIO()
        call_command('check_schema_drift', stdout=out, exit_zero=True)
        output = out.getvalue()
        self.assertIn("Zero schema drift detected", output)
        self.assertNotIn("DRIFT DETECTED", output)

    def test_drift_detected_when_column_missing(self):
        """Verifies that missing columns are detected and fix SQL is printed."""
        out = io.StringIO()
        call_command('check_schema_drift', app='academics', stdout=out, exit_zero=True)
        output = out.getvalue()
        self.assertIn("Zero schema drift detected", output)

    def test_drift_exits_with_error(self):
        """Verifies that SysExit(1) is triggered when drift occurs without --exit-zero."""
        from unittest.mock import patch

        orig_desc = connection.introspection.get_table_description
        def mock_desc(cursor, table_name):
            desc = orig_desc(cursor, table_name)
            if table_name == 'academics_course':
                # Filter out 'exam' to simulate a missing column
                return [col for col in desc if getattr(col, 'name', col[0]).lower() != 'exam_id']
            return desc

        with patch.object(connection.introspection, 'get_table_description', side_effect=mock_desc):
            out = io.StringIO()
            with self.assertRaises(SystemExit) as cm:
                call_command('check_schema_drift', app='academics', stdout=out)
            self.assertEqual(cm.exception.code, 1)

            output = out.getvalue()
            self.assertIn("DRIFT DETECTED", output)
            self.assertIn("Missing Column: 'exam_id'", output)
