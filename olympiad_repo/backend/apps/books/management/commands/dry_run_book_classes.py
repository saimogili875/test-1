from django.core.management.base import BaseCommand

from apps.academics.models import AcademicClass
from apps.books.class_linking import match_academic_class_for_book
from apps.books.models import BookProduct


class Command(BaseCommand):
    help = 'Read-only dry run showing which AcademicClass each unlinked BookProduct would link to.'

    def handle(self, *args, **options):
        all_classes = list(AcademicClass.objects.all().order_by('order', 'name'))
        unlinked_books = (
            BookProduct.objects.prefetch_related('academic_classes')
            .order_by('display_order', 'created_at')
        )

        count = 0
        matched_count = 0
        for book in unlinked_books:
            if book.academic_classes.exists():
                continue
            count += 1
            matched = match_academic_class_for_book(book.title, book.class_label, all_classes)
            if matched:
                matched_count += 1
                target = f"{matched.name} ({matched.slug})"
            else:
                target = 'NONE (stays unassigned)'
            self.stdout.write(f"{book.title} | class_label={book.class_label!r} -> {target}")

        self.stdout.write(f"DRY RUN COMPLETE: {count} unlinked books checked, {matched_count} would be linked.")
