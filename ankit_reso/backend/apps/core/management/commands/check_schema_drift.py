import sys
from django.core.management.base import BaseCommand
from django.apps import apps
from django.db import connection, router
from django.db.models.fields import NOT_PROVIDED


class Command(BaseCommand):
    help = "Inspects database tables and columns and detects any schema drift against Django models."

    def add_arguments(self, parser):
        parser.add_argument(
            '--app',
            type=str,
            default=None,
            help='Limit drift check to a specific app label (e.g. academics).'
        )
        parser.add_argument(
            '--fix-sql',
            action='store_true',
            help='Output idempotent SQL statements (ADD COLUMN IF NOT EXISTS) to fix detected column drifts.'
        )
        parser.add_argument(
            '--exit-zero',
            action='store_true',
            help='Always exit with status 0 even if drift is detected.'
        )

    def handle(self, *args, **options):
        app_filter = options.get('app')
        show_fix_sql = options.get('fix_sql')
        exit_zero = options.get('exit_zero')

        self.stdout.write(self.style.MIGRATE_HEADING("=== [SCHEMA DRIFT CHECK] Inspecting Database vs Django Models ==="))

        with connection.cursor() as cursor:
            raw_table_names = connection.introspection.table_names(cursor)
            db_tables = {t.lower(): t for t in raw_table_names}

            table_columns = {}
            for table_lower, orig_table in db_tables.items():
                desc = connection.introspection.get_table_description(cursor, orig_table)
                # desc item: col.name or col[0]
                cols = {getattr(col, 'name', col[0]).lower(): getattr(col, 'name', col[0]) for col in desc}
                table_columns[table_lower] = cols

        all_models = apps.get_models()
        missing_tables = []
        missing_columns = []
        total_models_checked = 0
        total_fields_checked = 0

        for model in all_models:
            if app_filter and model._meta.app_label != app_filter:
                continue
            if model._meta.abstract or model._meta.proxy or not model._meta.managed:
                continue

            total_models_checked += 1
            table_name = model._meta.db_table
            table_key = table_name.lower()

            if table_key not in table_columns:
                missing_tables.append((model, table_name))
                continue

            existing_cols = table_columns[table_key]
            for field in model._meta.concrete_fields:
                col_name = field.column
                if not col_name:
                    continue
                total_fields_checked += 1
                if col_name.lower() not in existing_cols:
                    missing_columns.append((model, table_name, field, col_name))

        # Report findings
        if not missing_tables and not missing_columns:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✓ [OK] Zero schema drift detected across {total_models_checked} models and {total_fields_checked} fields."
                )
            )
            return

        # Drift detected
        self.stdout.write(
            self.style.ERROR(
                f"✗ [DRIFT DETECTED] Found {len(missing_tables)} missing table(s) and {len(missing_columns)} missing column(s)!"
            )
        )

        if missing_tables:
            self.stdout.write(self.style.WARNING("\nMissing Tables:"))
            for model, table in missing_tables:
                self.stdout.write(f"  - Model: {model._meta.label} -> Table: '{table}' (Table not found in database)")

        generated_sqls = []
        if missing_columns:
            self.stdout.write(self.style.WARNING("\nMissing Columns:"))
            for model, table, field, col in missing_columns:
                db_type = field.db_type(connection) or "text"
                
                # Determine default / null clause
                default_clause = ""
                if field.has_default():
                    def_val = field.default
                    if callable(def_val):
                        try:
                            def_val = def_val()
                        except Exception:
                            def_val = None
                    if isinstance(def_val, str):
                        default_clause = f" DEFAULT '{def_val}'"
                    elif isinstance(def_val, bool):
                        default_clause = f" DEFAULT {str(def_val).upper()}"
                    elif isinstance(def_val, (int, float)):
                        default_clause = f" DEFAULT {def_val}"
                    elif def_val is not None:
                        default_clause = f" DEFAULT '{def_val}'"

                null_clause = " NULL" if field.null else (" NOT NULL" if default_clause else "")
                sql = f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{col}" {db_type}{default_clause}{null_clause};'
                generated_sqls.append(sql)

                self.stdout.write(
                    f"  - Model: {model._meta.label} | Table: '{table}' | Missing Column: '{col}' ({db_type})"
                )

        if show_fix_sql or generated_sqls:
            self.stdout.write(self.style.MIGRATE_HEADING("\n--- Recommended Idempotent Fix SQL ---"))
            for sql in generated_sqls:
                self.stdout.write(self.style.NOTICE(sql))
            self.stdout.write(self.style.MIGRATE_HEADING("--------------------------------------\n"))

        if not exit_zero:
            sys.exit(1)
