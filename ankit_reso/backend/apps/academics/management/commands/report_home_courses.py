from django.core.management.base import BaseCommand
from apps.academics.home_courses_services import report_home_courses_state


class Command(BaseCommand):
    help = 'Read-only report of courses currently shown on the home page and published courses with no class.'

    def handle(self, *args, **options):
        report = report_home_courses_state()
        self.stdout.write('=== Currently Shown Home Courses (Legacy Categories) ===')
        for row in report['currently_shown_legacy']:
            cls_str = ', '.join(row['classes']) or 'NO CLASS'
            self.stdout.write(f" - [{row['category']}] {row['title']} ({row['slug']}) -> Classes: {cls_str}")

        self.stdout.write('\n=== Published Courses Without Any AcademicClass ===')
        for c in report['published_courses_without_class']:
            self.stdout.write(f" - {c['title']} ({c['slug']}) [id={c['id']}]")
        if not report['published_courses_without_class']:
            self.stdout.write(' (none)')
