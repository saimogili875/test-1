from django.core.management.base import BaseCommand
from apps.academics.home_courses_services import seed_home_courses_from_current


class Command(BaseCommand):
    help = 'Dry-run (default) or --apply idempotent seed for HomeCourseClass and HomeCourse.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Apply seed rows to database')

    def handle(self, *args, **options):
        apply_flag = bool(options.get('apply'))
        res = seed_home_courses_from_current(apply=apply_flag)
        mode = 'APPLIED' if res['applied'] else 'DRY RUN'
        self.stdout.write(f"=== Home Courses Seed ({mode}) ===")
        for item in res['classes']:
            self.stdout.write(f"Class {item['class_name']} ({item['class_slug']}): {', '.join(item['courses'])}")
        if not apply_flag:
            self.stdout.write(self.style.WARNING('Dry run only. Pass --apply to persist.'))
