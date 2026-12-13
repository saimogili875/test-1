from django.core.management.base import BaseCommand
from django.db.models import Q

from apps.academics.models import AcademicClass, Chapter, Lecture
from apps.questions.models import Question
from apps.tests.models import Test


class Command(BaseCommand):
    help = 'Read-only audit of all AcademicClass rows and their linked object counts.'

    def handle(self, *args, **options):
        classes = AcademicClass.objects.all().order_by('order', 'name')
        total = classes.count()
        self.stdout.write(f'Found {total} AcademicClass row(s):\n')

        header = (
            f"{'ID':<38} {'Name':<20} {'Courses':>7} {'Subjects':>8} "
            f"{'Chapters':>8} {'Lectures':>8} {'Questions':>9} {'Tests':>6}"
        )
        self.stdout.write(header)
        self.stdout.write('-' * len(header))

        for cls in classes:
            courses_count = cls.courses.count()
            subjects_count = cls.subjects.count()
            chapters_count = Chapter.objects.filter(subject__academic_class=cls).count()
            lectures_count = Lecture.objects.filter(chapter__subject__academic_class=cls).count()
            questions_count = (
                Question.objects.filter(
                    Q(subject__academic_class=cls) | Q(chapter__subject__academic_class=cls)
                )
                .distinct()
                .count()
            )
            tests_count = (
                Test.objects.filter(
                    Q(sections__subject__academic_class=cls)
                    | Q(course__classes=cls)
                    | Q(audience_courses__classes=cls)
                )
                .distinct()
                .count()
            )

            self.stdout.write(
                f"{str(cls.id):<38} {cls.name:<20} {courses_count:>7} {subjects_count:>8} "
                f"{chapters_count:>8} {lectures_count:>8} {questions_count:>9} {tests_count:>6}"
            )
